"""Chat 路由 — POST /api/chat 对话接口（含并发保护与超时）。"""

from __future__ import annotations

import asyncio
import logging
import time
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from ecoagent.api.deps import (
    create_tool_registry,
    get_db,
    get_graph,
    get_llm_client,
    get_memory_plugin,
    get_config,
    get_trace_store,
)
from ecoagent.api.schemas import ChatHistoryResponse, ChatRequest, ChatResponse, MessageItem

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat")

# ── 并发锁：同 thread_id 的串行化，防止 graph 状态竞争 ──
_thread_locks: dict[str, asyncio.Lock] = {}
"""并发锁：同 thread_id 的请求串行化。

注意：asyncio.Lock 仅在同一事件循环内生效。
多 uvicorn worker（--workers N）部署时各 worker 有独立字典，无法跨进程互斥。
生产环境需改用 Redis 等外部锁。
"""
_CHAT_TIMEOUT = 60  # graph.ainvoke 超时秒数
_LOCK_ACQUIRE_TIMEOUT = 60  # 等待锁的超时秒数


@router.post("/")
async def chat_handler(
    request: ChatRequest,
    db=Depends(get_db),
    graph=Depends(get_graph),
    llm=Depends(get_llm_client),
    memory=Depends(get_memory_plugin),
    trace_store=Depends(get_trace_store),
    config=Depends(get_config),
) -> ChatResponse:
    """处理用户聊天消息，调用 Supervisor graph 生成回复。

    同一 thread_id 的请求串行执行（asyncio.Lock），
    graph.ainvoke 超时 60s → 504。
    """
    # ── graph 就绪检查 ──
    if graph is None:
        raise HTTPException(status_code=503, detail="Supervisor graph is not initialized")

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

        # ── Memory: inject user profile ──
        user_profile = None
        if memory is not None:
            user_profile = await memory.inject_user_profile(1)

        # ── Init state ──
        init_messages: list = []
        if user_profile:
            init_messages.append(SystemMessage(content=user_profile))
        init_messages.append(HumanMessage(content=request.message))

        init_state = {
            "messages": init_messages,
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
            "_final_response": "",
            "working_memory": {
                "intent": {},
                "entities": {},
                "execution": {"phase": "routing", "errors": []},
                "reasoning_trail": [],
            },
        }

        # ── Config ──
        config = {
            "configurable": {
                "thread_id": thread_id,
                "_tool_registry": tool_registry,
                "_llm_client": llm,
                "_db_session": db,
                "_config": {
                    "api_key": config.llm_api_key,
                    "model": config.llm_model,
                },
            }
        }

        # ── Invoke graph（带超时）──
        _start_time = time.monotonic()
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

        # ── Memory: save exchange ──
        if memory is not None:
            await memory.save_exchange(thread_id, request.message, final_response)

        # ── Save trace（含 AIMessage 以支持 history 回退路径）──
        trace_messages = list(messages)
        if final_response:
            trace_messages.append(AIMessage(content=final_response))
        trace_store[thread_id] = {
            "result": {**result, "messages": trace_messages},
            "config": config,
            "latency_ms": (time.monotonic() - _start_time) * 1000,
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
        parts = []
        for c in content:
            if isinstance(c, dict):
                ctype = c.get("type", "unknown")
                if ctype == "text":
                    parts.append(c.get("text", ""))
                elif ctype == "image_url":
                    parts.append("[图片]")
                elif ctype == "tool_use":
                    parts.append("[工具调用]")
                elif ctype == "tool_result":
                    parts.append("[工具结果]")
                else:
                    parts.append(f"[{ctype}]")
            else:
                parts.append(str(c))
        content = " ".join(parts)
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
    if graph is None:
        raise HTTPException(status_code=503, detail="Supervisor graph is not initialized")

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
