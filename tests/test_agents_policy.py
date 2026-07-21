"""Tests — PolicyAgent"""

from __future__ import annotations

from typing import Any

import pytest

from ecoagent.agent.agents import WORKER_TOOLS, get_worker_tools
from ecoagent.agent.agents.base import BaseWorkerAgent, WorkerContext
from ecoagent.infra.llm import LLMResponse, ToolCall
from tests.helpers import MockLLMClient, MockToolRegistry


class TestPolicyAgentProperties:
    """PolicyAgent 属性验证。"""

    def test_importable(self):
        from ecoagent.agent.agents.policy import PolicyAgent

        assert PolicyAgent is not None

    def test_is_worker_agent(self):
        from ecoagent.agent.agents.policy import PolicyAgent

        assert issubclass(PolicyAgent, BaseWorkerAgent)

    def test_can_instantiate(self):
        from ecoagent.agent.agents.policy import PolicyAgent

        agent = PolicyAgent()
        assert isinstance(agent, BaseWorkerAgent)

    def test_name(self):
        from ecoagent.agent.agents.policy import PolicyAgent

        assert PolicyAgent().name == "policy"

    def test_system_prompt_not_empty(self):
        from ecoagent.agent.agents.policy import PolicyAgent

        prompt = PolicyAgent().system_prompt
        assert isinstance(prompt, str)
        assert len(prompt) > 50
        assert "政策" in prompt or "退货" in prompt

    def test_available_tools_matches_worker_tools(self):
        from ecoagent.agent.agents.policy import PolicyAgent

        agent = PolicyAgent()
        assert agent.available_tools == WORKER_TOOLS["policy"]
        assert agent.available_tools == get_worker_tools("policy")

    def test_available_tools_contains_kb_search_only(self):
        from ecoagent.agent.agents.policy import PolicyAgent

        tools = PolicyAgent().available_tools
        assert "kb_search" in tools
        assert len(tools) == 1


@pytest.mark.asyncio
class TestPolicyAgentProcess:
    """PolicyAgent.process() 冒烟测试。"""

    @pytest.fixture(autouse=True)
    def _setup(self):
        from ecoagent.agent.agents.policy import PolicyAgent

        self.agent = PolicyAgent()

    def _mk_context(self, llm: Any, registry: Any = None, config: dict | None = None):
        return WorkerContext(
            config=config if config is not None else {"api_key": "sk-test"},
            llm_client=llm,
            tool_registry=registry or MockToolRegistry(),
        )

    async def test_direct_response(self):
        """LLM 直接回复 → Worker 返回文本。"""
        mock_llm = MockLLMClient(
            LLMResponse(content="根据退换货政策，7天无理由退货可申请全额退款。")
        )
        ctx = self._mk_context(mock_llm)

        result = await self.agent.process("退货政策是什么", ctx)

        assert result.success is True
        assert "7天" in result.response
        assert mock_llm.call_count == 1

    async def test_tool_call_then_response(self):
        """LLM 调用 kb_search → 执行 → 回复。"""
        tool_call = ToolCall(
            id="call_1",
            type="function",
            function={"name": "kb_search", "arguments": '{"query": "退货政策"}'},
        )
        mock_llm = MockLLMClient(
            LLMResponse(content=None, tool_calls=[tool_call]),
            LLMResponse(content="7天无理由退货，质量问题15天换货"),
        )
        mock_registry = MockToolRegistry({"kb_search": "7天无理由退货"})
        ctx = self._mk_context(mock_llm, mock_registry)

        result = await self.agent.process("退货政策", ctx)

        assert result.success is True
        assert "7天" in result.response
        assert mock_llm.call_count == 2
        assert mock_registry.executed_calls[0] == ("kb_search", {"query": "退货政策"})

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
            function={"name": "kb_search", "arguments": '{"query": "退货"}'},
        )
        mock_llm = MockLLMClient(
            LLMResponse(content=None, tool_calls=[tool_call]),
            LLMResponse(content="7天无理由退货"),
        )
        mock_registry = MockToolRegistry({"kb_search": "7天无理由退货"})
        ctx = self._mk_context(mock_llm, mock_registry)

        result = await self.agent.process("退货政策", ctx)

        assert result.success is True
        assert result.messages[0]["role"] == "system"
        for msg in result.messages:
            assert msg["role"] in ("system", "user", "assistant", "tool")
