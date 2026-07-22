"""Trace 路由 — GET /api/trace/{thread_id} trace 详情。"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from ecoagent.api.deps import get_trace_store
from ecoagent.api.schemas import TraceResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/trace")


def _sanitize_config(config: dict[str, Any] | None) -> dict[str, Any] | None:
    """过滤 config 中的不可序列化对象和敏感字段。

    ChatHandler 的 config 包含 _llm_client、_db_session 等运行时对象，
    无法 JSON 序列化。此函数只保留 thread_id 和 _config 中非敏感字段。
    """
    if not config:
        return config

    safe: dict[str, Any] = {}
    configurable = config.get("configurable", {})
    if isinstance(configurable, dict):
        safe_configurable: dict[str, Any] = {}
        # 只保留 thread_id
        if "thread_id" in configurable:
            safe_configurable["thread_id"] = configurable["thread_id"]
        # _config 中去掉 api_key
        inner = configurable.get("_config", {})
        if isinstance(inner, dict):
            safe_configurable["_config"] = {
                k: v for k, v in inner.items() if k.lower() != "api_key"
            }
        safe["configurable"] = safe_configurable

    return safe


@router.get("/{thread_id}")
async def get_trace(
    thread_id: str,
    trace_store=Depends(get_trace_store),
) -> TraceResponse:
    """获取指定 thread_id 的 trace 详情。

    从 trace_store 查找该 thread_id 的记录。
    找到 → 200 + TraceResponse；未找到 → 404。
    """
    trace = trace_store.get(thread_id)
    if trace is None:
        raise HTTPException(
            status_code=404,
            detail=f"Trace not found: {thread_id}",
        )

    return TraceResponse(
        thread_id=thread_id,
        result=trace.get("result", {}),
        config=_sanitize_config(trace.get("config")),
    )
