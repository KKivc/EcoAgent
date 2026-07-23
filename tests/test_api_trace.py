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


class TestTraceReasoningTrail:
    """Trace reasoning_trail 路径测试。"""

    def test_reasoning_trail_path_if_present(self):
        """reasoning_trail 存在时走推理轨迹路径（返回 summary + steps）。"""
        store = {
            "thread-1": {
                "result": {
                    "_final_response": "这是回复",
                    "routing_decision": "product",
                    "working_memory": {
                        "reasoning_trail": [
                            {
                                "type": "routing",
                                "description": "意图路由：product",
                                "input_summary": "推荐手机",
                                "output_summary": "路由决策：product",
                                "latency_ms": 100.0,
                                "timestamp": "2026-01-01T00:00:00",
                            },
                            {
                                "type": "execution",
                                "description": "Worker 执行：product",
                                "input_summary": "推荐手机",
                                "output_summary": "商品信息",
                                "latency_ms": 500.0,
                                "timestamp": "2026-01-01T00:00:01",
                            },
                            {
                                "type": "synthesis",
                                "description": "回复合成",
                                "input_summary": "从 1 个 Worker 结果合成",
                                "output_summary": "这是回复",
                                "latency_ms": 50.0,
                                "timestamp": "2026-01-01T00:00:02",
                            },
                        ]
                    },
                },
                "config": {"configurable": {"thread_id": "thread-1"}},
            }
        }
        app.dependency_overrides[get_trace_store] = lambda: store
        with TestClient(app) as client:
            resp = client.get("/api/trace/thread-1")
        assert resp.status_code == 200
        body = resp.json()

        # 应包含 reasoning_trail 路径的数据
        result = body["result"]
        assert "reasoning_trail" in result
        assert len(result["reasoning_trail"]) == 3
        assert "summary" in result
        assert result["summary"]["total_steps"] == 3
        assert result["summary"]["routing_count"] == 1
        assert result["summary"]["execution_count"] == 1
        # steps 数组应包含 3 个步骤
        assert len(result["steps"]) == 3
        assert result["steps"][0]["type"] == "routing"
        assert result["steps"][1]["type"] == "execution"
        assert result["steps"][2]["type"] == "synthesis"

        app.dependency_overrides.clear()

    def test_fallback_when_reasoning_trail_empty(self):
        """reasoning_trail 为空时回退到原始 trace_store 路径。"""
        store = {
            "thread-1": {
                "result": {
                    "_final_response": "测试回复",
                },
                "config": {"configurable": {"thread_id": "thread-1"}},
            }
        }
        app.dependency_overrides[get_trace_store] = lambda: store
        with TestClient(app) as client:
            resp = client.get("/api/trace/thread-1")
        assert resp.status_code == 200
        body = resp.json()
        # 应返回原始 result 而不含 reasoning_trail/summary/steps
        assert "_final_response" in body["result"]
        assert "reasoning_trail" not in body["result"]
        app.dependency_overrides.clear()

    def test_fallback_when_working_memory_missing(self):
        """working_memory 不存在时回退到原始路径。"""
        store = {
            "thread-1": {
                "result": {
                    "_final_response": "没有 working_memory",
                },
                "config": None,
            }
        }
        app.dependency_overrides[get_trace_store] = lambda: store
        with TestClient(app) as client:
            resp = client.get("/api/trace/thread-1")
        assert resp.status_code == 200
        body = resp.json()
        assert body["result"]["_final_response"] == "没有 working_memory"
        assert "reasoning_trail" not in body["result"]
        app.dependency_overrides.clear()
