"""校园统一身份认证（ca.muc.edu.cn）客户端与会话保管 —— 内核服务。

学生用学号 + 统一认证密码登录平台后，平台替他在学校各系统（信息门户、网费自助、研究生系统）
单点登录，读取只有本人登录后才能看到的通知、网费、课表。

安全约定（README 里同样写明）：
- 密码只在登录这一次请求中使用：按登录页公布的 SM2 公钥加密后提交给学校，不落盘、不写日志；
- 只保存学校颁发的会话 Cookie，用 Fernet 加密后存库，密钥在数据目录 secret.key（或 STUDYPOD_SECRET_KEY）；
- 会话过期后不会自动重登，只把状态标成“已过期”，等学生自己再登录一次；
- 验证码、短信二次验证都交给学生本人在页面上完成，平台不识别验证码；
- 只跟随跳转到 *.muc.edu.cn，Cookie 不会被带到校外。
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse

import httpx
from cryptography.fernet import Fernet, InvalidToken
from gmssl import sm2, sm3

from . import db

log = logging.getLogger('studypod.campus')
CAS = 'https://ca.muc.edu.cn'
# 信息门户在统一认证登记的服务地址；登录时以它为目标，成功后顺带拿到门户会话
PORTAL_SSO = 'http://my.muc.edu.cn/user/simpleSSOLogin'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
PENDING_SECONDS = 300
MESSAGES = {
    30000: '操作过于频繁，请稍后再试', 40000: '服务未授权', 40200: '登录流程出错，请重试', 40201: '登录流程出错，请重试',
    40202: '登录流程出错，请重试', 40400: '学号或密码不正确', 40401: '学号或密码不正确', 40402: '学号或密码不正确',
    40407: '登录已过期，请重试', 40601: '统一认证密码已过期，请先到学校门户修改密码', 40603: '账号被系统规则临时锁定，请稍后再试',
    40604: '统一认证账号未激活', 40610: '账号被管理员锁定', 40611: '账号已过期', 40620: '账号已被禁用',
    40700: '验证码不正确', 40701: '需要二次验证',
}
_fernet: Fernet | None = None
_pending: dict[str, dict] = {}
_transport: httpx.AsyncBaseTransport | None = None  # 测试时换成模拟的学校系统


class CampusError(Exception):
    def __init__(self, message: str, code: int = 0):
        super().__init__(message)
        self.code = code


class NeedCaptcha(CampusError):
    """学校要求图形验证码：把图片交给学生本人输入。"""

    def __init__(self, message: str, image: str, pending: str):
        super().__init__(message, 41100)
        self.image, self.pending = image, pending


class SessionExpired(CampusError):
    pass


# ---------- 密钥与存储 ----------
def init(data_dir: Path) -> None:
    global _fernet
    key = os.environ.get('STUDYPOD_SECRET_KEY', '').encode()
    if not key:
        path = data_dir / 'secret.key'
        if not path.exists():
            path.write_bytes(Fernet.generate_key())
            path.chmod(0o600)
        key = path.read_bytes().strip()
    _fernet = Fernet(key)
    with db.connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS campus_accounts(
          user_id TEXT PRIMARY KEY, student_id TEXT UNIQUE, real_name TEXT DEFAULT '', college TEXT DEFAULT '',
          cookies TEXT DEFAULT '', status TEXT DEFAULT 'ok', linked TEXT, checked TEXT, message TEXT DEFAULT '');
        ''')


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def seal_text(text: str) -> str:
    """用平台密钥加密一段文字（例如管理员填的大模型密钥）。"""
    return _fernet.encrypt(text.encode()).decode()


def open_text(blob: str) -> str:
    try:
        return _fernet.decrypt(blob.encode()).decode()
    except (InvalidToken, ValueError):
        return ''


def _seal(cookies: list[dict]) -> str:
    return _fernet.encrypt(json.dumps(cookies).encode()).decode()


def _open(blob: str) -> list[dict]:
    try:
        return json.loads(_fernet.decrypt(blob.encode()))
    except (InvalidToken, ValueError):
        return []


def account(user_id: str) -> dict | None:
    """给前端和其他模块看的绑定信息（不含 Cookie）。"""
    with db.connect() as c:
        r = c.execute('SELECT user_id, student_id, real_name, college, status, linked, checked, message '
                      'FROM campus_accounts WHERE user_id=?', (user_id,)).fetchone()
    return dict(r) if r else None


def user_by_student(student_id: str) -> str | None:
    with db.connect() as c:
        r = c.execute('SELECT user_id FROM campus_accounts WHERE student_id=?', (student_id,)).fetchone()
    return r[0] if r else None


def active_users() -> list[str]:
    """会话仍有效的同学，最近验证过的排在前面。"""
    with db.connect() as c:
        return [r[0] for r in c.execute("SELECT user_id FROM campus_accounts WHERE status='ok' ORDER BY checked DESC")]


def link(user_id: str, student_id: str, owner: dict, cookies: list[dict]) -> None:
    with db.connect() as c:
        c.execute('DELETE FROM campus_accounts WHERE student_id=? AND user_id<>?', (student_id, user_id))
        c.execute("""INSERT INTO campus_accounts(user_id, student_id, real_name, college, cookies, status, linked, checked, message)
          VALUES(?,?,?,?,?,'ok',?,?,'') ON CONFLICT(user_id) DO UPDATE SET student_id=excluded.student_id,
          real_name=excluded.real_name, college=excluded.college, cookies=excluded.cookies, status='ok',
          checked=excluded.checked, message=''""",
                  (user_id, student_id, owner.get('name', ''), owner.get('college', ''), _seal(cookies), _now(), _now()))


def unlink(user_id: str) -> None:
    with db.connect() as c:
        c.execute('DELETE FROM campus_accounts WHERE user_id=?', (user_id,))


def _mark(user_id: str, status: str, message: str = '', cookies: list[dict] | None = None) -> None:
    with db.connect() as c:
        if cookies is not None:
            c.execute('UPDATE campus_accounts SET status=?, message=?, checked=?, cookies=? WHERE user_id=?',
                      (status, message[:200], _now(), _seal(cookies), user_id))
        else:
            c.execute('UPDATE campus_accounts SET status=?, message=?, checked=? WHERE user_id=?',
                      (status, message[:200], _now(), user_id))


# ---------- SM2 ----------
def sm2_encrypt(text: str, public_key_b64: str) -> str:
    """与学校登录页 sm2.encrypt 相同：C1C3C2、不带 04 前缀、base64 输出。随机数用 secrets。"""
    pub = base64.b64decode(public_key_b64).hex()
    if len(pub) == 130 and pub.startswith('04'):
        pub = pub[2:]
    curve = sm2.CryptSM2(private_key='', public_key='')
    curve.public_key = pub  # 绕开构造函数里 lstrip('04') 会多删字符的问题
    n = int(curve.ecc_table['n'], 16)
    msg = text.encode().hex()
    while True:
        k = secrets.randbelow(n - 1) + 1
        c1 = curve._kg(k, curve.ecc_table['g'])
        xy = curve._kg(k, pub)
        t = sm3.sm3_kdf(xy.encode(), len(msg) // 2)
        if int(t, 16):
            break
    c2 = ('%0' + str(len(msg)) + 'x') % (int(msg, 16) ^ int(t, 16))
    c3 = sm3.sm3_hash(list(bytes.fromhex(xy[:64] + msg + xy[64:128])))
    return base64.b64encode(bytes.fromhex(c1 + c3 + c2)).decode()


# ---------- 登录页解析 ----------
def _json_var(html: str, name: str):
    m = re.search(r'var ' + name + r' = (.*?);\s*\n', html)
    if not m or m.group(1).strip() == 'null':
        return None
    try:
        return json.loads(m.group(1))
    except ValueError:
        return None


def parse_login_page(html: str) -> dict:
    flow = re.search(r'name="flowId" value="([^"]*)"', html)
    sso = _json_var(html, 'ssoConfig') or {}
    page = re.search(r'var pageName = "([^"]*)"', html)
    return {'flow_id': flow.group(1) if flow else '', 'public_key': ((sso.get('sm2') or {}).get('publicKey') or ''),
            'sm2': bool((sso.get('sm2') or {}).get('enabled')), 'error': _json_var(html, 'error') or {},
            'page': page.group(1) if page else ''}


def _cookies(jar: httpx.Cookies) -> list[dict]:
    return [{'name': c.name, 'value': c.value, 'domain': c.domain, 'path': c.path} for c in jar.jar]


def _client(cookies: list[dict] | None = None) -> httpx.AsyncClient:
    client = httpx.AsyncClient(timeout=20, headers={'User-Agent': UA, 'Accept-Language': 'zh-CN,zh;q=0.9'},
                               transport=_transport, trust_env=False)
    for c in cookies or []:
        client.cookies.set(c['name'], c['value'], domain=c['domain'], path=c['path'])
    return client


def _school(url: str, allow: tuple[str, ...] = ()) -> bool:
    host = urlparse(url).hostname or ''
    return any(host == d or host.endswith('.' + d) for d in ('muc.edu.cn', *allow))


async def follow(client: httpx.AsyncClient, method: str, url: str, data: dict | None = None, headers: dict | None = None,
                 hops: int = 12, allow: tuple[str, ...] = (), stop=None) -> httpx.Response:
    """手动跟随跳转，只允许学校域名（和 allow 里显式放行的域名）。stop(下一跳地址) 为真时停在这一跳，不再跟随。"""
    for _ in range(hops):
        if not _school(url, allow):
            raise CampusError('学校系统把请求跳到了未放行的地址，已停止')
        try:
            r = await client.request(method, url, data=data, headers=headers, follow_redirects=False)
        except (httpx.ConnectTimeout, httpx.ConnectError):  # 偶发的连接超时（实测缴费平台偶尔出现）：重试一次
            await asyncio.sleep(1)
            r = await client.request(method, url, data=data, headers=headers, follow_redirects=False)
        loc = r.headers.get('location')
        if r.status_code in (301, 302, 303, 307, 308) and loc:
            if stop and stop(urljoin(str(r.url), loc)):
                return r
            url = urljoin(str(r.url), loc)
            if r.status_code in (301, 302, 303):
                method, data = 'GET', None
            continue
        return r
    raise CampusError('学校系统跳转次数过多')


def _at_login(r: httpx.Response) -> bool:
    return urlparse(str(r.url)).hostname == 'ca.muc.edu.cn' and '/login' in urlparse(str(r.url)).path


async def _captcha(client: httpx.AsyncClient, scene: str) -> tuple[str, str]:
    r = await client.post(f'{CAS}/api/captcha/getCaptcha', params={'rnd': str(time.time())}, content=scene or '',
                          headers={'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
                                   'X-Requested-With': 'XMLHttpRequest'})
    data = (r.json() or {}).get('data') if r.headers.get('content-type', '').startswith('application/json') else None
    if not data:
        raise CampusError('学校要求输入验证码，但验证码图片取不到，请稍后再试')
    return data['captchaId'], 'data:image/jpeg;base64,' + data['captchaImg']


async def _owner(client: httpx.AsyncClient) -> dict:
    """登录后从信息门户读本人姓名、学院（只取这两项）。"""
    try:
        r = await client.post('https://my.muc.edu.cn/comsys-owner-portlet-web/getOwner', data={'portletInstanceId': 0},
                              headers={'X-Requested-With': 'XMLHttpRequest'})
        d = (r.json() or {}).get('data') or {}
        return {'name': str(d.get('name') or '')[:20], 'college': str(d.get('departmentName') or '')[:40],
                'id': str(d.get('workId') or d.get('account') or '')}
    except (httpx.HTTPError, ValueError):
        return {'name': '', 'college': '', 'id': ''}


def _drop_expired_pending() -> None:
    for k in [k for k, v in _pending.items() if v['expires'] < time.time()]:
        _pending.pop(k, None)


async def login(student_id: str, password: str, captcha: str = '', pending: str = '') -> dict:
    """统一认证登录。成功返回 {owner, cookies}；需要验证码时抛 NeedCaptcha；其余失败抛 CampusError。"""
    _drop_expired_pending()
    state = _pending.pop(pending, None) if pending else None
    if state and state['student_id'] != student_id:
        state = None
    client = _client(state['cookies'] if state else None)
    try:
        if state:
            page = state['page']
        else:
            r = await follow(client, 'GET', f'{CAS}/zfca/login?service={quote(PORTAL_SSO, safe="")}')
            page = parse_login_page(r.text)
        if not page['flow_id'] or not page['public_key']:
            raise CampusError('统一认证登录页结构变了，暂时无法登录')
        form = {'username': student_id, 'password': sm2_encrypt(password, page['public_key']) if page['sm2'] else password,
                'loginType': 'username_password', 'flowId': page['flow_id'], 'captcha': '', 'delegator': '',
                'tokenCode': '', 'continue': '', 'asserts': '', 'pageFrom': page['page'] or 'login', 'submit': '登录'}
        if state and state.get('captcha_id'):
            form['captcha'] = json.dumps({'captchaId': state['captcha_id'], 'captchaValue': captcha.strip()})
        r = await follow(client, 'POST', f'{CAS}/zfca/login', data=form)
        if not _at_login(r):  # 已经跳回信息门户：登录成功
            owner = await _owner(client)
            if owner['id'] and owner['id'] != student_id:
                log.info('门户返回的学号与登录学号不一致')
            return {'owner': owner, 'cookies': _cookies(client.cookies)}
        page = parse_login_page(r.text)
        err = page['error'] or {}
        code = int(err.get('code') or 0)
        data = err.get('data') if isinstance(err.get('data'), dict) else {}
        if code in (41100, 41102) or (code == 40700 and data.get('captchaType')):
            if data.get('captchaType') not in (None, 'penggle.image'):
                raise CampusError('学校这次要求滑块验证，平台无法代办。请先在学校门户网页登录一次，过几分钟再来', code)
            captcha_id, image = await _captcha(client, (data.get('captchaProvider') or {}).get('scene', ''))
            token = secrets.token_urlsafe(16)
            _pending[token] = {'student_id': student_id, 'cookies': _cookies(client.cookies), 'page': page,
                               'captcha_id': captcha_id, 'expires': time.time() + PENDING_SECONDS}
            raise NeedCaptcha('验证码不正确，请重新输入' if code == 40700 else '学校要求输入验证码', image, token)
        if code == 40701:
            raise CampusError('学校要求这次登录做二次验证（短信或扫码），平台暂不支持。请先在学校门户网页登录并信任设备后再试', code)
        raise CampusError(MESSAGES.get(code) or str(err.get('msg') or '登录没有成功，请稍后再试'), code)
    except httpx.HTTPError as exc:
        raise CampusError(f'连不上学校统一认证（{exc.__class__.__name__}）')
    finally:
        await client.aclose()


class Session:
    """用保存的统一认证会话访问学校系统：

        async with campus.Session(user_id) as s:
            r = await s.sso('https://move.muc.edu.cn/srun/wap/srun/index')
    """

    def __init__(self, user_id: str):
        self.user_id = user_id
        self.client: httpx.AsyncClient | None = None
        self.expired = False

    async def __aenter__(self) -> 'Session':
        with db.connect() as c:
            r = c.execute('SELECT cookies, status FROM campus_accounts WHERE user_id=?', (self.user_id,)).fetchone()
        if not r:
            raise CampusError('还没有绑定校园账号')
        if r['status'] != 'ok':
            raise SessionExpired('校园账号登录已过期，请重新登录一次')
        self.client = _client(_open(r['cookies']))
        return self

    async def sso(self, url: str, method: str = 'GET', data: dict | None = None, headers: dict | None = None,
                  allow: tuple[str, ...] = (), stop=None) -> httpx.Response:
        try:
            r = await follow(self.client, method, url, data=data, headers=headers, allow=allow, stop=stop)
        except httpx.HTTPError as exc:
            raise CampusError(f'连不上学校系统（{exc.__class__.__name__}）')
        if _at_login(r):
            self.expired = True
            raise SessionExpired('校园账号登录已过期，请重新登录一次')
        return r

    async def __aexit__(self, exc_type, exc, tb):
        if self.client:
            if self.expired:
                _mark(self.user_id, 'expired', '统一认证会话已过期', cookies=[])
            elif exc_type is None:
                _mark(self.user_id, 'ok', '', cookies=_cookies(self.client.cookies))
            await self.client.aclose()
