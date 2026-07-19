"""Tests for EmbeddingService.

Plan for Task 3.1 slices:
  Slice 1: Skeleton + Config integration + graceful skip on missing API key
  Slice 2: embed(text) single text embedding via mock OpenAI API
  Slice 3: embed_batch(texts) batch embedding
"""

from __future__ import annotations

import json
import logging

import httpx
import pytest

from ecoagent.rag.embedding import EmbeddingService


# ── 辅助：mock OpenAI embedding 响应 ─────────────────────────


def _mock_embedding_response(
    embeddings: list[list[float]],
    model: str = "BAAI/bge-large-zh-v1.5",
    indices: list[int] | None = None,
) -> httpx.Response:
    """创建 mock OpenAI embedding 响应。

    Args:
        embeddings: 每个 embedding 的向量值。
        model: 模型名称。
        indices: 每个 embedding 的 index。默认顺序 0, 1, 2...
    """
    if indices is None:
        indices = list(range(len(embeddings)))
    data = [
        {"object": "embedding", "index": idx, "embedding": emb}
        for idx, emb in zip(indices, embeddings)
    ]
    return httpx.Response(
        200,
        json={
            "object": "list",
            "data": data,
            "model": model,
            "usage": {"prompt_tokens": 4, "total_tokens": 4},
        },
    )


def _make_enabled_service(http_client: httpx.Client | None = None) -> EmbeddingService:
    """返回已启用的 EmbeddingService（用于 mock API 的测试）。"""
    return EmbeddingService(
        api_key="sk-test",
        base_url="https://api.example.com/v1",
        model="BAAI/bge-large-zh-v1.5",
        http_client=http_client,
    )


class TestEmbeddingServiceCreation:
    """EmbeddingService 创建和配置验证"""

    def test_from_config_returns_service(self):
        """from_config() 返回 EmbeddingService 实例"""
        service = EmbeddingService.from_config()
        assert isinstance(service, EmbeddingService)

    def test_construct_with_explicit_config(self):
        """显式传参构造"""
        service = EmbeddingService(
            api_key="sk-test",
            base_url="https://api.example.com/v1",
            model="text-embedding-3-small",
        )
        assert isinstance(service, EmbeddingService)

    def test_graceful_skip_when_no_api_key(self, caplog):
        """无 API key 时不报错，记录 error 日志"""
        caplog.set_level(logging.ERROR)
        service = EmbeddingService(api_key="")
        assert isinstance(service, EmbeddingService)
        assert any("EMBEDDING_API_KEY" in rec.message for rec in caplog.records)

    def test_embed_without_api_key_returns_empty(self, caplog):
        """无 API key 时 embed() 返回空列表"""
        caplog.set_level(logging.ERROR)
        service = EmbeddingService(api_key="")
        result = service.embed("test")
        assert result == []
        assert any("EMBEDDING_API_KEY" in rec.message for rec in caplog.records)

    def test_embed_batch_without_api_key_returns_empty(self):
        """无 API key 时 embed_batch() 返回空列表"""
        service = EmbeddingService(api_key="")
        result = service.embed_batch(["test"])
        assert result == []

    def test_enabled_when_api_key_provided(self):
        """有 API key 时服务状态为 enabled"""
        service = EmbeddingService(api_key="sk-test", base_url="https://api.example.com/v1")
        assert service._enabled is True

    def test_disabled_when_api_key_empty(self):
        """无 API key 时服务状态为 disabled"""
        service = EmbeddingService(api_key="")
        assert service._enabled is False

    def test_raises_on_empty_base_url_with_key(self):
        """有 API key 但无 base_url 时应抛出 ValueError"""
        with pytest.raises(ValueError, match="base_url"):
            EmbeddingService(api_key="sk-test", base_url="")

    def test_model_default_fallback_when_not_specified(self):
        """直接构造不传 model 时使用兜底模型名"""
        service = EmbeddingService(api_key="sk-test", base_url="https://api.example.com/v1")
        assert service.model == "BAAI/bge-large-zh-v1.5"

    def test_model_comes_from_config(self):
        """from_config() 使用配置中的 embedding_model"""
        service = EmbeddingService.from_config()
        from ecoagent.config import load_config
        cfg = load_config()
        assert service.model == cfg.embedding_model


# ── Slice 2: embed(text) ─────────────────────────────────


class TestEmbed:
    """embed(text) 行为验证"""

    def test_embed_returns_list_of_floats(self):
        """单文本嵌入返回 list[float]"""
        transport = httpx.MockTransport(
            lambda _: _mock_embedding_response([[0.1, 0.2, 0.3]])
        )
        service = _make_enabled_service(http_client=httpx.Client(transport=transport))

        result = service.embed("test text")

        assert isinstance(result, list)
        assert all(isinstance(v, float) for v in result)
        assert result == [0.1, 0.2, 0.3]

    def test_embed_sends_correct_request(self):
        """embed() 发送正确的 model 和 input 参数"""
        captured: list[dict] = []

        def handler(req: httpx.Request) -> httpx.Response:
            captured.append(json.loads(req.content))
            return _mock_embedding_response([[0.1, 0.2, 0.3]])

        transport = httpx.MockTransport(handler)
        service = _make_enabled_service(http_client=httpx.Client(transport=transport))

        service.embed("退货政策是什么")

        assert len(captured) == 1
        body = captured[0]
        assert body["model"] == "BAAI/bge-large-zh-v1.5"
        assert body["input"] == "退货政策是什么"

    def test_embed_empty_text(self):
        """空文本应返回空列表"""
        transport = httpx.MockTransport(
            lambda _: _mock_embedding_response([[]])
        )
        service = _make_enabled_service(http_client=httpx.Client(transport=transport))

        result = service.embed("")

        assert result == []

    def test_embed_api_error_returns_empty_list(self, caplog):
        """API 错误时返回空列表并记录警告"""
        caplog.set_level(logging.WARNING)

        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": {"message": "Invalid API key"}})

        transport = httpx.MockTransport(handler)
        service = _make_enabled_service(http_client=httpx.Client(transport=transport))

        result = service.embed("test")

        assert result == []
        assert any("Embedding failed" in rec.message for rec in caplog.records)

    def test_embed_respects_custom_dimension(self):
        """API 返回的维度可能不同于请求维度"""
        transport = httpx.MockTransport(
            lambda _: _mock_embedding_response([[0.1] * 256])
        )
        service = _make_enabled_service(http_client=httpx.Client(transport=transport))

        result = service.embed("test")

        assert len(result) == 256


# ── Slice 3: embed_batch(texts) ──────────────────────────────


class TestEmbedBatch:
    """embed_batch(texts) 行为验证"""

    def test_embed_batch_returns_list_of_vectors(self):
        """批量嵌入返回 list[list[float]]"""
        transport = httpx.MockTransport(
            lambda _: _mock_embedding_response([[0.1, 0.2], [0.3, 0.4]])
        )
        service = _make_enabled_service(http_client=httpx.Client(transport=transport))

        result = service.embed_batch(["文本A", "文本B"])

        assert isinstance(result, list)
        assert len(result) == 2
        assert all(isinstance(v, float) for vec in result for v in vec)
        assert result == [[0.1, 0.2], [0.3, 0.4]]

    def test_embed_batch_maintains_input_order(self):
        """批量嵌入保持输入顺序（按 index 排序）"""
        # API 返回 index=1 在 index=0 之前，SDK 原始的 data 列表可能是
        # [index=1, index=0]，但 embed_batch 按 index 排序后应恢复顺序
        transport = httpx.MockTransport(
            lambda _: _mock_embedding_response(
                [[0.3, 0.4], [0.1, 0.2]],  # 值 [B的值, A的值]
                indices=[1, 0],            # index 顺序 [B, A]
            )
        )
        service = _make_enabled_service(http_client=httpx.Client(transport=transport))

        result = service.embed_batch(["文本A", "文本B"])

        # A(index=0)=[0.1,0.2], B(index=1)=[0.3,0.4]
        assert result == [[0.1, 0.2], [0.3, 0.4]]

    def test_embed_batch_sends_correct_request(self):
        """embed_batch() 发送正确的 model 和 input 数组"""
        captured: list[dict] = []

        def handler(req: httpx.Request) -> httpx.Response:
            captured.append(json.loads(req.content))
            return _mock_embedding_response([[0.1], [0.2]])

        transport = httpx.MockTransport(handler)
        service = _make_enabled_service(http_client=httpx.Client(transport=transport))

        service.embed_batch(["退款", "退货"])

        assert len(captured) == 1
        body = captured[0]
        assert body["model"] == "BAAI/bge-large-zh-v1.5"
        assert body["input"] == ["退款", "退货"]

    def test_embed_batch_empty_list(self):
        """空列表应返回空列表"""
        transport = httpx.MockTransport(
            lambda _: _mock_embedding_response([])
        )
        service = _make_enabled_service(http_client=httpx.Client(transport=transport))

        result = service.embed_batch([])

        assert result == []

    def test_embed_batch_single_item(self):
        """单元素列表仍返回 list[list[float]]"""
        transport = httpx.MockTransport(
            lambda _: _mock_embedding_response([[0.5, 0.6]])
        )
        service = _make_enabled_service(http_client=httpx.Client(transport=transport))

        result = service.embed_batch(["单个"])

        assert isinstance(result, list)
        assert len(result) == 1
        assert result[0] == [0.5, 0.6]

    def test_embed_batch_api_error_returns_empty_list(self, caplog):
        """API 错误时返回空列表并记录警告"""
        caplog.set_level(logging.WARNING)

        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(500, json={"error": {"message": "Server error"}})

        transport = httpx.MockTransport(handler)
        service = _make_enabled_service(http_client=httpx.Client(transport=transport))

        result = service.embed_batch(["test"])

        assert result == []
        assert any("Batch embedding failed" in rec.message for rec in caplog.records)
