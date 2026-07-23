"""Tests — HybridRetriever（Dense + BM25 RRF 融合检索）。

测试策略：mock ChromaDB Collection + BM25Index，不依赖外部服务。
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from ecoagent.memory.hybrid_retriever import HybridRetriever, MemoryHit


# ── Fixtures ─────────────────────────────────────────────


@pytest.fixture
def mock_chroma():
    """Mock ChromaDB Collection — 仅 mock query() 方法。"""
    collection = MagicMock()
    collection.query = MagicMock(return_value={
        "documents": [[]],
        "metadatas": [[]],
        "distances": [[]],
        "ids": [[]],
    })
    return collection


@pytest.fixture
def mock_bm25():
    """Mock BM25Index."""
    index = MagicMock()
    index.search = AsyncMock(return_value=[])
    return index


# ═══════════════════════════════════════════════════════════
# Slice 1: Skeleton — class creation + instantiation
# ═══════════════════════════════════════════════════════════


class TestHybridRetrieverInit:
    """HybridRetriever 创建与属性。"""

    def test_create_with_default_weights(self, mock_chroma, mock_bm25):
        """默认 weights=(0.5, 0.5)。"""
        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        assert hr._w_dense == 0.5
        assert hr._w_bm25 == 0.5
        assert hr._chroma_collection is mock_chroma
        assert hr._bm25_index is mock_bm25

    def test_create_custom_weights(self, mock_chroma, mock_bm25):
        """自定义权重。"""
        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25, weights=(0.7, 0.3))
        assert hr._w_dense == 0.7
        assert hr._w_bm25 == 0.3

    def test_search_returns_list_of_memory_hit(self, mock_chroma, mock_bm25):
        """search() 返回 list[MemoryHit]（空结果时为空列表）。"""
        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        import asyncio
        result = asyncio.run(hr.search(user_id=1, query="测试", top_k=5))
        assert isinstance(result, list)
        assert len(result) == 0


# ═══════════════════════════════════════════════════════════
# MemoryHit TypedDict 验证
# ═══════════════════════════════════════════════════════════


class TestMemoryHitTypedDict:
    """MemoryHit 结构验证。"""

    def test_memory_hit_has_required_fields(self):
        """MemoryHit 包含所有必需字段。"""
        hit: MemoryHit = {
            "content": "测试内容",
            "type": "fact",
            "source_msg_id": "mid_123",
            "thread_id": "t1",
            "score": 0.85,
            "distance": 0.3,
            "bm25_score": 0.5,
        }
        assert hit["content"] == "测试内容"
        assert hit["type"] == "fact"
        assert hit["source_msg_id"] == "mid_123"
        assert hit["thread_id"] == "t1"
        assert hit["score"] == 0.85
        assert hit["distance"] == 0.3
        assert hit["bm25_score"] == 0.5

    def test_memory_hit_optional_distance_none(self):
        """distance 和 bm25_score 可为 None。"""
        hit: MemoryHit = {
            "content": "仅来自 BM25",
            "type": "preference",
            "source_msg_id": "mid_456",
            "thread_id": "t2",
            "score": 0.5,
            "distance": None,
            "bm25_score": 0.8,
        }
        assert hit["distance"] is None
        assert hit["bm25_score"] == 0.8


# ═══════════════════════════════════════════════════════════
# Slice 2: ChromaDB (dense) search path
# ═══════════════════════════════════════════════════════════


class TestChromaSearch:
    """ChromaDB 密集向量检索路径。"""

    @pytest.mark.asyncio
    async def test_chroma_returns_results_mapped_to_memory_hit(self, mock_chroma, mock_bm25):
        """ChromaDB 返回结果 → 正确映射到 MemoryHit。"""
        mock_chroma.query.return_value = {
            "documents": [["华为手机很好用", "苹果价格偏高"]],
            "metadatas": [[
                {"type": "fact", "source_msg_id": "m1", "thread_id": "t1"},
                {"type": "preference", "source_msg_id": "m2", "thread_id": "t1"},
            ]],
            "distances": [[0.15, 0.32]],
            "ids": [["id1", "id2"]],
        }

        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        results = await hr.search(user_id=1, query="华为", top_k=5)

        assert len(results) == 2
        # 按 distance 升序排列（最近匹配在前）
        assert results[0]["content"] == "华为手机很好用"
        assert results[0]["type"] == "fact"
        assert results[0]["source_msg_id"] == "m1"
        assert results[0]["thread_id"] == "t1"
        assert results[0]["distance"] == 0.15
        assert results[0]["bm25_score"] is None

        assert results[1]["type"] == "preference"
        assert results[1]["distance"] == 0.32

    @pytest.mark.asyncio
    async def test_chroma_query_called_with_user_id_filter(self, mock_chroma, mock_bm25):
        """调用 ChromaDB.query() 时传入 user_id 筛选。"""
        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        await hr.search(user_id=42, query="手机", top_k=3)

        mock_chroma.query.assert_called_once()
        _call_kwargs = mock_chroma.query.call_args.kwargs or mock_chroma.query.call_args[1]
        # 检查 where 参数包含 user_id
        assert _call_kwargs.get("where") == {"user_id": 42}

    @pytest.mark.asyncio
    async def test_chroma_empty_returns_empty(self, mock_chroma, mock_bm25):
        """ChromaDB 无结果 → 忽略 BM25 → 空列表。"""
        mock_chroma.query.return_value = {
            "documents": [[]],
            "metadatas": [[]],
            "distances": [[]],
            "ids": [[]],
        }
        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        results = await hr.search(user_id=1, query="不存在的内容", top_k=5)
        assert results == []
