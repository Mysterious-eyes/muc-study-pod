"""日程中心：把“通知里的截止日期”和“自己的待办、作业、考试、读论文计划”放进同一个日历。

日程只收“你主动选的”：在通知上点“加入日程”，本模块通过内核调用 notices 模块的 notice_detail 工具
取出这条通知识别到的截止日期 / 活动时间写进日程；没点的通知不会出现，日历保持清爽。模块之间没有 import 依赖。
研究生课表由 timetable.py 从研究生教育管理系统同步进来（kind=class），绑定校园账号时自动同步一次。
"""
from __future__ import annotations

import json
import re
import secrets
import time as _time
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from server.kernel import auth, campus, db
from server.kernel.module import AgentTool, Kernel, Module

from . import timetable

router = APIRouter(prefix='/api/schedule')
KINDS = {'class': '课程', 'todo': '待办', 'homework': '作业', 'exam': '考试', 'paper': '读论文', 'notice': '通知事项', 'event': '活动'}
_kernel: Kernel | None = None


def init() -> None:
    with db.connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS schedule_items(
          id TEXT PRIMARY KEY, user_id TEXT, title TEXT, due TEXT, time TEXT DEFAULT '', kind TEXT DEFAULT 'todo',
          note TEXT DEFAULT '', url TEXT DEFAULT '', notice_id TEXT DEFAULT '', done INTEGER DEFAULT 0, created TEXT);
        CREATE INDEX IF NOT EXISTS schedule_user_due ON schedule_items(user_id, due);
        CREATE TABLE IF NOT EXISTS timetable_meta(user_id TEXT PRIMARY KEY, term TEXT, courses TEXT, synced TEXT, message TEXT DEFAULT '');
        ''')
        if 'ext' not in {r[1] for r in c.execute('PRAGMA table_info(schedule_items)')}:
            c.execute("ALTER TABLE schedule_items ADD COLUMN ext TEXT DEFAULT ''")  # 外部来源的键，如 yjsy:课程号:日期:节次


def _clean(body: dict, partial: bool = False) -> dict:
    out: dict = {}
    if 'title' in body or not partial:
        title = str(body.get('title') or '').strip()[:120]
        if not title:
            raise HTTPException(400, '请填写事项名称')
        out['title'] = title
    if 'due' in body or not partial:
        due = str(body.get('due') or '')
        try:
            date.fromisoformat(due)
        except ValueError:
            raise HTTPException(400, '日期格式应为 YYYY-MM-DD')
        out['due'] = due
    if 'time' in body:
        t = str(body.get('time') or '')
        out['time'] = t if re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', t) else ''
    if 'kind' in body or not partial:
        out['kind'] = body.get('kind') if body.get('kind') in KINDS else 'todo'
    for k, n in (('note', 500), ('notice_id', 32)):
        if k in body:
            out[k] = str(body.get(k) or '')[:n]
    if 'url' in body:
        url = str(body.get('url') or '')
        out['url'] = url if re.match(r'^https?://', url) else ''
    if 'done' in body:
        out['done'] = int(bool(body.get('done')))
    return out


# ---------- 课表同步 ----------
_last_sync: dict[str, float] = {}


def timetable_info(user_id: str) -> dict | None:
    with db.connect() as c:
        r = c.execute('SELECT term, courses, synced, message FROM timetable_meta WHERE user_id=?', (user_id,)).fetchone()
    return {'term': json.loads(r['term'] or 'null'), 'courses': json.loads(r['courses'] or '[]'), 'synced': r['synced'],
            'message': r['message']} if r else None


def save_timetable(user_id: str, data: dict) -> int:
    """整学期替换：先删掉上次同步的课，再写入这次的。手动添加的事项不受影响。"""
    stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
    with db.connect() as c:
        c.execute("DELETE FROM schedule_items WHERE user_id=? AND ext LIKE 'yjsy:%'", (user_id,))
        for it in data['items']:
            c.execute('INSERT INTO schedule_items(id,user_id,title,due,time,kind,note,url,notice_id,done,created,ext) '
                      "VALUES(?,?,?,?,?,?,?,?,'',0,?,?)", (secrets.token_hex(8), user_id, it['title'][:120], it['due'], it['time'],
                                                          'class', it['note'][:500], '', stamp, it['ext']))
        c.execute('INSERT INTO timetable_meta VALUES(?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET term=excluded.term, '
                  "courses=excluded.courses, synced=excluded.synced, message=''",
                  (user_id, json.dumps(data['term'], ensure_ascii=False), json.dumps(data['courses'], ensure_ascii=False), stamp, ''))
    return len(data['items'])


async def sync_timetable(user_id: str) -> dict:
    acct = campus.account(user_id)
    if not acct:
        raise campus.CampusError('先在“我的”页面用学号登录校园账号，才能同步课表')
    data = await timetable.fetch(user_id, acct['student_id'])
    added = save_timetable(user_id, data)
    # 学院：研究生系统的学籍记录优先，没有再用统一认证账号里的
    auth.suggest_profile(user_id, **{'college': acct.get('college', ''), **data.get('profile', {})})
    return {'added': added, 'term': data['term'], 'courses': data['courses']}


def own_items(user: dict, start: str, end: str) -> list[dict]:
    with db.connect() as c:
        return [dict(r) for r in c.execute(
            'SELECT * FROM schedule_items WHERE user_id=? AND due BETWEEN ? AND ? ORDER BY due, time, created',
            (user['id'], start, end))]


async def collect(user: dict, start: date, end: date) -> list[dict]:
    """自己的事项：课表、待办、作业、考试，以及主动从通知加入的截止 / 活动时间。"""
    items = [dict(i, origin='mine') for i in own_items(user, start.isoformat(), end.isoformat())]
    return sorted(items, key=_order)


def _order(i: dict) -> tuple:
    """同一天里：有钟点的按钟点；课按节次（第3节排在第6节前）；其他事项放最后。"""
    if i['time']:
        return (i['due'], 0, i['time'], i['title'])
    m = re.match(r'第(\d+)', i.get('note') or '') if i['kind'] == 'class' else None
    return (i['due'], 1 if m else 2, f'{int(m.group(1)):02d}' if m else '', i['title'])


def _range(start: str, end: str) -> tuple[date, date]:
    try:
        s = date.fromisoformat(start) if start else date.today() - timedelta(days=7)
        e = date.fromisoformat(end) if end else date.today() + timedelta(days=60)
    except ValueError:
        raise HTTPException(400, '日期格式应为 YYYY-MM-DD')
    if (e - s).days > 200:
        raise HTTPException(400, '一次最多查询 200 天')
    return s, e


@router.get('')
async def list_items(request: Request, start: str = '', end: str = ''):
    s, e = _range(start, end)
    return {'items': await collect(request.state.user, s, e), 'kinds': KINDS}


@router.get('/timetable')
async def timetable_get(request: Request):
    return {'timetable': timetable_info(request.state.user['id']), 'linked': campus.account(request.state.user['id']) is not None}


@router.post('/timetable/sync')
async def timetable_sync(request: Request):
    uid = request.state.user['id']
    if _time.monotonic() - _last_sync.get(uid, float('-inf')) < 60:
        raise HTTPException(429, '刚同步过，请一分钟后再试')
    _last_sync[uid] = _time.monotonic()
    try:
        return await sync_timetable(uid)
    except campus.CampusError as exc:
        raise HTTPException(400, str(exc))
    except ValueError:
        raise HTTPException(502, '研究生系统返回的数据格式不对，可能接口变了')


@router.get('/notices')
async def linked_notices(request: Request):
    """已经加入日程的通知 id，通知列表用它显示“已加入”。"""
    with db.connect() as c:
        rows = c.execute("SELECT DISTINCT notice_id FROM schedule_items WHERE user_id=? AND notice_id<>''", (request.state.user['id'],))
        return {'ids': [r[0] for r in rows]}


@router.post('/from-notice')
async def from_notice(request: Request):
    """把一条通知里识别到的时间点（截止日期、活动时间）加入日程。"""
    user = request.state.user
    nid = str((await request.json()).get('notice_id') or '')[:32]
    n = await _kernel.call('notice_detail', user, notice_id=nid) if _kernel and _kernel.tool('notice_detail') else {'error': '通知模块未启用'}
    if n.get('error'):
        raise HTTPException(404, n['error'])
    points = [(d, k) for d, k in ((n.get('deadline'), 'notice'), (n.get('event_at'), 'event')) if d]
    if not points:
        raise HTTPException(400, '这条通知里没有识别到具体时间，可以在日程中心手动添加')
    created = []
    stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
    with db.connect() as c:
        if c.execute('SELECT 1 FROM schedule_items WHERE user_id=? AND notice_id=?', (user['id'], nid)).fetchone():
            return {'added': [], 'message': '已经在日程里了'}
        for due, kind in points:
            item = {'id': secrets.token_hex(8), 'user_id': user['id'], 'title': n['title'][:120], 'due': due, 'time': '',
                    'kind': kind, 'note': n.get('source_name') or '', 'url': n.get('url') or '', 'notice_id': nid, 'created': stamp}
            c.execute('INSERT INTO schedule_items(id,user_id,title,due,time,kind,note,url,notice_id,done,created) '
                      'VALUES(:id,:user_id,:title,:due,:time,:kind,:note,:url,:notice_id,0,:created)', item)
            created.append({k: item[k] for k in ('id', 'title', 'due', 'kind')})
    return {'added': created}


@router.delete('/from-notice/{notice_id}')
async def remove_notice(request: Request, notice_id: str):
    with db.connect() as c:
        n = c.execute('DELETE FROM schedule_items WHERE user_id=? AND notice_id=?', (request.state.user['id'], notice_id)).rowcount
    return {'removed': n}


@router.post('')
async def create(request: Request):
    user = request.state.user
    item = _clean(await request.json())
    item.update(id=secrets.token_hex(8), user_id=user['id'], created=datetime.now(timezone.utc).isoformat(timespec='seconds'))
    item.setdefault('time', ''); item.setdefault('note', ''); item.setdefault('url', ''); item.setdefault('notice_id', '')
    with db.connect() as c:
        if item['notice_id'] and c.execute('SELECT 1 FROM schedule_items WHERE user_id=? AND notice_id=?', (user['id'], item['notice_id'])).fetchone():
            raise HTTPException(400, '这条通知已经在日程里了')
        c.execute('INSERT INTO schedule_items(id,user_id,title,due,time,kind,note,url,notice_id,done,created) '
                  'VALUES(:id,:user_id,:title,:due,:time,:kind,:note,:url,:notice_id,0,:created)', item)
    return dict(item, done=0, origin='mine')


@router.patch('/{item_id}')
async def update(request: Request, item_id: str):
    changes = _clean(await request.json(), partial=True)
    if not changes:
        raise HTTPException(400, '没有要修改的内容')
    with db.connect() as c:
        sets = ', '.join(f'{k}=?' for k in changes)
        cur = c.execute(f'UPDATE schedule_items SET {sets} WHERE id=? AND user_id=?', (*changes.values(), item_id, request.state.user['id']))
        if not cur.rowcount:
            raise HTTPException(404, '事项不存在')
        return dict(c.execute('SELECT * FROM schedule_items WHERE id=?', (item_id,)).fetchone(), origin='mine')


@router.delete('/{item_id}')
async def remove(request: Request, item_id: str):
    with db.connect() as c:
        if not c.execute('DELETE FROM schedule_items WHERE id=? AND user_id=?', (item_id, request.state.user['id'])).rowcount:
            raise HTTPException(404, '事项不存在')
    return {'ok': True}


def _ics_escape(s: str) -> str:
    return s.replace('\\', '\\\\').replace(',', '\\,').replace(';', '\\;').replace('\n', ' ')


@router.get('/calendar.ics')
async def calendar(request: Request):
    """所有未完成事项导出为日历文件，前一天提醒。可导入手机日历、Outlook。"""
    today = date.today()
    items = [i for i in await collect(request.state.user, today - timedelta(days=7), today + timedelta(days=180)) if not i['done']]
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//MUCLearningPod//Schedule//CN', 'X-WR-CALNAME:民大智学舱 · 日程']
    for i in items:
        d = i['due'].replace('-', '')
        if i['time']:
            start = f'DTSTART:{d}T{i["time"].replace(":", "")}00'
            end = f'DTEND:{d}T{i["time"].replace(":", "")}00'
        else:
            nxt = (date.fromisoformat(i['due']) + timedelta(days=1)).isoformat().replace('-', '')
            start, end = f'DTSTART;VALUE=DATE:{d}', f'DTEND;VALUE=DATE:{nxt}'
        lines += ['BEGIN:VEVENT', f'UID:{i["id"]}@studypod', f'DTSTAMP:{stamp}', start, end,
                  'SUMMARY:' + _ics_escape(f'[{KINDS.get(i["kind"], "待办")}] {i["title"]}')[:220]]
        if i['url']:
            lines.append(f'URL:{i["url"]}')
        lines += ['BEGIN:VALARM', 'TRIGGER:-P1D', 'ACTION:DISPLAY', 'DESCRIPTION:' + _ics_escape(i['title'])[:120], 'END:VALARM', 'END:VEVENT']
    lines.append('END:VCALENDAR')
    return Response('\r\n'.join(lines) + '\r\n', media_type='text/calendar; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename="studypod-schedule.ics"'})


# ---------- 智能体工具 ----------
async def tool_add(user: dict, title: str, due: str, kind: str = 'todo', time: str = '', note: str = '') -> dict:
    try:
        item = _clean({'title': title, 'due': due, 'kind': kind, 'time': time, 'note': note})
    except HTTPException as exc:
        return {'error': exc.detail}
    item.update(id=secrets.token_hex(8), user_id=user['id'], created=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                url='', notice_id='')
    with db.connect() as c:
        c.execute('INSERT INTO schedule_items(id,user_id,title,due,time,kind,note,url,notice_id,done,created) '
                  'VALUES(:id,:user_id,:title,:due,:time,:kind,:note,:url,:notice_id,0,:created)', item)
    return {'added': {k: item[k] for k in ('id', 'title', 'due', 'time', 'kind')}}


async def tool_list(user: dict, days: int = 7, kind: str = '') -> dict:
    today = date.today()
    items = await collect(user, today - timedelta(days=3), today + timedelta(days=min(int(days), 60)))
    if kind in KINDS:
        items = [i for i in items if i['kind'] == kind]
    overdue = [i for i in items if i['due'] < today.isoformat() and not i['done'] and i['origin'] == 'mine' and i['kind'] != 'class']
    upcoming = [i for i in items if i['due'] >= today.isoformat() and not i['done']]
    pick = lambda i: {k: i.get(k, '') for k in ('id', 'title', 'due', 'time', 'kind', 'origin', 'url', 'note')}
    return {'today': today.isoformat(), 'overdue': [pick(i) for i in overdue], 'upcoming': [pick(i) for i in upcoming]}


async def brief(user: dict) -> dict:
    return await tool_list(user, 7)


async def startup(kernel: Kernel):
    global _kernel
    _kernel = kernel
    init()

    async def linked(payload: dict):
        # 刚登录校园账号：同步一次课表（本科生或系统不可用时静默跳过，页面上可手动重试）
        uid = payload['user_id']
        try:
            await sync_timetable(uid)
        except (campus.CampusError, ValueError) as exc:
            with db.connect() as c:
                c.execute('INSERT INTO timetable_meta(user_id, message) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET '
                          'message=excluded.message', (uid, str(exc)[:200]))
    kernel.bus.subscribe('campus.linked', linked)


def create() -> Module:
    return Module(
        id='schedule', name='日程中心', icon='calendar', order=15,
        description='课表、通知截止日期、作业、考试、读论文计划放进同一个日历，可导入手机日历。',
        router=router, startup=startup, brief=brief,
        tools=[
            AgentTool('add_schedule_item', '往我的日程里加一个事项（待办、作业、考试、读论文计划等）。相对日期请先换算成具体日期。',
                      {'type': 'object', 'properties': {
                          'title': {'type': 'string'}, 'due': {'type': 'string', 'description': 'YYYY-MM-DD'},
                          'kind': {'type': 'string', 'enum': list(KINDS)}, 'time': {'type': 'string', 'description': 'HH:MM，可选'},
                          'note': {'type': 'string'}}, 'required': ['title', 'due']},
                      tool_add),
            AgentTool('my_schedule', '查看我未来几天的日程：课程、自己的待办、我从通知里加入的截止/活动时间，以及逾期未完成的事项。',
                      {'type': 'object', 'properties': {'days': {'type': 'integer', 'description': '默认 7'},
                                                        'kind': {'type': 'string', 'enum': list(KINDS), 'description': '只看某一类，如 class 课程'}}},
                      tool_list),
        ])
