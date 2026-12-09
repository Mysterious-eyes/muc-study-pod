"""平台账号：一个账号贯穿所有模块（PaperNest 嵌入后用平台身份，不再单独登录）。

- 密码用 scrypt 加盐哈希；会话令牌只存哈希
- 网页：会话 Cookie HttpOnly；写请求需带 X-Hub-Token（防 CSRF）
- 微信小程序：请求不带 Cookie，登录时加 X-Client: miniprogram 头，响应里返回会话令牌，
  之后放在 Authorization: Bearer 头里（小程序存在本地缓存）；写请求同样带 X-Hub-Token
- 第一个注册的账号自动成为管理员（可手动刷新通知抓取）
- 也可以直接用学号 + 统一认证密码登录（/api/auth/campus），平台据此代为读取门户通知、网费、课表；
  密码只用于这一次登录，见 kernel/campus.py
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request, Response

from . import campus, db

COOKIE = 'studypod_session'
TOKEN_HEADER = 'x-hub-token'
SESSION_DAYS = 30
LEVELS = ('本科', '硕士', '博士')
CAMPUSES = ('海淀', '丰台', '海南')
router = APIRouter(prefix='/api/auth')
public_token = secrets.token_urlsafe(24)  # 未登录时注册/登录表单用的 CSRF 令牌
secure_cookie = False


def init() -> None:
    with db.connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(
          id TEXT PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE, pw TEXT, admin INTEGER DEFAULT 0,
          profile TEXT DEFAULT '{}', created TEXT);
        CREATE TABLE IF NOT EXISTS sessions(
          token TEXT PRIMARY KEY, user_id TEXT REFERENCES users(id) ON DELETE CASCADE, csrf TEXT, expires TEXT);
        ''')
        if 'display' not in {r[1] for r in c.execute('PRAGMA table_info(users)')}:
            c.execute("ALTER TABLE users ADD COLUMN display TEXT DEFAULT ''")  # 校园账号登录时显示真实姓名


def _hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return salt.hex() + '$' + digest.hex()


def _verify(password: str, stored: str) -> bool:
    try:
        salt, _ = stored.split('$', 1)
        return hmac.compare_digest(_hash(password, bytes.fromhex(salt)), stored)
    except ValueError:
        return False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def all_user_ids() -> list[str]:
    """给需要“对每个用户做点什么”的模块（如订阅推送）用，模块不直接查 users 表。"""
    with db.connect() as c:
        return [r[0] for r in c.execute('SELECT id FROM users')]


def users_brief() -> list[dict]:
    """管理后台用：账号列表（不含密码和画像）。"""
    with db.connect() as c:
        return [{'id': r['id'], 'name': r['name'], 'display': r['display'] or r['name'], 'admin': bool(r['admin']),
                 'created': r['created'] or ''} for r in c.execute('SELECT id, name, display, admin, created FROM users ORDER BY created')]


def require_admin(request: Request) -> dict:
    user = getattr(request.state, 'user', None) or identity(request)
    if not user or not user.get('admin'):
        raise HTTPException(403, '只有管理员可以使用管理后台')
    return user


def public_user(u: dict) -> dict:
    return {'id': u['id'], 'name': u['name'], 'display': u.get('display') or u['name'], 'admin': bool(u['admin']),
            'profile': json.loads(u['profile'] or '{}'), 'campus': u.get('campus_status') or ''}


def session_token(request: Request) -> str:
    """网页用 Cookie，小程序用 Authorization: Bearer。"""
    auth = request.headers.get('authorization', '')
    return request.cookies.get(COOKIE) or (auth[7:].strip() if auth.lower().startswith('bearer ') else '')


def identity(request: Request) -> dict | None:
    """返回 {id, name, admin, profile, csrf} 或 None。"""
    token = session_token(request)
    if not token:
        return None
    th = hashlib.sha256(token.encode()).hexdigest()
    with db.connect() as c:
        r = c.execute('''SELECT u.*, s.csrf, s.expires, a.status AS campus_status FROM sessions s JOIN users u ON u.id=s.user_id
          LEFT JOIN campus_accounts a ON a.user_id=u.id WHERE s.token=?''', (th,)).fetchone()
    if not r or r['expires'] < _now().isoformat():
        return None
    return {**public_user(dict(r)), 'csrf': r['csrf']}


def _client_token(request: Request, token: str) -> dict:
    """只有小程序（X-Client: miniprogram）才在响应里拿到会话令牌；网页只用 HttpOnly Cookie。"""
    return {'session': token} if request.headers.get('x-client') == 'miniprogram' else {}


def _start_session(response: Response, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    with db.connect() as c:
        c.execute('DELETE FROM sessions WHERE expires<?', (_now().isoformat(),))
        c.execute('INSERT INTO sessions VALUES(?,?,?,?)', (hashlib.sha256(token.encode()).hexdigest(), user_id,
                  secrets.token_urlsafe(24), (_now() + timedelta(days=SESSION_DAYS)).isoformat()))
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite='lax', secure=secure_cookie)
    return token


def clean_profile(raw: dict) -> dict:
    p = {}
    if raw.get('level') in LEVELS:
        p['level'] = raw['level']
    grade = str(raw.get('grade') or '').strip()
    if re.fullmatch(r'20\d{2}', grade):
        p['grade'] = grade
    if raw.get('campus') in CAMPUSES:
        p['campus'] = raw['campus']
    college = str(raw.get('college') or '').strip()[:40]
    if college:
        p['college'] = college
    major = str(raw.get('major') or '').strip()[:40]
    if major:
        p['major'] = major
    interests = raw.get('interests') or []
    if isinstance(interests, list):
        p['interests'] = [str(i).strip()[:12] for i in interests if str(i).strip()][:12]
    return p


def suggest_profile(user_id: str, **hints) -> dict:
    """模块从学校系统读到的身份信息（校区、学院、专业、入学年级、培养层次）只用来补全画像里的空缺项，不覆盖同学自己填的。"""
    with db.connect() as c:
        r = c.execute('SELECT profile FROM users WHERE id=?', (user_id,)).fetchone()
        if not r:
            return {}
        current = json.loads(r['profile'] or '{}')
        merged = clean_profile({**{k: v for k, v in hints.items() if v}, **current})
        if merged != current:
            c.execute('UPDATE users SET profile=? WHERE id=?', (json.dumps(merged, ensure_ascii=False), user_id))
    return merged


@router.get('/session')
async def session(request: Request):
    user = identity(request)
    return {'user': user and {k: v for k, v in user.items() if k != 'csrf'},
            'token': user['csrf'] if user else public_token}


@router.post('/register')
async def register(request: Request, response: Response):
    body = await request.json()
    name = str(body.get('name', '')).strip()
    password = str(body.get('password', ''))
    if not re.fullmatch(r'[\w一-鿿.-]{2,24}', name):
        raise HTTPException(400, '用户名 2–24 位，可用中文、字母、数字、下划线')
    if len(password) < 8:
        raise HTTPException(400, '密码至少 8 位')
    uid = secrets.token_hex(8)
    with db.connect() as c:
        if c.execute('SELECT 1 FROM users WHERE name=?', (name,)).fetchone():
            raise HTTPException(400, '用户名已被占用')
        first = c.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 0
        c.execute('INSERT INTO users(id, name, pw, admin, profile, created) VALUES(?,?,?,?,?,?)', (uid, name, _hash(password), int(first),
                  json.dumps(clean_profile(body.get('profile') or {}), ensure_ascii=False), _now().isoformat()))
    return {'ok': True, **_client_token(request, _start_session(response, uid))}


@router.post('/login')
async def login(request: Request, response: Response):
    body = await request.json()
    with db.connect() as c:
        r = c.execute('SELECT * FROM users WHERE name=?', (str(body.get('name', '')).strip(),)).fetchone()
    if not r or not _verify(str(body.get('password', '')), r['pw']):
        raise HTTPException(400, '用户名或密码不正确')
    return {'ok': True, **_client_token(request, _start_session(response, r['id']))}


# ---------- 校园统一身份认证 ----------
_attempts: dict[str, deque] = defaultdict(deque)
ATTEMPT_LIMIT, ATTEMPT_WINDOW = 5, 600  # 每个学号/来源 10 分钟最多 5 次，避免把学生的统一认证账号试到锁定


def _throttle(*keys: str) -> None:
    now = time.monotonic()
    for k in keys:
        q = _attempts[k]
        while q and now - q[0] > ATTEMPT_WINDOW:
            q.popleft()
        if len(q) >= ATTEMPT_LIMIT:
            raise HTTPException(429, '尝试次数太多，请 10 分钟后再试（连续输错可能导致学校账号被锁）')
    for k in keys:
        _attempts[k].append(now)


def _campus_user(student_id: str, owner: dict, current: dict | None) -> str:
    """当前已登录就绑定到当前账号；否则找已绑定该学号的账号；都没有就新建一个。"""
    if current:
        uid = current['id']
    else:
        uid = campus.user_by_student(student_id)
        if not uid:
            uid = secrets.token_hex(8)
            with db.connect() as c:
                first = c.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 0
                name = student_id if not c.execute('SELECT 1 FROM users WHERE name=?', (student_id,)).fetchone() else f'{student_id}-{uid[:4]}'
                c.execute('INSERT INTO users(id, name, pw, admin, profile, created) VALUES(?,?,?,?,?,?)',
                          (uid, name, '', int(first), '{}', _now().isoformat()))
    if owner.get('name'):
        with db.connect() as c:
            c.execute('UPDATE users SET display=? WHERE id=?', (owner['name'], uid))
    return uid


@router.post('/campus')
async def campus_login(request: Request, response: Response):
    """学号 + 统一认证密码登录（或给当前账号绑定校园账号）。需要验证码时返回图片，由本人输入后再提交一次。"""
    body = await request.json()
    student_id = str(body.get('student_id') or '').strip()
    password = str(body.get('password') or '')
    if not re.fullmatch(r'[0-9A-Za-z]{4,20}', student_id) or not password:
        raise HTTPException(400, '请填写学号和统一认证密码')
    _throttle('sid:' + student_id, 'ip:' + (request.client.host if request.client else ''))
    try:
        res = await campus.login(student_id, password, str(body.get('captcha') or ''), str(body.get('pending') or ''))
    except campus.NeedCaptcha as exc:
        return {'ok': False, 'captcha': exc.image, 'pending': exc.pending, 'message': str(exc)}
    except campus.CampusError as exc:
        raise HTTPException(400, str(exc))
    finally:
        password = ''  # noqa: F841  不再持有密码
    current = getattr(request.state, 'user', None)
    uid = _campus_user(student_id, res['owner'], current)
    campus.link(uid, student_id, res['owner'], res['cookies'])
    suggest_profile(uid, college=res['owner'].get('college', ''))
    session = _start_session(response, uid) if not current else ''
    kernel = getattr(request.app.state, 'kernel', None)
    if kernel:  # 事件驱动：门户通知、课表、网费各自订阅，登录接口不关心谁在用
        asyncio.create_task(kernel.bus.publish('campus.linked', {'user_id': uid}))
    return {'ok': True, 'name': res['owner'].get('name', ''), **(_client_token(request, session) if session else {})}


@router.get('/campus/status')
async def campus_status(request: Request):
    return {'account': campus.account(request.state.user['id'])}


@router.delete('/campus')
async def campus_unlink(request: Request):
    """解除绑定：删除保存的学校会话。门户通知等已抓取的公共数据保留。"""
    if not request.state.user:
        raise HTTPException(401, '请先登录')
    campus.unlink(request.state.user['id'])
    return {'ok': True}


@router.post('/logout')
async def logout(request: Request, response: Response):
    token = session_token(request)
    if token:
        with db.connect() as c:
            c.execute('DELETE FROM sessions WHERE token=?', (hashlib.sha256(token.encode()).hexdigest(),))
    response.delete_cookie(COOKIE)
    return {'ok': True}


@router.put('/profile')
async def profile(request: Request):
    user = request.state.user
    p = clean_profile(await request.json())
    with db.connect() as c:
        c.execute('UPDATE users SET profile=? WHERE id=?', (json.dumps(p, ensure_ascii=False), user['id']))
    return {'profile': p}
