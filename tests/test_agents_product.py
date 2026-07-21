"""Tests — ProductAgent"""

from __future__ import annotations

from typing import Any

import pytest

from ecoagent.agent.agents import WORKER_TOOLS, get_worker_tools
from ecoagent.agent.agents.base import BaseWorkerAgent, WorkerContext
from ecoagent.infra.llm import LLMResponse, ToolCall
from tests.helpers import MockLLMClient, MockToolRegistry


class TestProductAgentProperties:
    """ProductAgent 属性验证。"""

    def test_importable(self):
        """ProductAgent 可以导入。"""
        from ecoagent.agent.agents.product import ProductAgent

        assert ProductAgent is not None

    def test_is_worker_agent(self):
        """ProductAgent 是 BaseWorkerAgent 的子类。"""
        from ecoagent.agent.agents.product import ProductAgent

        assert issubclass(ProductAgent, BaseWorkerAgent)

    def test_can_instantiate(self):
        """ProductAgent 可以实例化。"""
        from ecoagent.agent.agents.product import ProductAgent

        agent = ProductAgent()
        assert isinstance(agent, BaseWorkerAgent)

    def test_name(self):
        """name 返回 'product'。"""
        from ecoagent.agent.agents.product import ProductAgent

        assert ProductAgent().name == "product"

    def test_system_prompt_not_empty(self):
        """system_prompt 从 prompts/product.md 加载，不为空。"""
        from ecoagent.agent.agents.product import ProductAgent

        prompt = ProductAgent().system_prompt
        assert isinstance(prompt, str)
        assert len(prompt) > 50
        assert "商品" in prompt  # 领域特征：包含"商品"

    def test_available_tools_matches_worker_tools(self):
        """available_tools 与 WORKER_TOOLS['product'] 一致。"""
        from ecoagent.agent.agents.product import ProductAgent

        agent = ProductAgent()
        assert agent.available_tools == WORKER_TOOLS["product"]
        assert agent.available_tools == get_worker_tools("product")

    def test_available_tools_contains_expected(self):
        """ProductAgent 有 search_products / get_product_detail / get_user_membership / kb_search。"""
        from ecoagent.agent.agents.product import ProductAgent

        tools = ProductAgent().available_tools
        assert "search_products" in tools
        assert "get_product_detail" in tools
        assert "get_user_membership" in tools
        assert "kb_search" in tools
        assert len(tools) == 4


@pytest.mark.asyncio
class TestProductAgentProcess:
    """ProductAgent.process() 冒烟测试（底层逻辑由 BaseWorkerAgent.process 覆盖）。"""

    @pytest.fixture(autouse=True)
    def _setup(self):
        from ecoagent.agent.agents.product import ProductAgent

        self.agent = ProductAgent()

    def _mk_context(self, llm: Any, registry: Any = None, config: dict | None = None):
        return WorkerContext(
            config=config if config is not None else {"api_key": "sk-test"},
            llm_client=llm,
            tool_registry=registry or MockToolRegistry(),
        )

    async def test_direct_response(self):
        """LLM 直接回复文本 → Worker 返回文本。"""
        mock_llm = MockLLMClient(LLMResponse(content="为您找到以下商品：华为Mate60"))
        ctx = self._mk_context(mock_llm)

        result = await self.agent.process("搜索手机", ctx)

        assert result.success is True
        assert "华为Mate60" in result.response
        assert mock_llm.call_count == 1

    async def test_single_tool_call_then_response(self):
        """LLM 调用 search_products → 执行 → LLM 再次调用 → 回复。"""
        tool_call = ToolCall(
            id="call_1",
            type="function",
            function={"name": "search_products", "arguments": '{"keyword": "手机"}'},
        )
        mock_llm = MockLLMClient(
            LLMResponse(content=None, tool_calls=[tool_call]),
            LLMResponse(content="找到 3 款手机：华为Mate60、小米14、iPhone15"),
        )
        mock_registry = MockToolRegistry({"search_products": "华为Mate60, 小米14, iPhone15"})
        ctx = self._mk_context(mock_llm, mock_registry)

        result = await self.agent.process("搜索手机", ctx)

        assert result.success is True
        assert "华为Mate60" in result.response
        assert mock_llm.call_count == 2
        assert len(mock_registry.executed_calls) == 1
        assert mock_registry.executed_calls[0] == ("search_products", {"keyword": "手机"})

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
        """Worker 返回的 messages 只包含该 Worker 内部的消息。"""
        tool_call = ToolCall(
            id="call_1",
            type="function",
            function={"name": "search_products", "arguments": '{"keyword": "手机"}'},
        )
        mock_llm = MockLLMClient(
            LLMResponse(content=None, tool_calls=[tool_call]),
            LLMResponse(content="找到 3 款手机"),
        )
        mock_registry = MockToolRegistry({"search_products": "华为, 小米, 苹果"})
        ctx = self._mk_context(mock_llm, mock_registry)

        result = await self.agent.process("搜索手机", ctx)

        assert result.success is True
        assert len(result.messages) > 0
        # messages 应包含 system + user + assistant(tool_calls) + tool + assistant(response)
        assert result.messages[0]["role"] == "system"
        assert result.messages[1]["role"] == "user"
        # 不应有来自其他 Worker 的消息
        for msg in result.messages:
            assert msg["role"] in ("system", "user", "assistant", "tool")
