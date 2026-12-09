"""管理后台（内核部分）：整个平台共用的大模型接口。

只有管理员能用。配置存在平台数据库的 platform_settings 表里，API Key 用平台密钥（数据目录的 secret.key）加密；
后台没配过时沿用 .env 里的 STUDYPOD_LLM_*。保存后立即生效：更新 kernel.llm（各模块调用时都读它），
再在事件总线上发 platform.llm，嵌入的论文模块据此换掉手里的平台模型配置。不用重启。
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Request

from . import auth, campus, db
from .llm import LLM, LLMError

router = APIRouter(prefix='/api/admin')
_kernel = None
MODEL = re.compile(r'[\w.:/@+-]{1,120}')
BASE = re.compile(r'https?://[^\s/?#]+(/[^\s?#]*)?')


def init(kernel) -> None:
    """建表，并把管理员保存过的配置装进 kernel.llm（在各模块启动之前调用）。"""
    global _kernel
    _kernel = kernel
    with db.connect() as c:
        c.execute('CREATE TABLE IF NOT EXISTS platform_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL, updated TEXT)')
    stored = _stored()
    if stored:
        kernel.llm.configure(stored['base_url'], campus.open_text(stored.get('key', '')), stored['model'], 'admin')


def _stored() -> dict | None:
    with db.connect() as c:
        r = c.execute("SELECT value, updated FROM platform_settings WHERE key='llm'").fetchone()
    return {**json.loads(r['value']), 'updated': r['updated']} if r else None


def _env() -> tuple[str, str, str]:
    s = _kernel.settings
    return s.llm_base_url, s.llm_api_key, s.llm_model


def _hint(key: str) -> str:
    return '…' + key[-4:] if len(key) >= 12 else ('已填写' if key else '')


def _view() -> dict:
    llm, stored = _kernel.llm, _stored()
    base, key, model = _env()
    return {'base_url': llm.base_url, 'model': llm.model, 'has_key': bool(llm.api_key), 'key_hint': _hint(llm.api_key),
            'available': llm.available, 'source': llm.source, 'updated': stored['updated'] if stored else '',
            'env': {'configured': bool(base and key and model), 'model': model}}


def _clean(body: dict) -> tuple[str, str, str]:
    base = str(body.get('base_url') or '').strip().rstrip('/')
    model = str(body.get('model') or '').strip()
    key = str(body.get('api_key') or '').strip()
    if len(base) > 300 or not BASE.fullmatch(base):
        raise ValueError('接口地址要以 http:// 或 https:// 开头，例如 https://api.deepseek.com/v1')
    if not MODEL.fullmatch(model):
        raise ValueError('请填写模型名称，例如 deepseek-chat')
    if len(key) > 400 or re.search(r'\s', key):
        raise ValueError('API Key 的格式不对（不能有空格或换行）')
    if not key and base == _kernel.llm.base_url:
        key = _kernel.llm.api_key  # 没改地址时可以不重填密钥；换了地址必须重填，免得旧密钥发给别的服务商
    if not key:
        raise ValueError('请填写 API Key（换了接口地址需要重新填写）')
    return base, key, model


async def _apply(base: str, key: str, model: str, source: str) -> None:
    _kernel.llm.configure(base, key, model, source)
    await _kernel.bus.publish('platform.llm', {'available': _kernel.llm.available})


async def _body(request: Request) -> dict:
    raw = await request.body()
    return json.loads(raw) if raw else {}


@router.get('/llm')
async def llm_get(request: Request):
    auth.require_admin(request)
    return _view()


@router.put('/llm')
async def llm_put(request: Request):
    auth.require_admin(request)
    base, key, model = _clean(await _body(request))
    now = datetime.now(timezone.utc).isoformat(timespec='seconds')
    with db.connect() as c:
        c.execute('''INSERT INTO platform_settings(key, value, updated) VALUES('llm', ?, ?)
                     ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated''',
                  (json.dumps({'base_url': base, 'model': model, 'key': campus.seal_text(key)}), now))
    await _apply(base, key, model, 'admin')
    return _view()


@router.delete('/llm')
async def llm_reset(request: Request):
    """删掉后台的配置，回到 .env。"""
    auth.require_admin(request)
    with db.connect() as c:
        c.execute("DELETE FROM platform_settings WHERE key='llm'")
    await _apply(*_env(), 'env')
    return _view()


@router.post('/llm/test')
async def llm_test(request: Request):
    """测试表单里填的配置（不保存）；什么都没填就测试当前在用的。会发起一次真实调用。"""
    auth.require_admin(request)
    body = await _body(request)
    probe = LLM(*_clean(body)) if body.get('base_url') or body.get('model') else _kernel.llm
    if not probe.available:
        raise ValueError('还没有配置大模型')
    try:
        msg = await probe.chat([{'role': 'user', 'content': '连接测试，只回复 OK。'}], max_tokens=8, temperature=0)
    except LLMError as exc:
        raise ValueError(str(exc)) from exc
    return {'ok': True, 'model': probe.model, 'reply': str(msg.get('content') or '')[:60]}


@router.get('/users')
async def users(request: Request):
    auth.require_admin(request)
    return {'users': auth.users_brief()}
