"""BaseWorkerAgent 数据模型 — WorkerContext & WorkerResult"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ecoagent.infra.llm import LLMClient


@dataclass
class WorkerContext:
    """Worker 执行上下文 —— 每个 Worker 进程在隔离的上下文中运行。"""

    config: dict[str, Any]
    """运行时配置，如 LLM API key、model 等。"""

    db_session: AsyncSession | None = None
    """数据库会话（可选）。"""

    llm_client: LLMClient | None = None
    """LLM 客户端（可选，Worker 自行创建时可为 None）。"""


@dataclass
class WorkerResult:
    """Worker 执行结果。"""

    response: str = ""
    """最终回复文本。"""

    messages: list[dict] = field(default_factory=list)
    """Worker 内部消息历史（用于 Trace 和调试）。"""

    error: str | None = None
    """错误信息；为 None 表示成功。"""

    trace_steps: list[dict] = field(default_factory=list)
    """执行步骤追踪（ToolCall、LLM 调用记录）。"""

    @property
    def success(self) -> bool:
        """是否执行成功（无错误）。"""
        return self.error is None
