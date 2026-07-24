"""Chat 路由 — POST /api/chat 对话接口（含并发保护与超时）。"""

from __future__ import annotations

import asyncio
import logging
import time
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from langchain_core.messages import AIMessage, HumanMessage

from ecoagent.api.deps import (
    create_tool_registry,
    get_db,
    get_graph,
    get_llm_client,
    get_memory_tool,
    get_distiller,
    get_config,
    get_trace_store,
)
from ecoagent.api.schemas import ChatHistoryResponse, ChatRequest, ChatResponse, MessageItem
from ecoagent.infra.llm import LLMClient, Message as LLMMessage
from ecoagent.infra.prompts import SUMMARIZE_PROMPT

logger = logging.getLogger(__name__)

# Token 预算分配（共 8000）
_BUDGET_SYSTEM = 1500  # system prompt
_BUDGET_TOOLS = 500  # tools 定义
_BUDGET_SUMMARY = 1000  # 压缩后的对话状态
_BUDGET_RECENT = 3000  # 最近对话原文
_BUDGET_OUTPUT = 2000  # LLM 回复
_BUDGET_HISTORY = _BUDGET_SUMMARY + _BUDGET_RECENT  # 历史可用 4000


async def _compress_history(
    history: list,
    llm_client: LLMClient,
) -> list:
    """按 token 预算压缩对话历史为结构化 conversation state。

    超过 ``_BUDGET_HISTORY``（4000）时：
    1. 从尾部保留最近消息直到填满 ``_BUDGET_RECENT``（3000）
    2. 更早的消息用 LLM 提取为结构化 conversation state（UserMessage）
    """

    # token 计数
    def _count(m):
        text = (m.content or "") if hasattr(m, "content") else ""
        return llm_client.count_tokens(str(text))

    total = sum(_count(m) for m in history)
    if total <= _BUDGET_HISTORY:
        return history

    # 从尾部保留最近消息，直到接近 _BUDGET_RECENT
    _keep_tokens = 0
    _keep_idx = len(history)
    for i in range(len(history) - 1, -1, -1):
        _t = _count(history[i])
        if _keep_tokens + _t > _BUDGET_RECENT:
            break
        _keep_tokens += _t
        _keep_idx = i

    recent = history[_keep_idx:]
    older = history[:_keep_idx]
    if not older:
        return history

    # 构建对话文本供 LLM 提取状态
    lines = []
    for m in older:
        role = "用户" if getattr(m, "type", "") == "human" else "助手"
        content = getattr(m, "content", "") or ""
        lines.append(f"{role}：{content[:200]}")
    conversation_text = "\n".join(lines)

    try:
        msg = LLMMessage(
            role="user", content=SUMMARIZE_PROMPT.format(conversation=conversation_text)
        )
        resp = await llm_client.chat(messages=[msg], temperature=0.3, max_tokens=256)
        raw = (resp.content or "").strip()
        # 提取 JSON：去掉可能的 markdown 代码块标记
        import re as _re
        import json as _json

        _m = _re.search(r"\{.*\}", raw, _re.DOTALL)
        state = _json.loads(_m.group()) if _m else _json.loads(raw)
    except Exception:
        logger.warning("History compression failed, falling back to raw truncation")
        return recent

    if not state:
        return recent

    # 格式化为可读的 conversation state
    parts = ["[对话状态]"]
    if state.get("current_goal"):
        parts.append(f"当前目标：{state['current_goal']}")
    if state.get("decisions"):
        parts.append("已确定：" + "；".join(state["decisions"][:3]))
    if state.get("open_questions"):
        parts.append("待解决：" + "；".join(state["open_questions"][:3]))
    if state.get("constraints"):
        parts.append("约束：" + "；".join(state["constraints"][:3]))
    state_text = "\n".join(parts)

    from langchain_core.messages import HumanMessage

    return [HumanMessage(content=state_text)] + recent


router = APIRouter(prefix="/chat")

# ── 并发锁：同 thread_id 的串行化，防止 graph 状态竞争 ──
_thread_locks: dict[str, asyncio.Lock] = {}
"""并发锁：同 thread_id 的请求串行化。

注意：asyncio.Lock 仅在同一事件循环内生效。
多 uvicorn worker（--workers N）部署时各 worker 有独立字典，无法跨进程互斥。
生产环境需改用 Redis 等外部锁。
"""
_CHAT_TIMEOUT = 120  # graph.ainvoke 超时秒数
_LOCK_ACQUIRE_TIMEOUT = 60  # 等待锁的超时秒数


@router.post("")
async def chat_handler(
    request: ChatRequest,
    db=Depends(get_db),
    graph=Depends(get_graph),
    llm=Depends(get_llm_client),
    memory_tool=Depends(get_memory_tool),
    distiller=Depends(get_distiller),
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

        # ── 从 L1 ShortTermMemory 加载历史对话（三层记忆架构）──
        history_messages: list = []
        if memory_tool is not None and thread_id:
            try:
                stm_history = await memory_tool.stm.get_history(thread_id, limit=20)
                for h in stm_history:
                    role = h.get("role", "")
                    content = h.get("content", "")
                    if role == "user":
                        history_messages.append(HumanMessage(content=content))
                    elif role in ("assistant", "ai"):
                        history_messages.append(AIMessage(content=content))
                # 上下文压缩：历史 token 数 > 5000 时触发 LLM 摘要压缩
                if llm is not None:
                    history_messages = await _compress_history(history_messages, llm)
            except Exception:
                logger.warning("Failed to load STM history for %s", thread_id, exc_info=True)

        # ── Init state（压缩后的 L1 历史 + 当前用户消息）──
        init_messages = history_messages + [HumanMessage(content=request.message)]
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
                "_user_id": request.user_id or 1,
                "_tool_registry": tool_registry,
                "_memory_tool": memory_tool,
                "_distiller": distiller,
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

        # ── Save trace ──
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
