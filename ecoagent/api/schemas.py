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
    worker_call_counts: dict[str, int] = {}
    error_count: int = 0


# ── KB ────────────────────────────────────────────────────


class UploadResponse(BaseModel):
    """文档上传响应。"""

    filename: str
    chunk_count: int
    message: str = ""


class DocumentItem(BaseModel):
    """文档元信息。"""

    filename: str
    size_bytes: int
    last_modified: str  # ISO 8601


class DocumentListResponse(BaseModel):
    """文档列表响应。"""

    documents: list[DocumentItem]
    total: int


# ── Settings ────────────────────────────────────────────────


class SettingsResponse(BaseModel):
    """运行时配置读取响应。"""

    llm_model: str | None = None
    llm_temperature: str | None = None
    top_k: str | None = None
    retrieval_mode: str | None = None


class SettingsUpdateRequest(BaseModel):
    """运行时配置更新请求。

    使用 ``extra="allow"`` 让敏感/未知字段也能传递到路由层进行校验。
    """

    model_config = {"extra": "allow"}

    llm_model: str | None = None
    llm_temperature: float | None = None
    top_k: int | None = None
    retrieval_mode: str | None = None


class SettingsUpdateResponse(BaseModel):
    """运行时配置更新响应。"""

    status: str = "ok"
    updated_fields: list[str] = []
    rejected_fields: list[str] = []
