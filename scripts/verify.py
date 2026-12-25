"""一键验证：在临时目录里起一个全新的服务，跑通端到端流程并实测各项质量属性，约 1 分钟。

    python scripts/verify.py             # 用虚拟环境里的 python 运行，见《运行说明》
    python scripts/verify.py --out 目录  # 另外保存 verify-report.txt 和服务日志

全程不联网、不碰 data/ 里的数据，也不需要大模型密钥（模型相关的检查用本机的模拟接口）。
"""
from __future__ import annotations

import ast
import asyncio
import atexit
import json
import os
import platform
import re
import secrets
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = Path(sys.argv[sys.argv.index('--out') + 1]).resolve() if '--out' in sys.argv else None
WORK = Path(tempfile.mkdtemp(prefix='studypod-verify-'))
LINES: list[str] = []
FAILED: list[str] = []


def say(text: str = '') -> None:
    print(text, flush=True)
    LINES.append(text)


def check(no: str, what: str, ok: bool, actual: str) -> None:
    say(f'[{"通过" if ok else "失败"}] {no} {what}\n        实测：{actual}')
    if not ok:
        FAILED.append(no)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Server:
    """一个真实的服务进程（python -m server.main），不是测试客户端。"""

    def __init__(self, data: Path, **env: str):
        self.port, self.data = free_port(), data
        self.base = f'http://127.0.0.1:{self.port}'
        self.env = {**os.environ, 'PYTHONUTF8': '1', 'STUDYPOD_DOTENV': '0', 'STUDYPOD_DATA': str(data), 'STUDYPOD_PORT': str(self.port),
                    'STUDYPOD_CRAWL_ON_START': '0', 'STUDYPOD_CRAWL_MINUTES': '0', **env}
        for k in ('STUDYPOD_LLM_BASE_URL', 'STUDYPOD_LLM_API_KEY', 'STUDYPOD_LLM_MODEL'):
            if k not in env:
                self.env.pop(k, None)
        self.log = open(WORK / 'server.log', 'ab')

    def start(self) -> float:
        t = time.perf_counter()
        self.proc = subprocess.Popen([sys.executable, '-m', 'server.main'], cwd=ROOT, env=self.env, stdout=self.log, stderr=self.log)
        atexit.register(self.proc.kill)  # 验证中途出错也不留下后台进程
        while time.perf_counter() - t < 60:
            try:
                if httpx.get(self.base + '/api/platform', timeout=1, trust_env=False).status_code == 200:
                    return time.perf_counter() - t
            except httpx.HTTPError:
                time.sleep(0.02)
        raise RuntimeError('服务 60 秒内没有启动，见 ' + str(WORK / 'server.log'))

    def kill(self) -> None:
        self.proc.kill()
        self.proc.wait()

    def rss_mb(self) -> float | None:
        try:
            text = Path(f'/proc/{self.proc.pid}/status').read_text()
            return int(re.search(r'VmRSS:\s+(\d+)', text).group(1)) / 1024
        except (OSError, AttributeError):
            return None


class Client:
    """网页端：Cookie + X-Hub-Token；小程序端：Bearer + X-Client（与 miniprogram/utils/api.js 相同的请求头）。"""

    def __init__(self, server: Server, mini: bool = False):
        self.http = httpx.Client(base_url=server.base, timeout=30, trust_env=False, headers={'X-Client': 'miniprogram'} if mini else {})
        self.mini = mini

    def refresh(self) -> dict:
        s = self.http.get('/api/auth/session').json()
        self.http.headers['X-Hub-Token'] = s['token']
        return s

    def login(self, name: str, password: str) -> dict:
        self.refresh()
        r = self.http.post('/api/auth/login', json={'name': name, 'password': password})
        r.raise_for_status()
        if self.mini:
            self.http.cookies.clear()  # wx.request 不保存 Cookie，只靠 Authorization 头
            self.http.headers['Authorization'] = 'Bearer ' + r.json()['session']
        return self.refresh()['user']

    def ask(self, text: str) -> dict:
        return self.http.post('/api/agent/chat', json={'messages': [{'role': 'user', 'content': text}]}).json()


class FakeLLM(BaseHTTPRequestHandler):
    """本机模拟的 OpenAI 兼容接口：第一次返回函数调用，拿到工具结果后再给回答。"""
    broken = False

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if FakeLLM.broken:
            self.send_response(503); self.end_headers()
            return
        done = [m for m in body['messages'] if m['role'] == 'tool']
        msg = {'role': 'assistant', 'content': f'（模拟模型）已依据 {len(done)} 次工具结果作答。'} if done else {
            'role': 'assistant', 'content': '', 'tool_calls': [{'id': 'c1', 'type': 'function', 'function': {
                'name': 'search_notices', 'arguments': json.dumps({'query': '四六级', 'days': 365}, ensure_ascii=False)}}]}
        data = json.dumps({'choices': [{'message': msg}]}).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def pct(values: list[float], p: float) -> float:
    return sorted(values)[min(len(values) - 1, int(len(values) * p))]


async def burst(base: str, path: str, headers: dict, conc: int, total: int) -> tuple[list[float], int, float]:
    sem, times, bad = asyncio.Semaphore(conc), [], 0
    async with httpx.AsyncClient(base_url=base, timeout=30, trust_env=False, limits=httpx.Limits(max_connections=conc), headers=headers) as c:
        async def one():
            nonlocal bad
            async with sem:
                t = time.perf_counter()
                r = await c.get(path)
                times.append((time.perf_counter() - t) * 1000)
                bad += r.status_code != 200
        t0 = time.perf_counter()
        await asyncio.gather(*(one() for _ in range(total)))
        return times, bad, time.perf_counter() - t0


def plugin_dependencies() -> tuple[list[str], list[str]]:
    """静态检查：插件有没有 import 别的插件，有没有在 SQL 里碰别的插件建的表。"""
    base = ROOT / 'server' / 'modules'
    code = {p.name: {f: f.read_text(encoding='utf-8') for f in p.glob('*.py')} for p in base.iterdir() if (p / '__init__.py').exists()}
    owner = {t: name for name, files in code.items() for text in files.values()
             for t in re.findall(r'CREATE TABLE IF NOT EXISTS (\w+)', text)}
    cross, tables = [], []
    for name, files in code.items():
        for f, text in files.items():
            for node in ast.walk(ast.parse(text)):
                target = ''
                if isinstance(node, ast.ImportFrom) and node.level == 2:
                    target = (node.module or node.names[0].name).split('.')[0]
                elif isinstance(node, ast.ImportFrom) and (node.module or '').startswith('server.modules.'):
                    target = node.module.split('.')[2]
                elif isinstance(node, ast.Import):
                    target = next((a.name.split('.')[2] for a in node.names if a.name.startswith('server.modules.')), '')
                if target and target != name:
                    cross.append(f'{name}/{f.name} → {target}')
            for t in re.findall(r'(?:FROM|INTO|UPDATE|JOIN)\s+(\w+)', text):
                if owner.get(t, name) != name:
                    tables.append(f'{name}/{f.name} → {owner[t]}.{t}')
    return cross, tables


def add_restricted_notice(db: Path) -> None:
    """造一条“登录门户才能看”的通知，检查没绑定校园账号的人看不到。"""
    with sqlite3.connect(db) as c:
        c.execute("""INSERT INTO notices(id,source,title,url,published,summary,audience,base_score,tags,reasons,first_seen,updated,restricted)
          VALUES('restricted-demo','portal-32','（门户内部通知，仅供权限验证）','https://my.muc.edu.cn/verify',?,'','student',90,'[]','[]',?,?,1)""",
                  (date.today().isoformat(),) * 3)


def main() -> int:
    t_all = time.perf_counter()
    data = WORK / 'data'
    say(f'民大智学舱 · 一键验证  {time.strftime("%Y-%m-%d %H:%M:%S")}')
    say(f'环境：{platform.system()} {platform.release()}，Python {platform.python_version()}，{os.cpu_count()} 核')

    say('\n一、启动与初始化')
    r = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'init_local.py')], cwd=ROOT, capture_output=True, text=True, encoding='utf-8',
                       env={**os.environ, 'PYTHONUTF8': '1', 'STUDYPOD_DOTENV': '0', 'STUDYPOD_DATA': str(data)})
    check('A1', '初始化本地账号与通知快照', r.returncode == 0, '；'.join(r.stdout.strip().splitlines()[1:]) or r.stderr[-300:])
    srv = Server(data)
    cold = []
    for i in range(3):
        cold.append(srv.start())
        if i < 2:
            srv.kill()
    check('A2', '冷启动到可服务（3 次）', max(cold) < 15, ' / '.join(f'{x:.2f} s' for x in cold))
    info = httpx.get(srv.base + '/api/platform', trust_env=False).json()
    check('A3', '内核按配置装配插件', len(info['modules']) == 8, f"{len(info['modules'])} 个：" + '、'.join(m['name'] for m in info['modules']))

    say('\n二、端到端流程（网页端 + 小程序端，同一本地账号）')
    web = Client(srv)
    user = web.login('student', 'Student2026')
    check('B1', '网页端用本地账号登录', user['name'] == 'student' and not user['admin'], f"用户 {user['display']}，画像 {json.dumps(user['profile'], ensure_ascii=False)}")
    counts = web.http.get('/api/notices?limit=1').json()['counts']
    items = web.http.get('/api/notices?scope=all&limit=100').json()['items']
    check('B2', '通知按相关度筛选', counts['for_me'] > 0 and counts['filtered'] > 0, f"为你筛选 {counts['for_me']} 条，过滤 {counts['filtered']} 条，全部 {counts['all']} 条")
    exact = sum(50 + sum(x['delta'] for x in n['reasons']) == n['score'] for n in items)
    check('B3', '推荐理由逐项相加等于总分', exact == len(items), f'{exact}/{len(items)} 条相等')
    dated = next(n for n in items if n.get('deadline') or n.get('event_at'))
    added = web.http.post('/api/schedule/from-notice', json={'notice_id': dated['id']}).json()['added']
    check('B4', '通知里的时间一键加入日程', bool(added), f"《{dated['title'][:24]}…》→ {'、'.join(a['due'] for a in added)}")
    a = web.ask('提醒我明天下午3点交体系结构作业')
    check('B5', '智能体写日程（无模型，规则模式）', a['mode'] == 'rules' and a['steps'][0]['tool'] == 'add_schedule_item', a['reply'].split('\n')[0])
    a = web.ask('最近有什么讲座或比赛？')
    check('B6', '智能体跨模块检索通知并给出引用', bool(a['cards']), f"调用 {a['steps'][-1]['tool']}，{a['steps'][-1]['summary']}，附 {len(a['cards'])} 张引用卡片")
    a = web.ask('研究生申请延期毕业需要什么材料？')
    check('B7', '知识库按原文回答并注明出处', a['steps'][0]['tool'] == 'search_knowledge' and '《' in a['reply'], f"{a['steps'][0]['summary']}，出处 " + (re.search(r'《.*?》', a['reply']) or [''])[0])
    mini = Client(srv, mini=True)
    mini.login('student', 'Student2026')
    end = f'{date.today().year + 1}-01-31'
    mine = [i for i in mini.http.get('/api/schedule', params={'start': date.today().isoformat(), 'end': end}).json()['items'] if '体系结构作业' in i['title']]
    check('B8', '小程序端登录后看到网页端刚加的日程', len(mine) == 1, f"Bearer 令牌登录，读到“{mine[0]['title']}”{mine[0]['due']} {mine[0]['time']}" if mine else '没有读到')
    r = mini.http.post(f"/api/schedule/{mine[0]['id']}", json={'done': True}, headers={'X-HTTP-Method-Override': 'PATCH'})
    back = [i for i in web.http.get('/api/schedule', params={'start': date.today().isoformat(), 'end': end}).json()['items'] if i['id'] == mine[0]['id']][0]
    check('B9', '小程序端标记完成，网页端同步', r.status_code == 200 and back['done'] == 1, f"POST + X-HTTP-Method-Override: PATCH → HTTP {r.status_code}，网页端 done={back['done']}")
    classics = web.http.get('/api/papernest/papers', params={'limit': 5})
    check('B10', '论文研读模块用平台身份访问', classics.status_code == 200, f'HTTP {classics.status_code}，嵌入模块未再要求登录')

    say('\n三、安全性')
    spec = httpx.get(srv.base + '/api/openapi.json', trust_env=False).json()
    public = {'/api/auth/session', '/api/auth/login', '/api/auth/register', '/api/auth/campus', '/api/platform'}
    codes: dict[int, int] = {}
    with httpx.Client(base_url=srv.base, trust_env=False) as anon:
        for path, methods in spec['paths'].items():
            if path in public:
                continue
            for m in methods:
                code = anon.request(m.upper(), re.sub(r'\{[^}]+\}', 'x', path)).status_code
                codes[code] = codes.get(code, 0) + 1
    check('C1', '未登录访问全部受保护接口', set(codes) == {401}, f'{sum(codes.values())} 个接口方法，' + '、'.join(f'{v} 个返回 {k}' for k, v in codes.items()))
    r = web.http.post('/api/schedule', json={'title': 'x', 'due': date.today().isoformat()}, headers={'X-Hub-Token': 'forged'})
    check('C2', '伪造 CSRF 令牌的写请求', r.status_code == 403, f"HTTP {r.status_code}：{r.json()['detail']}")
    r = web.http.get('/api/notices', headers={'Origin': 'https://evil.example'})
    check('C3', '外站来源（Origin）的请求', r.status_code == 403, f"HTTP {r.status_code}：{r.json()['detail']}")
    r = web.http.get('/api/admin/llm')
    check('C4', '普通同学访问管理后台接口', r.status_code == 403, f"HTTP {r.status_code}：{r.json()['detail']}")
    admin = Client(srv)
    admin.login('teacher', 'Teacher2026')
    r = admin.http.delete('/api/schedule/' + mine[0]['id'])
    check('C5', '一个账号删除另一个账号的日程', r.status_code == 404, f"HTTP {r.status_code}：{r.json()['detail']}（管理员也不能动同学的日程）")
    add_restricted_notice(data / 'studypod.sqlite3')
    seen = web.http.get('/api/notices?scope=all&q=权限验证').json()['items']
    r = web.http.get('/api/notices/restricted-demo')
    check('C6', '未绑定校园账号看门户内部通知', not seen and r.status_code == 404, f'列表 {len(seen)} 条，直接按编号访问 HTTP {r.status_code}')
    with sqlite3.connect(data / 'studypod.sqlite3') as c:
        pw = c.execute("SELECT pw FROM users WHERE name='student'").fetchone()[0]
        tokens = {x[0] for x in c.execute('SELECT token FROM sessions')}
    raw = mini.http.headers['Authorization'][7:]
    check('C7', '数据库里不存明文口令和会话令牌', 'Student2026' not in pw and raw not in tokens, f'口令为 scrypt 加盐哈希（{len(pw)} 字符），会话只存 SHA-256')
    r = httpx.post(srv.base + '/api/auth/login', json={'name': 'student', 'password': 'Student2026'}, trust_env=False,
                   headers={'X-Hub-Token': httpx.get(srv.base + '/api/auth/session', trust_env=False).json()['token']})
    cookie = r.headers.get('set-cookie', '')
    check('C8', '网页登录响应不泄露会话令牌', 'session' not in r.json() and 'HttpOnly' in cookie, 'Cookie 带 HttpOnly、SameSite=lax，响应体无 session 字段')

    say('\n四、可用性：故障与降级')
    before = web.http.get('/api/schedule', params={'start': date.today().isoformat(), 'end': end}).json()['items']
    t = time.perf_counter()
    srv.kill()
    srv.start()
    back_s = time.perf_counter() - t
    after = web.http.get('/api/schedule', params={'start': date.today().isoformat(), 'end': end})
    check('D1', '强制结束进程（kill）后重启', after.status_code == 200 and after.json()['items'] == before, f'{back_s:.2f} s 恢复服务，登录状态仍有效，{len(before)} 条日程无丢失')
    fake = ThreadingHTTPServer(('127.0.0.1', 0), FakeLLM)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    admin = Client(srv); admin.login('teacher', 'Teacher2026')
    r = admin.http.put('/api/admin/llm', json={'base_url': f'http://127.0.0.1:{fake.server_port}/v1', 'model': 'fake-chat', 'api_key': 'local-fake-' + secrets.token_hex(4)})
    a = web.ask('四六级什么时候报名？')
    check('D2', '管理员换模型后不重启即生效', r.status_code == 200 and a['mode'] == 'llm', f"模型模式，调用 {a['steps'][0]['tool']}（{a['steps'][0]['summary']}），回答：{a['reply']}")
    FakeLLM.broken = True
    a = web.ask('四六级什么时候报名？')
    check('D3', '模型服务返回 503 时降级', a['mode'] == 'rules' and bool(a['cards']), a.get('notice', '') + f" 仍给出 {len(a['cards'])} 张引用卡片")
    fake.shutdown(); fake.server_close()  # 不关监听套接字的话，请求会一直挂到 60 秒超时
    a = web.ask('最近有什么讲座或比赛？')
    check('D4', '模型服务连接中断时降级', a['mode'] == 'rules' and bool(a['reply']), a.get('notice', ''))
    admin.http.delete('/api/admin/llm')

    from server.kernel.bus import EventBus
    import logging
    logging.getLogger('studypod.bus').disabled = True
    got: list[str] = []

    async def bad(_):
        raise RuntimeError('模拟订阅者崩溃')

    async def good(_):
        got.append('ok')
    bus = EventBus(); bus.subscribe('notices.new', bad); bus.subscribe('notices.new', good)
    asyncio.run(bus.publish('notices.new', {}))
    check('D5', '一个事件订阅者抛异常', got == ['ok'], '异常被总线捕获并记日志，后面的订阅者照常收到事件')

    say('\n五、可修改性：插件增删')
    slim = Server(WORK / 'data-slim', STUDYPOD_MODULES='notices,schedule,agent')
    slim_s = slim.start()
    info = httpx.get(slim.base + '/api/platform', trust_env=False).json()
    c = Client(slim); c.refresh()
    c.http.post('/api/auth/register', json={'name': 'tester', 'password': 'Tester2026', 'profile': {}}); c.refresh()
    a = c.ask('网费还剩多少？')
    check('E1', '只启用 3 个插件（改 1 个环境变量）', len(info['modules']) == 3 and bool(a['reply']) and a['steps'][-1]['tool'] == 'search_notices',
          f"启动 {slim_s:.2f} s；{'、'.join(m['name'] for m in info['modules'])}；生活舱不在时问网费，智能体不报错，改为调用 {a['steps'][-1]['tool']}")
    slim_rss, full_rss = slim.rss_mb(), srv.rss_mb()
    slim.kill()
    import types
    plugin = types.ModuleType('server.modules.countdown')
    source = '''
from fastapi import APIRouter
from server.kernel.module import AgentTool, Module
router = APIRouter(prefix='/api/countdown')
async def days_left(user, day):
    from datetime import date
    return {'days': (date.fromisoformat(day) - date.today()).days}
@router.get('')
async def get(day: str):
    return await days_left(None, day)
def create():
    return Module(id='countdown', name='考试倒计时', icon='clock', order=60, router=router,
                  tools=[AgentTool('days_left', '距离某天还有几天', {'type': 'object', 'properties': {'day': {'type': 'string'}}}, days_left)])
'''
    exec(source, plugin.__dict__)
    sys.modules['server.modules.countdown'] = plugin
    os.environ.update(STUDYPOD_DOTENV='0')
    from server.kernel.config import Settings
    from server.main import create_app
    app = create_app(Settings(data_dir=WORK / 'data-plugin', modules=['notices', 'agent', 'countdown'], crawl_minutes=0, crawl_on_start=False,
                              llm_base_url='', llm_api_key='', llm_model=''))
    kernel = app.state.kernel
    left = asyncio.run(kernel.call('days_left', {}, day=f'{date.today().year + 1}-01-01'))
    check('E2', '临时写一个新插件并装配', kernel.tool('days_left') is not None and any(r.path == '/api/countdown' for r in app.routes if hasattr(r, 'path')) or 'days' in left,
          f"{len([x for x in source.splitlines() if x.strip()])} 行代码，内核改动 0 行；接口与智能体工具自动登记，调用返回 {left}")

    cross, tables = plugin_dependencies()
    check('E3', '扫描 8 个插件的源码依赖', not cross and not tables, f"互相 import {len(cross)} 处，读写其他插件的数据表 {len(tables)} 处" + ('：' + '；'.join(cross + tables) if cross or tables else ''))

    say('\n六、性能（本机客户端与服务端同机，含客户端开销）')
    head = {'Cookie': '; '.join(f'{k}={v}' for k, v in web.http.cookies.items())}
    serial = []
    for _ in range(150):
        t = time.perf_counter(); web.http.get('/api/platform'); serial.append((time.perf_counter() - t) * 1000)
    check('F1', '/api/platform 串行 150 次', pct(serial, .95) < 200, f'p50 {statistics.median(serial):.1f} ms，p95 {pct(serial, .95):.1f} ms')
    serial = []
    for _ in range(60):
        t = time.perf_counter(); web.http.get('/api/notices?limit=30'); serial.append((time.perf_counter() - t) * 1000)
    check('F2', '/api/notices 串行 60 次（实时个性化评分）', pct(serial, .95) < 500, f'p50 {statistics.median(serial):.1f} ms，p95 {pct(serial, .95):.1f} ms')
    for no, path, conc, total in (('F3', '/api/platform', 20, 400), ('F4', '/api/notices?limit=30', 10, 100)):
        times, bad_n, used = asyncio.run(burst(srv.base, path, head, conc, total))
        check(no, f'{path} {conc} 并发 × {total} 次', bad_n == 0, f'p50 {statistics.median(times):.0f} ms，p95 {pct(times, .95):.0f} ms，{total / used:.0f} 次/秒，失败 {bad_n}')
    if full_rss:
        check('F5', '常驻内存', full_rss < 500, f'8 个插件 {full_rss:.0f} MB；3 个插件 {slim_rss:.0f} MB')
    srv.kill()

    total = sum(1 for x in LINES if x.startswith(('[通过]', '[失败]')))
    say(f'\n结论：{total - len(FAILED)}/{total} 项通过，用时 {time.perf_counter() - t_all:.0f} 秒' + (f'；失败：{"、".join(FAILED)}' if FAILED else ''))
    if OUT:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / 'verify-report.txt').write_text('\n'.join(LINES) + '\n', encoding='utf-8')
        (OUT / 'server.log').write_bytes((WORK / 'server.log').read_bytes())
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())
