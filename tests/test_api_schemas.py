"""Schema 验证测试 — Pydantic v2 模型边界条件。"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from ecoagent.api.schemas import (
    ChatHistoryResponse,
    ChatRequest,
    ChatResponse,
    ErrorResponse,
    MessageItem,
)


class TestChatRequest:
    def test_valid_minimal(self):
        """最小合法输入。"""
        req = ChatRequest(message="hello")
        assert req.message == "hello"
        assert req.thread_id is None

    def test_valid_with_thread_id(self):
        """带 thread_id 的合法输入。"""
        req = ChatRequest(message="hello", thread_id="abc123")
        assert req.message == "hello"
        assert req.thread_id == "abc123"

    def test_empty_message_raises(self):
        """空 message 应触发验证错误。"""
        with pytest.raises(ValidationError):
            ChatRequest(message="")

    def test_message_too_long_default(self):
        """超长 message（默认未设 max_length，只测不合理边界）。"""
        req = ChatRequest(message="x" * 100_000)
        assert len(req.message) == 100_000


class TestChatResponse:
    def test_valid(self):
        resp = ChatResponse(response="hi", thread_id="t1")
        assert resp.response == "hi"
        assert resp.thread_id == "t1"

    def test_empty_response(self):
        """空 response 是合法的（LLM 可能返回空）。"""
        resp = ChatResponse(response="", thread_id="t1")
        assert resp.response == ""


class TestErrorResponse:
    def test_default_code(self):
        err = ErrorResponse(detail="bad")
        assert err.detail == "bad"
        assert err.code == "UNKNOWN"

    def test_custom_code(self):
        err = ErrorResponse(detail="timeout", code="TIMEOUT")
        assert err.code == "TIMEOUT"


class TestMessageItem:
    def test_valid(self):
        item = MessageItem(role="user", content="hello")
        assert item.role == "user"
        assert item.content == "hello"

    def test_empty_content(self):
        item = MessageItem(role="assistant", content="")
        assert item.content == ""


class TestChatHistoryResponse:
    def test_valid(self):
        resp = ChatHistoryResponse(
            thread_id="t1",
            messages=[MessageItem(role="user", content="hi")],
        )
        assert resp.thread_id == "t1"
        assert len(resp.messages) == 1

    def test_empty_messages(self):
        resp = ChatHistoryResponse(thread_id="t1", messages=[])
        assert resp.messages == []
