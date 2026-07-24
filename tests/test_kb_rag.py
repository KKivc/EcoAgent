"""Tests for KBRAG — end-to-end RAG pipeline.

Plan for Task 4.1 slices:
  Slice 1: KBRAG skeleton + from_config() + ingest_document() (happy path)
  Slice 2: retrieve(query, top_k=5)
  Slice 3: Graceful degradation (disabled embedding, edge cases)

Plan for Task 2.4 slices (KBRAG graph hybrid integration):
  Slice 1: Constructor accepts optional graph_store, extractor, retriever
  Slice 2: ingest_document with entity extraction + graph + BM25
  Slice 3: retrieve with hybrid + entity relations
  Slice 4: Graceful degradation + backward compat integration
"""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import chromadb
import pytest

from ecoagent.rag.chunker import Chunker
from ecoagent.rag.kb_rag import KBRAG
from ecoagent.rag.parser.converter import DocumentConverter
from ecoagent.rag.vector_store import VectorStore


# ── 辅助：Fake EmbeddingService ─────────────────────────

import asyncio


def _ingest(kb: KBRAG, path: str) -> dict:
    """Helper: run async ingest_document synchronously for tests."""
    return asyncio.run(kb.ingest_document(path))


class _FakeEmbeddingService:
    """Deterministic fake embedding for testing (4-dim vectors)."""

    def __init__(self, enabled: bool = True):
        self._enabled = enabled

    def embed(self, text: str) -> list[float]:
        if not self._enabled:
            return []
        base = sum(ord(c) for c in text) if text else 0
        return [float(base * (i + 1) % 100) / 100.0 for i in range(4)]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not self._enabled:
            return []
        return [self.embed(t) for t in texts]


def _make_vector_store(
    *,
    enabled: bool = True,
    client: chromadb.Client | None = None,
) -> VectorStore:
    """Create a VectorStore pre-configured for testing with fake embedding."""
    service = _FakeEmbeddingService(enabled=enabled)
    if client is None:
        client = chromadb.EphemeralClient()
    # Clean collection — DuckDB in-memory is process-global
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


# ── Slice 1: Skeleton + Config + ingest_document ────────


class TestKBRAGCreation:
    """KBRAG 创建和配置验证"""

    def test_construct_with_explicit_deps(self):
        """显式传参构造"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        assert isinstance(kb, KBRAG)

    def test_from_config_returns_instance(self):
        """from_config() 返回 KBRAG 实例"""
        kb = KBRAG.from_config()
        assert isinstance(kb, KBRAG)

    def test_from_config_has_default_fields(self):
        """from_config() 创建的实例各字段可用"""
        kb = KBRAG.from_config()
        assert hasattr(kb, "converter")
        assert hasattr(kb, "chunker")
        assert hasattr(kb, "vector_store")


class TestIngestDocument:
    """ingest_document(file_path) 行为验证"""

    def test_ingest_returns_correct_shape(self):
        """返回 dict 含 filename 和 chunk_count"""
        client = chromadb.EphemeralClient()
        store = _make_vector_store(enabled=True, client=client)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        result = _ingest(kb, "tests/fixtures/sample.md")

        assert isinstance(result, dict)
        assert "filename" in result
        assert "chunk_count" in result
        assert result["filename"] == "sample.md"
        assert isinstance(result["chunk_count"], int)
        assert result["chunk_count"] > 0

    def test_ingest_writes_to_vector_store(self):
        """数据实际写入 VectorStore"""
        client = chromadb.EphemeralClient()
        store = _make_vector_store(enabled=True, client=client)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        _ingest(kb, "tests/fixtures/sample.md")

        docs = store.list_documents()
        assert "sample.md" in docs

    def test_ingest_chunk_count_matches_stored(self):
        """返回的 chunk_count 与实际写入数一致"""
        client = chromadb.EphemeralClient()
        store = _make_vector_store(enabled=True, client=client)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        result = _ingest(kb, "tests/fixtures/sample.md")

        col = client.get_collection(VectorStore.COLLECTION_NAME)
        assert col.count() == result["chunk_count"]

    def test_ingest_non_existent_file_raises(self):
        """不存在的文件抛出 FileNotFoundError"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        with pytest.raises(FileNotFoundError):
            _ingest(kb, "tests/fixtures/nonexistent.md")


# ── Slice 2: retrieve ───────────────────────────────────


class TestRetrieve:
    """retrieve(query, top_k=5) 行为验证"""

    @pytest.fixture
    def kb_with_data(self) -> KBRAG:
        """Return a KBRAG instance with sample.md already ingested."""
        client = chromadb.EphemeralClient()
        store = _make_vector_store(enabled=True, client=client)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        _ingest(kb, "tests/fixtures/sample.md")
        return kb

    def test_retrieve_returns_string(self, kb_with_data: KBRAG):
        """retrieve 返回字符串"""
        result = kb_with_data.retrieve("会员权益")
        assert isinstance(result, str)
        assert len(result) > 0

    def test_retrieve_contains_source(self, kb_with_data: KBRAG):
        """结果包含来源文件名"""
        result = kb_with_data.retrieve("会员权益")
        assert "sample.md" in result

    def test_retrieve_contains_content(self, kb_with_data: KBRAG):
        """结果包含检索到的文本内容"""
        result = kb_with_data.retrieve("会员权益")
        # Should contain content from the document
        assert "会员" in result or "等级" in result or "积分" in result

    def test_retrieve_contains_score(self, kb_with_data: KBRAG):
        """结果包含匹配分数"""
        result = kb_with_data.retrieve("会员权益")
        # Score should be a number like 0.85
        import re

        assert re.search(r"\d+\.\d+", result)

    def test_retrieve_respects_top_k(self):
        """top_k 控制返回结果数量"""
        client = chromadb.EphemeralClient()
        store = _make_vector_store(enabled=True, client=client)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        _ingest(kb, "tests/fixtures/sample.md")

        result_1 = kb.retrieve("会员权益", top_k=1)
        result_5 = kb.retrieve("会员权益", top_k=5)

        # top_k=1 should produce shorter output than top_k=5
        assert len(result_1) <= len(result_5)

    def test_retrieve_no_results(self):
        """无匹配结果时返回提示信息"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )

        result = kb.retrieve("不存在的查询")
        assert isinstance(result, str)
        assert "未检索到相关结果" in result


# ── Slice 3: Graceful degradation + edge cases ──────────


class TestGracefulDegradation:
    """EmbeddingService disabled / empty file / graceful skip"""

    def test_ingest_skip_when_embedding_disabled(self):
        """Embedding disabled 时 ingest 仍解析和切分，但向量存储跳过，chunk_count 反映总块数"""
        client = chromadb.EphemeralClient()
        store = _make_vector_store(enabled=False, client=client)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )

        result = _ingest(kb, "tests/fixtures/sample.md")

        assert isinstance(result, dict)
        assert result["filename"] == "sample.md"
        # 嵌入禁用时，解析/切分完成返回 chunks 数（而非 0）
        assert result["chunk_count"] == 4

    def test_ingest_skip_does_not_write_chromadb(self):
        """Embedding disabled 时不写 ChromaDB"""
        client = chromadb.EphemeralClient()
        store = _make_vector_store(enabled=False, client=client)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        _ingest(kb, "tests/fixtures/sample.md")

        # Collection should not exist (never created)
        with pytest.raises(chromadb.errors.NotFoundError):
            client.get_collection(VectorStore.COLLECTION_NAME)

    def test_retrieve_skip_when_embedding_disabled(self):
        """Embedding disabled 时 retrieve 返回无结果提示"""
        store = _make_vector_store(enabled=False)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )

        result = kb.retrieve("会员权益")
        assert isinstance(result, str)
        assert "未检索" in result or "无" in result

    def test_ingest_empty_file_handled_gracefully(self):
        """空文件不报错，正常返回 dict"""
        import tempfile
        import os

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".md", delete=False, encoding="utf-8"
        ) as f:
            f.write("")
            empty_path = f.name

        try:
            store = _make_vector_store(enabled=True)
            kb = KBRAG(
                converter=DocumentConverter(),
                chunker=Chunker(),
                vector_store=store,
            )
            result = _ingest(kb, empty_path)

            assert isinstance(result, dict)
            assert result["filename"].endswith(".md")
            assert isinstance(result["chunk_count"], int)
        finally:
            os.unlink(empty_path)

    def test_ingest_skip_logs_warning(self, caplog):
        """Embedding disabled 时记录 warning 日志"""
        caplog.set_level(logging.WARNING)
        store = _make_vector_store(enabled=False)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        _ingest(kb, "tests/fixtures/sample.md")

        # Should contain a warning about skipped embedding
        assert any("skipped" in rec.message or "disabled" in rec.message for rec in caplog.records)


# ── Slice 1: Constructor + from_config with optional components ──


class TestKBRAGOptionalComponents:
    """KBRAG 接受可选的 graph_store, extractor, retriever 参数"""

    def test_construct_without_optional_params(self):
        """不传可选参数，默认值为 None"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        assert kb.graph_store is None
        assert kb.extractor is None
        assert kb.retriever is None

    def test_construct_with_optional_params(self):
        """显式传入 graph_store, extractor, retriever"""
        store = _make_vector_store(enabled=True)
        graph_store = MagicMock()
        extractor = MagicMock()
        retriever = MagicMock()

        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
            graph_store=graph_store,
            extractor=extractor,
            retriever=retriever,
        )
        assert kb.graph_store is graph_store
        assert kb.extractor is extractor
        assert kb.retriever is retriever

    def test_construct_with_partial_optional_params(self):
        """只传部分可选参数，其余为 None"""
        store = _make_vector_store(enabled=True)
        graph_store = MagicMock()

        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
            graph_store=graph_store,
        )
        assert kb.graph_store is graph_store
        assert kb.extractor is None
        assert kb.retriever is None

    def test_from_config_returns_instance(self):
        """from_config() 返回 KBRAG 实例（可选组件由 config 决定）"""
        kb = KBRAG.from_config()
        assert isinstance(kb, KBRAG)
        # 可选组件可能是 None 或实际实例，取决于 env
        assert hasattr(kb, "graph_store")
        assert hasattr(kb, "extractor")
        assert hasattr(kb, "retriever")


# ── Slice 2: ingest_document with entity extraction + graph + BM25 ──


class TestIngestWithGraph:
    """ingest_document 集成实体提取和图谱存储"""

    @pytest.fixture
    def mock_extractor(self):
        """Return a mock EntityExtractor that returns sample entities/relations."""
        from unittest.mock import AsyncMock

        m = MagicMock()
        m._enabled = True
        entities = [
            {"type": "Product", "name": "iPhone 15", "properties": {"price": 6999}},
            {"type": "Category", "name": "手机", "properties": {}},
        ]
        relations = [
            {
                "subject_type": "Product",
                "subject_name": "iPhone 15",
                "type": "BELONGS_TO",
                "object_type": "Category",
                "object_name": "手机",
            }
        ]
        m.extract = AsyncMock(return_value=(entities, relations))
        return m

    @pytest.fixture
    def kb_with_graph(self, mock_extractor):
        """Return a KBRAG instance with mocked graph components."""
        client = chromadb.EphemeralClient()
        store = _make_vector_store(enabled=True, client=client)
        graph_store = MagicMock()
        retriever = MagicMock()
        return (
            KBRAG(
                converter=DocumentConverter(),
                chunker=Chunker(),
                vector_store=store,
                graph_store=graph_store,
                extractor=mock_extractor,
                retriever=retriever,
            ),
            graph_store,
            retriever,
            mock_extractor,
        )

    def test_ingest_calls_extractor(self, kb_with_graph):
        """ingest_document 调用 extractor.extract"""
        kb, gs, rt, ex = kb_with_graph
        result = _ingest(kb, "tests/fixtures/sample.md")
        ex.extract.assert_called_once()
        assert result["entity_count"] == 2
        assert result["relation_count"] == 1

    def test_ingest_calls_graph_store_upserts(self, kb_with_graph):
        """extract 结果写入 graph_store"""
        kb, gs, rt, ex = kb_with_graph
        _ingest(kb, "tests/fixtures/sample.md")
        assert gs.upsert_entity.call_count == 2
        assert gs.upsert_relation.call_count == 1

    def test_ingest_does_not_feed_chunks_to_retriever(self, kb_with_graph):
        """ingest_document 不再 feed chunks，仅失效 BM25 缓存"""
        kb, gs, rt, ex = kb_with_graph
        _ingest(kb, "tests/fixtures/sample.md")
        rt.add_chunks.assert_not_called()
        # BM25 缓存通过 public API 失效
        rt.invalidate_cache.assert_called_once()

    def test_ingest_return_includes_entity_relation_counts(self, kb_with_graph):
        """返回 dict 包含 entity_count 和 relation_count"""
        kb, gs, rt, ex = kb_with_graph
        result = _ingest(kb, "tests/fixtures/sample.md")
        assert "entity_count" in result
        assert "relation_count" in result
        assert result["entity_count"] == 2
        assert result["relation_count"] == 1
        assert "chunk_count" in result
        assert "filename" in result

    def test_ingest_without_extractor_skips_graph(self):
        """没有 extractor 时 entity_count/relation_count 为 0"""
        client = chromadb.EphemeralClient()
        store = _make_vector_store(enabled=True, client=client)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        result = _ingest(kb, "tests/fixtures/sample.md")
        assert result["entity_count"] == 0
        assert result["relation_count"] == 0
        assert result["chunk_count"] > 0

    def test_ingest_without_retriever_still_works(self):
        """没有 retriever 时 ingest 正常完成"""
        ex = MagicMock()
        ex._enabled = True
        ex.extract.return_value = ([], [])
        graph_store = MagicMock()
        client = chromadb.EphemeralClient()
        store = _make_vector_store(enabled=True, client=client)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
            graph_store=graph_store,
            extractor=ex,
        )
        result = _ingest(kb, "tests/fixtures/sample.md")
        assert "entity_count" in result
        assert result["chunk_count"] > 0


# ── Slice 3: retrieve with hybrid + entity relations ─────


class TestRetrieveWithHybrid:
    """retrieve(query, top_k, mode) 测试 hybrid 和纯向量两种模式"""

    def test_retrieve_uses_hybrid_when_retriever_available(self):
        """retriever 存在时默认调用 retriever.hybrid"""
        store = _make_vector_store(enabled=True)
        retriever = MagicMock()
        retriever.hybrid.return_value = [
            {
                "content": "会员权益相关",
                "score": 0.9,
                "source": "sample.md",
                "chunk_index": 0,
                "metadata": {},
            }
        ]
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
            retriever=retriever,
        )
        result = kb.retrieve("会员权益")
        retriever.hybrid.assert_called_once()
        assert isinstance(result, str)
        assert "检索到" in result

    def test_retrieve_vector_mode_skips_hybrid(self):
        """mode='vector' 时跳过 retriever.hybrid，直接调 vector_store.query"""
        store = _make_vector_store(enabled=True)
        retriever = MagicMock()
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
            retriever=retriever,
        )
        _ingest(kb, "tests/fixtures/sample.md")
        result = kb.retrieve("会员权益", mode="vector")
        retriever.hybrid.assert_not_called()
        assert isinstance(result, str)
        assert "检索到" in result
        assert "向量检索" in result

    def test_retrieve_vector_mode_without_retriever(self):
        """mode='vector' 且无 retriever 时正常工作"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        _ingest(kb, "tests/fixtures/sample.md")
        result = kb.retrieve("会员权益", mode="vector")
        assert isinstance(result, str)
        assert "检索到" in result
        assert "向量检索" in result

    def test_retrieve_invalid_mode_raises(self):
        """非法 mode 抛出 ValueError"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        with pytest.raises(ValueError, match="Unknown mode"):
            kb.retrieve("test", mode="bm25")

    def test_retrieve_falls_back_to_vector_store(self):
        """无 retriever 时使用 vector_store.query"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        _ingest(kb, "tests/fixtures/sample.md")
        result = kb.retrieve("会员权益")
        assert isinstance(result, str)
        assert "检索到" in result

    def test_retrieve_includes_entity_relations(self):
        """graph_store 可用时输出包含关联实体"""
        store = _make_vector_store(enabled=True)
        # Pre-ingest so vector store has data
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        _ingest(kb, "tests/fixtures/sample.md")

        graph_store = MagicMock()
        graph_store._enabled = True
        graph_store.query_entities.return_value = [
            {"id": 1, "type": "Product", "name": "iPhone 15", "properties": {}}
        ]
        graph_store.query_related.return_value = [
            {
                "subject_type": "Product",
                "subject_name": "iPhone 15",
                "relation_type": "BELONGS_TO",
                "object_type": "Category",
                "object_name": "手机",
                "properties": {},
            }
        ]

        kb2 = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
            graph_store=graph_store,
        )
        result = kb2.retrieve("会员权益")
        assert "关联实体" in result
        assert "iPhone 15" in result
        assert "手机" in result

    def test_retrieve_without_graph_store(self):
        """无 graph_store 时 retrieve 正常返回文本结果"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        _ingest(kb, "tests/fixtures/sample.md")
        result = kb.retrieve("会员权益")
        assert isinstance(result, str)
        # Should NOT contain entity section
        assert "关联实体" not in result

    def test_retrieve_no_results_with_optional_components(self):
        """无可选组件时返回无结果提示"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
            graph_store=MagicMock(),
            retriever=MagicMock(),
            extractor=MagicMock(),
        )
        kb.retriever.hybrid.return_value = []
        result = kb.retrieve("不存在的查询")
        assert isinstance(result, str)
        assert "未检索到相关结果" in result


# ── retrieve_raw: 测评用纯数据接口 ──────────────────


class TestRetrieveRaw:
    """retrieve_raw() 返回结构化 list[dict]，无格式化、无实体关系"""

    def test_retrieve_raw_returns_list_of_dicts(self):
        """默认 hybrid 模式返回 list[dict]"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        _ingest(kb, "tests/fixtures/sample.md")
        results = kb.retrieve_raw("会员权益")
        assert isinstance(results, list)
        if results:
            assert "content" in results[0]
            assert "score" in results[0]
            assert "source" in results[0]

    def test_retrieve_raw_vector_mode(self):
        """mode='vector' 返回纯向量检索结果"""
        store = _make_vector_store(enabled=True)
        retriever = MagicMock()
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
            retriever=retriever,
        )
        _ingest(kb, "tests/fixtures/sample.md")
        results = kb.retrieve_raw("会员权益", mode="vector")
        retriever.hybrid.assert_not_called()
        assert isinstance(results, list)

    def test_retrieve_raw_empty_results(self):
        """无数据时返回空列表"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        results = kb.retrieve_raw("不存在的查询")
        assert results == []

    def test_retrieve_raw_invalid_mode(self):
        """非法 mode 抛出 ValueError"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        with pytest.raises(ValueError, match="Unknown mode"):
            kb.retrieve_raw("test", mode="bm25")


# ── Slice 4: Graceful degradation + backward compat ─────


class TestGracefulDegradationWithGraph:
    """Neo4j/Extractor 不可用时 graceful degradation"""

    def test_ingest_graph_store_disabled_vector_store_works(self):
        """graph_store disabled 时向量存储不受影响"""
        store = _make_vector_store(enabled=True)

        # Simulate a disabled graph store (like when Neo4j is not available)
        disabled_graph = MagicMock()
        disabled_graph._enabled = False

        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
            graph_store=disabled_graph,
        )
        result = _ingest(kb, "tests/fixtures/sample.md")

        assert result["chunk_count"] > 0
        docs = store.list_documents()
        assert "sample.md" in docs

    def test_ingest_all_components_disabled_backward_compat(self):
        """所有可选组件 None，行为与 Plan-01 一致"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
            # graph_store=None, extractor=None, retriever=None (defaults)
        )
        result = _ingest(kb, "tests/fixtures/sample.md")

        # Plan-01 fields still present
        assert "filename" in result
        assert "chunk_count" in result
        assert result["filename"] == "sample.md"
        assert result["chunk_count"] > 0
        assert "entity_count" in result
        assert "relation_count" in result

    def test_retrieve_all_components_disabled_backward_compat(self):
        """所有可选组件 None，retrieve 行为与 Plan-01 一致"""
        store = _make_vector_store(enabled=True)
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
        )
        _ingest(kb, "tests/fixtures/sample.md")

        result = kb.retrieve("会员权益")
        assert isinstance(result, str)
        assert "检索到" in result or "未检索到" in result
        # Plan-01 format: no "混合检索" label (uses "向量检索")
        assert "向量检索" in result

    def test_ingest_extractor_disabled_vector_store_works(self):
        """extractor disabled 时向量存储不受影响"""
        store = _make_vector_store(enabled=True)
        disable_extractor = MagicMock()
        disable_extractor._enabled = False

        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
            extractor=disable_extractor,
        )
        result = _ingest(kb, "tests/fixtures/sample.md")

        assert result["chunk_count"] > 0
        assert result["entity_count"] == 0
        assert result["relation_count"] == 0

    def test_hybrid_mixed_retriever_only(self):
        """只有 retriever 没有 graph_store，retrieve 使用 hybrid 但不显示实体"""
        store = _make_vector_store(enabled=True)
        retriever = MagicMock()
        retriever.hybrid.return_value = [
            {
                "content": "会员权益相关",
                "score": 0.9,
                "source": "sample.md",
                "chunk_index": 0,
                "metadata": {},
            }
        ]
        kb = KBRAG(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=store,
            retriever=retriever,
        )
        result = kb.retrieve("会员权益")
        assert "混合检索" in result
        assert "关联实体" not in result
