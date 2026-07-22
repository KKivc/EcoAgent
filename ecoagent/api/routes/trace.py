"""Trace 路由 — GET /api/trace/{thread_id} trace 详情。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException

from ecoagent.api.deps import get_trace_store
from ecoagent.api.schemas import TraceResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/trace")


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
        config=trace.get("config"),
    )
