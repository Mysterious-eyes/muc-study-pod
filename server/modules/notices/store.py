"""通知的存储与查询。分类结果在抓取时算好存库，个性化分在查询时按用户画像实时算。"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta, timezone

from server.kernel import db

from .classify import personalize
from .review import adjustment
from .sources import BY_ID

FOR_ME_THRESHOLD = 55
JSON_FIELDS = ('tags', 'reasons', 'attachments')


def init() -> None:
    with db.connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS notices(
          id TEXT PRIMARY KEY, source TEXT, title TEXT, url TEXT UNIQUE, published TEXT, summary TEXT,
          content TEXT DEFAULT '', attachments TEXT DEFAULT '[]', pinned INTEGER DEFAULT 0,
          audience TEXT, base_score INTEGER, tags TEXT, reasons TEXT,
          deadline TEXT DEFAULT '', event_at TEXT DEFAULT '', detail INTEGER DEFAULT 0,
          first_seen TEXT, updated TEXT, ai_summary TEXT DEFAULT '');
        CREATE INDEX IF NOT EXISTS notices_pub ON notices(published DESC);
        CREATE TABLE IF NOT EXISTS notice_state(
          user_id TEXT, notice_id TEXT, read INTEGER DEFAULT 0, starred INTEGER DEFAULT 0, feedback TEXT DEFAULT '',
          PRIMARY KEY(user_id, notice_id));
        CREATE TABLE IF NOT EXISTS notice_runs(
          id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, started TEXT, finished TEXT, status TEXT,
          found INTEGER DEFAULT 0, added INTEGER DEFAULT 0, message TEXT DEFAULT '');
        ''')
        cols = {r[1] for r in c.execute('PRAGMA table_info(notices)')}
        if 'dept' not in cols:  # 门户通知自带发布单位
            c.execute("ALTER TABLE notices ADD COLUMN dept TEXT DEFAULT ''")
        if 'restricted' not in cols:  # 1 = 登录门户才能看到，只给绑定了校园账号的同学
            c.execute('ALTER TABLE notices ADD COLUMN restricted INTEGER DEFAULT 0')


def nid(url: str) -> str:
    return hashlib.sha1(url.encode()).hexdigest()[:16]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def known(urls: list[str]) -> set[str]:
    if not urls:
        return set()
    with db.connect() as c:
        marks = ','.join('?' * len(urls))
        return {r[0] for r in c.execute(f'SELECT url FROM notices WHERE url IN ({marks}) AND detail=1', urls)}


def upsert(item: dict) -> bool:
    """插入或更新一条通知，返回是否为新通知。"""
    with db.connect() as c:
        old = c.execute('SELECT id FROM notices WHERE url=?', (item['url'],)).fetchone()
        values = dict(item, dept=item.get('dept', ''), restricted=int(item.get('restricted', 0)),
                      tags=json.dumps(item['tags'], ensure_ascii=False),
                      reasons=json.dumps(item['reasons'], ensure_ascii=False),
                      attachments=json.dumps(item.get('attachments', []), ensure_ascii=False), updated=now())
        if old:
            c.execute('''UPDATE notices SET title=:title, published=COALESCE(NULLIF(:published,''),published),
              summary=CASE WHEN :summary<>'' THEN :summary ELSE summary END,
              content=CASE WHEN :content<>'' THEN :content ELSE content END,
              attachments=CASE WHEN :detail=1 THEN :attachments ELSE attachments END,
              pinned=:pinned, audience=:audience, base_score=:base_score, tags=:tags, reasons=:reasons,
              deadline=:deadline, event_at=:event_at, detail=MAX(detail,:detail), updated=:updated,
              dept=CASE WHEN :dept<>'' THEN :dept ELSE dept END, restricted=:restricted WHERE url=:url''',
                      values)
            return False
        values.update(id=nid(item['url']), first_seen=now())
        c.execute('''INSERT INTO notices(id,source,title,url,published,summary,content,attachments,pinned,audience,
          base_score,tags,reasons,deadline,event_at,detail,first_seen,updated,dept,restricted) VALUES(:id,:source,:title,:url,
          :published,:summary,:content,:attachments,:pinned,:audience,:base_score,:tags,:reasons,:deadline,:event_at,:detail,
          :first_seen,:updated,:dept,:restricted)''', values)
        return True


def _age_days(published: str) -> int:
    try:
        return (date.today() - date.fromisoformat(published)).days
    except ValueError:
        return 0


def _decorate(r: dict, profile: dict | None, state: dict | None) -> dict:
    source = BY_ID.get(r['source'], {})
    score, extra = personalize(r, profile, source)
    age = _age_days(r.get('published') or '')
    if age > 365:
        score -= 25; extra.append({'kind': 'age', 'text': '一年前发布', 'delta': -25})
    elif age > 120:
        score -= 10; extra.append({'kind': 'age', 'text': '发布较早', 'delta': -10})
    audience = r['audience']
    if r.get('llm_at') and r.get('llm_score') is not None:  # 大模型复核：一条单独的加减分，理由可见
        d = adjustment(r['base_score'], r['llm_score'])
        score += d
        extra.append({'kind': 'llm', 'text': f"大模型复核（{r['llm_score']} 分）：{r.get('llm_reason') or '无理由'}", 'delta': d})
        audience = {'student': 'student', 'staff': 'staff'}.get(r.get('llm_audience') or '', 'general' if audience == 'staff' else audience)
    if score > 100 or score < 0:
        extra.append({'kind': 'cap', 'text': '分数封顶' if score > 100 else '分数保底', 'delta': (100 if score > 100 else 0) - score})
    score = max(0, min(100, score))
    r.update(score=score, reasons=(r.get('reasons') or []) + extra, source_name=source.get('name', r['source']),
             dept=r.get('dept') or source.get('dept', ''), read=bool(state and state['read']), starred=bool(state and state['starred']),
             feedback=(state or {}).get('feedback', ''))
    r['audience'] = audience
    r['for_me'] = audience != 'staff' and score >= FOR_ME_THRESHOLD and r['feedback'] != 'irrelevant'
    if r['feedback'] == 'useful':
        r['for_me'] = True
    return r


def can_see_portal(user: dict) -> bool:
    """绑定过校园账号（无论会话当前是否过期）才能看门户通知。"""
    return bool(user.get('campus'))


def query(user: dict, scope: str = 'for_me', tag: str = '', source: str = '', q: str = '',
          starred: bool = False, limit: int = 30, offset: int = 0, days: int = 0) -> dict:
    """scope: for_me 为你筛选 | all 全部 | filtered 被过滤的。"""
    sql = 'SELECT * FROM notices WHERE 1=1'
    args: list = []
    if not can_see_portal(user):
        sql += ' AND restricted=0'
    if source:
        sql += ' AND source=?'; args.append(source)
    if q:
        sql += ' AND (title LIKE ? OR summary LIKE ? OR content LIKE ?)'; args += [f'%{q}%'] * 3
    if days:
        sql += ' AND published>=?'; args.append((date.today() - timedelta(days=days)).isoformat())
    sql += " ORDER BY COALESCE(NULLIF(published,''), substr(first_seen,1,10)) DESC, first_seen DESC LIMIT 600"
    with db.connect() as c:
        rows = [db.row(r, JSON_FIELDS) for r in c.execute(sql, args)]
        states = {r['notice_id']: dict(r) for r in c.execute('SELECT * FROM notice_state WHERE user_id=?', (user['id'],))}
    items = [_decorate(r, user.get('profile'), states.get(r['id'])) for r in rows]
    counts = {'all': len(items), 'for_me': sum(i['for_me'] for i in items)}
    counts['filtered'] = counts['all'] - counts['for_me']
    if tag:
        items = [i for i in items if tag in (i['tags'] or [])]
    if starred:
        items = [i for i in items if i['starred']]
    if scope == 'for_me':
        items = [i for i in items if i['for_me']]
    elif scope == 'filtered':
        items = [i for i in items if not i['for_me']]
    tag_counts: dict[str, int] = {}
    for i in items:
        for t in i['tags'] or []:
            tag_counts[t] = tag_counts.get(t, 0) + 1
    page = items[offset: offset + limit]
    for i in page:
        content = i.pop('content', None) or ''
        if not i.get('summary') and content:
            i['summary'] = content[:160]
    return {'items': page, 'total': len(items), 'counts': counts, 'tags': tag_counts}


def get(user: dict, notice_id: str) -> dict | None:
    with db.connect() as c:
        r = db.row(c.execute('SELECT * FROM notices WHERE id=?' + ('' if can_see_portal(user) else ' AND restricted=0'),
                             (notice_id,)).fetchone(), JSON_FIELDS)
        s = c.execute('SELECT * FROM notice_state WHERE user_id=? AND notice_id=?', (user['id'], notice_id)).fetchone()
    return _decorate(r, user.get('profile'), dict(s) if s else None) if r else None


def set_state(user: dict, notice_id: str, **changes) -> dict:
    allowed = {k: v for k, v in changes.items() if k in ('read', 'starred', 'feedback') and v is not None}
    with db.connect() as c:
        c.execute('INSERT OR IGNORE INTO notice_state(user_id, notice_id) VALUES(?,?)', (user['id'], notice_id))
        for k, v in allowed.items():
            v = v if k == 'feedback' else int(bool(v))
            if k == 'feedback' and v not in ('', 'useful', 'irrelevant'):
                continue
            c.execute(f'UPDATE notice_state SET {k}=? WHERE user_id=? AND notice_id=?', (v, user['id'], notice_id))
    return get(user, notice_id) or {}


def deadlines(user: dict, days: int = 30, include_past: int = 0) -> list[dict]:
    """与我相关或我收藏的、截止/活动日期在未来 days 天内的通知。"""
    start = (date.today() - timedelta(days=include_past)).isoformat()
    end = (date.today() + timedelta(days=days)).isoformat()
    with db.connect() as c:
        rows = [db.row(r, JSON_FIELDS) for r in c.execute(
            '''SELECT * FROM notices WHERE ((deadline BETWEEN ? AND ?) OR (event_at BETWEEN ? AND ?))'''
            + ('' if can_see_portal(user) else ' AND restricted=0'), (start, end, start, end))]
        states = {r['notice_id']: dict(r) for r in c.execute('SELECT * FROM notice_state WHERE user_id=?', (user['id'],))}
    out = []
    for r in rows:
        d = _decorate(r, user.get('profile'), states.get(r['id']))
        if not (d['for_me'] or d['starred']):
            continue
        d.pop('content', None)
        d['due'] = d['deadline'] if start <= (d['deadline'] or '') <= end else d['event_at']
        d['due_kind'] = 'deadline' if d['due'] == d['deadline'] else 'event'
        out.append(d)
    return sorted(out, key=lambda d: d['due'])


def reclassify(classify_fn, times_fn) -> int:
    """规则调整后重新给库里的通知打分（几百条，毫秒级），不必重新抓取。"""
    with db.connect() as c:
        # 旧版本可能把正文里的未来日期当成发布日期，清掉
        c.execute("UPDATE notices SET published='', detail=0 WHERE published > date('now', '+1 day')")  # detail=0：下轮重抓详情
        rows = [dict(r) for r in c.execute('SELECT id, source, title, summary, content, published FROM notices')]
        for r in rows:
            source = BY_ID.get(r['source'])
            if not source:
                continue
            k = classify_fn(r, source)
            t = times_fn(r['title'] + '。' + (r['summary'] or '') + '。' + (r['content'] or ''), r['published'] or '')
            c.execute('UPDATE notices SET audience=?, base_score=?, tags=?, reasons=?, deadline=?, event_at=? WHERE id=?',
                      (k['audience'], k['base_score'], json.dumps(k['tags'], ensure_ascii=False),
                       json.dumps(k['reasons'], ensure_ascii=False), t['deadline'], t['event_at'], r['id']))
    return len(rows)


PUBLIC_FIELDS = ('id', 'source', 'title', 'url', 'published', 'summary', 'content', 'tags', 'audience', 'base_score',
                 'deadline', 'event_at', 'restricted')


def public_rows(ids: list[str] | None = None) -> list[dict]:
    """事件载荷：与用户无关的通知字段。ids=None 表示全部（供知识库回放）。"""
    sql = f'SELECT {",".join(PUBLIC_FIELDS)} FROM notices'
    args: list = []
    if ids is not None:
        if not ids:
            return []
        sql += f' WHERE id IN ({",".join("?" * len(ids))})'
        args = ids
    with db.connect() as c:
        rows = [db.row(r, ('tags',)) for r in c.execute(sql, args)]
    for r in rows:
        r['source_name'] = BY_ID.get(r['source'], {}).get('name', r['source'])
    return rows


def save_ai_summary(notice_id: str, text: str) -> None:
    with db.connect() as c:
        c.execute('UPDATE notices SET ai_summary=? WHERE id=?', (text, notice_id))


def run_start(source: str) -> int:
    with db.connect() as c:
        return c.execute('INSERT INTO notice_runs(source, started, status) VALUES(?,?,?)', (source, now(), 'running')).lastrowid


def run_finish(run_id: int, status: str, found: int = 0, added: int = 0, message: str = '') -> None:
    with db.connect() as c:
        c.execute('UPDATE notice_runs SET finished=?, status=?, found=?, added=?, message=? WHERE id=?',
                  (now(), status, found, added, message[:300], run_id))


def last_runs() -> list[dict]:
    with db.connect() as c:
        return [dict(r) for r in c.execute('''SELECT r.* FROM notice_runs r JOIN (SELECT source, MAX(id) id FROM notice_runs
            GROUP BY source) m ON m.id=r.id ORDER BY r.source''')]


def source_has_items(source: str) -> bool:
    with db.connect() as c:
        return c.execute('SELECT 1 FROM notices WHERE source=? LIMIT 1', (source,)).fetchone() is not None
