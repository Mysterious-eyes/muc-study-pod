"""模型网关：OpenAI 兼容的 /chat/completions，支持函数调用。

未配置密钥时 available=False，各模块走规则/模板兜底，平台照样可用。
接口地址、密钥、模型最初来自 .env；管理员在后台改过后以后台的为准（见 kernel/admin.py），运行中直接生效。
各模块调用时都读 kernel.llm 的当前值，所以改配置不用重启。
"""
from __future__ import annotations

import httpx


class LLMError(RuntimeError):
    pass


class LLM:
    def __init__(self, base_url: str, api_key: str, model: str, source: str = 'env'):
        self.configure(base_url, api_key, model, source)

    def configure(self, base_url: str, api_key: str, model: str, source: str = 'env') -> None:
        self.base_url, self.api_key, self.model = base_url.rstrip('/'), api_key, model
        self.source = source if self.available else 'none'  # env：来自 .env；admin：管理员在后台填的

    @property
    def available(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)

    def describe(self) -> dict:
        return {'available': self.available, 'model': self.model if self.available else '', 'source': self.source}

    def host_config(self, name: str) -> dict:
        """交给嵌入模块（PaperNest）的配置。"""
        return {'name': name, 'base_url': self.base_url, 'api_key': self.api_key, 'model': self.model, 'protocol': 'chat'}

    async def chat(self, messages: list[dict], tools: list[dict] | None = None,
                   max_tokens: int = 900, temperature: float = 0.3) -> dict:
        """返回 OpenAI 格式的 message：{role, content, tool_calls?}。"""
        if not self.available:
            raise LLMError('未配置模型')
        payload: dict = {'model': self.model, 'messages': messages, 'max_tokens': max_tokens, 'temperature': temperature}
        if tools:
            payload['tools'] = tools
            payload['tool_choice'] = 'auto'
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                r = await client.post(f'{self.base_url}/chat/completions', json=payload,
                                      headers={'Authorization': f'Bearer {self.api_key}'})
        except httpx.HTTPError as exc:
            raise LLMError(f'模型服务连接失败：{exc.__class__.__name__}') from exc
        if r.status_code >= 400:
            raise LLMError(f'模型服务返回 HTTP {r.status_code}')
        try:
            return r.json()['choices'][0]['message']
        except (ValueError, KeyError, IndexError) as exc:
            raise LLMError('模型返回格式无法解析') from exc
