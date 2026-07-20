"""BaseWorkerAgent — 抽象基类与数据模型。"""
from __future__ import annotations

from abc import ABC, abstractmethod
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


class BaseWorkerAgent(ABC):
    """Worker Agent 抽象基类。

    所有领域 Worker（ProductAgent / OrderAgent / PolicyAgent）继承此类，
    实现各自的 name、system_prompt、available_tools 和 process 方法。
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Worker 唯一标识名称（如 "product"、"order"、"policy"）。"""
        ...

    @property
    @abstractmethod
    def system_prompt(self) -> str:
        """Worker 系统 Prompt。"""
        ...

    @property
    @abstractmethod
    def available_tools(self) -> list[str]:
        """Worker 可使用的工具名称列表（对应 ToolRegistry 中的注册名）。"""
        ...

    @abstractmethod
    async def process(self, user_input: str, context: WorkerContext) -> WorkerResult:
        """执行 Worker 处理流程。

        Args:
            user_input: 用户输入文本。
            context: Worker 执行上下文。

        Returns:
            WorkerResult — 包含响应、消息历史、错误信息、执行追踪。
        """
        ...

    def validate_config(self, context: WorkerContext) -> str | None:
        """验证配置是否满足运行条件。

        默认检查 LLM API key 是否存在。
        子类可覆盖以扩展校验。

        Returns:
            None 表示配置有效，str 表示错误信息。
        """
        api_key = context.config.get("api_key") or context.config.get("LLM_API_KEY")
        if not api_key:
            return "LLM not configured"
        return None
