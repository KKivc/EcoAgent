"""Supervisor State — 多 Agent 编排的图状态定义"""

from typing import Annotated, Any

from langgraph.graph.message import add_messages
from typing_extensions import TypedDict


def _merge_worker_results(
    existing: dict[str, Any] | None,
    update: dict[str, Any],
) -> dict[str, Any]:
    """合并 worker_results 字典（各 Worker 写入互不覆盖）。"""
    merged = dict(existing) if existing is not None else {}
    merged.update(update)
    return merged


# ── 四区块类型 ────────────────────────────────────────


class IntentState(TypedDict, total=False):
    """路由意图：label + 原始查询 + 置信度 + 决策时间。"""

    label: str
    """路由决策：product / order / policy / mixed / general / clarify。"""

    original_query: str
    """本轮用户原始查询文本。"""

    confidence: float
    """路由置信度（0.0 ~ 1.0）。"""

    resolved_at: str
    """路由决策时间戳（ISO 8601）。"""


class EntityRecord(TypedDict, total=False):
    """识别的实体（单条）。"""

    value: str
    """实体值（如 "华为Mate60"、"OD20240701"）。"""

    category: str
    """实体类别（如 "product"、"order"、"user"）。"""

    source: str
    """来源（如 "extract_entities"、"tool_result"）。"""

    confidence: float
    """提取置信度（0.0 ~ 1.0）。"""

    turn: int
    """在哪一轮对话中提取。"""

    updated_at: str
    """最后更新时间（ISO 8601）。"""


class ExecutionState(TypedDict, total=False):
    """Worker 执行状态。"""

    phase: str
    """当前阶段：routing / executing / synthesizing / done。"""

    current_worker: str | None
    """当前正在执行的 Worker 名称（如 "product"），None 表示无 Worker。"""

    worker_input: str | None
    """传入当前 Worker 的用户查询文本。"""

    errors: list[str]
    """本轮执行中累积的错误信息列表。"""

    progress: str | None
    """执行进度文本（如 "正在查询商品..."）。"""


class ReasoningStep(TypedDict, total=False):
    """推理轨迹中的单步记录。"""

    type: str
    """步骤类型：routing / execution / synthesis / tool_call。"""

    description: str
    """步骤描述（如 "意图路由：product（置信度0.95）"）。"""

    input_summary: str
    """输入摘要。"""

    output_summary: str
    """输出摘要。"""

    latency_ms: float
    """该步骤耗时（毫秒）。"""

    timestamp: str
    """步骤时间戳（ISO 8601）。"""


class WorkingMemory(TypedDict, total=False):
    """L2 当前工作区 — LangGraph State 内嵌的工作记忆。

    四个区块分别由路由节点、实体提取节点、执行节点和合成节点写入。
    使用 _merge_working_memory reducer 精细合并各子字段。
    """

    intent: IntentState
    """路由意图：谁（routing node）决定去哪、置信度多少。"""

    entities: dict[str, EntityRecord]
    """当前识别到的实体（key 为实体值，如 "华为Mate60" → EntityRecord）。"""

    execution: ExecutionState
    """Worker 执行状态：当前执行阶段、正在执行的 Worker、累积错误。"""

    reasoning_trail: list[ReasoningStep]
    """推理轨迹：各步骤的按序记录，用于 trace 审计。"""

    injected_context: dict[str, str | list[str]]
    """注入的上下文：从 MemoryTool 加载的用户画像和检索记忆。

    由 extract_entities 节点填充，供 supervisor_routing 节点
    注入路由 prompt。包含 profile（字符串）和 memories（字符串列表）。
    """

    @staticmethod
    def default() -> "WorkingMemory":
        """返回工作记忆的默认初始值。"""
        return {
            "intent": {},
            "entities": {},
            "execution": {"phase": "routing", "errors": []},
            "reasoning_trail": [],
        }


# ── WorkingMemory Merge Reducer ────────────────────────


def _merge_working_memory(
    existing: WorkingMemory | None,
    update: WorkingMemory,
) -> WorkingMemory:
    """合并 working_memory 子字段（精细合并而非整体替换）。

    各 node 只写入自己负责的子区块，merge reducer 确保不会互相覆盖：
    - intent / execution / entities: shallow dict merge
    - reasoning_trail: append items
    """
    merged: WorkingMemory = dict(existing) if existing is not None else {}
    for k, v in update.items():
        if k == "reasoning_trail" and isinstance(v, list):
            merged.setdefault(k, [])
            merged[k].extend(v)  # type: ignore[union-attr]
        elif k in ("intent", "execution", "entities") and isinstance(v, dict):
            merged.setdefault(k, {})
            merged[k].update(v)  # type: ignore[typeddict-item]
        else:
            merged[k] = v
    return merged


def _merge_memory_tool_results(
    existing: list[dict] | None,
    update: list[dict],
) -> list[dict]:
    """合并 _memory_tool_results 列表（追加而非覆盖）。"""
    merged = list(existing) if existing is not None else []
    merged.extend(update)
    return merged


class SupervisorState(TypedDict):
    """Supervisor 图状态。

    扩展基础 AgentState，加入路由决策、Worker 结果、阶段追踪和工作记忆。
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

    _final_response: str
    """合成节点输出的最终回复文本。"""

    working_memory: Annotated[WorkingMemory, _merge_working_memory]
    """L2 工作区：intent / entities / execution / reasoning_trail。

    各 node 只写入自己负责的子字段，merge reducer 自动合并。
    默认值由 WorkingMemory.default() 提供，初始化时可由外部覆盖。
    """

    _memory_tool_results: Annotated[list[dict], _merge_memory_tool_results]
    """MemoryTool 调用结果记录（按调用顺序追加）。

    LLM 通过工具调用调用记忆工具时，结果记录在此列表。
    graph 节点也可通过此字段传递工具执行结果。
    使用 merge reducer 追加而非覆盖。
    """
