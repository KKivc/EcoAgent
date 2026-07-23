"""Trace 路由 — GET /api/trace/{thread_id} trace 详情。

支持两个数据源：
1. reasoning_trail（优先）— 从 Agent 推理轨迹生成的结构化 trace
2. trace_store 回退 — 原有的内存 store
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from ecoagent.api.deps import get_trace_store
from ecoagent.api.schemas import TraceResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/trace")


def _sanitize_config(config: dict[str, Any] | None) -> dict[str, Any] | None:
    """过滤 config 中的不可序列化对象和敏感字段。"""
    if not config:
        return config

    safe: dict[str, Any] = {}
    configurable = config.get("configurable", {})
    if isinstance(configurable, dict):
        safe_configurable: dict[str, Any] = {}
        if "thread_id" in configurable:
            safe_configurable["thread_id"] = configurable["thread_id"]
        inner = configurable.get("_config", {})
        if isinstance(inner, dict):
            safe_configurable["_config"] = {
                k: v for k, v in inner.items() if k.lower() != "api_key"
            }
        safe["configurable"] = safe_configurable

    return safe


def _build_trace_from_reasoning_trail(result: dict) -> dict[str, Any]:
    """从 working_memory.reasoning_trail 构建 trace 详情。"""
    wm = result.get("working_memory", {}) or {}
    trail = wm.get("reasoning_trail", []) or []

    trace_result: dict[str, Any] = {
        "response": result.get("_final_response", ""),
        "routing_decision": result.get("routing_decision"),
        "reasoning_trail": trail,
    }

    # 从 trail 中提取 summary stats
    routing_steps = [s for s in trail if s.get("type") == "routing"]
    execution_steps = [s for s in trail if s.get("type") == "execution"]
    tool_steps = [s for s in trail if s.get("type") == "tool_call"]

    trace_result["summary"] = {
        "total_steps": len(trail),
        "routing_count": len(routing_steps),
        "execution_count": len(execution_steps),
        "tool_call_count": len(tool_steps),
    }

    # 按类型拆分 steps 供 trace dashboard 消费
    trace_result["steps"] = [
        {
            "type": s.get("type", "unknown"),
            "description": s.get("description", ""),
            "input": s.get("input_summary", ""),
            "output": s.get("output_summary", ""),
            "latency_ms": s.get("latency_ms", 0),
        }
        for s in trail
    ]

    return trace_result


@router.get("/{thread_id}")
async def get_trace(
    thread_id: str,
    trace_store=Depends(get_trace_store),
) -> TraceResponse:
    """获取指定 thread_id 的 trace 详情。

    查找顺序：
    1. 从 trace_store 读取结果中的 reasoning_trail（优先）
    2. 回退到 trace_store 的原始记录
    3. 都不存在 → 404
    """
    trace = trace_store.get(thread_id)
    if trace is None:
        raise HTTPException(
            status_code=404,
            detail=f"Trace not found: {thread_id}",
        )

    result = trace.get("result", {})
    wm = result.get("working_memory", {}) or {}
    trail = wm.get("reasoning_trail", []) or []

    if trail:
        # 路径 1: reasoning_trail 非空 → 从中构造 trace
        trace_result = _build_trace_from_reasoning_trail(result)
        return TraceResponse(
            thread_id=thread_id,
            result=trace_result,
            config=_sanitize_config(trace.get("config")),
        )

    # 路径 2: 回退到原始 trace_store 记录
    return TraceResponse(
        thread_id=thread_id,
        result=result,
        config=_sanitize_config(trace.get("config")),
    )
