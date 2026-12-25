"""校园通知模块：抓取各部门网站通知 + 信息门户登录后的通知栏，筛出值得学生关注的部分。"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from server.kernel import campus
from server.kernel.llm import LLMError
from server.kernel.module import AgentTool, Kernel, Module

from . import crawler, portal, review, store
from .classify import CATEGORIES, TAGS, classify, find_times
from .sources import OFFICIAL_LINKS, PORTAL_SOURCES, SOURCES

log = logging.getLogger('studypod.notices')

_kernel: Kernel | None = None
_task: asyncio.Task | None = None
_last_manual = float('-inf')  # 不能用 0：monotonic 从开机算起，刚开机时会被误判为“刚刷新过”
_portal_lock = asyncio.Lock()
_portal_last = float('-inf')
portal_state = {'running': False, 'finished': '', 'message': ''}
router = APIRouter(prefix='/api/notices')


def _user(request: Request) -> dict:
    return request.state.user


@router.get('')
async def list_notices(request: Request, scope: str = 'for_me', tag: str = '', source: str = '', q: str = '',
                       starred: bool = False, limit: int = 30, offset: int = 0):
    return store.query(_user(request), scope, tag, source, q.strip()[:40], starred, min(limit, 100), max(offset, 0))


@router.get('/meta')
async def meta():
    runs = {r['source']: r for r in store.last_runs()}
    return {'tags': TAGS, 'links': OFFICIAL_LINKS, 'crawler': crawler.state, 'portal': portal_state,
            'review': {**review.stats(), 'llm': _kernel.llm.describe() if _kernel else {'available': False}},
            'sources': [{**{k: s[k] for k in ('id', 'name', 'dept', 'url', 'audience')}, 'restricted': bool(s.get('restricted')),
                         'run': runs.get(s['id'])} for s in SOURCES + PORTAL_SOURCES]}


@router.get('/deadlines')
async def deadlines(request: Request, days: int = 30):
    return store.deadlines(_user(request), min(days, 120))


@router.get('/calendar.ics')
async def calendar(request: Request):
    """把截止日期导出成日历文件，可导入手机/Outlook 日历。"""
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//MUCLearningPod//Notices//CN', 'X-WR-CALNAME:民大智学舱 · 截止提醒']
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    for d in store.deadlines(_user(request), 120):
        day = d['due'].replace('-', '')
        nxt = (date.fromisoformat(d['due']) + timedelta(days=1)).isoformat().replace('-', '')
        title = ('截止：' if d['due_kind'] == 'deadline' else '活动：') + d['title']
        lines += ['BEGIN:VEVENT', f'UID:{d["id"]}-{d["due_kind"]}@studypod', f'DTSTAMP:{stamp}',
                  f'DTSTART;VALUE=DATE:{day}', f'DTEND;VALUE=DATE:{nxt}',
                  'SUMMARY:' + title.replace(',', '\\,').replace(';', '\\;')[:200], f'URL:{d["url"]}',
                  'BEGIN:VALARM', 'TRIGGER:-P1D', 'ACTION:DISPLAY', 'DESCRIPTION:明天截止', 'END:VALARM', 'END:VEVENT']
    lines.append('END:VCALENDAR')
    return Response('\r\n'.join(lines) + '\r\n', media_type='text/calendar; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename="studypod-deadlines.ics"'})


@router.get('/{notice_id}')
async def detail(request: Request, notice_id: str):
    item = store.get(_user(request), notice_id)
    if not item:
        raise HTTPException(404, '通知不存在')
    store.set_state(_user(request), notice_id, read=True)
    return item


@router.post('/{notice_id}/state')
async def state(request: Request, notice_id: str):
    body = await request.json()
    if not store.get(_user(request), notice_id):
        raise HTTPException(404, '通知不存在')
    return store.set_state(_user(request), notice_id, read=body.get('read'), starred=body.get('starred'),
                           feedback=body.get('feedback'))


@router.post('/{notice_id}/summary')
async def summarize(request: Request, notice_id: str):
    item = store.get(_user(request), notice_id)
    if not item:
        raise HTTPException(404, '通知不存在')
    if item.get('ai_summary'):
        return {'text': item['ai_summary'], 'cached': True}
    if not _kernel or not _kernel.llm.available:
        raise HTTPException(400, '管理员尚未配置模型，暂不能生成摘要')
    prompt = (f'通知标题：{item["title"]}\n发布：{item["published"]}\n正文：{(item.get("content") or item.get("summary"))[:3500]}\n\n'
              '请用 3–5 条要点告诉一名大学生：这条通知和谁有关、要做什么、截止时间与地点、需要准备的材料。'
              '原文没写的就不要猜，最后一行写“原文未说明”的项目。')
    try:
        msg = await _kernel.llm.chat([{'role': 'system', 'content': '你是严谨的校园通知助手，只依据原文回答。'},
                                      {'role': 'user', 'content': prompt}], max_tokens=500)
    except LLMError as exc:
        raise HTTPException(502, str(exc))
    text = (msg.get('content') or '').strip()
    store.save_ai_summary(notice_id, text)
    return {'text': text, 'cached': False}


@router.post('/refresh')
async def refresh(request: Request):
    global _last_manual
    user = _user(request)
    gap = 60 if user.get('admin') else 600
    if time.monotonic() - _last_manual < gap:
        raise HTTPException(429, f'刚刷新过，请 {gap // 60} 分钟后再试')
    if crawler.state['running']:
        return {'ok': True, 'message': '正在抓取中'}
    _last_manual = time.monotonic()

    async def job():
        await crawler.crawl_all(_kernel.bus if _kernel else None)
        if user.get('campus') == 'ok':
            await crawl_portal(_kernel.bus if _kernel else None, user['id'])
        await review.run(_kernel.llm if _kernel else None)
    asyncio.create_task(job())
    return {'ok': True, 'message': '已开始抓取，稍后刷新列表'}


@router.post('/review')
async def run_review(request: Request):
    """管理员手动触发一轮大模型复核（平时每轮抓取后自动进行）。"""
    if not _user(request).get('admin'):
        raise HTTPException(403, '只有管理员可以手动触发复核')
    if not _kernel or not _kernel.llm.available:
        raise HTTPException(400, '还没有配置大模型：在项目根目录的 .env 里填写 STUDYPOD_LLM_* 后重启')
    return {**await review.run(_kernel.llm), **review.stats()}


async def crawl_portal(bus=None, user_id: str | None = None, min_gap: float = 0) -> dict:
    """借一位已绑定校园账号同学的会话读门户通知栏。会话过期就换下一位；都不可用时跳过。"""
    global _portal_last
    if _portal_lock.locked() or time.monotonic() - _portal_last < min_gap:
        return {'ok': False, 'message': '刚读过门户'}
    async with _portal_lock:
        portal_state['running'] = True
        candidates = [user_id] if user_id else campus.active_users()[:3]
        got, message = None, '还没有同学绑定校园账号'
        for uid in candidates:
            try:
                async with campus.Session(uid) as session:
                    got = await portal.fetch(session, PORTAL_SOURCES)
                break
            except campus.CampusError as exc:
                message = str(exc)
            except ValueError as exc:  # 门户接口返回格式不对
                message = str(exc)
                log.warning('门户通知读取失败：%s', exc)
                break
        new_ids: list[str] = []
        if got is not None:
            _portal_last = time.monotonic()  # 只有真正读到才计入“刚读过”，空跑不占用间隔
            message = ''
            for src in PORTAL_SOURCES:
                run, items, added = store.run_start(src['id']), got.get(src['id'], []), 0
                for item in items:
                    item['source'] = src['id']
                    item.update(classify(item, src))
                    item.update(find_times(item['title'] + '。' + item['summary'] + '。' + item['content'], item['published']))
                    if store.upsert(item):
                        added += 1
                        new_ids.append(store.nid(item['url']))
                store.run_finish(run, 'ok', len(items), added)
        portal_state.update(running=False, finished=store.now(), message=message)
    if bus and new_ids:
        await bus.publish('notices.new', {'notices': store.public_rows(new_ids)})
    return {'ok': got is not None, 'added': len(new_ids), 'message': message}


# ---------- 给智能体的工具 ----------
async def tool_search(user: dict, query: str = '', tag: str = '', days: int = 60, include_filtered: bool = False) -> dict:
    res = store.query(user, 'all' if include_filtered else 'for_me', tag if tag in TAGS else '', '', query.strip()[:30],
                      limit=8, days=days)
    if not res['items'] and query:  # 关键词太长时退化为逐词匹配
        words = [w for w in query.replace('，', ' ').split() if len(w) >= 2][:3]
        seen, items = set(), []
        for w in words:
            for i in store.query(user, 'all' if include_filtered else 'for_me', '', '', w, limit=5, days=days)['items']:
                if i['id'] not in seen:
                    seen.add(i['id']); items.append(i)
        res['items'] = items[:8]
    return {'notices': [{k: i[k] for k in ('id', 'title', 'published', 'deadline', 'event_at', 'tags', 'url', 'source_name', 'score')}
                        | {'summary': (i.get('summary') or '')[:160]} for i in res['items']]}


async def tool_deadlines(user: dict, days: int = 14, past_days: int = 0) -> dict:
    items = store.deadlines(user, min(int(days), 120), include_past=min(max(int(past_days), 0), 60))
    return {'deadlines': [{k: d[k] for k in ('id', 'title', 'due', 'due_kind', 'url', 'source_name', 'starred')} for d in items]}


async def tool_detail(user: dict, notice_id: str) -> dict:
    item = store.get(user, notice_id)
    if not item:
        return {'error': '通知不存在'}
    return {k: item.get(k) for k in ('id', 'title', 'published', 'deadline', 'event_at', 'url', 'source_name', 'attachments')} | {
        'content': (item.get('content') or item.get('summary') or '')[:2500]}


async def tool_links(user: dict) -> dict:
    return {'links': OFFICIAL_LINKS}


async def brief(user: dict) -> dict:
    res = store.query(user, 'for_me', days=7, limit=5)
    counts = store.query(user, 'for_me', limit=1)['counts']  # 统计用全部时间范围，与侧栏一致
    return {'new_notices': res['items'], 'deadlines': store.deadlines(user, 10)[:5], 'counts': counts}


async def _loop(kernel: Kernel):
    minutes = kernel.settings.crawl_minutes
    if kernel.settings.crawl_on_start:
        await crawler.crawl_all(kernel.bus)
        await crawl_portal(kernel.bus)
    await review.run(kernel.llm)  # 规则之后的可选过滤器：大模型复核拿不准的通知
    while minutes > 0:
        await asyncio.sleep(minutes * 60)
        await crawler.crawl_all(kernel.bus)
        await crawl_portal(kernel.bus)
        await review.run(kernel.llm)


async def startup(kernel: Kernel):
    global _kernel, _task
    _kernel = kernel
    store.init()
    review.init()
    store.reclassify(classify, find_times)  # 规则引擎改动后，旧数据立即按新规则生效

    async def replay(_payload: dict):
        # 知识库启动时请求回放：把库里已有的通知全部发一遍，供其建索引
        await kernel.bus.publish('notices.indexable', {'notices': store.public_rows()})
    kernel.bus.subscribe('knowledge.ready', replay)

    async def linked(payload: dict):
        # 有同学刚登录校园账号：马上用他的会话读一次门户通知（10 分钟内只读一次）
        await crawl_portal(kernel.bus, payload.get('user_id'), min_gap=600)
        await review.run(kernel.llm)
    kernel.bus.subscribe('campus.linked', linked)
    _task = asyncio.create_task(_loop(kernel))


async def shutdown():
    if _task:
        _task.cancel()


def create() -> Module:
    return Module(
        id='notices', name='校园通知', icon='megaphone', order=10,
        description='从教务处、研究生院、就业网等部门网站和信息门户通知栏汇总通知，过滤掉采购、人事等面向教职工的公告。',
        router=router, startup=startup, shutdown=shutdown, brief=brief, vocab=dict(CATEGORIES),
        tools=[
            AgentTool('search_notices', '按关键词/分类检索与当前学生相关的校园通知（来自学校各部门官网）。',
                      {'type': 'object', 'properties': {
                          'query': {'type': 'string', 'description': '关键词，如 奖学金、四六级、选课、讲座'},
                          'tag': {'type': 'string', 'enum': TAGS, 'description': '通知分类，可选'},
                          'days': {'type': 'integer', 'description': '只看最近多少天，默认 60'},
                          'include_filtered': {'type': 'boolean', 'description': '是否包括被判定为面向教职工的通知'}}},
                      tool_search),
            AgentTool('upcoming_deadlines', '列出未来若干天内与我相关的报名截止、提交截止和活动日期。',
                      {'type': 'object', 'properties': {'days': {'type': 'integer', 'description': '未来天数，默认 14'},
                                                        'past_days': {'type': 'integer', 'description': '同时包含过去几天，默认 0'}}},
                      tool_deadlines),
            AgentTool('notice_detail', '读取一条通知的正文和附件，用于回答细节问题。',
                      {'type': 'object', 'properties': {'notice_id': {'type': 'string'}}, 'required': ['notice_id']},
                      tool_detail),
            AgentTool('official_links', '学校各部门官方网站入口，回答“去哪儿查/去哪儿办”时引用。',
                      {'type': 'object', 'properties': {}}, tool_links),
        ])
