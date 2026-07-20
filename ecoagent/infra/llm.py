"""LLM 抽象层 — 接口定义 + OpenAI 兼容实现"""

from __future__ import annotations

from abc import ABCMeta, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
import openai

from ecoagent.config import Config


# ── 数据类 ────────────────────────────────────────────────


@dataclass(frozen=True)  # frozen=True → 不可变
class Message:
    """聊天消息"""

    role: str
    """消息角色：system / user / assistant / tool。"""

    content: str | None = None
    """消息内容（tool_calls 消息可以为 None）。"""

    tool_call_id: str | None = None
    """工具调用 ID（仅 tool 角色需要）。"""

    tool_calls: list | None = None
    """工具调用列表（仅 assistant 角色需要，OpenAI 格式）。"""


@dataclass(frozen=True)
class ToolCall:
    """工具调用"""

    id: str
    type: str = "function"
    function: dict | None = None


@dataclass
class LLMResponse:
    """LLM 响应"""

    content: str | None = None
    tool_calls: list[ToolCall] | None = None
    finish_reason: str = "stop"
    usage: dict | None = None


# ── 抽象基类 ──────────────────────────────────────────────


class LLMClient(metaclass=ABCMeta):
    """LLM 客户端抽象基类"""

    @abstractmethod
    async def chat(
        self,
        messages: list[Message],
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> LLMResponse:
        """发送聊天补全请求（非流式）。"""
        ...

    @abstractmethod
    async def chat_stream(
        self,
        messages: list[Message],
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[str]:
        """流式聊天补全，逐段产出文本。"""
        ...
        yield  # pragma: no cover — 让 generator 语法合法

    @abstractmethod
    async def chat_with_tools(
        self,
        messages: list[Message],
        tools: list[dict],
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> LLMResponse:
        """带工具/函数调用的聊天补全。"""
        ...

    def count_tokens(self, text: str) -> int:
        """估算 token 数（子类可覆盖以实现精确计数）。"""
        if not text:
            return 0
        return max(1, len(text) // 2)


# ── OpenAI 实现 ──────────────────────────────────────────


class OpenAIClient(LLMClient):
    """基于 OpenAI SDK 的实现（兼容 OpenAI / SiliconFlow / 任意 OpenAI 协议服务）。"""

    def __init__(
        self,
        config: Config,
        http_client: httpx.AsyncClient | None = None,
    ):
        self._config = config
        self._client = openai.AsyncOpenAI(
            api_key=config.llm_api_key,
            base_url=config.llm_base_url,
            http_client=http_client,
        )

    async def chat(
        self,
        messages: list[Message],
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> LLMResponse:
        if not messages:
            raise ValueError("messages must not be empty")

        params = self._build_params(messages, temperature, max_tokens, **kwargs)
        try:
            response = await self._client.chat.completions.create(**params)
        except openai.APIStatusError as e:
            raise RuntimeError(f"LLM API error: {e}") from e

        return self._to_response(response)

    async def chat_stream(
        self,
        messages: list[Message],
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[str]:
        if not messages:
            raise ValueError("messages must not be empty")

        params = self._build_params(messages, temperature, max_tokens, stream=True, **kwargs)
        try:
            response = await self._client.chat.completions.create(**params)
        except openai.APIStatusError as e:
            raise RuntimeError(f"LLM API error: {e}") from e

        async for chunk in response:
            choice = chunk.choices[0] if chunk.choices else None
            if choice and choice.delta and choice.delta.content:
                yield choice.delta.content

    async def chat_with_tools(
        self,
        messages: list[Message],
        tools: list[dict],
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> LLMResponse:
        if not messages:
            raise ValueError("messages must not be empty")

        params = self._build_params(messages, temperature, max_tokens, tools=tools, **kwargs)
        try:
            response = await self._client.chat.completions.create(**params)
        except openai.APIStatusError as e:
            raise RuntimeError(f"LLM API error: {e}") from e

        return self._to_response(response)

    def count_tokens(self, text: str) -> int:
        """基于字符数估算 token 数。"""
        return super().count_tokens(text)

    # ── 内部辅助 ───────────────────────────────────────

    def _build_params(
        self,
        messages: list[Message],
        temperature: float,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        msg_dicts: list[dict] = []
        for m in messages:
            d: dict = {"role": m.role}
            if m.content is not None:
                d["content"] = m.content
            if m.tool_call_id:
                d["tool_call_id"] = m.tool_call_id
            if m.tool_calls:
                d["tool_calls"] = m.tool_calls
            msg_dicts.append(d)

        params: dict[str, Any] = {
            "model": self._config.llm_model,
            "messages": msg_dicts,
            "temperature": temperature,
        }
        if max_tokens is not None:
            params["max_tokens"] = max_tokens
        params.update(kwargs)
        return params

    def _to_response(self, response: Any) -> LLMResponse:
        choice = response.choices[0]
        message = choice.message

        tool_calls = None
        if message.tool_calls:
            tool_calls = [
                ToolCall(
                    id=tc.id,
                    type=tc.type,
                    function=tc.function.model_dump() if tc.function else None,
                )
                for tc in message.tool_calls
            ]

        return LLMResponse(
            content=message.content,
            tool_calls=tool_calls,
            finish_reason=choice.finish_reason or "stop",
            usage=response.usage.model_dump() if response.usage else None,
        )


# ── llm_provider 注册表 ─────────────────────────────────────────────

# 1. 先建注册表 + 注册函数
_CLIENT_REGISTRY = {}


def register_client(name, cls: type[LLMClient]):
    _CLIENT_REGISTRY[name] = cls


register_client("openai", OpenAIClient)

# ── 工厂函数 ─────────────────────────────────────────────


def create_llm_client(
    config: Config,
    http_client: httpx.AsyncClient | None = None,
) -> LLMClient:
    """工厂函数：根据配置创建 LLM 客户端。

    可通过 http_client 参数注入 mock 用于测试。
    """

    cls = _CLIENT_REGISTRY.get(config.llm_provider)
    if not cls:
        raise ValueError(f"未知提供商: {config.llm_provider}")
    return cls(config, http_client=http_client)
