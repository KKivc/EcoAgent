"""Pydantic v2 请求/响应模型 — API Schema 定义。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """聊天请求体。"""

    message: str = Field(..., min_length=1, description="用户消息内容")
    thread_id: str | None = Field(None, description="对话线程 ID，为空时服务端生成")


class ChatResponse(BaseModel):
    """聊天响应体。"""

    response: str
    thread_id: str


class MessageItem(BaseModel):
    """单条对话消息。"""

    role: str
    content: str


class ChatHistoryResponse(BaseModel):
    """对话历史响应。"""

    thread_id: str
    messages: list[MessageItem]


class TraceResponse(BaseModel):
    """Trace 详情响应。"""

    thread_id: str
    result: dict
    config: dict | None = None


class MetricsResponse(BaseModel):
    """Metrics 聚合响应。"""

    total_calls: int = 0
    avg_latency_ms: float = 0.0
    p95_latency_ms: float = 0.0
    total_tokens: int = 0
    avg_tokens_per_call: float = 0.0
    worker_call_counts: dict[str, int] = {}
    error_count: int = 0
