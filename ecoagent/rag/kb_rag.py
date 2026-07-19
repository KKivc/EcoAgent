"""KBRAG — end-to-end RAG pipeline.

Orchestrates: converter → chunker → embedding → vector_store,
with optional graph store, entity extraction, and hybrid retrieval.

用法:
    kb = KBRAG.from_config()
    result = kb.ingest_document("policy.md")
    answer = kb.retrieve("退货政策是什么")
"""

from __future__ import annotations

import logging
import os
from typing import Any

from ecoagent.rag.chunker import Chunker
from ecoagent.rag.parser.converter import DocumentConverter
from ecoagent.rag.vector_store import VectorStore

logger = logging.getLogger(__name__)


class KBRAG:
    """Knowledge-Based Retrieval-Augmented Generation pipeline.

    Args:
        converter: Document parser.
        chunker: Text chunker.
        vector_store: Vector storage and retrieval.
        graph_store: Optional Neo4j graph storage for entity relations.
        extractor: Optional LLM-based entity/relation extractor.
        retriever: Optional hybrid retriever (BM25 + vector + RRF + Reranker).
    """

    def __init__(
        self,
        converter: DocumentConverter,
        chunker: Chunker,
        vector_store: VectorStore,
        *,
        graph_store: Any = None,
        extractor: Any = None,
        retriever: Any = None,
    ):
        self.converter = converter
        self.chunker = chunker
        self.vector_store = vector_store
        self.graph_store = graph_store
        self.extractor = extractor
        self.retriever = retriever

    # ── Public API ────────────────────────────────────────────

    @classmethod
    def from_config(cls) -> KBRAG:
        """从环境配置创建 KBRAG 实例（自动创建/跳过可选组件）。"""
        from ecoagent.rag.extractor import EntityExtractor
        from ecoagent.rag.graph_store import GraphStore
        from ecoagent.rag.hybrid import Retriever

        return cls(
            converter=DocumentConverter(),
            chunker=Chunker(),
            vector_store=VectorStore.from_config(),
            graph_store=GraphStore.from_config(),
            extractor=EntityExtractor.from_config(),
            retriever=Retriever.from_config(),
        )

    def ingest_document(self, file_path: str) -> dict:
        """解析并入库一个文档。

        Args:
            file_path: 文档路径。

        Returns:
            ``{"filename": str, "chunk_count": int,
              "entity_count": int, "relation_count": int}``

        Raises:
            FileNotFoundError: 文件不存在。
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        source = os.path.basename(file_path)

        # Step 1: Parse
        parse_result = self.converter.parse(file_path)

        # Step 2: Chunk
        chunks = self.chunker.chunk(parse_result, source)

        # Step 3: Embed + Store
        count = self.vector_store.add_documents(chunks)

        # Step 4: Entity extraction + graph store
        entity_count = 0
        relation_count = 0

        if self.extractor is not None and getattr(self.extractor, "_enabled", False):
            try:
                import asyncio
                import inspect

                maybe_coro = self.extractor.extract(chunks)
                if inspect.iscoroutine(maybe_coro):
                    entities, relations = asyncio.run(maybe_coro)
                else:
                    entities, relations = maybe_coro
            except Exception:
                logger.warning("Entity extraction failed during ingest", exc_info=True)
                entities, relations = [], []

            # Write entities/relations to graph store
            if self.graph_store is not None:
                ghost = self.graph_store
                for ent in entities:
                    try:
                        ghost.upsert_entity(
                            entity_type=ent["type"],
                            name=ent["name"],
                            properties=ent.get("properties"),
                        )
                    except Exception:
                        logger.warning(
                            "Failed to upsert entity %s/%s", ent["type"], ent["name"]
                        )

                for rel in relations:
                    try:
                        ghost.upsert_relation(
                            subject_type=rel["subject_type"],
                            subject_name=rel["subject_name"],
                            relation_type=rel["type"],
                            object_type=rel["object_type"],
                            object_name=rel["object_name"],
                            properties=rel.get("properties"),
                        )
                    except Exception:
                        logger.warning(
                            "Failed to upsert relation %s->%s",
                            rel.get("subject_name", "?"),
                            rel.get("object_name", "?"),
                        )

            entity_count = len(entities)
            relation_count = len(relations)

        # Step 5: Update retriever BM25 index
        if self.retriever is not None:
            try:
                self.retriever.add_chunks(chunks)
            except Exception:
                logger.warning("Retriever.add_chunks failed during ingest", exc_info=True)

        logger.info(
            "Ingested %s: %d chunks (%d stored), %d entities, %d relations",
            source,
            len(chunks),
            count,
            entity_count,
            relation_count,
        )

        return {
            "filename": source,
            "chunk_count": count,
            "entity_count": entity_count,
            "relation_count": relation_count,
        }

    def retrieve(self, query: str, top_k: int = 5) -> str:
        """检索与查询语义匹配的文档块，并展示关联实体。

        Args:
            query: 查询文本。
            top_k: 返回结果数量上限。默认 5。

        Returns:
            格式化的检索结果文本，可用于 LLM 上下文。
            当 graph_store 可用时，额外展示关联实体关系。
        """
        # Step 1: 文本检索（优先 hybrid，fallback 向量）
        if self.retriever is not None:
            try:
                results = self.retriever.hybrid(query, top_k=top_k)
                source_label = "混合检索"
            except Exception:
                logger.warning("Hybrid retrieval failed, falling back to vector", exc_info=True)
                results = self.vector_store.query(query, top_k=top_k)
                source_label = "向量检索"
        else:
            results = self.vector_store.query(query, top_k=top_k)
            source_label = "向量检索"

        if not results:
            return "未检索到相关结果。"

        # Step 2: 格式化文本结果
        lines: list[str] = [f"检索到 {len(results)} 条相关结果：\n"]

        for i, r in enumerate(results, start=1):
            score = r.get("score", 0)
            source = r.get("source", "未知")
            content = r.get("content", "").strip()
            lines.append(f"[{i}] {source} — {source_label} ({score:.4f})\n    {content}\n")

        # Step 3: 查询实体关联关系
        if self.graph_store is not None and getattr(self.graph_store, "_enabled", False):
            try:
                entities = self.graph_store.query_entities()
                if entities:
                    lines.append("\n关联实体：\n")
                    seen: set[str] = set()
                    for ent in entities[:20]:
                        related = self.graph_store.query_related(
                            ent["type"], ent["name"], depth=1,
                        )
                        for rel in related:
                            key = (
                                f"{rel['subject_name']}|"
                                f"{rel['relation_type']}|"
                                f"{rel['object_name']}"
                            )
                            if key not in seen:
                                seen.add(key)
                                lines.append(
                                    f"- {rel['subject_type']}「{rel['subject_name']}」"
                                    f"→ {rel['relation_type']} → "
                                    f"{rel['object_type']}「{rel['object_name']}」\n"
                                )
            except Exception:
                logger.warning("Failed to query entity relations", exc_info=True)

        return "\n".join(lines)
