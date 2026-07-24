"""KBRAG — end-to-end RAG pipeline.

Orchestrates: converter → chunker → embedding → vector_store,
with optional graph store, entity extraction, and hybrid retrieval.

用法:
    kb = KBRAG.from_config()
    result = kb.ingest_document("policy.md")
    answer = kb.retrieve("退货政策是什么")
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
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

    async def ingest_document(
        self,
        file_path: str,
        progress_callback: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> dict:
        """解析并入库一个文档。

        Args:
            file_path: 文档路径。
            progress_callback: 可选进度回调，在每个阶段被调用，
                参数 ``(stage, data)``。阶段名称：
                ``parsing``／``chunking``／``embedding``／``extracting``／``complete``／``failed``。

        Returns:
            ``{"filename": str, "chunk_count": int,
              "entity_count": int, "relation_count": int}``

        Raises:
            FileNotFoundError: 文件不存在。
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        source = os.path.basename(file_path)

        def _cb(stage: str, **kw: Any) -> None:
            if progress_callback is not None:
                try:
                    progress_callback(stage, kw)
                except Exception:
                    pass

        # Step 1: Parse (sync I/O)
        _cb("parsing")
        try:
            parse_result = await asyncio.to_thread(self.converter.parse, file_path)
        except Exception:
            logger.warning("Document parsing failed for %s", file_path, exc_info=True)
            _cb("failed", error="Document parsing failed")
            return {"filename": source, "chunk_count": 0, "entity_count": 0, "relation_count": 0}

        # Step 2: Chunk (sync)
        _cb("chunking")
        try:
            chunks = await asyncio.to_thread(self.chunker.chunk, parse_result, source)
        except Exception:
            logger.warning("Chunking failed for %s", file_path, exc_info=True)
            _cb("failed", error="Chunking failed")
            return {"filename": source, "chunk_count": 0, "entity_count": 0, "relation_count": 0}

        # Step 3 & 4: Embed + Entity extraction (并行执行)
        _cb("embedding", chunk_count=len(chunks))
        _cb("extracting")

        async def _parallel_embed() -> int:
            try:
                return await asyncio.to_thread(self.vector_store.add_documents, chunks)
            except Exception:
                logger.warning("Vector store insertion failed", exc_info=True)
                return 0

        async def _parallel_extract() -> tuple[list[dict], list[dict]]:
            if self.extractor is None or not getattr(self.extractor, "_enabled", False):
                return [], []
            try:
                return await self.extractor.extract(chunks)
            except Exception:
                logger.warning("Entity extraction failed", exc_info=True)
                return [], []

        embed_task = asyncio.create_task(_parallel_embed())
        extract_task = asyncio.create_task(_parallel_extract())

        count, (entities, relations) = await asyncio.gather(embed_task, extract_task)

        # 如果嵌入失败，直接返回
        if count == 0 and not entities:
            _cb("failed", error="Embedding and extraction both failed")
            return {
                "filename": source,
                "chunk_count": len(chunks),
                "entity_count": 0,
                "relation_count": 0,
            }

        # 写入实体/关系到图存储
        entity_count = len(entities)
        relation_count = len(relations)
        if entities and self.graph_store is not None:
            ghost = self.graph_store
            for ent in entities:
                try:
                    await asyncio.to_thread(
                        ghost.upsert_entity,
                        entity_type=ent["type"],
                        name=ent["name"],
                        properties=ent.get("properties"),
                    )
                except Exception:
                    logger.warning("Failed to upsert entity %s/%s", ent["type"], ent["name"])
            for rel in relations:
                try:
                    await asyncio.to_thread(
                        ghost.upsert_relation,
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

        # Step 5: Invalidate retriever BM25 cache
        if self.retriever is not None:
            await asyncio.to_thread(self.retriever.invalidate_cache)

        _cb("complete", chunk_count=count, entity_count=entity_count)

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

    def retrieve_raw(self, query: str, top_k: int = 5, mode: str = "hybrid") -> list[dict]:
        """原始检索，返回结构化的结果列表（无格式化，无实体关系）。

        专供测评平台使用，便于算 recall/NDCG 等指标。
        Agent 应用请使用 :meth:`retrieve`，返回已格式化的文本。

        Args:
            query: 查询文本。
            top_k: 返回结果数量上限。默认 5。
            mode: 检索模式。``"hybrid"`` (默认) BM25 + 向量 + RRF 混合检索；
                ``"vector"`` 仅使用向量检索。
                当 retriever 不可用时，两种模式均回退为纯向量检索。

        Returns:
            ``[{content, score, source, chunk_index, metadata}, ...]``
        """
        if mode not in ("hybrid", "vector"):
            raise ValueError(f"Unknown mode: {mode!r}; expected 'hybrid' or 'vector'")

        if mode == "vector":
            return self.vector_store.query(query, top_k=top_k)
        elif self.retriever is not None:
            try:
                return self.retriever.hybrid(query, top_k=top_k)
            except Exception:
                logger.warning("Hybrid retrieval failed, falling back to vector", exc_info=True)
                return self.vector_store.query(query, top_k=top_k)
        else:
            return self.vector_store.query(query, top_k=top_k)

    def retrieve(self, query: str, top_k: int = 5, mode: str = "hybrid") -> str:
        """检索与查询语义匹配的文档块，并展示关联实体。

        Agent 应用通过此方法获取可直接作为 LLM context 的文本。
        测评平台请使用 :meth:`retrieve_raw` 获取结构化数据。

        .. note::
           检索前需先调用 :meth:`ingest_document` 入库文档。

        Args:
            query: 查询文本。
            top_k: 返回结果数量上限。默认 5。
            mode: 检索模式。``"hybrid"`` (默认) BM25 + 向量 + RRF 混合检索；
                ``"vector"`` 仅使用向量检索。
                当 retriever 不可用时，两种模式均回退为纯向量检索。

        Returns:
            格式化的检索结果文本，可用于 LLM 上下文。
            当 graph_store 可用时，额外展示关联实体关系。
        """
        results = self.retrieve_raw(query, top_k=top_k, mode=mode)

        if not results:
            return "未检索到相关结果。"

        # 确定检索方式标签
        if mode == "vector" or self.retriever is None:
            source_label = "向量检索"
        else:
            # 仅用于 console 标签，不影响实际检索结果
            source_label = "混合检索"

        # 格式化文本结果
        lines: list[str] = [f"检索到 {len(results)} 条相关结果：\n"]

        for i, r in enumerate(results, start=1):
            score = r.get("score", 0)
            source = r.get("source", "未知")
            content = r.get("content", "").strip()
            lines.append(f"[{i}] {source} — {source_label} ({score:.4f})\n    {content}\n")

        # 查询关联实体 — 只显示与检索内容相关的实体
        if self.graph_store is not None and getattr(self.graph_store, "_enabled", False):
            try:
                # Build content text from retrieved results for relevance matching
                content_text = " ".join(r.get("content", "") for r in results)
                all_entities = self.graph_store.query_entities()

                # Only show entities whose names appear in the retrieved content
                relevant_entities = [ent for ent in all_entities if ent["name"] in content_text]
                # Fallback: if no name-match found, show first 5 entities as context
                if not relevant_entities and all_entities:
                    relevant_entities = all_entities[:5]

                if relevant_entities:
                    lines.append("\n关联实体：\n")
                    seen: set[str] = set()
                    for ent in relevant_entities[:10]:
                        related = self.graph_store.query_related(
                            ent["type"],
                            ent["name"],
                            depth=1,
                        )
                        for rel in related:
                            key = (
                                f"{rel['subject_name']}|{rel['relation_type']}|{rel['object_name']}"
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
