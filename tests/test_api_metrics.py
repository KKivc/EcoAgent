"""Metrics API 测试 — GET /api/metrics。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from ecoagent.api.deps import get_trace_store
from ecoagent.api.main import app


def _make_data_store() -> dict:
    """创建含 3 条预置数据的 trace_store。"""
    return {
        "t1": {
            "result": {
                "_final_response": "回复1",
                "worker_results": {
                    "product": {"response": "商品1", "error": None, "trace_steps": []},
                },
            },
            "latency_ms": 100.0,
        },
        "t2": {
            "result": {
                "_final_response": "回复2",
                "worker_results": {
                    "order": {"response": "订单1", "error": None, "trace_steps": []},
                    "product": {"response": "商品2", "error": None, "trace_steps": []},
                },
            },
            "latency_ms": 200.0,
        },
        "t3": {
            "result": {
                "_final_response": "回复3",
                "worker_results": {
                    "product": {"response": "", "error": "API error", "trace_steps": []},
                },
            },
            "latency_ms": 300.0,
        },
    }


class TestMetricsEndpoint:
    """GET /api/metrics 端点测试。"""

    def test_empty_store_returns_zeros(self):
        """空 store → 全 0 / 空值。"""
        app.dependency_overrides[get_trace_store] = lambda: {}
        with TestClient(app) as client:
            resp = client.get("/api/metrics")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total_calls"] == 0
        assert body["avg_latency_ms"] == 0.0
        assert body["p95_latency_ms"] == 0.0
        assert body["total_tokens"] == 0
        assert body["avg_tokens_per_call"] == 0.0
        assert body["worker_call_counts"] == {}
        assert body["error_count"] == 0
        app.dependency_overrides.clear()

    def test_store_with_data_returns_aggregated(self):
        """有数据 → 正确聚合。"""
        app.dependency_overrides[get_trace_store] = _make_data_store
        with TestClient(app) as client:
            resp = client.get("/api/metrics")
        assert resp.status_code == 200
        body = resp.json()

        # total_calls = 3 traces
        assert body["total_calls"] == 3

        # avg_latency_ms = (100 + 200 + 300) / 3 = 200
        assert body["avg_latency_ms"] == 200.0

        # p95: sorted [100, 200, 300], idx=ceil(0.95*3)-1=2 → 300
        assert body["p95_latency_ms"] == 300.0

        # worker_call_counts: product=3 times, order=1 time
        assert body["worker_call_counts"]["product"] == 3
        assert body["worker_call_counts"]["order"] == 1

        # error_count: t3 has an error
        assert body["error_count"] == 1

        # total_tokens not tracked yet → 0
        assert body["total_tokens"] == 0
        assert body["avg_tokens_per_call"] == 0.0
        app.dependency_overrides.clear()
