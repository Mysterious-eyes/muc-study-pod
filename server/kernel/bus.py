"""进程内事件总线（发布-订阅）。模块之间用事件解耦，互不 import。

已定义的主题：
- notices.new        {notices: [...]}  抓取到新通知 → alerts 按订阅推送、knowledge 建索引
- knowledge.ready    {}                知识库启动 → notices 回放已有通知
- notices.indexable  {notices: [...]}  回放的通知 → knowledge 补建索引
- campus.linked      {user_id}         同学用学号登录/绑定校园账号 → notices 读门户通知、schedule 同步课表、utilities 查网费
- notify             {user_id, title, body, url, ref}  任意模块的单条提醒（如电量不足）→ alerts 按渠道投递
- platform.llm       {available}       管理员在后台改了平台大模型 → 论文模块换掉手里的平台模型配置
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Awaitable, Callable

log = logging.getLogger('studypod.bus')
Handler = Callable[[dict], Awaitable[None]]


class EventBus:
    def __init__(self):
        self._subs: dict[str, list[Handler]] = defaultdict(list)

    def subscribe(self, topic: str, handler: Handler) -> None:
        self._subs[topic].append(handler)

    async def publish(self, topic: str, payload: dict) -> None:
        for handler in list(self._subs.get(topic, [])):
            try:
                await handler(payload)
            except Exception:  # 一个订阅者出错不影响其他订阅者
                log.exception('事件 %s 的订阅者出错', topic)

    def emit(self, topic: str, payload: dict) -> None:
        asyncio.get_running_loop().create_task(self.publish(topic, payload))
