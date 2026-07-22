"""Trace API 测试 — GET /api/trace/{thread_id}。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from ecoagent.api.deps import get_trace_store
from ecoagent.api.main import app


def _make_store() -> dict:
    """创建含一条预置数据的 trace_store。"""
    return {
        "thread-1": {
            "result": {
                "_final_response": "测试回复",
                "current_phase": "done",
                "worker_results": {
                    "product": {"response": "商品信息", "error": None, "trace_steps": []},
                },
                "messages": [],
            },
            "config": {"configurable": {"thread_id": "thread-1"}},
        },
    }


class TestTraceEndpoint:
    """GET /api/trace/{thread_id} 端点测试。"""

    def test_get_existing_trace_returns_200(self):
        """存在 thread_id → 200 + 完整字段。"""
        app.dependency_overrides[get_trace_store] = _make_store
        with TestClient(app) as client:
            resp = client.get("/api/trace/thread-1")
        assert resp.status_code == 200
        body = resp.json()
        assert body["thread_id"] == "thread-1"
        assert "result" in body
        assert body["result"]["_final_response"] == "测试回复"
        assert "config" in body
        app.dependency_overrides.clear()

    def test_get_nonexistent_trace_returns_404(self):
        """不存在 thread_id → 404。"""
        app.dependency_overrides[get_trace_store] = _make_store
        with TestClient(app) as client:
            resp = client.get("/api/trace/ghost-thread")
        assert resp.status_code == 404
        assert "not found" in resp.json().get("detail", "").lower()
        app.dependency_overrides.clear()

    def test_empty_store_returns_404(self):
        """空 store → 任意 thread_id 都返回 404。"""
        app.dependency_overrides[get_trace_store] = lambda: {}
        with TestClient(app) as client:
            resp = client.get("/api/trace/any")
        assert resp.status_code == 404
        app.dependency_overrides.clear()
