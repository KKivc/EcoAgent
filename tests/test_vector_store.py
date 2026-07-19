"""Tests for VectorStore (ChromaDB-backed).

Plan for Task 3.2 slices:
  Slice 1: Skeleton + Config integration + add_documents (graceful skip + enabled)
  Slice 2: query(query, top_k=5)
  Slice 3: delete_document(source) + list_documents()
"""

from __future__ import annotations

import logging

import chromadb
import pytest

from ecoagent.rag.chunker import Chunk
from ecoagent.rag.vector_store import VectorStore


# ── 辅助：Mock EmbeddingService ─────────────────────────


class _FakeEmbeddingService:
    """Deterministic fake embedding for testing (4-dim vectors)."""

    def __init__(self, enabled: bool = True):
        self._enabled = enabled

    def embed(self, text: str) -> list[float]:
        """Return deterministic 4-dim vector based on text content."""
        if not self._enabled:
            return []
        base = sum(ord(c) for c in text) if text else 0
        return [float(base * (i + 1) % 100) / 100.0 for i in range(4)]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Batch version of embed."""
        if not self._enabled:
            return []
        return [self.embed(t) for t in texts]


def _make_store(
    *,
    enabled: bool = True,
    client: chromadb.Client | None = None,
) -> VectorStore:
    """Create a VectorStore pre-configured for testing.

    Each call starts with a clean ``documents`` collection (EphemeralClient
    shares DuckDB in-memory state across instances, so we clean first).
    """
    service = _FakeEmbeddingService(enabled=enabled)
    if client is None:
        client = chromadb.EphemeralClient()
    # Ensure clean state — DuckDB in-memory is process-global, so each
    # EphemeralClient shares the same store.  We delete the collection
    # so the next test starts fresh.
    _clean_collection(client, VectorStore.COLLECTION_NAME)
    return VectorStore(
        chroma_path=":memory:",
        embedding_service=service,
        _client=client,
    )


def _clean_collection(client: chromadb.Client, name: str) -> None:
    """Delete a ChromaDB collection if it exists (no-op if absent)."""
    try:
        client.delete_collection(name)
    except (ValueError, chromadb.errors.NotFoundError):
        pass


def _make_chunks(*sources: str) -> list[Chunk]:
    """Create a list of Chunk objects from source strings.

    Each source string generates one chunk with that source.
    Multiple strings generate multiple chunks, each with chunk_index 0.
    """
    return [Chunk(content=f"Content from {s}", source=s, chunk_index=0) for s in sources]


# ── Slice 1: Skeleton + Config + add_documents ──────────


class TestVectorStoreCreation:
    """VectorStore 创建和配置验证"""

    def test_construct_with_explicit_params(self):
        """显式传参构造"""
        service = _FakeEmbeddingService(enabled=True)
        store = VectorStore(
            chroma_path="/tmp/test_chroma",
            embedding_service=service,
        )
        assert isinstance(store, VectorStore)

    def test_from_config_returns_store(self):
        """from_config() 返回 VectorStore 实例"""
        store = VectorStore.from_config()
        assert isinstance(store, VectorStore)

    def test_from_config_uses_chroma_path(self):
        """from_config() 使用配置中的 chroma_path"""
        store = VectorStore.from_config()
        from ecoagent.config import load_config

        cfg = load_config()
        # Access the private attribute to verify; OK for same-package test
        assert store._chroma_path == cfg.chroma_path


class TestAddDocuments:
    """add_documents(chunks) 行为验证"""

    def test_add_empty_list_returns_zero(self):
        """空列表返回 0"""
        store = _make_store(enabled=True)
        count = store.add_documents([])
        assert count == 0

    def test_add_returns_count(self):
        """返回写入的 chunk 数量"""
        store = _make_store(enabled=True)
        chunks = _make_chunks("a.txt", "b.txt")
        count = store.add_documents(chunks)
        assert count == 2

    def test_add_persists_to_chromadb(self):
        """数据实际写入 ChromaDB"""
        client = chromadb.EphemeralClient()
        store = _make_store(enabled=True, client=client)
        chunks = [Chunk(content="Hello world", source="test.txt", chunk_index=0)]
        store.add_documents(chunks)

        col = client.get_collection("documents")
        assert col.count() == 1
        result = col.get(ids=["test.txt::0"])
        assert result["documents"][0] == "Hello world"
        assert result["metadatas"][0]["source"] == "test.txt"
        assert result["metadatas"][0]["chunk_index"] == 0

    def test_add_embeds_content(self):
        """发送给 ChromaDB 的 embeddings 来自 EmbeddingService"""
        client = chromadb.EphemeralClient()
        _clean_collection(client, VectorStore.COLLECTION_NAME)
        service = _FakeEmbeddingService(enabled=True)
        store = VectorStore(
            chroma_path=":memory:",
            embedding_service=service,
            _client=client,
        )
        chunk = Chunk(content="test", source="x.txt", chunk_index=0)
        store.add_documents([chunk])

        # Verify embeddings were stored (ChromaDB wouldn't accept empty ones)
        col = client.get_collection("documents")
        stored = col.get(ids=["x.txt::0"], include=["embeddings"])
        # The stored embeddings should match our fake service's output
        # (ChromaDB stores float32 → slight precision loss)
        expected = service.embed("test")
        stored_embedding = stored["embeddings"][0].tolist()
        for a, b in zip(stored_embedding, expected):
            assert a == pytest.approx(b, abs=1e-5)

    def test_add_returns_zero_when_embedding_disabled(self, caplog):
        """EmbeddingService disabled 时 add 返回 0"""
        caplog.set_level(logging.WARNING)
        store = _make_store(enabled=False)
        chunks = _make_chunks("a.txt")
        count = store.add_documents(chunks)
        assert count == 0

    def test_add_does_not_touch_chromadb_when_disabled(self):
        """EmbeddingService disabled 时不写 ChromaDB"""
        client = chromadb.EphemeralClient()
        store = _make_store(enabled=False, client=client)
        chunks = _make_chunks("a.txt")
        store.add_documents(chunks)

        # Collection should not exist (never created)
        with pytest.raises(chromadb.errors.NotFoundError):
            client.get_collection("documents")


# ── Slice 2: query ─────────────────────────────────────


class TestQuery:
    """query(query_text, top_k=5) 行为验证"""

    def _store_with_data(self, client) -> VectorStore:
        """Return a store with 3 pre-inserted chunks and the owning client."""
        store = _make_store(enabled=True, client=client)
        chunks = [
            Chunk(content="退款政策：签收后7天内可申请退款", source="policy.txt", chunk_index=0),
            Chunk(content="发货政策：下单后48小时内发货", source="policy.txt", chunk_index=1),
            Chunk(content="商品A 是一款高性能无线鼠标", source="product.txt", chunk_index=0),
        ]
        store.add_documents(chunks)
        return store

    def test_query_returns_list_of_dicts(self):
        """query 返回 list[dict]"""
        client = chromadb.EphemeralClient()
        store = self._store_with_data(client)
        results = store.query("退款")
        assert isinstance(results, list)
        assert len(results) > 0
        assert all(isinstance(r, dict) for r in results)

    def test_query_returns_correct_fields(self):
        """返回结果包含 content / score / source / chunk_index / metadata"""
        client = chromadb.EphemeralClient()
        store = self._store_with_data(client)
        results = store.query("退款")
        for r in results:
            assert "content" in r
            assert "score" in r
            assert "source" in r
            assert "chunk_index" in r
            assert "metadata" in r

    def test_query_returns_content_and_metadata(self):
        """返回的 content 和 metadata 来自写入时的数据"""
        client = chromadb.EphemeralClient()
        store = self._store_with_data(client)
        # Use top_k large enough to return all chunks (fake embedding has no
        # semantic meaning, so we can't rely on ranking order)
        results = store.query("无线鼠标", top_k=5)
        assert len(results) == 3
        sources = {r["source"] for r in results}
        assert "policy.txt" in sources
        assert "product.txt" in sources
        # Metadata should be present
        assert all(isinstance(r["metadata"], dict) for r in results)
        # Each result has the expected fields
        for r in results:
            assert isinstance(r["content"], str)
            assert isinstance(r["chunk_index"], int)

    def test_query_respects_top_k(self):
        """top_k 参数控制返回条数"""
        client = chromadb.EphemeralClient()
        store = self._store_with_data(client)
        results_1 = store.query("政策", top_k=1)
        assert len(results_1) == 1

        results_3 = store.query("政策", top_k=3)
        assert len(results_3) == 3

    def test_query_returns_score_in_range(self):
        """score 是 [0, 1] 范围内的 float"""
        client = chromadb.EphemeralClient()
        store = self._store_with_data(client)
        results = store.query("退款")
        for r in results:
            assert isinstance(r["score"], float)
            assert 0.0 <= r["score"] <= 1.0

    def test_query_returns_empty_when_embedding_disabled(self):
        """EmbeddingService disabled 时 query 返回空列表"""
        store = _make_store(enabled=False)
        results = store.query("退款")
        assert results == []

    def test_query_returns_empty_when_no_data(self):
        """无数据时 query 返回空列表"""
        client = chromadb.EphemeralClient()
        store = _make_store(enabled=True, client=client)
        results = store.query("退款")
        assert results == []


# ── Slice 3: delete_document + list_documents ─────────


class TestDeleteDocument:
    """delete_document(source) 行为验证"""

    def test_delete_removes_source(self):
        """删除后该 source 的文档不再可查"""
        client = chromadb.EphemeralClient()
        store = _make_store(enabled=True, client=client)
        chunks = [
            Chunk(content="内容A", source="a.txt", chunk_index=0),
            Chunk(content="内容B", source="b.txt", chunk_index=0),
        ]
        store.add_documents(chunks)
        assert len(store.query("内容", top_k=5)) == 2

        store.delete_document("a.txt")

        results = store.query("内容", top_k=5)
        sources = {r["source"] for r in results}
        assert "a.txt" not in sources
        assert "b.txt" in sources

    def test_delete_nonexistent_source(self):
        """删除不存在的 source 不报错"""
        client = chromadb.EphemeralClient()
        store = _make_store(enabled=True, client=client)
        # Should not raise
        store.delete_document("nonexistent.txt")

    def test_delete_multiple_chunks_same_source(self):
        """删除 source 时删除该源的所有 chunk"""
        client = chromadb.EphemeralClient()
        store = _make_store(enabled=True, client=client)
        chunks = [
            Chunk(content="政策A", source="policy.txt", chunk_index=0),
            Chunk(content="政策B", source="policy.txt", chunk_index=1),
            Chunk(content="商品A", source="product.txt", chunk_index=0),
        ]
        store.add_documents(chunks)
        assert len(store.query("", top_k=5)) == 3

        store.delete_document("policy.txt")

        results = store.query("", top_k=5)
        assert len(results) == 1
        assert results[0]["source"] == "product.txt"

    def test_delete_also_works_when_embedding_disabled(self):
        """Embedding disabled 不影响 delete（metadata 操作）"""
        client = chromadb.EphemeralClient()
        # First, add data with enabled embedding
        store_enabled = _make_store(enabled=True, client=client)
        store_enabled.add_documents(
            [
                Chunk(content="数据", source="x.txt", chunk_index=0),
            ]
        )

        # Then delete with disabled embedding — still works (no embedding needed)
        store_disabled = _make_store(enabled=False, client=client)
        store_disabled.delete_document("x.txt")

        # Verify deletion via enabled store
        results = store_enabled.query("数据", top_k=5)
        assert len(results) == 0


class TestListDocuments:
    """list_documents() 行为验证"""

    def test_list_returns_sources(self):
        """返回所有已索引的文档来源"""
        client = chromadb.EphemeralClient()
        store = _make_store(enabled=True, client=client)
        chunks = [
            Chunk(content="内容A", source="a.txt", chunk_index=0),
            Chunk(content="内容B", source="b.txt", chunk_index=0),
            Chunk(content="内容C", source="a.txt", chunk_index=1),
        ]
        store.add_documents(chunks)

        sources = store.list_documents()
        assert isinstance(sources, list)
        assert all(isinstance(s, str) for s in sources)
        assert set(sources) == {"a.txt", "b.txt"}

    def test_list_returns_sorted(self):
        """返回列表按字母序排序"""
        client = chromadb.EphemeralClient()
        store = _make_store(enabled=True, client=client)
        store.add_documents(
            [
                Chunk(content="Z内容", source="z.txt", chunk_index=0),
                Chunk(content="A内容", source="a.txt", chunk_index=0),
            ]
        )

        sources = store.list_documents()
        assert sources == ["a.txt", "z.txt"]

    def test_list_empty_when_no_data(self):
        """无数据时返回空列表"""
        client = chromadb.EphemeralClient()
        store = _make_store(enabled=True, client=client)
        assert store.list_documents() == []

    def test_list_after_delete(self):
        """删除后 list 不再包含该 source"""
        client = chromadb.EphemeralClient()
        store = _make_store(enabled=True, client=client)
        store.add_documents(
            [
                Chunk(content="A", source="a.txt", chunk_index=0),
                Chunk(content="B", source="b.txt", chunk_index=0),
            ]
        )
        store.delete_document("a.txt")

        sources = store.list_documents()
        assert sources == ["b.txt"]
