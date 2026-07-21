"""Tests — OrderAgent"""

from __future__ import annotations

from typing import Any

import pytest

from ecoagent.agent.agents import WORKER_TOOLS, get_worker_tools
from ecoagent.agent.agents.base import BaseWorkerAgent, WorkerContext
from ecoagent.infra.llm import LLMResponse, ToolCall
from tests.helpers import MockLLMClient, MockToolRegistry


class TestOrderAgentProperties:
    """OrderAgent 属性验证。"""

    def test_importable(self):
        from ecoagent.agent.agents.order import OrderAgent

        assert OrderAgent is not None

    def test_is_worker_agent(self):
        from ecoagent.agent.agents.order import OrderAgent

        assert issubclass(OrderAgent, BaseWorkerAgent)

    def test_can_instantiate(self):
        from ecoagent.agent.agents.order import OrderAgent

        agent = OrderAgent()
        assert isinstance(agent, BaseWorkerAgent)

    def test_name(self):
        from ecoagent.agent.agents.order import OrderAgent

        assert OrderAgent().name == "order"

    def test_system_prompt_not_empty(self):
        from ecoagent.agent.agents.order import OrderAgent

        prompt = OrderAgent().system_prompt
        assert isinstance(prompt, str)
        assert len(prompt) > 50
        assert "订单" in prompt

    def test_available_tools_matches_worker_tools(self):
        from ecoagent.agent.agents.order import OrderAgent

        agent = OrderAgent()
        assert agent.available_tools == WORKER_TOOLS["order"]
        assert agent.available_tools == get_worker_tools("order")

    def test_available_tools_contains_expected(self):
        from ecoagent.agent.agents.order import OrderAgent

        tools = OrderAgent().available_tools
        assert "get_order_status" in tools
        assert "get_user_orders" in tools
        assert "cancel_order" in tools
        assert "logistics_track" in tools
        assert "kb_search" in tools
        assert len(tools) == 5


@pytest.mark.asyncio
class TestOrderAgentProcess:
    """OrderAgent.process() 冒烟测试。"""

    @pytest.fixture(autouse=True)
    def _setup(self):
        from ecoagent.agent.agents.order import OrderAgent

        self.agent = OrderAgent()

    def _mk_context(self, llm: Any, registry: Any = None, config: dict | None = None):
        return WorkerContext(
            config=config if config is not None else {"api_key": "sk-test"},
            llm_client=llm,
            tool_registry=registry or MockToolRegistry(),
        )

    async def test_direct_response(self):
        """LLM 直接回复 → Worker 返回文本。"""
        mock_llm = MockLLMClient(LLMResponse(content="您的订单已发货，运单号 SF123456"))
        ctx = self._mk_context(mock_llm)

        result = await self.agent.process("查快递", ctx)

        assert result.success is True
        assert "SF123456" in result.response
        assert mock_llm.call_count == 1

    async def test_tool_call_then_response(self):
        """LLM 调用 cancel_order → 执行 → 回复。"""
        tool_call = ToolCall(
            id="call_1",
            type="function",
            function={"name": "cancel_order", "arguments": '{"order_no": "ORD001"}'},
        )
        mock_llm = MockLLMClient(
            LLMResponse(content=None, tool_calls=[tool_call]),
            LLMResponse(content="订单 ORD001 已成功取消"),
        )
        mock_registry = MockToolRegistry({"cancel_order": "订单 ORD001 已取消"})
        ctx = self._mk_context(mock_llm, mock_registry)

        result = await self.agent.process("取消订单 ORD001", ctx)

        assert result.success is True
        assert "已成功取消" in result.response
        assert mock_llm.call_count == 2
        assert mock_registry.executed_calls[0] == ("cancel_order", {"order_no": "ORD001"})

    async def test_missing_api_key(self):
        """缺少 api_key → WorkerResult(error=...)。"""
        mock_llm = MockLLMClient(LLMResponse(content="test"))
        ctx = self._mk_context(mock_llm, config={})

        result = await self.agent.process("hello", ctx)
        assert result.success is False
        assert "LLM not configured" in (result.error or "")

    async def test_missing_llm_client(self):
        """缺少 llm_client → WorkerResult(error=...)。"""
        ctx = WorkerContext(
            config={"api_key": "sk-test"},
            llm_client=None,
            tool_registry=MockToolRegistry(),
        )
        result = await self.agent.process("hello", ctx)
        assert result.success is False
        assert "LLM client" in (result.error or "")

    async def test_llm_call_failure(self):
        """LLM 调用异常 → WorkerResult(error=...)。"""

        class _FailingLLM:
            async def chat_with_tools(self, **kwargs: Any) -> LLMResponse:
                raise RuntimeError("API timeout")

        ctx = self._mk_context(_FailingLLM())  # type: ignore
        result = await self.agent.process("hello", ctx)
        assert result.success is False
        assert "API timeout" in (result.error or "")

    async def test_messages_are_isolated(self):
        """Worker 返回的 messages 只包含该 Worker 内部消息。"""
        tool_call = ToolCall(
            id="call_1",
            type="function",
            function={"name": "get_order_status", "arguments": '{"order_no": "ORD001"}'},
        )
        mock_llm = MockLLMClient(
            LLMResponse(content=None, tool_calls=[tool_call]),
            LLMResponse(content="订单 ORD001 已发货"),
        )
        mock_registry = MockToolRegistry({"get_order_status": "已发货"})
        ctx = self._mk_context(mock_llm, mock_registry)

        result = await self.agent.process("查订单", ctx)

        assert result.success is True
        assert result.messages[0]["role"] == "system"
        for msg in result.messages:
            assert msg["role"] in ("system", "user", "assistant", "tool")
