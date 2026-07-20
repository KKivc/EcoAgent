"""Supervisor 图构建 — build_supervisor_graph"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, StateGraph

from ecoagent.agent.state import SupervisorState
from ecoagent.agent.supervisor import supervisor_routing_node
from ecoagent.infra.llm import LLMClient


# ── 图 Node 函数 ─────────────────────────────────────


async def _synthesize(state: SupervisorState) -> dict[str, Any]:
    """合成节点 — 生成最终回复。

    当前为占位实现（Task 3.4 将集成 LLM 回复合成），
    仅标记 current_phase = "done" 结束流程。
    """
    # TODO(Task 3.4): 整合 worker_results 生成统一回复
    return {"current_phase": "done"}


# ── 条件路由 ─────────────────────────────────────────


def _decide_next(state: SupervisorState) -> str:
    """根据 state 决定 supervisor_routing 的下一个节点。

    Returns:
        节点名称："synthesize"、"execute_product"、"execute_order" 等。
    """
    phase = state.get("current_phase", "routing")
    decision = state.get("routing_decision", "general")

    if phase == "synthesizing":
        return "synthesize"

    if decision == "general":
        return "synthesize"

    # product / order / policy / mixed
    # 无 Worker 时走 synthesize（Task 3.2+ 将改为 execute_<name>）
    return "synthesize"


# ── 图构建 ───────────────────────────────────────────


def build_supervisor_graph(
    llm_client: LLMClient | None = None,
    checkpointer: Any = None,
    worker_registry: Any = None,
) -> StateGraph:
    """构建并编译 Supervisor 图。

    Args:
        llm_client: LLM 客户端（用于路由和合成）。
        checkpointer: LangGraph Checkpointer（可选，Task 3.5）。
        worker_registry: Worker 注册表（可选，Task 3.2）。

    Returns:
        编译后的 CompiledStateGraph。
    """
    builder = StateGraph(SupervisorState)

    # ── 节点，每一个步骤 ──
    builder.add_node("supervisor_routing", supervisor_routing_node(llm_client))
    builder.add_node("synthesize", _synthesize)

    builder.set_entry_point("supervisor_routing")

    # ── supervisor_routing → 条件边 步骤间的连接线 ──
    # Task 3.2+: 将添加 execute_<name> 分支
    builder.add_conditional_edges(
        "supervisor_routing",
        _decide_next,
        {
            "synthesize": "synthesize",
        },
    )

    # ── synthesize → END ──
    builder.add_edge("synthesize", END)

    return builder.compile(checkpointer=checkpointer)
