"""生活缴费：校园网、宿舍电费、校园一卡通。

三个数据源都通过内核 campus 服务的统一认证会话单点登录后读取，协议细节分别在：
- network.py  校园网自助（move.muc.edu.cn）：余额、状态、本期流量、免费额度、已购流量包
- power.py    缴费平台（zymzdx.mp.sinojy.cn）：丰台校区宿舍剩余电量（移植自 muc-campus-hub）
- ecard.py    校园卡（ecardvx.muc.edu.cn）：余额、本月消费与流水（移植自 muc-campus-hub）
本文件负责：按用户缓存、一次会话里依次刷新（避免并发写坏 Cookie）、电量读数记录与预估、低电量/欠费提醒、接口和智能体工具。

缓存：校园网和电费 30 分钟、一卡通 15 分钟；手动刷新至少间隔 1 分钟，与在学校网页上手动查询的频率相当。
没绑定校园账号、或宿舍不在丰台校区时，电费仍可以手动记读数（官方入口 + 记一笔 + 预估）。
提醒通过事件总线发 notify 事件，由订阅推送模块投递，本模块不关心渠道。
"""
from __future__ import annotations

import asyncio
import json
import secrets
import time
from collections import defaultdict
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, HTTPException, Request

from server.kernel import auth, campus, db
from server.kernel.module import AgentTool, Kernel, Module

from . import ecard as ecard_api
from . import network as network_api
from . import power as power_api

router = APIRouter(prefix='/api/utilities')
KINDS = ('network', 'power', 'ecard')
TTL = {'network': 30 * 60, 'power': 30 * 60, 'ecard': 15 * 60}
URLS = {'network': network_api.NETWORK_URL, 'power': power_api.CAS_ENTRY, 'ecard': ecard_api.ENTRY}
CAMPUSES = ('海淀', '丰台', '海南')
ECARD_LOW = 20.0
parse_network = network_api.parse_html  # 旧接口名，测试和外部脚本在用
_kernel: Kernel | None = None
_last_force: dict[str, float] = {}
_errors: dict[str, dict[str, str]] = defaultdict(dict)
_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def init() -> None:
    with db.connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS utility_cache(user_id TEXT, kind TEXT, data TEXT, updated TEXT, PRIMARY KEY(user_id, kind));
        CREATE TABLE IF NOT EXISTS dorms(user_id TEXT PRIMARY KEY, campus TEXT, room TEXT, threshold REAL DEFAULT 20, updated TEXT);
        CREATE TABLE IF NOT EXISTS power_readings(id TEXT PRIMARY KEY, user_id TEXT, kwh REAL, at TEXT);
        CREATE INDEX IF NOT EXISTS power_user_at ON power_readings(user_id, at);
        ''')
        if 'source' not in {r[1] for r in c.execute('PRAGMA table_info(power_readings)')}:
            c.execute("ALTER TABLE power_readings ADD COLUMN source TEXT DEFAULT 'manual'")  # manual 手动记 | auto 自动查询


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------- 缓存 ----------
def cache_get(user_id: str, kind: str) -> dict | None:
    with db.connect() as c:
        r = c.execute('SELECT data, updated FROM utility_cache WHERE user_id=? AND kind=?', (user_id, kind)).fetchone()
    return {**json.loads(r['data']), 'updated': r['updated']} if r else None


def cache_put(user_id: str, kind: str, data: dict) -> dict:
    stamp = _now().isoformat(timespec='seconds')
    with db.connect() as c:
        c.execute('INSERT INTO utility_cache VALUES(?,?,?,?) ON CONFLICT(user_id, kind) DO UPDATE SET data=excluded.data, '
                  'updated=excluded.updated', (user_id, kind, json.dumps(data, ensure_ascii=False), stamp))
    return {**data, 'updated': stamp}


def cache_drop(user_id: str, kind: str) -> None:
    with db.connect() as c:
        c.execute('DELETE FROM utility_cache WHERE user_id=? AND kind=?', (user_id, kind))


def _stale(cached: dict | None, kind: str) -> bool:
    return not cached or (_now() - datetime.fromisoformat(cached['updated'])).total_seconds() >= TTL[kind]


# ---------- 宿舍与读数 ----------
def dorm(user_id: str, profile: dict | None = None) -> dict:
    with db.connect() as c:
        r = c.execute('SELECT campus, room, threshold FROM dorms WHERE user_id=?', (user_id,)).fetchone()
    return dict(r) if r else {'campus': (profile or {}).get('campus') or '', 'room': '', 'threshold': 20}


def readings(user_id: str, limit: int = 30) -> list[dict]:
    with db.connect() as c:
        return [dict(r) for r in c.execute('SELECT id, kwh, at, source FROM power_readings WHERE user_id=? ORDER BY at DESC LIMIT ?',
                                           (user_id, limit))]


def add_reading(user_id: str, kwh: float, source: str = 'manual') -> None:
    with db.connect() as c:
        c.execute('INSERT INTO power_readings(id, user_id, kwh, at, source) VALUES(?,?,?,?,?)',
                  (secrets.token_hex(6), user_id, round(kwh, 2), _now().isoformat(timespec='seconds'), source))
        c.execute('DELETE FROM power_readings WHERE user_id=? AND id NOT IN (SELECT id FROM power_readings WHERE user_id=? '
                  'ORDER BY at DESC LIMIT 120)', (user_id, user_id))


def estimate(rows: list[dict]) -> dict | None:
    """用最近两次“电量在下降”的读数估算日均用电和还能用几天。充值后读数会上涨，跳过这一段。"""
    rows = sorted(rows, key=lambda r: r['at'])
    for a, b in zip(reversed(rows[:-1]), reversed(rows[1:])):
        days = (datetime.fromisoformat(b['at']) - datetime.fromisoformat(a['at'])).total_seconds() / 86400
        if days >= 0.5 and b['kwh'] < a['kwh']:
            daily = (a['kwh'] - b['kwh']) / days
            last = rows[-1]['kwh']
            return {'daily': round(daily, 1), 'days_left': round(last / daily, 1) if daily > 0 else None,
                    'based_on': [a['at'][:10], b['at'][:10]]}
    return None


async def _notify(user_id: str, title: str, body: str, url: str = '') -> None:
    if _kernel:
        await _kernel.bus.publish('notify', {'user_id': user_id, 'title': title, 'body': body, 'url': url, 'ref': 'utilities:' + title})


# ---------- 刷新（一次会话里依次查，避免并发写坏 Cookie） ----------
async def _after_network(user_id: str, data: dict) -> None:
    hint = next((c for c in CAMPUSES if any(c in p['name'] for p in data['products'])), '')  # 如“丰台校区学生”
    if hint:
        auth.suggest_profile(user_id, campus=hint)
    if data['arrears'] == '是' or data['balance'] < 0:
        await _notify(user_id, '校园网账户欠费', '校园网自助服务显示账户欠费，可能影响上网，请及时处理。', URLS['network'])


async def _after_power(user_id: str, data: dict) -> None:
    rows = readings(user_id, 1)
    last = rows[0] if rows else None
    if not last or abs(last['kwh'] - data['kwh']) >= 0.5 or (_now() - datetime.fromisoformat(last['at'])).total_seconds() > 6 * 3600:
        add_reading(user_id, data['kwh'], 'auto')  # 自动读数也记进历史，用来估算日均用电
    d = dorm(user_id)
    if data['kwh'] <= d['threshold']:
        est = estimate(readings(user_id))
        days = est and est['days_left']
        await _notify(user_id, '宿舍电量不多了', f'宿舍 {data["room"]} 剩余 {data["kwh"]:g} 度' +
                      (f'，按最近用量大约还能用 {days:g} 天' if days else '') + '，记得充电费。', URLS['power'])


async def _after_ecard(user_id: str, data: dict) -> None:
    if data.get('balance') is not None and data['balance'] < ECARD_LOW:
        await _notify(user_id, '校园卡余额不足', f'校园卡余额 {data["balance"]:.2f} 元，记得充值。', '')


async def refresh(user_id: str, kinds=KINDS, force: bool = False) -> dict[str, str]:
    """刷新过期（或 force）的数据源，返回 {kind: 错误信息或 ''}。"""
    acct = campus.account(user_id)
    if not acct:
        return {k: '先用学号登录校园账号' for k in kinds}
    if acct['status'] != 'ok':
        return {k: '校园账号登录已过期，请重新登录一次' for k in kinds}
    todo = [k for k in kinds if k in KINDS and (force or _stale(cache_get(user_id, k), k))]
    d = dorm(user_id)
    if 'power' in todo and not d['room']:
        todo.remove('power')
        _errors[user_id]['power'] = '先设置宿舍号'
    result: dict[str, str] = {}
    if not todo:
        return result
    async with _locks[user_id]:
        try:
            async with campus.Session(user_id) as s:
                for k in todo:
                    try:
                        if k == 'network':
                            data = await network_api.fetch(s)
                        elif k == 'power':
                            data = await power_api.query(s, user_id, d['room'], d['campus'])
                        else:
                            data = await ecard_api.fetch(s, user_id)
                        cache_put(user_id, k, data)
                        await {'network': _after_network, 'power': _after_power, 'ecard': _after_ecard}[k](user_id, data)
                        result[k] = ''
                    except campus.SessionExpired:
                        raise
                    except (campus.CampusError, ValueError, KeyError, TypeError, httpx.HTTPError) as exc:
                        result[k] = str(exc) or f'查询失败（{exc.__class__.__name__}）'
        except campus.SessionExpired as exc:
            for k in todo:
                result.setdefault(k, str(exc))
        except campus.CampusError as exc:
            for k in todo:
                result.setdefault(k, str(exc))
    _errors[user_id].update(result)
    return result


def overview(user: dict) -> dict:
    uid = user['id']
    acct = campus.account(uid)
    out: dict = {'linked': bool(acct), 'status': (acct or {}).get('status', ''), 'urls': URLS}
    for k in KINDS:
        cached = cache_get(uid, k)
        out[k] = {'data': cached, 'stale': _stale(cached, k), 'error': _errors[uid].get(k, '')}
    d = dorm(uid, user.get('profile'))
    rows = readings(uid)
    last = rows[0] if rows else None
    out['power'].update(
        dorm=d, last=last, readings=rows[:12], estimate=estimate(rows),
        low=bool(last and last['kwh'] <= d['threshold']),
        auto=bool(acct) and d['campus'] in ('', '丰台'),  # 缴费平台目前只有丰台校区的电费项目
        steps=['点“打开官方电费查询”，用统一身份认证登录', f'进入“{d["campus"] or "所在校区"}电费充值”',
               f'输入宿舍号{(" " + d["room"]) if d["room"] else ""}，点“下一步”看到剩余电量',
               '回到这里记一笔读数（不需要充值时，不要点“立即支付”）'])
    return out


# ---------- 接口 ----------
@router.get('')
async def get_overview(request: Request):
    return overview(request.state.user)


@router.post('/refresh')
async def post_refresh(request: Request):
    """kinds 缺省为全部；force=false 时只刷新过期的（页面打开、每 15 分钟自动调用），force=true 为手动刷新。"""
    user = request.state.user
    body = await request.json() if request.headers.get('content-length') not in (None, '0') else {}
    kinds = [k for k in (body.get('kinds') or KINDS) if k in KINDS]
    force = bool(body.get('force'))
    if force:
        if time.monotonic() - _last_force.get(user['id'], float('-inf')) < 60:
            raise HTTPException(429, '刚查过，请一分钟后再试')
        _last_force[user['id']] = time.monotonic()
    if not campus.account(user['id']):
        raise HTTPException(400, '先在“我的”页面用学号登录校园账号，才能自动查询')
    await refresh(user['id'], kinds, force)
    return overview(user)


@router.put('/dorm')
async def set_dorm(request: Request):
    body = await request.json()
    raw = str(body.get('room') or '').strip()
    room = power_api.normalize_room(raw) if raw else ''
    if raw and not room:
        raise HTTPException(400, '宿舍号格式应为 楼号-楼层-房间号，如 1-2-1203')
    campus_name = body.get('campus') if body.get('campus') in CAMPUSES else ''
    try:
        threshold = min(max(float(body.get('threshold', 20)), 0), 500)
    except (TypeError, ValueError):
        raise HTTPException(400, '提醒阈值应为数字')
    uid = request.state.user['id']
    old = dorm(uid)
    with db.connect() as c:
        c.execute('INSERT INTO dorms VALUES(?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET campus=excluded.campus, '
                  'room=excluded.room, threshold=excluded.threshold, updated=excluded.updated',
                  (uid, campus_name, room, threshold, _now().isoformat(timespec='seconds')))
    if (old['room'], old['campus']) != (room, campus_name):
        cache_drop(uid, 'power')  # 换了宿舍：旧读数作废，下次刷新查新宿舍
        _errors[uid].pop('power', None)
    return overview(request.state.user)


@router.post('/power')
async def post_reading(request: Request):
    user = request.state.user
    body = await request.json()
    try:
        kwh = float(body.get('kwh'))
    except (TypeError, ValueError):
        raise HTTPException(400, '请填写剩余电量（度）')
    if not 0 <= kwh <= 10000:
        raise HTTPException(400, '剩余电量应在 0–10000 度之间')
    add_reading(user['id'], kwh, 'manual')
    d = dorm(user['id'])
    if kwh <= d['threshold']:
        est = estimate(readings(user['id']))
        days = est and est['days_left']
        await _notify(user['id'], '宿舍电量不多了', f'剩余 {kwh:g} 度' + (f'，按最近用量大约还能用 {days:g} 天' if days else '') +
                      '，记得充电费。', URLS['power'])
    return overview(user)


@router.delete('/power/{reading_id}')
async def delete_reading(request: Request, reading_id: str):
    with db.connect() as c:
        if not c.execute('DELETE FROM power_readings WHERE id=? AND user_id=?', (reading_id, request.state.user['id'])).rowcount:
            raise HTTPException(404, '记录不存在')
    return overview(request.state.user)


@router.get('/demo')
async def demo(variant: str = 'default'):
    """示例数据（数值虚构），没绑定校园账号时也能看看页面效果；variant=packages 展示买了流量包的情况。"""
    from .demo import build
    return build(variant)


# ---------- 智能体工具与简报 ----------
def _ago(stamp: str) -> str:
    return stamp[:16].replace('T', ' ') if stamp else ''


def texts(o: dict) -> dict:
    n, p, e = o['network']['data'], o['power'], o['ecard']['data']
    if n:
        pr = (n.get('products') or [{}])[0]
        net = f"校园网余额 {n['balance']:.2f} 元，账号{n['status'] or '状态未知'}"
        if pr.get('used'):
            net += f"，本期已用 {pr['used']}"
        if pr.get('free_left_gb') is not None:
            net += f"，免费额度还剩 {pr['free_left_gb']:g} GB"
        for pk in pr.get('packages') or []:
            net += f"，流量包“{pk['name']}”剩余 {pk['remain']}"
        net += f"（{_ago(n['updated'])} 更新）"
    else:
        net = '还没有网费数据' + ('' if o['linked'] else '（需先用学号登录校园账号）')
    if p['data']:
        pw = f"宿舍 {p['data']['room']} 剩余 {p['data']['kwh']:g} 度（{_ago(p['data']['updated'])} 查询）"
    elif p['last']:
        pw = f"宿舍{(' ' + p['dorm']['room']) if p['dorm']['room'] else ''}上次记录剩余 {p['last']['kwh']:g} 度（{p['last']['at'][:10]}）"
    else:
        pw = '还没有电费数据' + ('' if p['dorm']['room'] else '（先设置宿舍号）')
    if p['estimate'] and p['estimate']['days_left'] is not None:
        pw += f"，日均约 {p['estimate']['daily']:g} 度，预计还能用 {p['estimate']['days_left']:g} 天"
    if e and e.get('balance') is not None:
        card = f"校园卡余额 {e['balance']:.2f} 元，本月消费 {e['month']['expense']:.2f} 元（{e['month']['count']} 笔）"
    else:
        card = '还没有校园卡数据' + ('' if o['linked'] else '（需先用学号登录校园账号）')
    return {'network': net, 'power': pw, 'ecard': card}


async def tool_balance(user: dict) -> dict:
    if campus.account(user['id']):
        await refresh(user['id'])  # 只刷新过期的
    o = overview(user)
    return {**texts(o), 'power_url': URLS['power'], 'network_url': URLS['network'],
            'low_power': o['power']['low'] or bool(o['power']['data'] and o['power']['data']['kwh'] <= o['power']['dorm']['threshold'])}


async def brief(user: dict) -> dict:
    o = overview(user)  # 只读缓存，不等学校系统
    n, e, p = o['network']['data'] or {}, o['ecard']['data'] or {}, o['power']
    pr = (n.get('products') or [{}])[0] if n else {}
    pk = (pr.get('packages') or [{}])[0] if pr else {}
    return {'network': {'linked': o['linked'], 'status': o['status'], 'balance': n.get('balance'), 'used': pr.get('used', ''),
                        'free_left_gb': pr.get('free_left_gb'), 'remain': pk.get('remain', ''), 'package': pk.get('name', ''),
                        'updated': n.get('updated', '')},
            'power': {'kwh': (p['data'] or {}).get('kwh'), 'last': p['last'], 'low': p['low'], 'estimate': p['estimate'],
                      'room': p['dorm']['room'], 'auto': p['auto']},
            'ecard': {'balance': e.get('balance'), 'expense': (e.get('month') or {}).get('expense')},
            'text': '；'.join(texts(o).values())}


async def startup(kernel: Kernel):
    global _kernel
    _kernel = kernel
    init()

    async def linked(payload: dict):
        await refresh(payload['user_id'], force=True)
    kernel.bus.subscribe('campus.linked', linked)


def create() -> Module:
    return Module(
        id='utilities', name='生活舱', icon='zap', order=18,
        description='校园网余额与流量、丰台宿舍剩余电量、校园卡余额与本月消费自动查询；电量记录历史并预估还能用几天，快用完时提醒。',
        router=router, startup=startup, brief=brief,
        tools=[AgentTool('utility_balance', '查询我的校园网余额和流量、宿舍剩余电量和预计可用天数、校园卡余额和本月消费。',
                         {'type': 'object', 'properties': {}}, tool_balance)],
    )
