"""从学校各部门网站的列表页、详情页中提取通知。

民大大部分部门网站使用同一套 CMS（列表为 <li> + 带 title 的链接 + 日期），
就业网是另一套系统，但同样是 <li><a title=...><span>日期</span></li> 结构。
因此这里不为每个站点写专用解析器，而是用一套通用规则，站点差异放到 sources.py 的配置里。
"""
from __future__ import annotations

import html as htmllib
import re
from urllib.parse import urljoin

LI_RE = re.compile(r'<li\b[^>]*>(.*?)</li>', re.S | re.I)
A_RE = re.compile(r'<a\b([^>]*)>(.*?)</a>', re.S | re.I)
P_RE = re.compile(r'<p\b[^>]*>(.*?)</p>', re.S | re.I)
TAG_RE = re.compile(r'<[^>]+>')
DROP_RE = re.compile(r'<(script|style|noscript)\b.*?</\1>|<!--.*?-->', re.S | re.I)
VSB_ITEM_RE = re.compile(r'<[a-z]+\b[^>]*\bid="line_u\d+_\d+"', re.I)
# 详情页链接的常见形态：info/1083/57068.htm、showContent.jspa?contentId=...、/123456.htm
ITEM_HREF_RE = re.compile(r'(info/\d+/\d+\.s?html?|showContent|contentId=|zpxx\.jspa|[?&]tid=\d|/\d{3,}\.s?html?$|/article/|/detail)', re.I)
FULL_DATE_RE = re.compile(r'(20\d{2})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})')
# 部分模板把日期拆成 <span>08</span><span>2026-11</span> 或反过来
SPLIT_DAY_FIRST = re.compile(r'>\s*(\d{1,2})\s*<(?:[^>]+>\s*<)*[^>]*>\s*(20\d{2})[-/.](\d{1,2})\s*<')
SPLIT_YM_FIRST = re.compile(r'>\s*(20\d{2})[-/.](\d{1,2})\s*<(?:[^>]+>\s*<)*[^>]*>\s*(\d{1,2})\s*<')
ATTACH_RE = re.compile(r'\.(pdf|docx?|xlsx?|pptx?|zip|rar|7z)(\?|$)|download\.jsp', re.I)


def clean(fragment: str) -> str:
    """去标签、反转义、压缩空白。"""
    text = TAG_RE.sub(' ', DROP_RE.sub(' ', fragment or ''))
    text = htmllib.unescape(text).replace('　', ' ').replace('\xa0', ' ')
    return re.sub(r'\s+', ' ', text).strip()


def attr(attrs: str, name: str) -> str:
    m = re.search(name + r'\s*=\s*(["\'])(.*?)\1', attrs, re.S | re.I)
    return htmllib.unescape(m.group(2)).strip() if m else ''


def _date(y: str, m: str, d: str) -> str:
    try:
        mi, di = int(m), int(d)
    except ValueError:
        return ''
    if not (1 <= mi <= 12 and 1 <= di <= 31):
        return ''
    return f'{int(y):04d}-{mi:02d}-{di:02d}'


def _future(iso: str) -> bool:
    from datetime import date, timedelta
    try:
        return date.fromisoformat(iso) > date.today() + timedelta(days=1)
    except ValueError:
        return True


def find_date(fragment: str) -> str:
    """列表项里的发布日期；晚于明天的不可能是发布日期，丢弃。"""
    value = _find_date(fragment)
    return '' if value and _future(value) else value


def _find_date(fragment: str) -> str:
    m = FULL_DATE_RE.search(clean(fragment))
    if m:
        return _date(*m.groups())
    m = SPLIT_DAY_FIRST.search(fragment)
    if m:
        d, y, mo = m.groups()
        return _date(y, mo, d)
    m = SPLIT_YM_FIRST.search(fragment)
    if m:
        y, mo, d = m.groups()
        return _date(y, mo, d)
    return ''


def section(page: str, marker: str | None) -> str:
    """只取页面中某个区块（如就业网的 id="tabs-29"），到下一个同类区块为止。"""
    if not marker:
        return page
    start = page.find(marker)
    if start < 0:
        return ''
    # 'id="tabs-29"' 的下一个同类区块是下一个 'id="tabs-'
    m = re.match(r'(.*?)\d+"?$', marker)
    prefix = m.group(1) if m else marker
    nxt = page.find(prefix, start + len(marker))
    return page[start: nxt if nxt > 0 else len(page)]


def _chunks(page: str) -> list[str]:
    """CMS 的每条列表项都带 id="line_uN_M"（不论是 li、div 还是 dl），优先按它切；否则按 <li> 切。"""
    starts = [m.start() for m in VSB_ITEM_RE.finditer(page)]
    if starts:
        return [page[a:b] for a, b in zip(starts, starts[1:] + [min(len(page), starts[-1] + 6000)])]
    return LI_RE.findall(page)


def extract_items(page: str, base_url: str, marker: str | None = None) -> list[dict]:
    """列表页 → [{title, url, published, summary, pinned}]，按页面顺序，按 URL 去重。"""
    items, seen = [], set()
    for raw in _chunks(section(page, marker)):
        chunk = DROP_RE.sub(' ', raw)
        for attrs, inner in A_RE.findall(chunk):
            href = attr(attrs, 'href')
            if not href or href.startswith(('javascript:', '#', 'mailto:')):
                continue
            titled = bool(attr(attrs, 'title'))
            # 部门网站常直接链到公众号文章，带 title 的外链也算通知
            if not (ITEM_HREF_RE.search(href) or (titled and 'mp.weixin.qq.com' in href)):
                continue
            title = attr(attrs, 'title') or clean(inner)
            title = re.sub(r'^\s*\[?置顶\]?\s*', '', title).strip()
            if len(title) < 6:
                continue
            url = urljoin(base_url, href)
            if url in seen:
                break
            seen.add(url)
            summary, rest = '', chunk.replace(attrs, ' ')
            for p in P_RE.findall(chunk):
                if '<a' in p.lower():
                    continue
                text = clean(p)
                if len(text) > 30:
                    summary = summary or text[:400]
                    rest = rest.replace(p, ' ')  # 摘要里的“2026-2027年度”之类不能当发布日期
            items.append({
                'title': title,
                'url': url,
                'published': find_date(rest.replace(inner, ' ')) or find_date(inner),
                'summary': summary,
                'pinned': '置顶' in clean(chunk),
            })
            break
    return items


CONTENT_MARKERS = ('id="vsb_content"', 'class="v_news_content"', 'class="entry-content"', 'class="article', 'class="content"',
                   'class="content ', 'class="detail')


DIV_TOKEN = re.compile(r'<(/?)div\b', re.I)


def _container(page: str, marker_at: int) -> str:
    """从标记所在的 <div ...> 起，按 div 嵌套层数找到它的闭合标签，只返回容器内部。"""
    start = page.rfind('<', 0, marker_at)
    if start < 0 or not page[start:start + 4].lower().startswith('<div'):
        return ''
    depth = 0
    for m in DIV_TOKEN.finditer(page, start):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return page[page.find('>', start) + 1: m.start()]
    return ''


def extract_detail(page: str, base_url: str) -> dict:
    """详情页 → {published, text, attachments}。text 截断到 8000 字，够做检索和截止日期抽取。"""
    body, around = page, ''
    for marker in CONTENT_MARKERS:
        i = page.find(marker)
        if i > 0:
            body = _container(page, i) or page[page.find('>', i) + 1: i + 120_000]
            form_end = page.find('</form>', i)
            around = page[i: form_end if 0 < form_end < i + 200_000 else i + 30_000]  # 附件列表常在正文容器之后
            break
    # 发布日期在标题区：取正文开始之前、离正文最近的那个日期；不在正文里找（正文常有“服务期至2027年1月1日”）
    published = ''
    if body is not page:
        start = page.find(body[:200]) if body[:200] else -1
        head = page[max(0, start - 8000): start] if start > 0 else ''
        found = [_date(*m.groups()) for m in FULL_DATE_RE.finditer(clean(head))]
        published = next((d for d in reversed(found) if d and not _future(d)), '')
    if body is page:  # 没认出正文容器：多半是外部页面或改版，宁可不要正文也不要导航栏杂讯
        return {'published': '', 'text': '', 'attachments': []}
    end = body.find('</form>')
    text = clean(body[: end if end > 0 else len(body)])
    attachments = []
    seen = set()
    for attrs, inner in A_RE.findall(around or body):
        href = attr(attrs, 'href')
        if href and ATTACH_RE.search(href) and href not in seen:
            seen.add(href)
            name = clean(inner) or href.rsplit('/', 1)[-1]
            attachments.append({'name': name[:120], 'url': urljoin(base_url, href)})
    return {'published': published, 'text': text[:8000], 'attachments': attachments[:20]}


def next_page_url(page: str, base_url: str) -> str:
    """CMS 分页的“下页”链接；没有就返回空字符串。"""
    m = re.search(r'<a[^>]+href="([^"]+)"[^>]*>\s*下页\s*</a>', page)
    return urljoin(base_url, htmllib.unescape(m.group(1))) if m else ''
