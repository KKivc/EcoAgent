"""Tests — BaseWorkerAgent data structures (Slice 1)"""
from __future__ import annotations

import pytest

from ecoagent.agent.agents.base import WorkerContext, WorkerResult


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
