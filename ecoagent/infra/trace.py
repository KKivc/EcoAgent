"""Trace 系统 — Step-by-step 全链路追踪数据结构"""

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import uuid4


# ── 数据类 ────────────────────────────────────────────────


@dataclass
class ToolCallRecord:
    """工具调用记录"""

    name: str
    args: dict
    result: str
    latency_ms: int


@dataclass
class RAGResultRecord:
    """RAG 检索结果记录"""

    query: str
    chunks: list[dict] | None = None  # [{content, score, source}]
    latency_ms: int = 0


@dataclass
class TraceStep:
    """单个追踪步骤"""

    node_name: str  # Router / TaskPlanning / ProductAgent / Response / ...
    node_type: str  # router / planner / agent / tool / response
    input: str
    output: str
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    rag_results: list[RAGResultRecord] = field(default_factory=list)
    latency_ms: int = 0
    token_count: int = 0
    model: str = ""
    error: str | None = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class AgentTrace:
    """完整的 Agent 执行追踪"""

    trace_id: str
    user_query: str
    final_response: str = ""
    steps: list[TraceStep] = field(default_factory=list)
    total_latency_ms: int = 0
    total_tokens: int = 0
    agent_type: Literal["single", "multi"] = "multi"
    eval_score: dict | None = None

    # ── 序列化 ───────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """将 AgentTrace 转换为可 JSON 序列化的字典。"""

        def _step_to_dict(s: TraceStep) -> dict[str, Any]:
            return {
                "node_name": s.node_name,
                "node_type": s.node_type,
                "input": s.input,
                "output": s.output,
                "tool_calls": [
                    {
                        "name": tc.name,
                        "args": tc.args,
                        "result": tc.result,
                        "latency_ms": tc.latency_ms,
                    }
                    for tc in s.tool_calls
                ],
                "rag_results": [
                    {
                        "query": rr.query,
                        "chunks": rr.chunks,
                        "latency_ms": rr.latency_ms,
                    }
                    for rr in s.rag_results
                ],
                "latency_ms": s.latency_ms,
                "token_count": s.token_count,
                "model": s.model,
                "error": s.error,
                "timestamp": s.timestamp,
            }

        return {
            "trace_id": self.trace_id,
            "user_query": self.user_query,
            "final_response": self.final_response,
            "steps": [_step_to_dict(s) for s in self.steps],
            "total_latency_ms": self.total_latency_ms,
            "total_tokens": self.total_tokens,
            "agent_type": self.agent_type,
            "eval_score": self.eval_score,
        }

    def to_json(self, **kwargs: Any) -> str:
        """将 AgentTrace 转换为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, **kwargs)


# ── TraceCollector ─────────────────────────────────────────


class TraceCollector:
    """每个 Agent session 一个 collector，收集所有步骤。

    用法:
        collector = TraceCollector(user_query="搜索手机")
        collector.add_step(TraceStep(...))
        trace = collector.finalize(response="...")
    """

    def __init__(
        self,
        trace_id: str | None = None,
        user_query: str = "",
        agent_type: str = "multi",
    ):
        self._trace = AgentTrace(
            trace_id=trace_id or uuid4().hex[:12],
            user_query=user_query,
            agent_type=agent_type,  # type: ignore[arg-type]
        )

    def add_step(self, step: TraceStep) -> None:
        """添加一个追踪步骤。"""
        self._trace.steps.append(step)

    def finalize(self, response: str) -> AgentTrace:
        """结束追踪，计算汇总字段。"""
        self._trace.final_response = response
        self._trace.total_latency_ms = sum(s.latency_ms for s in self._trace.steps)
        self._trace.total_tokens = sum(s.token_count for s in self._trace.steps)
        return self._trace

    def to_dict(self) -> dict[str, Any]:
        """返回当前追踪的字典表示。"""
        return self._trace.to_dict()

    def to_json(self, **kwargs: Any) -> str:
        """返回当前追踪的 JSON 字符串。"""
        return self._trace.to_json(**kwargs)
