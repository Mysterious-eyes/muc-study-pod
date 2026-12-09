"""论文研读模块：嵌入舍友开发的 PaperNest（papernest/ 子目录，独立仓库）。

平台只做这几件事：把平台身份交给 PaperNest、把平台统一的大模型交给 PaperNest（翻译、概览、解读、导图默认共用，
同学不用各自填密钥；想单独用自己的模型可以在论文模块的设置里配，清除后回到平台模型）、挂载它的路由、
把它的论文库包装成智能体工具、给管理后台提供论文数据的存储管理（storage.py）。
管理员在后台换了平台模型时，通过事件总线的 platform.llm 通知这里，立即换给 PaperNest。
PaperNest 自身的代码不依赖本平台，仍可单独运行。
"""
from __future__ import annotations

import sys

from server.kernel import auth
from server.kernel.config import PLATFORM_NAME, ROOT
from server.kernel.module import AgentTool, Kernel, Module

from . import storage

PAPERNEST = ROOT / 'papernest'
_pn = None


def _identity(request):
    user = getattr(request.state, 'user', None) or auth.identity(request)
    return user and {'id': user['id'], 'name': user['name'], 'csrf': user['csrf']}


def _rows(user: dict, table: str) -> list[dict]:
    from backend import db  # PaperNest 的数据层
    space = _pn.space_of(user['id'])
    token = db.workspace.set(space)
    try:
        if not (db.data_dir() / 'papernest.sqlite3').exists():
            return []
        return db.all_rows(table)
    finally:
        db.workspace.reset(token)


def _brief(p: dict) -> dict:
    return {'id': p['id'], 'title': p.get('title', ''), 'authors': (p.get('authors') or [])[:3],
            'published': (p.get('published') or '')[:10], 'status': p.get('status', ''),
            'read_page': p.get('read_page'), 'abstract': (p.get('abstract') or '')[:240]}


async def tool_search_library(user: dict, query: str = '', status: str = '') -> dict:
    q = query.lower().strip()
    papers = [p for p in _rows(user, 'papers') if p.get('saved')]
    if q:
        papers = [p for p in papers if q in (p.get('title', '') + ' ' + p.get('abstract', '') + ' ' +
                                              ' '.join(p.get('tags') or [])).lower()]
    if status:
        papers = [p for p in papers if p.get('status') == status]
    return {'papers': [_brief(p) for p in papers[:8]], 'total_saved': sum(1 for p in _rows(user, 'papers') if p.get('saved'))}


async def tool_reading_queue(user: dict) -> dict:
    papers = [p for p in _rows(user, 'papers') if p.get('saved')]
    reading = sorted([p for p in papers if p.get('status') == '正在读'], key=lambda p: p.get('read_at') or '', reverse=True)
    todo = [p for p in papers if p.get('status') in ('未读', '稍后读')]
    return {'reading': [_brief(p) for p in reading[:3]], 'to_read': [_brief(p) for p in todo[:5]],
            'directions': [d.get('name') for d in _rows(user, 'directions')]}


async def tool_recent_notes(user: dict, limit: int = 5) -> dict:
    notes = sorted(_rows(user, 'notes'), key=lambda n: n.get('created', ''), reverse=True)[:limit]
    titles = {p['id']: p.get('title', '') for p in _rows(user, 'papers')}
    return {'notes': [{'paper': titles.get(n.get('paper_id'), ''), 'quote': (n.get('quote') or '')[:160],
                       'text': (n.get('text') or '')[:200], 'page': n.get('page')} for n in notes]}


async def brief(user: dict) -> dict:
    return await tool_reading_queue(user)


async def startup(kernel: Kernel):
    def follow_platform_llm():
        _pn.configure_llm(kernel.llm.host_config(PLATFORM_NAME))

    async def on_llm_changed(_payload: dict):
        follow_platform_llm()

    follow_platform_llm()  # 管理员在后台保存过的配置优先于 .env，启动时同步一次
    kernel.bus.subscribe('platform.llm', on_llm_changed)
    await _pn.startup()


async def shutdown():
    await _pn.shutdown()


def create() -> Module:
    global _pn
    from server.kernel.config import Settings
    settings = Settings()
    if str(PAPERNEST) not in sys.path:
        sys.path.insert(0, str(PAPERNEST))
    from backend.embed import create_module  # noqa: E402

    _pn = create_module(identity=_identity, data_dir=settings.data_dir / 'papernest', prefix='/api/papernest',
                        features=set(settings.papernest_features),
                        llm={'name': PLATFORM_NAME, 'base_url': settings.llm_base_url, 'api_key': settings.llm_api_key,
                             'model': settings.llm_model, 'protocol': 'chat'})
    module = Module(
        id='papers', name='论文研读', icon='book-open', order=20,
        description='知阅 PaperNest：研究方向订阅、每日论文、PDF 精读、划词翻译、笔记与专题导图。',
        router=_pn.router, startup=startup, shutdown=shutdown, brief=brief,
        extra={'apiBase': '/api/papernest', 'features': sorted(_pn.features)},
        tools=[
            AgentTool('search_my_papers', '在我收藏的论文库里按关键词或阅读状态查找论文。',
                      {'type': 'object', 'properties': {
                          'query': {'type': 'string', 'description': '标题/摘要/标签关键词'},
                          'status': {'type': 'string', 'enum': ['未读', '稍后读', '正在读', '已读'], 'description': '可选'}}},
                      tool_search_library),
            AgentTool('reading_queue', '我正在读和待读的论文，以及我的研究方向。', {'type': 'object', 'properties': {}},
                      tool_reading_queue),
            AgentTool('recent_paper_notes', '我最近在论文里做的笔记和摘录。',
                      {'type': 'object', 'properties': {'limit': {'type': 'integer'}}}, tool_recent_notes),
        ])
    def on_app(app):
        _pn.install_handlers(app)  # 外部论文源出错时给出可读提示
        app.include_router(storage.build(_pn, settings.data_dir / 'backups'))  # 管理后台：论文数据存储

    module.on_app = on_app
    return module
