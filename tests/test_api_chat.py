"""Chat API 集成测试。"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from ecoagent.api.deps import get_graph, get_llm_client, get_settings, get_trace_store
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
    mock_settings = {}

    overrides = {
        get_graph: lambda: mock_graph,
        get_llm_client: lambda: mock_llm,
        get_trace_store: lambda: trace_store,
        get_settings: lambda: mock_settings,
    }
    app.dependency_overrides.update(overrides)

    yield {
        "trace_store": trace_store,
        "mock_graph": mock_graph,
        "mock_llm": mock_llm,
        "mock_settings": mock_settings,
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

    def test_chat_different_threads_isolated(self, mock_deps):
        """不同 thread_id 的请求应互不干扰。"""
        with TestClient(app) as client:
            r1 = client.post("/api/chat", json={"message": "a", "thread_id": "t1"})
            r2 = client.post("/api/chat", json={"message": "b", "thread_id": "t2"})
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r1.json()["thread_id"] == "t1"
        assert r2.json()["thread_id"] == "t2"
