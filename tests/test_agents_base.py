"""Tests — BaseWorkerAgent (Slice 1: data structures, Slice 2: abstract class)"""
from __future__ import annotations

from abc import ABC
from typing import Any

import pytest

from ecoagent.agent.agents.base import (
    BaseWorkerAgent,
    WorkerContext,
    WorkerResult,
)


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

    async def process(
        self, user_input: str, context: WorkerContext
    ) -> WorkerResult:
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

    def test_process_is_abstract(self):
        """process 是抽象方法。"""

        class MissingProcess(BaseWorkerAgent):  # type: ignore
            @property
            def name(self) -> str:
                return "x"
            @property
            def system_prompt(self) -> str:
                return ""
            @property
            def available_tools(self) -> list[str]:
                return []

        with pytest.raises(TypeError):
            MissingProcess()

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
