"""Shared test helpers — mock LLM client and tool registry.

Reused across domain Worker Agent tests (ProductAgent, OrderAgent, PolicyAgent).
"""

from __future__ import annotations

from typing import Any

from ecoagent.infra.llm import LLMResponse


class MockLLMClient:
    """Mock LLMClient — returns preset LLMResponse list in order."""

    def __init__(self, *responses: LLMResponse):
        self._responses = list(responses)
        self.call_count = 0
        self.last_messages: list | None = None
        self.last_tools: list | None = None

    async def chat_with_tools(
        self,
        messages: list,
        tools: list[dict] | None = None,
        **kwargs: Any,
    ) -> LLMResponse:
        idx = self.call_count
        self.call_count += 1
        self.last_messages = messages
        self.last_tools = tools
        if idx < len(self._responses):
            return self._responses[idx]
        return LLMResponse(content="默认回复")


class MockToolRegistry:
    """Mock ToolRegistry — supports list_openai_tools and execute."""

    def __init__(self, tool_results: dict[str, str] | None = None):
        self._tool_results = tool_results or {}
        self.executed_calls: list[tuple[str, dict]] = []

    def list_openai_tools(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "product_search",
                    "description": "按关键词搜索商品",
                    "parameters": {
                        "type": "object",
                        "properties": {"keyword": {"type": "string"}},
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "product_detail",
                    "description": "获取商品详情",
                    "parameters": {
                        "type": "object",
                        "properties": {"product_id": {"type": "integer"}},
                        "required": ["product_id"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "order_query",
                    "description": "查询订单信息",
                    "parameters": {
                        "type": "object",
                        "properties": {"order_no": {"type": "string"}},
                        "required": ["order_no"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "order_return",
                    "description": "取消订单或退换货",
                    "parameters": {
                        "type": "object",
                        "properties": {"order_no": {"type": "string"}},
                        "required": ["order_no"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "logistics_track",
                    "description": "查询物流信息",
                    "parameters": {
                        "type": "object",
                        "properties": {"order_no": {"type": "string"}},
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "membership_query",
                    "description": "查询会员等级和权益",
                    "parameters": {
                        "type": "object",
                        "properties": {"user_id": {"type": "integer"}},
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "kb_search",
                    "description": "知识库搜索",
                    "parameters": {
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                        "required": ["query"],
                    },
                },
            },
        ]

    async def execute(self, name: str, **kwargs: Any) -> str:
        self.executed_calls.append((name, kwargs))
        if name in self._tool_results:
            return self._tool_results[name]
        return f"{name} executed"
