"""EcoAgent API Client — httpx 封装层。

用法::

    client = ApiClient(base_url="http://localhost:8000/api")
    result = await client.chat("你好", thread_id="t1")
    trace = await client.get_trace("t1")
    if client.health_check():
        ...
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT = 120.0


class ApiClient:
    """EcoAgent API 客户端。

    所有 ``async`` 方法返回 ``dict | list | None``，
    UI 层据此处理空状态（None = 调用失败，不抛异常）。
    """

    def __init__(self, base_url: str, timeout: float = _DEFAULT_TIMEOUT) -> None:
        self.base_url = base_url.rstrip("/")

        # async 客户端：用于 chat / trace / metrics / upload / list / delete
        self._async_client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(timeout),
            follow_redirects=True,
        )

        # sync 客户端：用于 health_check（不需要 event loop）
        self._sync_client = httpx.Client(
            base_url=self.base_url,
            timeout=httpx.Timeout(5.0),  # health_check 超时短
        )

    # ── Chat ─────────────────────────────────────────────

    async def chat(
        self,
        message: str,
        thread_id: str | None = None,
        user_id: int = 1,
    ) -> dict[str, Any] | None:
        """发送聊天消息。

        Returns:
            ChatResponse dict ({"response", "thread_id"}) 或 None。
        """
        try:
            resp = await self._async_client.post(
                "/chat",
                json={"message": message, "thread_id": thread_id, "user_id": user_id},
            )
            resp.raise_for_status()
            return resp.json()
        except Exception:
            logger.warning("chat() failed", exc_info=True)
            return None

    # ── Trace ────────────────────────────────────────────

    async def get_trace(self, thread_id: str) -> dict[str, Any] | None:
        """获取指定 thread_id 的 Trace 详情。"""
        try:
            resp = await self._async_client.get(f"/trace/{thread_id}")
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return resp.json()
        except Exception:
            logger.warning("get_trace() failed", exc_info=True)
            return None

    # ── Metrics ──────────────────────────────────────────

    async def get_metrics(self) -> dict[str, Any] | None:
        """获取系统聚合指标。"""
        try:
            resp = await self._async_client.get("/metrics")
            resp.raise_for_status()
            return resp.json()
        except Exception:
            logger.warning("get_metrics() failed", exc_info=True)
            return None

    # ── KB: Upload ───────────────────────────────────────

    async def upload_document(
        self,
        file: Any,  # streamlit.UploadedFile or file-like object
        filename: str | None = None,
    ) -> dict[str, Any] | None:
        """上传知识库文档。

        Args:
            file: 文件类对象（支持 ``.read()``），如 Streamlit UploadedFile。
            filename: 文件名，未指定时优先使用 ``file.name``，否则用 ``"upload"``。
        """
        try:
            content = file.read() if hasattr(file, "read") else file
            name = filename or getattr(file, "name", "upload")
            files = {"file": (name, content, "application/octet-stream")}
            resp = await self._async_client.post("/kb/upload", files=files)
            resp.raise_for_status()
            return resp.json()
        except Exception:
            logger.warning("upload_document() failed", exc_info=True)
            return None

    # ── KB: List ─────────────────────────────────────────

    async def list_documents(self) -> list[dict[str, Any]]:
        """列出已入库的文档列表。"""
        try:
            resp = await self._async_client.get("/kb/documents")
            resp.raise_for_status()
            data = resp.json()
            return data.get("documents", [])
        except Exception:
            logger.warning("list_documents() failed", exc_info=True)
            return []

    # ── KB: Status ──────────────────────────────────────

    async def get_document_status(self, filename: str) -> dict[str, Any] | None:
        """查询文档入库进度。"""
        try:
            resp = await self._async_client.get(f"/kb/documents/{filename}/status")
            resp.raise_for_status()
            return resp.json()
        except Exception:
            logger.warning("get_document_status() failed", exc_info=True)
            return None

    # ── KB: Delete ───────────────────────────────────────

    async def delete_document(self, filename: str) -> bool:
        """删除知识库文档。成功返回 True，失败返回 False。"""
        try:
            resp = await self._async_client.delete(f"/kb/documents/{filename}")
            if resp.status_code == 204:
                return True
            resp.raise_for_status()
            return True
        except Exception:
            logger.warning("delete_document() failed", exc_info=True)
            return False

    # ── KB: Search ──────────────────────────────────────

    async def search_documents(self, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        """搜索知识库。"""
        try:
            params = {"query": query, "top_k": top_k}
            resp = await self._async_client.get("/kb/search", params=params)
            resp.raise_for_status()
            data = resp.json()
            return data.get("results", [])
        except Exception:
            logger.warning("search_documents() failed", exc_info=True)
            return []

    # ── Health ───────────────────────────────────────────

    def health_check(self) -> bool:
        """同步健康检查。返回 True / False。"""
        try:
            resp = self._sync_client.get("/health")
            return resp.status_code == 200
        except Exception:
            logger.warning("health_check() failed", exc_info=True)
            return False

    # ── Cleanup ─────────────────────────────────────────

    async def close(self) -> None:
        """关闭底层 httpx 客户端。"""
        await self._async_client.aclose()
        self._sync_client.close()
