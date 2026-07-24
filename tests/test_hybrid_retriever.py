"""Tests — HybridRetriever（Dense + BM25 RRF 融合检索）。

测试策略：mock ChromaDB Collection + BM25Index，不依赖外部服务。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from ecoagent.memory.hybrid_retriever import HybridRetriever, MemoryHit


# ── Fixtures ─────────────────────────────────────────────


@pytest.fixture
def mock_chroma():
    """Mock ChromaDB Collection — 仅 mock query() 方法。"""
    collection = MagicMock()
    collection.query = MagicMock(
        return_value={
            "documents": [[]],
            "metadatas": [[]],
            "distances": [[]],
            "ids": [[]],
        }
    )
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
        hr = HybridRetriever(
            chroma_collection=mock_chroma, bm25_index=mock_bm25, weights=(0.7, 0.3)
        )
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
            "metadatas": [
                [
                    {"type": "fact", "source_msg_id": "m1", "thread_id": "t1"},
                    {"type": "preference", "source_msg_id": "m2", "thread_id": "t1"},
                ]
            ],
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


# ═══════════════════════════════════════════════════════════
# Slice 3: BM25 full-text search path
# ═══════════════════════════════════════════════════════════


class TestBM25Search:
    """BM25 全文检索路径。"""

    @pytest.mark.asyncio
    async def test_bm25_returns_results_mapped_to_memory_hit(self, mock_chroma, mock_bm25):
        """BM25 返回结果 → 正确映射到 MemoryHit。"""
        # ChromaDB 无结果
        mock_chroma.query.return_value = {
            "documents": [[]],
            "metadatas": [[]],
            "distances": [[]],
            "ids": [[]],
        }
        mock_bm25.search.return_value = [
            {
                "doc_id": "b1",
                "content": "华为手机评测",
                "source_msg_id": "m3",
                "thread_id": "t2",
                "type": "fact",
                "timestamp": "1",
                "score": 2.5,
            },
            {
                "doc_id": "b2",
                "content": "苹果价格",
                "source_msg_id": "m4",
                "thread_id": "t2",
                "type": "preference",
                "timestamp": "2",
                "score": 1.8,
            },
        ]

        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        results = await hr.search(user_id=1, query="华为", top_k=5)

        assert len(results) == 2
        assert results[0]["content"] == "华为手机评测"
        assert results[0]["type"] == "fact"
        assert results[0]["source_msg_id"] == "m3"
        assert results[0]["thread_id"] == "t2"
        assert results[0]["distance"] is None
        assert results[0]["bm25_score"] == 2.5

        assert results[1]["content"] == "苹果价格"
        assert results[1]["bm25_score"] == 1.8

    @pytest.mark.asyncio
    async def test_bm25_empty_when_chroma_has_results(self, mock_chroma, mock_bm25):
        """ChromaDB 有结果 + BM25 无结果 → 仅返回 Chroma 结果。"""
        mock_chroma.query.return_value = {
            "documents": [["手机评测内容"]],
            "metadatas": [[{"type": "fact", "source_msg_id": "m1", "thread_id": "t1"}]],
            "distances": [[0.25]],
            "ids": [["id1"]],
        }
        mock_bm25.search.return_value = []  # BM25 无结果

        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        results = await hr.search(user_id=1, query="手机", top_k=5)

        assert len(results) == 1
        assert results[0]["content"] == "手机评测内容"
        assert results[0]["distance"] == 0.25
        assert results[0]["bm25_score"] is None

    @pytest.mark.asyncio
    async def test_bm25_search_called_with_query(self, mock_chroma, mock_bm25):
        """BM25 search 调用传入正确的 query 和 top_k。"""
        mock_chroma.query.return_value = {
            "documents": [[]],
            "metadatas": [[]],
            "distances": [[]],
            "ids": [[]],
        }
        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        await hr.search(user_id=1, query="华为手机", top_k=3)

        mock_bm25.search.assert_called_once_with("华为手机", top_k=3, user_id=1)

    @pytest.mark.asyncio
    async def test_bm25_failure_does_not_block_dense(self, mock_chroma, mock_bm25):
        """BM25 抛出异常 → 仅返回 Chroma 结果，不崩溃。"""
        mock_chroma.query.return_value = {
            "documents": [["来自 Chroma 的结果"]],
            "metadatas": [[{"type": "fact", "source_msg_id": "m1", "thread_id": "t1"}]],
            "distances": [[0.3]],
            "ids": [["id1"]],
        }
        mock_bm25.search.side_effect = RuntimeError("BM25 broken")

        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        results = await hr.search(user_id=1, query="手机", top_k=5)

        assert len(results) == 1
        assert results[0]["content"] == "来自 Chroma 的结果"


# ═══════════════════════════════════════════════════════════
# Slice 4: RRF fusion — dedup + Reciprocal Rank Fusion
# ═══════════════════════════════════════════════════════════


class TestRRFFusion:
    """RRF 融合排序与去重。"""

    def _setup_both_sources(
        self, mock_chroma, mock_bm25, chroma_docs, chroma_mds, chroma_dists, bm25_results
    ):
        """辅助：同时设置 Chroma + BM25 mock 数据。"""
        mock_chroma.query.return_value = {
            "documents": [chroma_docs] if chroma_docs else [[]],
            "metadatas": [chroma_mds] if chroma_mds else [[]],
            "distances": [chroma_dists] if chroma_dists else [[]],
            "ids": [[f"id_{i}" for i in range(len(chroma_docs))]] if chroma_docs else [[]],
        }
        mock_bm25.search.return_value = bm25_results

    @pytest.mark.asyncio
    async def test_rrf_same_content_dedup(self, mock_chroma, mock_bm25):
        """同一内容出现在两个来源 → 融合为一条，score 为两者 RRF 之和。"""
        self._setup_both_sources(
            mock_chroma,
            mock_bm25,
            chroma_docs=["华为手机很好用"],
            chroma_mds=[{"type": "fact", "source_msg_id": "m1", "thread_id": "t1"}],
            chroma_dists=[0.15],
            bm25_results=[
                {
                    "doc_id": "b1",
                    "content": "华为手机很好用",
                    "source_msg_id": "m1",
                    "thread_id": "t1",
                    "type": "fact",
                    "timestamp": "1",
                    "score": 2.5,
                },
            ],
        )

        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        results = await hr.search(user_id=1, query="华为", top_k=5)

        assert len(results) == 1  # 去重
        hit = results[0]
        assert hit["content"] == "华为手机很好用"
        # RRF: 1/(60+0)*0.5 + 1/(60+0)*0.5 ≈ 0.01667
        # Dense rank 0, BM25 rank 0 => 0.5/60 + 0.5/60 = 0.01667
        assert hit["source_msg_id"] == "m1"
        assert hit["thread_id"] == "t1"
        assert hit["distance"] == 0.15
        assert hit["bm25_score"] == 2.5
        assert isinstance(hit["score"], float)

    @pytest.mark.asyncio
    async def test_rrf_top_k_truncation(self, mock_chroma, mock_bm25):
        """融合后只返回 top_k 条。"""
        self._setup_both_sources(
            mock_chroma,
            mock_bm25,
            chroma_docs=["A", "B", "C"],
            chroma_mds=[
                {"type": "fact", "source_msg_id": f"m{i}", "thread_id": "t1"} for i in range(3)
            ],
            chroma_dists=[0.1, 0.2, 0.3],
            bm25_results=[
                {
                    "doc_id": f"b{i}",
                    "content": c,
                    "source_msg_id": f"m{i}",
                    "thread_id": "t1",
                    "type": "fact",
                    "timestamp": "1",
                    "score": 1.0,
                }
                for i, c in enumerate(["D", "E"])
            ],
        )

        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        results = await hr.search(user_id=1, query="test", top_k=2)

        assert len(results) == 2

    @pytest.mark.asyncio
    async def test_rrf_ordering_by_score(self, mock_chroma, mock_bm25):
        """RRF 排序 — Score 高的在前。"""
        self._setup_both_sources(
            mock_chroma,
            mock_bm25,
            chroma_docs=["热门A", "冷门B"],
            chroma_mds=[
                {"type": "fact", "source_msg_id": "m1", "thread_id": "t1"},
                {"type": "fact", "source_msg_id": "m2", "thread_id": "t1"},
            ],
            chroma_dists=[0.05, 0.5],
            bm25_results=[],
        )

        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        results = await hr.search(user_id=1, query="test", top_k=5)

        # Chroma-only: RRF score = 1/(60+rank) * 0.5
        # A: rank=0 → 0.5/60 = 0.00833
        # B: rank=1 → 0.5/61 = 0.00820
        assert len(results) == 2
        assert results[0]["content"] == "热门A"
        assert results[1]["content"] == "冷门B"
        assert results[0]["score"] > results[1]["score"]

    @pytest.mark.asyncio
    async def test_rrf_score_is_reasonable(self, mock_chroma, mock_bm25):
        """RRF 分数在合理范围内。"""
        self._setup_both_sources(
            mock_chroma,
            mock_bm25,
            chroma_docs=["华为手机", "苹果手机", "小米手机"],
            chroma_mds=[
                {"type": "fact", "source_msg_id": f"m{i}", "thread_id": "t1"} for i in range(3)
            ],
            chroma_dists=[0.1, 0.2, 0.3],
            bm25_results=[
                {
                    "doc_id": "b1",
                    "content": "华为手机",
                    "source_msg_id": "m0",
                    "thread_id": "t1",
                    "type": "fact",
                    "timestamp": "1",
                    "score": 3.0,
                },
            ],
        )

        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        results = await hr.search(user_id=1, query="华为", top_k=3)

        # "华为手机" 在两边 rank=0 → RRF=0.5/60+0.5/60=0.01667
        # "苹果手机" 只在 dense rank=1 → RRF=0.5/61=0.00820
        # "小米手机" 只在 dense rank=2 → RRF=0.5/62=0.00806
        assert len(results) == 3
        assert results[0]["content"] == "华为手机"  # 两边都匹配 → 最高分
        assert results[0]["distance"] == 0.1
        assert results[0]["bm25_score"] == 3.0
        # 验证分数递减
        scores = [r["score"] for r in results]
        assert all(scores[i] >= scores[i + 1] for i in range(len(scores) - 1))

    @pytest.mark.asyncio
    async def test_rrf_custom_weights(self, mock_chroma, mock_bm25):
        """自定义权重影响排序。"""
        self._setup_both_sources(
            mock_chroma,
            mock_bm25,
            chroma_docs=["BM25匹配好", "Chroma匹配好"],
            chroma_mds=[
                {"type": "fact", "source_msg_id": "m1", "thread_id": "t1"},
                {"type": "fact", "source_msg_id": "m2", "thread_id": "t1"},
            ],
            chroma_dists=[0.4, 0.05],  # "BM25匹配好" 距离大（不相关）, "Chroma匹配好" 距离小
            bm25_results=[
                {
                    "doc_id": "b1",
                    "content": "BM25匹配好",
                    "source_msg_id": "m1",
                    "thread_id": "t1",
                    "type": "fact",
                    "timestamp": "1",
                    "score": 5.0,
                },
            ],
        )

        # BM25 权重提升 → BM25 匹配的结果排第一
        hr = HybridRetriever(
            chroma_collection=mock_chroma,
            bm25_index=mock_bm25,
            weights=(0.3, 0.7),
        )
        results = await hr.search(user_id=1, query="BM25", top_k=5)
        assert results[0]["content"] == "BM25匹配好"


# ═══════════════════════════════════════════════════════════
# Slice 5: Degradation — 单一路径故障时降级
# ═══════════════════════════════════════════════════════════


class TestDegradation:
    """单一路径不可用时的降级行为。"""

    @pytest.mark.asyncio
    async def test_chroma_fails_bm25_still_returns(self, mock_chroma, mock_bm25):
        """ChromaDB 异常 → BM25 结果仍然返回。"""
        mock_chroma.query.side_effect = ValueError("ChromaDB unavailable")
        mock_bm25.search.return_value = [
            {
                "doc_id": "b1",
                "content": "来自 BM25 的结果",
                "source_msg_id": "m3",
                "thread_id": "t1",
                "type": "fact",
                "timestamp": "1",
                "score": 2.0,
            },
        ]

        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        results = await hr.search(user_id=1, query="手机", top_k=5)

        assert len(results) == 1
        assert results[0]["content"] == "来自 BM25 的结果"
        assert results[0]["bm25_score"] == 2.0
        assert results[0]["distance"] is None

    @pytest.mark.asyncio
    async def test_both_fail_returns_empty(self, mock_chroma, mock_bm25):
        """两个检索器都异常 → 返回空列表。"""
        mock_chroma.query.side_effect = ValueError("ChromaDB unavailable")
        mock_bm25.search.side_effect = RuntimeError("BM25 unavailable")

        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        results = await hr.search(user_id=1, query="手机", top_k=5)
        assert results == []

    @pytest.mark.asyncio
    async def test_both_no_results_returns_empty(self, mock_chroma, mock_bm25):
        """两个检索器都无匹配 → 返回空列表。"""
        mock_chroma.query.return_value = {
            "documents": [[]],
            "metadatas": [[]],
            "distances": [[]],
            "ids": [[]],
        }
        mock_bm25.search.return_value = []

        hr = HybridRetriever(chroma_collection=mock_chroma, bm25_index=mock_bm25)
        results = await hr.search(user_id=1, query="不存在的内容", top_k=5)
        assert results == []
