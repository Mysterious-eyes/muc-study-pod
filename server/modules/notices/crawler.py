"""抓取流水线（管道-过滤器）：列表页 → 解析 → 去重 → 详情页 → 规则分类 → 截止日期抽取 → 入库 → 发布事件
→（可选）大模型复核拿不准的通知（review.py）。

礼貌抓取：同一主机两次请求至少间隔 1.5 秒；每个来源每轮最多补 12 篇详情；
默认 2 小时一轮。学校网站没有 robots.txt，但仍按低频、可识别的方式访问。
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from urllib.parse import urlparse

import httpx

from . import store
from .classify import classify, find_times
from .extract import extract_detail, extract_items, next_page_url
from .sources import SOURCES

log = logging.getLogger('studypod.notices')
UA = 'Mozilla/5.0 (compatible; MUCLearningPod/0.2; student study platform, low-frequency)'
HOST_GAP = 1.5
DETAIL_LIMIT = 12
_last_hit: dict[str, float] = {}
_host_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
_page_cache: dict[str, str] = {}  # 一轮抓取内的列表页缓存（就业网三个栏目在同一页）
_final: dict[str, str] = {}  # 请求地址 → 跟随跳转后的最终地址
_lock = asyncio.Lock()
state = {'running': False, 'started': '', 'finished': ''}


async def _get(client: httpx.AsyncClient, url: str, cache: bool = False) -> str:
    if cache and url in _page_cache:
        return _page_cache[url]
    host = urlparse(url).netloc
    async with _host_locks[host]:  # 同一主机串行 + 间隔
        if cache and url in _page_cache:
            return _page_cache[url]
        wait = _last_hit.get(host, 0) + HOST_GAP - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            r = await client.get(url)
        finally:
            _last_hit[host] = time.monotonic()
    _final[url] = str(r.url)
    r.raise_for_status()
    if not r.encoding or r.encoding.lower() in ('iso-8859-1', 'ascii'):
        r.encoding = 'utf-8'
    if cache:
        _page_cache[url] = r.text
    return r.text


async def crawl_source(client: httpx.AsyncClient, source: dict) -> dict:
    run = store.run_start(source['id'])
    found = added = 0
    new_ids: list[str] = []
    try:
        url, items = source['url'], []
        pages = source.get('pages', 1) if not store.source_has_items(source['id']) else 1
        for _ in range(pages):
            html = await _get(client, url, cache=True)
            items += extract_items(html, url, source.get('marker'))
            if source.get('title_prefix'):
                for i in items:
                    i['title'] = i['title'] if i['title'].startswith(source['title_prefix']) else source['title_prefix'] + i['title']
            url = next_page_url(html, url)
            if not url:
                break
        found = len(items)
        done = store.known([i['url'] for i in items])
        budget = DETAIL_LIMIT
        for item in items:
            item.update(source=source['id'], content='', attachments=[], detail=0)
            internal = urlparse(item['url']).netloc.endswith('muc.edu.cn')
            if item['url'] not in done and budget > 0 and internal:
                budget -= 1
                try:
                    html = await _get(client, item['url'])
                    detail = extract_detail(html, item['url'])
                    if not urlparse(_final.get(item['url'], item['url'])).netloc.endswith('muc.edu.cn'):
                        detail = {'text': '', 'attachments': [], 'published': ''}  # 跳到公众号等外站，不取正文
                    item.update(content=detail['text'], attachments=detail['attachments'], detail=1)
                    item['published'] = item['published'] or detail['published']
                except httpx.HTTPError as exc:
                    log.info('详情页失败 %s: %s', item['url'], exc)
            elif item['url'] in done:
                continue  # 已抓过详情，列表信息变化不大，跳过以减少写库
            item.update(classify(item, source))
            item.update(find_times(item['title'] + '。' + item['summary'] + '。' + item['content'], item['published']))
            if store.upsert(item):
                added += 1
                new_ids.append(store.nid(item['url']))
        store.run_finish(run, 'ok', found, added, '' if found else '列表页没有解析到通知，页面结构可能变了')
    except httpx.HTTPStatusError as exc:
        store.run_finish(run, 'failed', found, added, f'HTTP {exc.response.status_code}')
    except httpx.HTTPError as exc:
        store.run_finish(run, 'failed', found, added, f'网络错误：{exc.__class__.__name__}')
    except Exception as exc:  # 单个来源出错不影响其他来源
        log.exception('抓取 %s 失败', source['id'])
        store.run_finish(run, 'failed', found, added, str(exc))
    return {'source': source['id'], 'found': found, 'added': added, 'new_ids': new_ids}


async def crawl_all(bus=None, only: list[str] | None = None) -> list[dict]:
    if _lock.locked():
        return []
    async with _lock:
        state.update(running=True, started=store.now())
        _page_cache.clear()
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers={'User-Agent': UA}) as client:
                # 不同主机并发，同一主机串行（由 _get 的间隔保证）
                results = await asyncio.gather(*(crawl_source(client, s) for s in SOURCES if not only or s['id'] in only))
        finally:
            state.update(running=False, finished=store.now())
        new_ids = [i for r in results for i in r.pop('new_ids')]
        if bus and new_ids:
            # 事件驱动：订阅推送、问答知识库各自订阅这个事件，通知模块不知道也不关心谁在用
            await bus.publish('notices.new', {'notices': store.public_rows(new_ids)})
        return list(results)
