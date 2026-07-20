"""Supervisor 路由 Node — 意图分析与 Worker 分派决策"""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import BaseMessage as LangChainBaseMessage

from ecoagent.agent.state import SupervisorState
from ecoagent.infra.llm import LLMClient, Message


# ── 路由提示词 ────────────────────────────────────────


ROUTING_SYSTEM_PROMPT = """你是一个电商客服系统的意图路由分类器。

请判断用户意图属于以下哪个类别：
- product: 商品咨询（搜索、比较、推荐、详情、价格）
- order: 订单售后（查询、退换货、物流追踪、取消订单）
- policy: 政策咨询（退换货政策、配送说明、会员权益）
- mixed: 综合问题（同时涉及多个类别）
- general: 其他（问候、闲聊、无法归类的请求）

判断原则：
1. 优先单一类别，除非确实明显涉及多个领域
2. general 用于无法归类的输入或纯问候
3. 结合对话历史上下文消歧
4. 如果用户同时提到多个类别（如查订单+搜商品），使用 mixed

输出格式（仅返回 JSON，不要有其他内容）：
- 单一类别：{{"decision": "product"}}
- 混合类别：{{"decision": "mixed", "plan": ["order", "product"]}}
  （plan 数组按优先级降序排列，最紧急的在前）

对话历史：
{chat_history}

用户输入：{user_input}"""


def _format_chat_history(messages: list[LangChainBaseMessage]) -> str:
    """将对话历史格式化为文本。"""
    parts = []
    for m in messages:
        role = getattr(m, "type", "unknown")
        content = m.content or "" if hasattr(m, "content") else ""
        if content:
            parts.append(f"{role}: {content}")
    return "\n".join(parts) if parts else "(无历史)"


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

    Args:
        messages: 对话历史（LangChain BaseMessage 列表）。
        llm_client: LLM 客户端。

    Returns:
        (decision, plan) 元组。
    """
    # 分离最后一条用户消息和历史
    user_input = ""
    chat_history = list(messages)

    if messages:
        last_msg = messages[-1]
        if hasattr(last_msg, "content") and last_msg.content:
            user_input = last_msg.content

    # 格式化历史（排除最后一条 user 消息）
    history_text = _format_chat_history(chat_history[:-1]) if len(chat_history) > 1 else "(无历史)"

    prompt = ROUTING_SYSTEM_PROMPT.format(
        chat_history=history_text,
        user_input=user_input,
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

    Args:
        llm_client: LLM 客户端。

    Returns:
        一个 async 函数，接受 SupervisorState 返回 state update dict。
    """

    async def _node(state: SupervisorState) -> dict[str, Any]:
        messages = state["messages"]
        decision, plan = await route_intent(messages, llm_client)

        update: dict[str, Any] = {
            "routing_decision": decision,
            "plan": plan if decision == "mixed" else None,
            "times": state.get("times", 0) + 1,
        }

        if decision in ("product", "order", "policy", "mixed"):
            update["current_phase"] = "executing"
        else:
            update["current_phase"] = "synthesizing"

        return update

    return _node
