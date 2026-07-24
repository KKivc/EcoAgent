"""Tests — BaseWorkerAgent (Slice 1: data structures, Slice 2: abstract class, Slice 3: ReAct loop)"""

from __future__ import annotations

from abc import ABC
from typing import Any

import pytest

from ecoagent.agent.agents.base import (
    BaseWorkerAgent,
    WorkerContext,
    WorkerResult,
)
from ecoagent.infra.llm import LLMResponse, ToolCall


class TestWorkerContext:
    """WorkerContext dataclass 基本功能。"""

    def test_create_with_config_only(self):
        """仅 config 即可创建。"""
        ctx = WorkerContext(config={"api_key": "sk-test"})
        assert ctx.config["api_key"] == "sk-test"
        assert ctx.db_session is None
        assert ctx.llm_client is None

    def test_create_with_all_fields(self):
        """所有字段均可传入。"""

        class FakeSession:
            pass

        class FakeClient:
            pass

        ctx = WorkerContext(
            config={"model": "gpt-4"},
            db_session=FakeSession(),  # type: ignore
            llm_client=FakeClient(),  # type: ignore
        )
        assert ctx.config["model"] == "gpt-4"
        assert ctx.db_session is not None
        assert ctx.llm_client is not None

    def test_config_is_mutable(self):
        """config 字典可修改。"""
        ctx = WorkerContext(config={})
        ctx.config["key"] = "value"
        assert ctx.config["key"] == "value"


class TestWorkerResult:
    """WorkerResult dataclass 基本功能。"""

    def test_default_response_is_empty(self):
        """默认 response 为空字符串。"""
        result = WorkerResult()
        assert result.response == ""

    def test_default_error_is_none(self):
        """默认 error 为 None（表示成功）。"""
        result = WorkerResult()
        assert result.error is None

    def test_success_property_when_no_error(self):
        """success 为 True 当 error 为 None。"""
        result = WorkerResult()
        assert result.success is True

    def test_success_property_when_error(self):
        """success 为 False 当 error 有值。"""
        result = WorkerResult(error="something wrong")
        assert result.success is False

    def test_default_messages_and_trace_steps_are_empty(self):
        """默认 messages 和 trace_steps 为空列表。"""
        result = WorkerResult()
        assert result.messages == []
        assert result.trace_steps == []

    def test_worker_result_with_all_fields(self):
        """所有字段均可构造。"""
        result = WorkerResult(
            response="你好",
            messages=[{"role": "assistant", "content": "你好"}],
            trace_steps=[{"step": "call_llm"}],
        )
        assert result.response == "你好"
        assert len(result.messages) == 1
        assert len(result.trace_steps) == 1

    def test_shared_defaults_are_independent(self):
        """每个实例的 mutable default 互不影响。"""
        r1 = WorkerResult()
        r2 = WorkerResult()
        r1.messages.append({"role": "user", "content": "hi"})
        assert len(r2.messages) == 0  # 不共享


# ── 辅助：最小 Worker 实现（跨测试复用） ─────────────


class _ConcreteWorker(BaseWorkerAgent):
    """最小化的 BaseWorkerAgent 实现，用于接口测试。"""

    @property
    def name(self) -> str:
        return "test_worker"

    @property
    def system_prompt(self) -> str:
        return "你是一个测试 Worker。"

    @property
    def available_tools(self) -> list[str]:
        return ["test_tool"]

    async def process(self, user_input: str, context: WorkerContext) -> WorkerResult:
        return WorkerResult(response=f"processed: {user_input}")


class TestBaseWorkerAgentAbstract:
    """BaseWorkerAgent 抽象基类接口验证。"""

    def test_cannot_instantiate_directly(self):
        """BaseWorkerAgent 不可直接实例化。"""
        with pytest.raises(TypeError):
            BaseWorkerAgent()  # type: ignore

    def test_is_abc(self):
        """BaseWorkerAgent 是 ABC 的子类。"""
        assert issubclass(BaseWorkerAgent, ABC)

    def test_name_is_abstract(self):
        """name 是抽象属性。"""

        class MissingName(BaseWorkerAgent):  # type: ignore
            @property
            def system_prompt(self) -> str:
                return ""

            @property
            def available_tools(self) -> list[str]:
                return []

            async def process(self, user_input: str, context: WorkerContext) -> WorkerResult:
                return WorkerResult()

        with pytest.raises(TypeError):
            MissingName()

    def test_process_has_default_implementation(self):
        """process 有默认实现（不再抽象），仅需子类实现 name/system_prompt/available_tools。"""

        class DefaultProcessWorker(BaseWorkerAgent):  # type: ignore
            @property
            def name(self) -> str:
                return "default_process_worker"

            @property
            def system_prompt(self) -> str:
                return ""

            @property
            def available_tools(self) -> list[str]:
                return []

        # 不应抛出 TypeError
        w = DefaultProcessWorker()
        assert callable(w.process)

    def test_concrete_worker_can_be_instantiated(self):
        """实现所有抽象方法的类可实例化。"""
        w = _ConcreteWorker()
        assert isinstance(w, BaseWorkerAgent)

    def test_concrete_worker_returns_name(self):
        """name 属性返回正确值。"""
        w = _ConcreteWorker()
        assert w.name == "test_worker"

    def test_concrete_worker_returns_system_prompt(self):
        """system_prompt 属性返回正确值。"""
        w = _ConcreteWorker()
        assert w.system_prompt == "你是一个测试 Worker。"

    def test_concrete_worker_returns_available_tools(self):
        """available_tools 属性返回工具列表。"""
        w = _ConcreteWorker()
        assert w.available_tools == ["test_tool"]


@pytest.mark.asyncio
async def test_concrete_worker_process():
    """process 方法可运行并返回 WorkerResult。"""
    w = _ConcreteWorker()
    ctx = WorkerContext(config={"api_key": "sk-test"})
    result = await w.process("hello", ctx)
    assert isinstance(result, WorkerResult)
    assert result.response == "processed: hello"
    assert result.success is True


class TestValidateConfig:
    """BaseWorkerAgent.validate_config 方法测试。"""

    def test_validate_config_returns_none_when_api_key_present(self):
        """api_key 存在时返回 None。"""
        w = _ConcreteWorker()
        ctx = WorkerContext(config={"api_key": "sk-valid"})
        assert w.validate_config(ctx) is None

    def test_validate_config_returns_none_when_llm_api_key_present(self):
        """LLM_API_KEY 存在时也返回 None（兼容键名）。"""
        w = _ConcreteWorker()
        ctx = WorkerContext(config={"LLM_API_KEY": "sk-valid"})
        assert w.validate_config(ctx) is None

    def test_validate_config_returns_error_when_no_api_key(self):
        """缺少 api_key 时返回错误信息。"""
        w = _ConcreteWorker()
        ctx = WorkerContext(config={})
        err = w.validate_config(ctx)
        assert err is not None
        assert "LLM not configured" in err

    def test_validate_config_returns_error_when_config_empty(self):
        """空 config 也返回错误。"""
        w = _ConcreteWorker()
        ctx = WorkerContext(config={})
        assert w.validate_config(ctx) is not None


# ── ReAct 循环辅助：Mock LLM / Registry ──────────────


class _MockLLMClient:
    """Mock LLMClient —— 返回预设的 LLMResponse 列表。"""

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


class _MockToolRegistry:
    """Mock ToolRegistry —— 支持 list_openai_tools 和 execute。"""

    def __init__(self, tool_results: dict[str, str] | None = None):
        self._tool_results = tool_results or {}
        self.executed_calls: list[tuple[str, dict]] = []

    def list_openai_tools(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "test_tool",
                    "description": "测试工具",
                    "parameters": {
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                        "required": ["query"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "other_tool",
                    "description": "其他工具",
                    "parameters": {
                        "type": "object",
                        "properties": {"x": {"type": "string"}},
                    },
                },
            },
        ]

    async def execute(self, name: str, **kwargs: Any) -> str:
        self.executed_calls.append((name, kwargs))
        if name in self._tool_results:
            return self._tool_results[name]
        return f"{name} 执行结果"


class _ReactWorker(BaseWorkerAgent):
    """使用默认 process 实现的 Worker（测试 ReAct 循环）。"""

    @property
    def name(self) -> str:
        return "react_test"

    @property
    def system_prompt(self) -> str:
        return "你是一个测试助手。"

    @property
    def available_tools(self) -> list[str]:
        return ["test_tool"]


# ── ReAct 循环测试 ──────────────────────────────────


class TestReActProcess:
    """BaseWorkerAgent.process() ReAct 循环验证。"""

    def _make_context(
        self,
        llm: _MockLLMClient,
        registry: _MockToolRegistry | None = None,
        config: dict | None = None,
    ) -> WorkerContext:
        return WorkerContext(
            config=config or {"api_key": "sk-test"},
            llm_client=llm,  # type: ignore
            tool_registry=registry or _MockToolRegistry(),
        )

    @pytest.mark.asyncio
    async def test_direct_response_no_tool_calls(self):
        """LLM 直接返回文本（无 tool_calls）→ Worker 直接回复。"""
        worker = _ReactWorker()
        mock_llm = _MockLLMClient(LLMResponse(content="你好！有什么可以帮助您？"))
        ctx = self._make_context(mock_llm)

        result = await worker.process("你好", ctx)

        assert result.success is True
        assert result.response == "你好！有什么可以帮助您？"
        assert mock_llm.call_count == 1
        assert len(result.trace_steps) == 1
        assert result.trace_steps[0]["type"] == "llm_call"
        assert result.trace_steps[0]["tool_calls"] is False

    @pytest.mark.asyncio
    async def test_single_tool_call_then_response(self):
        """LLM 调用工具 → 执行工具 → LLM 再次调用 → 回复。"""
        worker = _ReactWorker()
        tool_call = ToolCall(
            id="call_1",
            type="function",
            function={"name": "test_tool", "arguments": '{"query": "手机"}'},
        )
        mock_llm = _MockLLMClient(
            LLMResponse(content=None, tool_calls=[tool_call]),
            LLMResponse(content="查询到 3 款手机。"),
        )
        mock_registry = _MockToolRegistry({"test_tool": "华为Mate50, 小米14, 华为MatePad"})
        ctx = self._make_context(mock_llm, mock_registry)

        result = await worker.process("搜索手机", ctx)

        assert result.success is True
        assert result.response == "查询到 3 款手机。"
        assert mock_llm.call_count == 2
        assert len(mock_registry.executed_calls) == 1
        assert mock_registry.executed_calls[0] == ("test_tool", {"query": "手机"})

        # trace 包含 llm_call + tool_execution + tool_result + llm_call
        trace_types = [s["type"] for s in result.trace_steps]
        assert trace_types == ["llm_call", "tool_execution", "tool_result", "llm_call"]

    @pytest.mark.asyncio
    async def test_no_llm_client_returns_error(self):
        """缺少 llm_client → WorkerResult(error=...)。"""
        worker = _ReactWorker()
        ctx = WorkerContext(
            config={"api_key": "sk-test"},
            llm_client=None,
            tool_registry=_MockToolRegistry(),
        )

        result = await worker.process("hello", ctx)
        assert result.success is False
        assert result.error is not None
        assert "LLM client" in result.error

    @pytest.mark.asyncio
    async def test_no_tool_registry_returns_error(self):
        """缺少 tool_registry → WorkerResult(error=...)。"""
        worker = _ReactWorker()
        mock_llm = _MockLLMClient(LLMResponse(content="hi"))
        ctx = WorkerContext(
            config={"api_key": "sk-test"},
            llm_client=mock_llm,  # type: ignore
            tool_registry=None,
        )

        result = await worker.process("hello", ctx)
        assert result.success is False
        assert "ToolRegistry" in (result.error or "")

    @pytest.mark.asyncio
    async def test_config_error_returns_early(self):
        """API key 缺失 → process 直接返回错误。"""
        worker = _ReactWorker()
        ctx = WorkerContext(config={})

        result = await worker.process("hello", ctx)
        assert result.success is False
        assert "LLM not configured" in (result.error or "")

    @pytest.mark.asyncio
    async def test_max_react_rounds_exceeded(self):
        """工具调用超过 MAX_REACT_ROUNDS → 返回兜底消息。"""
        worker = _ReactWorker()
        worker.MAX_REACT_ROUNDS = 3  # 缩短轮次限制

        tool_call = ToolCall(
            id="call_loop",
            type="function",
            function={"name": "test_tool", "arguments": "{}"},
        )
        # LLM 每次都返回 tool_calls（永不停止）
        mock_llm = _MockLLMClient(
            *[LLMResponse(content=None, tool_calls=[tool_call]) for _ in range(5)]
        )
        ctx = self._make_context(mock_llm)

        result = await worker.process("一直查", ctx)

        assert result.success is True
        assert "已达到处理上限" in result.response
        assert mock_llm.call_count == 3  # 只调了 MAX_REACT_ROUNDS 次

    @pytest.mark.asyncio
    async def test_llm_call_failure(self):
        """LLM 调用异常 → WorkerResult(error=...)。"""

        class _FailingLLM:
            async def chat_with_tools(self, **kwargs: Any) -> LLMResponse:
                raise RuntimeError("API timeout")

        worker = _ReactWorker()
        ctx = self._make_context(llm=_FailingLLM())  # type: ignore

        result = await worker.process("hello", ctx)
        assert result.success is False
        assert "API timeout" in (result.error or "")

    @pytest.mark.asyncio
    async def test_multiple_tool_calls_in_one_round(self):
        """单次 LLM 返回多个 tool_calls → 全部执行并追加到消息。"""
        worker = _ReactWorker()
        tool1 = ToolCall(
            id="call_1",
            function={"name": "test_tool", "arguments": '{"query": "a"}'},
        )
        tool2 = ToolCall(
            id="call_2",
            function={"name": "test_tool", "arguments": '{"query": "b"}'},
        )
        mock_llm = _MockLLMClient(
            LLMResponse(content=None, tool_calls=[tool1, tool2]),
            LLMResponse(content="两个工具都执行完了。"),
        )
        ctx = self._make_context(mock_llm)

        result = await worker.process("多工具", ctx)

        assert result.success is True
        assert mock_llm.call_count == 2
        # trace: llm + 2*(tool_execution+tool_result) + llm = 6
        assert len(result.trace_steps) == 6
