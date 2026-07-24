"""Chat API 集成测试。"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from ecoagent.api.deps import (
    get_db,
    get_graph,
    get_llm_client,
    get_memory_tool,
    get_config,
    get_trace_store,
)
from ecoagent.api.main import app


@pytest.fixture
def mock_deps():
    """Override all chat endpoint dependencies with mocks.

    Returns a dict of mocks that tests can access for assertions.
    """
    trace_store: dict[str, dict] = {}

    mock_graph = AsyncMock()
    mock_graph.ainvoke.return_value = {
        "_final_response": "你好，我是 EcoAgent，请问有什么可以帮您？",
        "messages": [],
    }

    mock_llm = AsyncMock()

    from types import SimpleNamespace

    mock_config = SimpleNamespace(llm_api_key="", llm_model="")

    overrides = {
        get_graph: lambda: mock_graph,
        get_llm_client: lambda: mock_llm,
        get_trace_store: lambda: trace_store,
        get_config: lambda: mock_config,
        get_db: lambda: AsyncMock(),
        get_memory_tool: lambda: None,
    }
    app.dependency_overrides.update(overrides)

    yield {
        "trace_store": trace_store,
        "mock_graph": mock_graph,
        "mock_llm": mock_llm,
        "mock_config": mock_config,
    }

    app.dependency_overrides.clear()


class TestChatEndpoint:
    """POST /api/chat 端点测试。"""

    def test_chat_valid_message_returns_200(self, mock_deps):
        """正常消息 → 200 + ChatResponse。"""
        with TestClient(app) as client:
            resp = client.post("/api/chat", json={"message": "你好"})
        assert resp.status_code == 200
        body = resp.json()
        assert "response" in body
        assert body["response"] == "你好，我是 EcoAgent，请问有什么可以帮您？"
        assert "thread_id" in body
        assert len(body["thread_id"]) == 12

    def test_chat_empty_message_returns_422(self, mock_deps):
        """空消息 → 422（Pydantic validation）。"""
        with TestClient(app) as client:
            resp = client.post("/api/chat", json={"message": ""})
        assert resp.status_code == 422

    def test_chat_without_thread_id_generates_new(self, mock_deps):
        """无 thread_id → 服务端生成 12 个 hex 字符的 thread_id。"""
        with TestClient(app) as client:
            resp = client.post("/api/chat", json={"message": "hi"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["thread_id"] is not None
        assert len(body["thread_id"]) == 12
        # hex chars only
        assert all(c in "0123456789abcdef" for c in body["thread_id"])

    def test_chat_with_thread_id_preserves(self, mock_deps):
        """提供 thread_id → 响应中包含相同 thread_id。"""
        with TestClient(app) as client:
            resp = client.post("/api/chat", json={"message": "hi", "thread_id": "my-test-id"})
        assert resp.status_code == 200
        assert resp.json()["thread_id"] == "my-test-id"

    def test_chat_timeout_returns_504(self, mock_deps):
        """graph.ainvoke 超时 → 504。"""
        mock_deps["mock_graph"].ainvoke = AsyncMock(
            side_effect=asyncio.TimeoutError("simulated timeout")
        )
        with TestClient(app) as client:
            resp = client.post("/api/chat", json={"message": "hi"})
        assert resp.status_code == 504
        body = resp.json()
        assert "timed out" in body.get("detail", "").lower()

    def test_chat_trace_stored(self, mock_deps):
        """请求完成后，trace_store 应包含该 thread_id 的记录。"""
        with TestClient(app) as client:
            resp = client.post("/api/chat", json={"message": "hello"})
        assert resp.status_code == 200
        thread_id = resp.json()["thread_id"]
        assert thread_id in mock_deps["trace_store"]
        assert "result" in mock_deps["trace_store"][thread_id]

    def test_chat_memory_tool_none_does_not_crash(self, mock_deps):
        """memory_tool 为 None → graph 内部静默跳过，不报错。"""
        with TestClient(app) as client:
            resp = client.post("/api/chat", json={"message": "测试跳过"})
        assert resp.status_code == 200
        body = resp.json()
        assert "测试跳过" not in body["response"]  # 正常返回不受影响


class TestChatHistory:
    """GET /api/chat/history/{thread_id} 端点测试。"""

    def make_snapshot(self, messages: list | None = None):
        """创建一个模拟的 StateSnapshot，使 .get(key) 行为与 LangGraph 一致。"""
        from collections.abc import Mapping

        values = {
            "messages": messages or [],
            "_final_response": "done",
            "current_phase": "done",
        }

        class FakeSnapshot(Mapping):
            def __init__(self, data):
                self._data = data

            def __getitem__(self, key):
                return self._data[key]

            def __iter__(self):
                return iter(self._data)

            def __len__(self):
                return len(self._data)

        return FakeSnapshot(values)

    def test_existing_thread_returns_messages(self, mock_deps):
        """已有 thread_id → 200 + messages 列表。"""
        from langchain_core.messages import HumanMessage, AIMessage

        messages = [
            HumanMessage(content="你好"),
            AIMessage(content="你好！请问有什么可以帮您的？"),
        ]
        snapshot = self.make_snapshot(messages)
        mock_deps["mock_graph"].aget_state = AsyncMock(return_value=snapshot)

        with TestClient(app) as client:
            resp = client.get("/api/chat/history/test-thread-1")
        assert resp.status_code == 200
        body = resp.json()
        assert body["thread_id"] == "test-thread-1"
        assert len(body["messages"]) == 2
        assert body["messages"][0]["role"] == "human"
        assert body["messages"][0]["content"] == "你好"
        assert body["messages"][1]["role"] == "ai"
        assert body["messages"][1]["content"] == "你好！请问有什么可以帮您的？"

    def test_nonexistent_thread_returns_empty(self, mock_deps):
        """不存在 thread_id → 200 + 空 messages 列表。"""
        mock_deps["mock_graph"].aget_state = AsyncMock(side_effect=ValueError("not found"))

        with TestClient(app) as client:
            resp = client.get("/api/chat/history/ghost-thread")
        assert resp.status_code == 200
        body = resp.json()
        assert body["thread_id"] == "ghost-thread"
        assert body["messages"] == []

    def test_no_checkpointer_fallback_to_trace_store(self, mock_deps):
        """graph 无 aget_state 时回退到 trace_store。"""
        mock_deps["trace_store"]["trace-test-1"] = {
            "result": {
                "_final_response": "fallback reply",
                "messages": [],
            },
        }
        # aget_state 抛出 AttributeError → 回退路径
        mock_deps["mock_graph"].aget_state = AsyncMock(
            side_effect=AttributeError("no checkpointer")
        )

        with TestClient(app) as client:
            resp = client.get("/api/chat/history/trace-test-1")
        assert resp.status_code == 200
        body = resp.json()
        assert body["thread_id"] == "trace-test-1"
        # 回退路径返回空列表（trace_store 只有 result 没有 messages 内容）
        assert body["messages"] == []
