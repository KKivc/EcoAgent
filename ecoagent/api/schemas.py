"""Pydantic v2 请求/响应模型 — API Schema 定义。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """聊天请求体。"""

    message: str = Field(..., min_length=1, description="用户消息内容")
    thread_id: str | None = Field(None, description="对话线程 ID，为空时服务端生成")
    user_id: int = Field(1, description="用户 ID，默认 1")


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


class SearchResultItem(BaseModel):
    """KB 检索结果项。"""

    content: str
    score: float = 0.0
    source: str = ""
    chunk_index: int = 0


class SearchResponse(BaseModel):
    """KB 检索响应。"""

    query: str
    results: list[SearchResultItem]
    total: int


class IngestStatusResponse(BaseModel):
    """文档入库进度状态。"""

    filename: str
    status: str = (
        "unknown"  # pending / parsing / chunking / embedding / extracting / complete / failed
    )
    chunk_count: int = 0
    error: str = ""
