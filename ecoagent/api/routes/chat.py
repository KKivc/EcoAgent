"""Chat 路由 — POST /api/chat 对话接口。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from ecoagent.api.deps import (
    create_tool_registry,
    get_db,
    get_graph,
    get_llm_client,
    get_settings,
    get_trace_store,
)
from ecoagent.api.schemas import ChatRequest, ChatResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat")


@router.post("/")
async def chat_handler(
    request: ChatRequest,
    db=Depends(get_db),
    graph=Depends(get_graph),
    llm=Depends(get_llm_client),
    trace_store=Depends(get_trace_store),
    settings=Depends(get_settings),
) -> ChatResponse:
    """处理用户聊天消息，调用 Supervisor graph 生成回复。"""
    # ── thread_id ──
    from uuid import uuid4

    thread_id = request.thread_id or uuid4().hex[:12]

    # ── Tool registry ──
    tool_registry = create_tool_registry(db)  # type: ignore[arg-type]

    # ── Init state ──
    from langchain_core.messages import HumanMessage

    init_state = {
        "messages": [HumanMessage(content=request.message)],
        "times": 0,
        "routing_decision": None,
        "plan": None,
        "worker_results": {},
        "current_phase": "routing",
        "_final_response": "",
    }

    # ── Config ──
    config = {
        "configurable": {
            "thread_id": thread_id,
            "_tool_registry": tool_registry,
            "_llm_client": llm,
            "_db_session": db,
            "_config": {
                "api_key": settings.get("api_key", ""),
                "model": settings.get("model", ""),
            },
        }
    }

    # ── Invoke graph ──
    result = await graph.ainvoke(init_state, config)
    final_response = result.get("_final_response", "")
    messages = result.get("messages", [])

    # ── Save trace ──
    trace_store[thread_id] = {
        "result": result,
        "config": config,
    }

    return ChatResponse(response=final_response, thread_id=thread_id)
