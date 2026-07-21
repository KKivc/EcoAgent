"""Worker Agent 注册表 — 领域工具映射与 Worker 实例管理。

WORKER_TOOLS 集中定义每个 Worker 可使用的工具，不散落在各个类中。
WORKER_REGISTRY 在运行时填充，供 Supervisor Graph 动态调度。"""

from __future__ import annotations

from ecoagent.agent.agents.base import BaseWorkerAgent

# ── 工具映射 ────────────────────────────────────────────

WORKER_TOOLS: dict[str, list[str]] = {
    "product": [
        "search_products",
        "get_product_detail",
        "get_user_membership",
        "kb_search",
    ],
    "order": [
        "get_order_status",
        "get_user_orders",
        "cancel_order",
        "logistics_track",
        "kb_search",
    ],
    "policy": [
        "kb_search",
    ],
}
"""
Worker 名称 → 可用工具名称列表。
Worker 类通过此映射获取 available_tools，不各自硬编码。
"""

# Worker 领域类导入（放到 WORKER_TOOLS 之后，避免循环导入）
from ecoagent.agent.agents.order import OrderAgent  # noqa: E402, F401
from ecoagent.agent.agents.policy import PolicyAgent  # noqa: E402, F401
from ecoagent.agent.agents.product import ProductAgent  # noqa: E402, F401

# ── 工具映射 ────────────────────────────────────────────

WORKER_TOOLS: dict[str, list[str]] = {
    "product": [
        "search_products",
        "get_product_detail",
        "get_user_membership",
        "kb_search",
    ],
    "order": [
        "get_order_status",
        "get_user_orders",
        "cancel_order",
        "logistics_track",
        "kb_search",
    ],
    "policy": [
        "kb_search",
    ],
}
"""
Worker 名称 → 可用工具名称列表。
Worker 类通过此映射获取 available_tools，不各自硬编码。
"""

# ── 注册表类型 ──────────────────────────────────────────

WorkerRegistry = dict[str, BaseWorkerAgent]
"""Worker 名称 → Worker 实例的映射，供 Supervisor 图使用。"""


def build_worker_registry(
    workers: dict[str, BaseWorkerAgent] | None = None,
) -> WorkerRegistry:
    """构建 Worker 注册表。

    Args:
        workers: 可选的预构建 Worker 实例 dict。
                 为 None 时返回空注册表（供测试覆盖）。

    Returns:
        完整的 Worker 注册表 dict（名称 → 实例）。
    """
    return dict(workers or {})


# ── 注册表查询辅助 ──────────────────────────────────────


def get_worker_names(registry: WorkerRegistry) -> list[str]:
    """返回注册表中所有 Worker 名称列表。"""
    return list(registry.keys())


def get_worker_tools(worker_name: str) -> list[str]:
    """返回指定 Worker 的工具列表，未知名称返回空列表。"""
    return WORKER_TOOLS.get(worker_name, [])


__all__ = [
    "WORKER_TOOLS",
    "WorkerRegistry",
    "build_worker_registry",
    "get_worker_names",
    "get_worker_tools",
    "ProductAgent",
    "OrderAgent",
    "PolicyAgent",
]
