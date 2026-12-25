"""民大智学舱 · 平台内核入口。

    python -m server.main            # 默认 http://127.0.0.1:8780

按 STUDYPOD_MODULES 装配模块；每个模块都是 server/modules/<id> 下的一个包，导出 create() -> Module。
"""
from __future__ import annotations

import importlib
import logging
import mimetypes
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .kernel import admin, auth, campus, db
from .kernel.bus import EventBus
from .kernel.config import PLATFORM_NAME, ROOT, Settings
from .kernel.llm import LLM
from .kernel.module import Kernel

log = logging.getLogger('studypod')
# Windows 会从注册表读扩展名类型，有的电脑上 .js 被登记成 text/plain，浏览器会拒绝执行模块脚本、页面空白，这里固定下来
for _ext in ('.js', '.mjs'):
    mimetypes.add_type('text/javascript', _ext)
PUBLIC_API = {'/api/auth/session', '/api/auth/login', '/api/auth/register', '/api/auth/campus', '/api/platform'}


class MethodOverride:
    """微信小程序的 wx.request 不支持 PATCH：用 POST + X-HTTP-Method-Override: PATCH 代替（只认 PATCH，CSRF 校验照常）。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http' and scope['method'] == 'POST' and \
                dict(scope.get('headers') or []).get(b'x-http-method-override', b'').upper() == b'PATCH':
            scope = dict(scope, method='PATCH')
        await self.app(scope, receive, send)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    db.configure(settings.db_path)
    auth.init()
    campus.init(settings.data_dir)
    auth.secure_cookie = settings.public_origin.startswith('https://')
    kernel = Kernel(settings, EventBus(), LLM(settings.llm_base_url, settings.llm_api_key, settings.llm_model))
    admin.init(kernel)  # 管理员在后台改过的大模型配置优先于 .env
    for name in settings.modules:
        kernel.register(importlib.import_module(f'server.modules.{name}').create())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        for m in kernel.ordered():
            if m.startup:
                await m.startup(kernel)
        yield
        for m in reversed(kernel.ordered()):
            if m.shutdown:
                await m.shutdown()

    app = FastAPI(title=PLATFORM_NAME, lifespan=lifespan, docs_url='/api/docs', openapi_url='/api/openapi.json')
    app.state.kernel = kernel
    app.include_router(auth.router)
    app.include_router(admin.router)
    for m in kernel.ordered():
        if m.router:
            app.include_router(m.router)
        if m.on_app:
            m.on_app(app)

    @app.middleware('http')
    async def guard(request: Request, call_next):
        path = request.url.path
        if path.startswith('/api') and not path.startswith(('/api/docs', '/api/openapi')):
            origin = request.headers.get('origin')
            if origin and origin.rstrip('/') not in settings.allowed_origins:
                return JSONResponse({'detail': '来源不被允许'}, 403)
            user = auth.identity(request)
            request.state.user = user
            if not user and path not in PUBLIC_API:
                return JSONResponse({'detail': '请先登录'}, 401)
            if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
                expected = user['csrf'] if user else auth.public_token
                if request.headers.get(auth.TOKEN_HEADER) != expected:
                    return JSONResponse({'detail': '页面已过期，请刷新后重试'}, 403)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'same-origin'
        if path.startswith('/api'):
            response.headers.setdefault('Cache-Control', 'no-store')
        return response

    app.add_middleware(MethodOverride)

    @app.exception_handler(ValueError)
    async def value_error(request: Request, exc: ValueError):
        return JSONResponse({'detail': str(exc)}, 400)

    @app.get('/api/platform')
    async def platform():
        return {'name': PLATFORM_NAME, 'modules': [m.manifest() for m in kernel.ordered()], 'llm': kernel.llm.describe(),
                'notice': '非官方学生项目，信息以学校各部门官网为准'}

    dist = ROOT / 'web' / 'dist'
    if dist.exists():
        app.mount('/assets', StaticFiles(directory=dist / 'assets'), name='assets')

        @app.get('/{path:path}', include_in_schema=False)
        async def spa(path: str):
            target = (dist / path).resolve()
            if path and target.is_file() and dist.resolve() in target.parents:
                return FileResponse(target)
            # 入口页不缓存：重新构建后浏览器才会拿到新的分块文件名（带哈希的 /assets 可以长期缓存）
            return FileResponse(dist / 'index.html', headers={'Cache-Control': 'no-cache'})
    return app


def main():
    import uvicorn
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(name)s %(levelname)s %(message)s')
    s = Settings()
    uvicorn.run(create_app(s), host=s.host, port=s.port)


if __name__ == '__main__':
    main()
