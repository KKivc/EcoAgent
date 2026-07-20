"""Supervisor State — 多 Agent 编排的图状态定义"""

from typing import Annotated, Any

from langgraph.graph.message import add_messages
from typing_extensions import TypedDict


class SupervisorState(TypedDict):
    """Supervisor 图状态。

    扩展基础 AgentState，加入路由决策、Worker 结果和阶段追踪。
    """

    messages: Annotated[list, add_messages]
    """完整对话历史（由 add_messages reducer 自动合并）。"""

    times: int
    """总循环计数（Supervisor 路由轮次，上限 10）。"""

    routing_decision: str | None
    """LLM 路由决策结果：product / order / policy / mixed / general。"""

    plan: list[str] | None
    """mixed 意图时的待处理队列，如 ["order", "product"]。"""

    worker_results: dict[str, Any]
    """各 Worker 执行结果：{worker_name: result_dict}。"""

    current_phase: str
    """当前阶段：routing / executing / synthesizing / done。"""
