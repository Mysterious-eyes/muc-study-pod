"""本地一键启动：装依赖 → 初始化本地账号和示例数据 → 启动服务 → 打开浏览器。

    python start.py              # 网页版 http://127.0.0.1:8780，微信开发者工具也连这个地址
    python start.py --lan        # 同时监听局域网，手机真机预览小程序时用
    python start.py --no-browser # 不自动打开浏览器

第一次运行会在项目目录下新建 .venv 并安装依赖，需要联网；之后再启动不用联网。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / '.venv'
PY = VENV / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
MIRROR = 'https://pypi.tuna.tsinghua.edu.cn/simple'


def ensure_dependencies() -> None:
    files = [ROOT / 'requirements.txt', ROOT / 'papernest' / 'requirements.txt']
    want = hashlib.sha256(b''.join(f.read_bytes() for f in files)).hexdigest()
    mark = VENV / '.studypod-ready'
    if PY.exists() and mark.exists() and mark.read_text() == want:
        return
    if not PY.exists():
        print('[1/3] 创建虚拟环境 .venv …', flush=True)
        subprocess.check_call([sys.executable, '-m', 'venv', str(VENV)])
    print('[1/3] 安装依赖（只有第一次需要，约 1–3 分钟）…', flush=True)
    base = [str(PY), '-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', str(files[0])]
    if subprocess.call(base) != 0:
        print('      默认源安装失败，改用清华镜像重试 …', flush=True)
        subprocess.check_call(base + ['-i', MIRROR])
    mark.write_text(want)


def lan_addresses() -> list[str]:
    try:
        found = {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        found = set()
    return sorted(a for a in found if not a.startswith('127.'))


def open_when_ready(url: str, browser: bool) -> None:
    for _ in range(120):
        try:
            urllib.request.urlopen(url + '/api/platform', timeout=1).read()
            break
        except OSError:
            time.sleep(0.5)
    else:
        return
    print(f'\n启动完成：{url}\n  本地账号见《运行说明》：teacher（管理员）、student（普通同学）\n  停止服务：在本窗口按 Ctrl+C\n', flush=True)
    if browser:
        webbrowser.open(url)


def main() -> None:
    if sys.version_info < (3, 10):
        sys.exit(f'需要 Python 3.10 或更高版本，当前是 {sys.version.split()[0]}')
    ap = argparse.ArgumentParser(description='民大智学舱本地一键启动')
    ap.add_argument('--port', type=int, default=int(os.environ.get('STUDYPOD_PORT', '8780')))
    ap.add_argument('--lan', action='store_true', help='监听 0.0.0.0，供手机真机预览小程序')
    ap.add_argument('--no-browser', action='store_true')
    args = ap.parse_args()

    ensure_dependencies()
    env = dict(os.environ, PYTHONUTF8='1', STUDYPOD_PORT=str(args.port))
    if args.lan:
        env['STUDYPOD_HOST'] = '0.0.0.0'
    print('[2/3] 初始化本地账号和示例数据 …', flush=True)
    subprocess.check_call([str(PY), str(ROOT / 'scripts' / 'init_local.py')], cwd=ROOT, env=env)
    print('[3/3] 启动服务 …', flush=True)
    if args.lan:
        for a in lan_addresses():
            print(f'      手机上的小程序把服务器地址填成 http://{a}:{args.port}', flush=True)
    threading.Thread(target=open_when_ready, args=(f'http://127.0.0.1:{args.port}', not args.no_browser), daemon=True).start()
    try:
        sys.exit(subprocess.call([str(PY), '-m', 'server.main'], cwd=ROOT, env=env))
    except KeyboardInterrupt:
        print('已停止')


if __name__ == '__main__':
    main()
