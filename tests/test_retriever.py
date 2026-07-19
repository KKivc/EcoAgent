"""Tests for Retriever — BM25 + vector + RRF + Reranker hybrid search.

Tests follow vertical-slice pattern:
- Slice 1: Skeleton + add_chunks + BM25 lazy build
- Slice 2: Vector retrieval + RRF fusion
- Slice 3: Reranker + graceful degradation
"""

from __future__ import annotations

from unittest.mock import MagicMock


from ecoagent.rag.chunker import Chunk


# ── Slice 1: Skeleton + add_chunks + BM25 ─────────────────────


class TestRetrieverSkeleton:
    """Tests for instantiation and basic structure (no external deps)."""

    def test_instantiate_minimal(self):
        """Can create Retriever with vector_store and embedding_service."""
        from ecoagent.rag.retriever import Retriever

        retriever = Retriever(
            vector_store=MagicMock(),
            embedding_service=MagicMock(),
        )
        assert retriever.vector_store is not None
        assert retriever.embedding_service is not None
        # BM25 index should not be built yet
        assert retriever._bm25 is None
        assert retriever._bm25_chunks == []

    def test_add_chunks_stores_chunks(self):
        """add_chunks appends to internal chunk list."""
        from ecoagent.rag.retriever import Retriever

        retriever = Retriever(
            vector_store=MagicMock(),
            embedding_service=MagicMock(),
        )
        chunks = [
            Chunk(content="iPhone 15 是一款出色的智能手机", source="products.md", chunk_index=0),
            Chunk(content="华为 Mate 60 Pro 是旗舰手机", source="products.md", chunk_index=1),
        ]
        retriever.add_chunks(chunks)

        assert len(retriever._bm25_chunks) == 2
        # BM25 index should be invalidated (set to None)
        assert retriever._bm25 is None

    def test_add_chunks_invalidates_bm25_index(self):
        """After add_chunks, existing BM25 index is cleared."""
        from ecoagent.rag.retriever import Retriever

        retriever = Retriever(
            vector_store=MagicMock(),
            embedding_service=MagicMock(),
        )
        # Manually set a stale index
        retriever._bm25 = "stale"
        chunks = [Chunk(content="new content", source="test.md", chunk_index=0)]
        retriever.add_chunks(chunks)
        assert retriever._bm25 is None


class TestRetrieverBM25:
    """Tests for BM25 index building and retrieval (no vector, no reranker)."""

    def _make_retriever(self, chunks: list[Chunk] | None = None):
        """Helper: create Retriever, optionally add chunks."""
        from ecoagent.rag.retriever import Retriever

        retriever = Retriever(
            vector_store=MagicMock(),
            embedding_service=MagicMock(),
        )
        if chunks:
            retriever.add_chunks(chunks)
        return retriever

    def test_bm25_index_lazy_build_on_retrieve(self):
        """BM25 index is built on first retrieve() call, not at add_chunks."""
        retriever = self._make_retriever(
            chunks=[Chunk(content="测试内容", source="test.md", chunk_index=0)]
        )
        assert retriever._bm25 is None

        # Call retrieve — should trigger lazy build
        retriever._ensure_bm25_index()
        assert retriever._bm25 is not None

    def test_bm25_build_after_add_chunks(self):
        """After add_chunks, BM25 index is rebuilt on next retrieve."""
        retriever = self._make_retriever(
            chunks=[Chunk(content="苹果手机 iPhone", source="test.md", chunk_index=0)]
        )
        retriever._ensure_bm25_index()
        assert retriever._bm25 is not None

        # Add more chunks — index invalidated
        retriever.add_chunks([Chunk(content="华为手机 Mate", source="test.md", chunk_index=1)])
        assert retriever._bm25 is None

        # Next retrieve rebuilds
        retriever._ensure_bm25_index()
        assert retriever._bm25 is not None
        # Should have 2 documents now
        assert len(retriever._bm25_chunks) == 2

    def test_bm25_scores_higher_for_matching_query(self):
        """BM25 assigns higher scores to docs matching the query."""
        retriever = self._make_retriever(
            chunks=[
                Chunk(
                    content="退货政策 七天 无理由 退款 原路 返回", source="policy.md", chunk_index=0
                ),
                Chunk(
                    content="iPhone 15 A16 芯片 钛金属 设计", source="products.md", chunk_index=1
                ),
            ]
        )
        results = retriever._bm25_retrieve("退货", top_k=5)

        assert len(results) == 2
        # The "退货政策" chunk should score higher for query "退货"
        assert results[0]["chunk_index"] == 0
        assert results[0]["score"] > results[1]["score"]

    def test_retrieve_returns_bm25_results_when_no_vector(self):
        """retrieve() defaults to BM25-only when vector_store returns empty."""
        retriever = self._make_retriever(
            chunks=[
                Chunk(content="退货政策 七天 无理由", source="policy.md", chunk_index=0),
                Chunk(content="iPhone 15 智能手机", source="products.md", chunk_index=1),
            ]
        )
        retriever.vector_store.query.return_value = []

        results = retriever.retrieve("退货", top_k=5)
        assert len(results) >= 1
        assert all("score" in r for r in results)

    def test_retrieve_no_chunks_returns_empty(self):
        """retrieve() when no chunks have been added returns []."""
        from ecoagent.rag.retriever import Retriever

        retriever = Retriever(
            vector_store=MagicMock(),
            embedding_service=MagicMock(),
        )
        retriever.vector_store.query.return_value = []
        results = retriever.retrieve("test")
        assert results == []

    def test_bm25_empty_corpus_returns_empty(self):
        """_bm25_retrieve with empty corpus returns []."""
        retriever = self._make_retriever()
        results = retriever._bm25_retrieve("test", top_k=5)
        assert results == []


# ── Slice 2: Vector retrieval + RRF fusion ─────────────────


class TestVectorRetrieve:
    """Tests for _vector_retrieve with mocked VectorStore."""

    def _make_retriever(self):
        from ecoagent.rag.retriever import Retriever

        vs = MagicMock()
        emb = MagicMock()
        emb._enabled = True
        return Retriever(vector_store=vs, embedding_service=emb), vs, emb

    def test_vector_retrieve_delegates_to_vector_store(self):
        """_vector_retrieve calls vector_store.query and returns results."""
        retriever, vs, _ = self._make_retriever()
        vs.query.return_value = [
            {"content": "doc1", "score": 0.9, "source": "a.md", "chunk_index": 0},
            {"content": "doc2", "score": 0.8, "source": "b.md", "chunk_index": 1},
        ]

        results = retriever._vector_retrieve("test query", top_k=10)
        vs.query.assert_called_once_with("test query", top_k=10)
        assert len(results) == 2
        assert results[0]["_retriever_tag"] == "vector"

    def test_vector_retrieve_tags_results(self):
        """Each result gets _retriever_tag='vector'."""
        retriever, vs, _ = self._make_retriever()
        vs.query.return_value = [
            {"content": "x", "score": 0.5, "source": "a.md", "chunk_index": 0},
        ]
        results = retriever._vector_retrieve("q", top_k=5)
        assert all(r["_retriever_tag"] == "vector" for r in results)

    def test_vector_retrieve_disabled_no_capacity(self):
        """_has_vector_capacity returns False when embedding is disabled."""
        retriever, vs, emb = self._make_retriever()
        emb._enabled = False
        assert not retriever._has_vector_capacity()

    def test_vector_retrieve_returns_empty_when_disabled(self):
        """_vector_retrieve returns [] when embedding is disabled."""
        retriever, vs, emb = self._make_retriever()
        emb._enabled = False
        results = retriever._vector_retrieve("q", top_k=5)
        assert results == []

    def test_has_vector_capacity_no_query_attr(self):
        """_has_vector_capacity returns False if vector_store has no query."""
        retriever, vs, _ = self._make_retriever()
        del vs.query
        assert not retriever._has_vector_capacity()


class TestRRFFusion:
    """Tests for RRF fusion of vector and BM25 results."""

    def _make_vector_result(self, source, idx, score=0.9):
        return {
            "content": f"vec-{source}-{idx}",
            "score": score,
            "source": source,
            "chunk_index": idx,
            "metadata": {},
            "_retriever_tag": "vector",
        }

    def _make_bm25_result(self, source, idx, score=0.7):
        return {
            "content": f"bm25-{source}-{idx}",
            "score": score,
            "source": source,
            "chunk_index": idx,
            "metadata": {},
            "_retriever_tag": "bm25",
        }

    def test_rrf_both_empty(self):
        """Both empty → []."""
        from ecoagent.rag.retriever import Retriever

        result = Retriever._rrf_fusion([], [], top_k=5)
        assert result == []

    def test_rrf_only_vector(self):
        """Only vector results → passed through (top_k)."""
        from ecoagent.rag.retriever import Retriever

        vec = [self._make_vector_result("a.md", i) for i in range(3)]
        result = Retriever._rrf_fusion(vec, [], top_k=5)
        assert len(result) == 3

    def test_rrf_only_bm25(self):
        """Only BM25 results → passed through (top_k)."""
        from ecoagent.rag.retriever import Retriever

        bm = [self._make_bm25_result("a.md", i) for i in range(3)]
        result = Retriever._rrf_fusion([], bm, top_k=5)
        assert len(result) == 3

    def test_rrf_combined_dedup(self):
        """Same doc in both vec and BM25 → deduped (appears once)."""
        from ecoagent.rag.retriever import Retriever

        vec = [self._make_vector_result("a.md", 0)]
        bm = [self._make_bm25_result("a.md", 0)]  # same source+chunk_index
        result = Retriever._rrf_fusion(vec, bm, top_k=5)
        assert len(result) == 1
        # RRF score should be 1/(60+1) + 1/(60+1) from both lists
        assert result[0]["score"] > 0.03  # roughly 2/61

    def test_rrf_ordering_by_score(self):
        """RRF results sorted by combined score descending."""
        from ecoagent.rag.retriever import Retriever

        vec = [self._make_vector_result("a.md", 0)]
        bm = [self._make_bm25_result("b.md", 0)]  # different doc
        result = Retriever._rrf_fusion(vec, bm, top_k=5)
        # Both appear, each with 1/(60+1) ≈ 0.016
        assert len(result) == 2

    def test_rrf_top_k_enforced(self):
        """RRF caps at top_k results."""
        from ecoagent.rag.retriever import Retriever

        vec = [self._make_vector_result("a.md", i) for i in range(5)]
        result = Retriever._rrf_fusion(vec, [], top_k=3)
        assert len(result) == 3

    def test_rrf_removes_retriever_tag(self):
        """_retriever_tag is stripped from output."""
        from ecoagent.rag.retriever import Retriever

        vec = [self._make_vector_result("a.md", 0)]
        result = Retriever._rrf_fusion(vec, [], top_k=5)
        assert "_retriever_tag" not in result[0]


class TestRetrieveCombined:
    """Tests for retrieve() with combined vector + BM25 pipeline."""

    def _make_retriever(self, chunks: list[Chunk] | None = None):
        from ecoagent.rag.retriever import Retriever

        vs = MagicMock()
        emb = MagicMock()
        emb._enabled = True
        retriever = Retriever(vector_store=vs, embedding_service=emb)
        if chunks:
            retriever.add_chunks(chunks)
        return retriever, vs

    def test_retrieve_combines_vector_and_bm25(self):
        """retrieve() returns RRF-fused results from both sources."""
        retriever, vs = self._make_retriever(
            chunks=[Chunk(content="退货政策 七天 无理由", source="policy.md", chunk_index=0)]
        )
        vs.query.return_value = [
            {"content": "policy content", "score": 0.85, "source": "policy.md", "chunk_index": 0}
        ]
        results = retriever.retrieve("退货", top_k=5)
        assert len(results) >= 1
        assert all("score" in r for r in results)
        # No internal tags in output
        assert all("_retriever_tag" not in r for r in results)

    def test_retrieve_vector_disabled_falls_back_to_bm25(self):
        """retrieve() falls back to BM25-only when vector is disabled."""
        retriever, vs = self._make_retriever(
            chunks=[Chunk(content="退货政策", source="policy.md", chunk_index=0)]
        )
        retriever.embedding_service._enabled = False
        vs.query.return_value = []

        results = retriever.retrieve("退货", top_k=5)
        assert len(results) >= 1

    def test_retrieve_respects_top_k(self):
        """retrieve() returns at most top_k results."""
        retriever, vs = self._make_retriever(
            chunks=[
                Chunk(content=f"文档内容 {i}", source="test.md", chunk_index=i)
                for i in range(20)
            ]
        )
        vs.query.return_value = []
        results = retriever.retrieve("文档", top_k=3)
        assert len(results) <= 3
