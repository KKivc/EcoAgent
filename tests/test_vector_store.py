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
    return [
        Chunk(content=f"Content from {s}", source=s, chunk_index=0)
        for s in sources
    ]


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
