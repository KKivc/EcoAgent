"""Supervisor 路由 Node — 两层路由（Level 1 规则 + Level 2 LLM）"""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import BaseMessage as LangChainBaseMessage

from ecoagent.agent.state import SupervisorState
from ecoagent.infra.llm import LLMClient, Message
from ecoagent.infra.prompts import ROUTING_SYSTEM_PROMPT
from ecoagent.infra.router_rules import apply_rules, build_rules, RoutingMatch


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


def _parse_routing_response(content: str) -> tuple[str, list[str] | None]:
    """解析 LLM 返回的路由决策 JSON。

    Returns:
        (decision, plan) — decision 为 product/order/policy/mixed/general，
        plan 仅在 mixed 时有值。
    """
    if not content or not content.strip():
        return "general", None

    # 尝试从 JSON 代码块中提取
    json_match = re.search(r"\{[^}]+\}", content.strip())
    if not json_match:
        # 尝试纯文本回退（简化版关键字匹配）
        text = content.strip().lower()
        for keyword in ("product", "order", "policy", "mixed", "general"):
            if keyword in text:
                return keyword, None
        return "general", None

    try:
        data = json.loads(json_match.group())
    except json.JSONDecodeError:
        return "general", None

    decision = data.get("decision", "general")
    plan = data.get("plan")

    # 校验 decision 值
    if decision not in ("product", "order", "policy", "mixed", "general"):
        return "general", None

    if decision != "mixed":
        plan = None

    return decision, plan


async def route_intent(
    messages: list[LangChainBaseMessage],
    llm_client: LLMClient,
) -> tuple[str, list[str] | None]:
    """分析用户意图，返回 (routing_decision, plan)。

    调用 LLM 进行路由分类。

    Args:
        messages: 对话历史（LangChain BaseMessage 列表）。
        llm_client: LLM 客户端。

    Returns:
        (decision, plan) 元组。
    """
    # 分离最后一条用户消息和历史
    chat_history = list(messages)
    user_input = _extract_last_user_input(messages)
    history_text = _format_chat_history(chat_history[:-1]) if len(chat_history) > 1 else "(无历史)"

    prompt = (
        ROUTING_SYSTEM_PROMPT.replace("{chat_history}", history_text)
        .replace("{user_input}", user_input)
    )

    infra_messages = [Message(role="user", content=prompt)]

    try:
        response = await llm_client.chat(messages=infra_messages)
    except Exception:
        return "general", None

    return _parse_routing_response(response.content)


# ── 图 Node 工厂 ─────────────────────────────────────


def supervisor_routing_node(
    llm_client: LLMClient,
) -> Any:
    """创建 Supervisor 路由 Node 的工厂函数。

    两层路由：
    - Level 1：规则匹配（问候/关键词/正则），零 LLM
    - Level 2：LLM 路由（仅当 Level 1 无明确匹配时）

    Args:
        llm_client: LLM 客户端。

    Returns:
        一个 async 函数，接受 SupervisorState 返回 state update dict。
    """

    async def _node(state: SupervisorState) -> dict[str, Any]:
        messages = state.get("messages", [])
        plan = state.get("plan") or []
        current_phase = state.get("current_phase", "routing")

        # ── 场景 A：plan 队列非空（mixed 意图的后续路由） ──
        # supervisor_routing 被再次调用，说明 plan 还有剩余
        # 但此时应走 plan_dispatch（graph 条件边处理），这里不重复 pop
        if plan:
            return {
                "current_phase": "executing",
                "times": state.get("times", 0),
            }

        # ── 提取用户输入 ──
        user_input = _extract_last_user_input(messages)

        # ── Level 1：规则匹配（零 LLM） ──
        rule_match: RoutingMatch | None = apply_rules(user_input, build_rules())
        if rule_match:
            decision = rule_match.decision
            update: dict[str, Any] = {
                "routing_decision": decision,
                "plan": None,
                "times": state.get("times", 0) + 1,
            }
            if decision in ("product", "order", "policy", "mixed"):
                update["current_phase"] = "executing"
            else:
                update["current_phase"] = "synthesizing"
            return update

        # ── Level 2：LLM 路由 ──
        decision, new_plan = await route_intent(messages, llm_client)

        update = {
            "routing_decision": decision,
            "plan": new_plan if decision == "mixed" else None,
            "times": state.get("times", 0) + 1,
        }

        if decision in ("product", "order", "policy", "mixed"):
            update["current_phase"] = "executing"
        else:
            update["current_phase"] = "synthesizing"

        return update

    return _node
