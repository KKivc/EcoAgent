"""Supervisor State — 多 Agent 编排的图状态定义"""

from typing import Annotated, Any

from langgraph.graph.message import add_messages
from typing_extensions import TypedDict


def _merge_worker_results(
    existing: dict[str, Any],
    update: dict[str, Any],
) -> dict[str, Any]:
    """合并 worker_results 字典（各 Worker 写入互不覆盖）。"""
    merged = dict(existing)
    merged.update(update)
    return merged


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

    worker_results: Annotated[dict[str, Any], _merge_worker_results]
    """各 Worker 执行结果：{worker_name: result_dict}。

    使用合并 reducer，各 Worker 写入互不覆盖。
    """

    current_phase: str
    """当前阶段：routing / executing / synthesizing / done。"""

    # ── 运行时依赖（由 CustomerServiceAgent 注入） ──

    _tool_registry: Any | None
    """工具注册表（Worker 执行 tool 时使用）。"""

    _llm_client: Any | None
    """LLM 客户端（Worker 独立 LLM 调用）。"""

    _db_session: Any | None
    """数据库会话（Worker 查 DB 时使用）。"""

    _config: dict[str, Any]
    """运行时配置（LLM API key 等）。"""

    _final_response: str
    """合成节点输出的最终回复文本。"""
