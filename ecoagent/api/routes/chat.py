"""Chat 路由 — POST /api/chat 对话接口（含并发保护与超时）。"""

from __future__ import annotations

import asyncio
import logging
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from langchain_core.messages import HumanMessage

from ecoagent.api.deps import (
    create_tool_registry,
    get_db,
    get_graph,
    get_llm_client,
    get_settings,
    get_trace_store,
)
from ecoagent.api.schemas import ChatHistoryResponse, ChatRequest, ChatResponse, MessageItem

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat")

# ── 并发锁：同 thread_id 的串行化，防止 graph 状态竞争 ──
_thread_locks: dict[str, asyncio.Lock] = {}
_CHAT_TIMEOUT = 60  # graph.ainvoke 超时秒数
_LOCK_ACQUIRE_TIMEOUT = 60  # 等待锁的超时秒数


@router.post("/")
async def chat_handler(
    request: ChatRequest,
    db=Depends(get_db),
    graph=Depends(get_graph),
    llm=Depends(get_llm_client),
    trace_store=Depends(get_trace_store),
    settings=Depends(get_settings),
) -> ChatResponse:
    """处理用户聊天消息，调用 Supervisor graph 生成回复。

    同一 thread_id 的请求串行执行（asyncio.Lock），
    graph.ainvoke 超时 60s → 504。
    """
    # ── thread_id ──
    thread_id = request.thread_id or uuid4().hex[:12]

    # ── 获取/创建 thread 锁 ──
    if thread_id not in _thread_locks:
        _thread_locks[thread_id] = asyncio.Lock()

    lock = _thread_locks[thread_id]
    try:
        await asyncio.wait_for(lock.acquire(), timeout=_LOCK_ACQUIRE_TIMEOUT)

        # ── Tool registry ──
        tool_registry = create_tool_registry(db)  # type: ignore[arg-type]

        # ── Init state ──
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

        # ── Invoke graph（带超时）──
        try:
            result = await asyncio.wait_for(
                graph.ainvoke(init_state, config),
                timeout=_CHAT_TIMEOUT,
            )
        except asyncio.TimeoutError:
            logger.warning("Chat request timed out for thread %s", thread_id)
            raise HTTPException(status_code=504, detail="Chat request timed out")

        final_response = result.get("_final_response", "")
        messages = result.get("messages", [])

        # ── Save trace ──
        trace_store[thread_id] = {
            "result": result,
            "config": config,
        }

        return ChatResponse(response=final_response, thread_id=thread_id)

    finally:
        # ── 清理锁 ──
        if lock.locked():
            lock.release()
        _thread_locks.pop(thread_id, None)


def _message_to_item(msg) -> MessageItem:
    """将 LangChain 消息转换为 MessageItem。"""
    role = getattr(msg, "type", "unknown")
    content = getattr(msg, "content", "")
    if isinstance(content, list):
        content = " ".join(
            c.get("text", "") if isinstance(c, dict) else str(c) for c in content
        )
    return MessageItem(role=role, content=str(content or ""))


@router.get("/history/{thread_id}")
async def chat_history_handler(
    thread_id: str,
    graph=Depends(get_graph),
    trace_store=Depends(get_trace_store),
) -> ChatHistoryResponse:
    """获取指定 thread_id 的对话历史。

    优先从 graph checkpoint 加载；
    若无 checkpointer，回退到 trace_store 查询。
    """
    config = {"configurable": {"thread_id": thread_id}}

    # ── 路径 1: graph checkpoint ──
    try:
        snapshot = await graph.aget_state(config)
        raw_messages = snapshot.get("messages", [])
        messages = [_message_to_item(m) for m in raw_messages]
        return ChatHistoryResponse(thread_id=thread_id, messages=messages)
    except (ValueError, AttributeError, NotImplementedError):
        pass

    # ── 路径 2: trace_store 回退 ──
    trace = trace_store.get(thread_id)
    if trace:
        raw_messages = trace.get("result", {}).get("messages", [])
        messages = [_message_to_item(m) for m in raw_messages]
        return ChatHistoryResponse(thread_id=thread_id, messages=messages)

    return ChatHistoryResponse(thread_id=thread_id, messages=[])
