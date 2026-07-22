"""Metrics 路由 — GET /api/metrics 统计聚合。"""

from __future__ import annotations

import logging
import math

from fastapi import APIRouter, Depends

from ecoagent.api.deps import get_trace_store
from ecoagent.api.schemas import MetricsResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/metrics")


def _p95(values: list[float]) -> float:
    """计算 P95 百分位延迟。"""
    if not values:
        return 0.0
    sorted_vals = sorted(values)
    idx = math.ceil(0.95 * len(sorted_vals)) - 1
    return sorted_vals[idx]


@router.get("/")
async def get_metrics(
    trace_store=Depends(get_trace_store),
) -> MetricsResponse:
    """获取系统级聚合统计指标。

    从 trace_store 全量遍历，实时聚合计算：
    - total_calls: 总调用次数
    - avg_latency_ms: 平均响应耗时
    - p95_latency_ms: 95% 分位耗时
    - total_tokens: 总 token 消耗
    - avg_tokens_per_call: 平均每次 token 数
    - worker_call_counts: 各 Worker 调用次数
    - error_count: 有错误的调用次数
    """
    traces = list(trace_store.values())

    if not traces:
        return MetricsResponse()

    total_calls = len(traces)
    latencies: list[float] = []
    worker_call_counts: dict[str, int] = {}
    error_count = 0
    total_tokens = 0

    for trace in traces:
        # Latency
        lat = trace.get("latency_ms", 0)
        if lat:
            latencies.append(float(lat))

        # Worker calls & errors
        worker_results = trace.get("result", {}).get("worker_results", {})
        for name, info in worker_results.items():
            if isinstance(info, dict):
                worker_call_counts[name] = worker_call_counts.get(name, 0) + 1
                if info.get("error"):
                    error_count += 1

        # Tokens
        token_count = trace.get("token_count", 0) or 0
        total_tokens += token_count

    avg_latency = sum(latencies) / len(latencies) if latencies else 0.0
    p95_latency = _p95(latencies) if latencies else 0.0
    avg_tokens = total_tokens / total_calls if total_calls else 0.0

    return MetricsResponse(
        total_calls=total_calls,
        avg_latency_ms=round(avg_latency, 2),
        p95_latency_ms=round(p95_latency, 2),
        total_tokens=total_tokens,
        avg_tokens_per_call=round(avg_tokens, 2),
        worker_call_counts=worker_call_counts,
        error_count=error_count,
    )
