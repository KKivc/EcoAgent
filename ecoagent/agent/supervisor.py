"""Supervisor 路由 Node — LLM 意图路由分类"""

from __future__ import annotations

import json
import logging
import re
import sys
import time
from datetime import datetime, timezone
from typing import Any

from langchain_core.messages import BaseMessage as LangChainBaseMessage

from ecoagent.agent.state import SupervisorState
from ecoagent.infra.llm import LLMClient, Message
from ecoagent.infra.prompts import ROUTING_SYSTEM_PROMPT

logger = logging.getLogger(__name__)


def _format_chat_history(messages: list[LangChainBaseMessage]) -> str:
    """将对话历史格式化为文本。"""
    parts = []
    for m in messages:
        role = getattr(m, "type", "unknown")
        content = m.content or "" if hasattr(m, "content") else ""
        if content:
            parts.append(f"{role}: {content}")
    return "\n".join(parts) if parts else "(无历史)"


def _extract_last_user_input(messages: list[LangChainBaseMessage]) -> str:
    """从对话消息中提取最后一条用户输入。"""
    for m in reversed(messages):
        if hasattr(m, "type") and m.type == "human":
            return m.content or ""
    return ""


# ── 路由逻辑 ─────────────────────────────────────────


def _parse_routing_response(content: str) -> tuple[str, float, list[str] | None]:
    """解析 LLM 返回的路由决策 JSON。

    Returns:
        (decision, confidence, plan) — decision 为 product/order/policy/mixed/general，
        confidence 为 0.0 ~ 1.0，plan 仅在 mixed 时有值。
    """
    if not content or not content.strip():
        return "general", 0.0, None

    # 尝试从 JSON 代码块中提取
    # 使用 DOTALL 使 . 能匹配换行，贪婪匹配取第一个 { 到最后一个 }
    json_match = re.search(r"\{.*?\}", content.strip(), re.DOTALL)
    if not json_match:
        # 尝试纯文本回退（简化版关键字匹配）— 置信度低
        text = content.strip().lower()
        for keyword in ("product", "order", "policy", "mixed", "general"):
            if keyword in text:
                return keyword, 0.4, None
        return "general", 0.0, None

    try:
        data = json.loads(json_match.group())
    except json.JSONDecodeError:
        return "general", 0.0, None

    decision = data.get("decision", "general")
    confidence = data.get("confidence", 0.5)
    plan = data.get("plan")

    # 校验 decision 值
    if decision not in ("product", "order", "policy", "mixed", "general"):
        return "general", 0.0, None

    if decision != "mixed":
        plan = None

    # 钳制 confidence 到 [0.0, 1.0]
    confidence = max(0.0, min(1.0, confidence))

    return decision, confidence, plan


async def route_intent(
    messages: list[LangChainBaseMessage],
    llm_client: LLMClient,
    user_context: dict | None = None,
) -> tuple[str, float, list[str] | None]:
    """分析用户意图，返回 (routing_decision, confidence, plan)。

    调用 LLM 进行路由分类。
    可选注入 user_context（画像 + 记忆）到路由 prompt。

    Args:
        messages: 对话历史（LangChain BaseMessage 列表）。
        llm_client: LLM 客户端。
        user_context: 可选字典，包含 profile（str）和 memories（list[str]）。

    Returns:
        (decision, confidence, plan) 元组。
    """
    # 分离最后一条用户消息和历史
    chat_history = list(messages)
    user_input = _extract_last_user_input(messages)
    history_text = _format_chat_history(chat_history[:-1]) if len(chat_history) > 1 else "(无历史)"

    prompt = ROUTING_SYSTEM_PROMPT.replace("{chat_history}", history_text).replace(
        "{user_input}", user_input
    )

    # 注入用户上下文（画像 + 记忆）
    if user_context:
        context_lines = []
        profile = user_context.get("profile", "")
        if profile:
            context_lines.append(f"## 当前用户信息\n{profile}")
        memories = user_context.get("memories", [])
        if memories:
            memory_text = "\n".join(f"- {m}" for m in memories)
            context_lines.append(f"## 相关记忆\n{memory_text}")
        if context_lines:
            prompt += "\n\n" + "\n\n".join(context_lines)

    infra_messages = [Message(role="user", content=prompt)]

    try:
        response = await llm_client.chat(messages=infra_messages)
    except Exception:
        return "general", 0.0, None

    return _parse_routing_response(response.content)


# ── 图 Node 工厂 ─────────────────────────────────────


def supervisor_routing_node(
    llm_client: LLMClient,
) -> Any:
    """创建 Supervisor 路由 Node 的工厂函数。

    调用 LLM 对用户输入进行意图分类（product/order/policy/mixed/general）。

    Args:
        llm_client: LLM 客户端。

    Returns:
        一个 async 函数，接受 SupervisorState 返回 state update dict。
    """

    async def _node(state: SupervisorState) -> dict[str, Any]:
        messages = state.get("messages", [])

        # ── 获取最后一条用户消息（用于 intent tracking） ──
        original_query = ""
        for m in reversed(messages):
            if hasattr(m, "type") and m.type == "human":
                original_query = m.content or ""
                break

        # ── 读取注入的上下文（画像 + 检索记忆） ──
        wm = state.get("working_memory") or {}
        injected_context = wm.get("injected_context") or {}

        # ── LLM 路由 ──
        _t0 = time.monotonic()
        decision, confidence, new_plan = await route_intent(
            messages, llm_client, user_context=injected_context
        )
        _routing_ms = (time.monotonic() - _t0) * 1000
        sys.stderr.write(
            f"[DIAG] Route: decision={decision} confidence={confidence:.3f} "
            f"plan={new_plan} latency={_routing_ms:.0f}ms query={original_query[:60]}\n"
        )
        sys.stderr.flush()

        update: dict[str, Any] = {
            "routing_decision": decision,
            "plan": new_plan if decision == "mixed" else None,
            "times": state.get("times", 0) + 1,
            "working_memory": {
                "intent": {
                    "label": decision,
                    "original_query": original_query,
                    "confidence": confidence,
                    "resolved_at": datetime.now(timezone.utc).isoformat(),
                },
                "_node_timing": {"routing_ms": _routing_ms},
            },
        }

        if decision in ("product", "order", "policy", "mixed"):
            update["current_phase"] = "executing"
        else:
            update["current_phase"] = "synthesizing"

        return update

    return _node
