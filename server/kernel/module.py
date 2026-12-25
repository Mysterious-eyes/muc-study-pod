"""模块（插件）契约 —— 微内核的 SPI。

内核只负责：身份、配置、数据目录、事件总线、定时任务、模型网关、模块装配。
所有业务都是模块：校园通知、论文研读（PaperNest）、校园智能体……
一个模块需要提供：
- manifest：给前端的元信息（名字、图标、导航顺序）
- router：自己的 HTTP 接口，内核统一挂到 /api/<id>
- tools：暴露给智能体的工具（函数调用），智能体由此“跨模块”办事
- startup/shutdown：生命周期钩子
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from fastapi import APIRouter


@dataclass
class AgentTool:
    name: str
    description: str
    parameters: dict  # JSON Schema
    handler: Callable[..., Awaitable[dict]]  # async (user, **args) -> dict
    module: str = ''


@dataclass
class Module:
    id: str
    name: str
    icon: str
    order: int = 50
    description: str = ''
    router: APIRouter | None = None
    tools: list[AgentTool] = field(default_factory=list)
    startup: Callable[['Kernel'], Awaitable[None]] | None = None
    shutdown: Callable[[], Awaitable[None]] | None = None
    # 交给智能体的“状态摘要”，例如“今天有 3 条新通知”，用于每日简报
    brief: Callable[[dict], Awaitable[dict | None]] | None = None
    # 本模块的词表（分类 → 关键词），智能体的离线规则模式用它听懂用户的说法；其他模块要用词表就从这里取，不 import 本模块
    vocab: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # 需要往宿主 FastAPI 应用上挂异常处理器等时使用
    on_app: Callable[[Any], None] | None = None
    extra: dict = field(default_factory=dict)

    def manifest(self) -> dict:
        return {'id': self.id, 'name': self.name, 'icon': self.icon, 'order': self.order,
                'description': self.description, **self.extra}


class Kernel:
    """模块看到的内核。模块之间不互相 import，只通过内核的工具表和事件总线协作。"""

    def __init__(self, settings, bus, llm):
        self.settings = settings
        self.bus = bus
        self.llm = llm
        self.modules: dict[str, Module] = {}

    def register(self, module: Module) -> None:
        if module.id in self.modules:
            raise ValueError(f'模块 {module.id} 重复注册')
        for tool in module.tools:
            tool.module = module.id
        self.modules[module.id] = module

    def tools(self) -> list[AgentTool]:
        return [t for m in self.ordered() for t in m.tools]

    def tool(self, name: str) -> AgentTool | None:
        return next((t for t in self.tools() if t.name == name), None)

    def ordered(self) -> list[Module]:
        return sorted(self.modules.values(), key=lambda m: m.order)

    async def call(self, name: str, user: dict, **args: Any) -> dict:
        tool = self.tool(name)
        if not tool:
            return {'error': f'没有名为 {name} 的工具'}
        return await tool.handler(user, **args)
