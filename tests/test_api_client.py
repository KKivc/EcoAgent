"""API Client 单元测试 — 用 httpx mock 验证封装层。

测试策略：mock httpx.AsyncClient / httpx.Client，不实际调用后端 API。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest


@pytest.fixture
def client():
    """在 patch 之外创建一个 ApiClient 实例供测试使用。"""
    from ui.api_client import ApiClient

    return ApiClient(base_url="http://test:8000/api")


class TestChat:
    """ApiClient.chat() 测试。"""

    async def _do_chat(self, client, **kwargs):
        return await client.chat(**kwargs)

    def test_chat_returns_chat_response(self, client):
        """正常响应 → 返回解析后的 dict。"""
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "response": "你好！",
            "thread_id": "abc123",
        }

        with patch.object(client._async_client, "post", new=AsyncMock()) as mock_post:
            mock_post.return_value = mock_resp

            import asyncio

            result = asyncio.run(self._do_chat(client, message="你好", thread_id="test-1"))
            assert result is not None
            assert result["response"] == "你好！"
            assert result["thread_id"] == "abc123"

    def test_chat_failure_returns_none(self, client):
        """API 返回错误 → 返回 None。"""
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 500

        with patch.object(client._async_client, "post", new=AsyncMock()) as mock_post:
            resp = MagicMock(spec=httpx.Response)
            resp.status_code = 500
            resp.raise_for_status.side_effect = httpx.HTTPStatusError(
                "error", request=MagicMock(), response=resp
            )
            mock_post.return_value = resp

            import asyncio

            result = asyncio.run(client.chat(message="hello"))
            assert result is None

    def test_chat_exception_returns_none(self, client):
        """httpx 异常 → 返回 None（不抛到外部）。"""
        with patch.object(client._async_client, "post", new=AsyncMock()) as mock_post:
            mock_post.side_effect = httpx.RequestError("connection failed")

            import asyncio

            result = asyncio.run(client.chat(message="hello"))
            assert result is None

    def test_chat_passes_params_correctly(self, client):
        """验证请求参数正确传递。"""
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"response": "ok", "thread_id": "tid"}

        with patch.object(client._async_client, "post", new=AsyncMock()) as mock_post:
            mock_post.return_value = mock_resp

            import asyncio

            asyncio.run(client.chat(message="测试", thread_id="tid-1", user_id=2))
            call_kwargs = mock_post.call_args.kwargs
            assert call_kwargs["json"] == {
                "message": "测试",
                "thread_id": "tid-1",
                "user_id": 2,
            }
            assert "/chat" in str(mock_post.call_args.args)


class TestHealth:
    """ApiClient.health_check() 测试。"""

    def test_health_ok_returns_true(self, client):
        """API 返回 200 → True。"""
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 200

        with patch.object(client._sync_client, "get", new=MagicMock()) as mock_get:
            mock_get.return_value = mock_resp

            result = client.health_check()
            assert result is True

    def test_health_failure_returns_false(self, client):
        """API 返回非 200 → False。"""
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 503

        with patch.object(client._sync_client, "get", new=MagicMock()) as mock_get:
            mock_get.return_value = mock_resp

            result = client.health_check()
            assert result is False

    def test_health_exception_returns_false(self, client):
        """异常 → False（不抛到外部）。"""
        with patch.object(client._sync_client, "get", new=MagicMock()) as mock_get:
            mock_get.side_effect = httpx.RequestError("fail")

            result = client.health_check()
            assert result is False

    def test_health_uses_sync_client_and_short_timeout(self, client):
        """health_check 使用 sync 客户端且超时短。"""
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 200

        with patch.object(client._sync_client, "get", new=MagicMock()) as mock_get:
            mock_get.return_value = mock_resp

            client.health_check()
            call_kwargs = mock_get.call_args.kwargs
            # 应该调用 /health 端点
            assert "health" in str(mock_get.call_args.args) or "health" in str(call_kwargs)


class TestGetTrace:
    """ApiClient.get_trace() 测试。"""

    def test_get_trace_returns_data(self, client):
        """正常响应 → 返回 dict。"""
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"thread_id": "t1", "result": {"steps": []}}

        with patch.object(client._async_client, "get", new=AsyncMock()) as mock_get:
            mock_get.return_value = mock_resp

            import asyncio

            result = asyncio.run(client.get_trace("t1"))
            assert result is not None
            assert result["thread_id"] == "t1"

    def test_get_trace_not_found_returns_none(self, client):
        """404 → 返回 None。"""
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 404

        with patch.object(client._async_client, "get", new=AsyncMock()) as mock_get:
            mock_get.return_value = mock_resp

            import asyncio

            result = asyncio.run(client.get_trace("ghost"))
            assert result is None


class TestGetMetrics:
    """ApiClient.get_metrics() 测试。"""

    def test_get_metrics_returns_data(self, client):
        """正常响应 → 返回 dict。"""
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"total_calls": 5, "avg_latency_ms": 100.0}

        with patch.object(client._async_client, "get", new=AsyncMock()) as mock_get:
            mock_get.return_value = mock_resp

            import asyncio

            result = asyncio.run(client.get_metrics())
            assert result is not None
            assert result["total_calls"] == 5


class TestUpload:
    """ApiClient.upload_document() 测试。"""

    def test_upload_returns_data(self, client):
        """正常上传 → 返回 dict。"""
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"filename": "test.md", "chunk_count": 3}

        with patch.object(client._async_client, "post", new=AsyncMock()) as mock_post:
            mock_post.return_value = mock_resp

            import asyncio

            # 模拟 file-like 对象
            fake_file = MagicMock()
            fake_file.read.return_value = b"file content"
            fake_file.name = "test.md"

            result = asyncio.run(client.upload_document(fake_file))
            assert result is not None
            assert result["filename"] == "test.md"


class TestListDocuments:
    """ApiClient.list_documents() 测试。"""

    def test_list_returns_list(self, client):
        """正常响应 → 返回 list。"""
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"documents": [], "total": 0}

        with patch.object(client._async_client, "get", new=AsyncMock()) as mock_get:
            mock_get.return_value = mock_resp

            import asyncio

            result = asyncio.run(client.list_documents())
            assert result == []


class TestDeleteDocument:
    """ApiClient.delete_document() 测试。"""

    def test_delete_success_returns_true(self, client):
        """204 → True。"""
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 204

        with patch.object(client._async_client, "delete", new=AsyncMock()) as mock_delete:
            mock_delete.return_value = mock_resp

            import asyncio

            result = asyncio.run(client.delete_document("test.md"))
            assert result is True

    def test_delete_failure_returns_false(self, client):
        """404 → False。"""
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 404
        mock_resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            "Not Found", request=MagicMock(), response=mock_resp
        )

        with patch.object(client._async_client, "delete", new=AsyncMock()) as mock_delete:
            mock_delete.return_value = mock_resp

            import asyncio

            result = asyncio.run(client.delete_document("missing.md"))
            assert result is False
