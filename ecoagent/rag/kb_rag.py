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
            ``{"filename": str, "chunk_count": int}``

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

        logger.info(
            "Ingested %s: %d chunks (%d stored)",
            source,
            len(chunks),
            count,
        )

        return {
            "filename": source,
            "chunk_count": count,
        }

    def retrieve(self, query: str, top_k: int = 5) -> str:
        """检索与查询语义匹配的文档块。

        Args:
            query: 查询文本。
            top_k: 返回结果数量上限。默认 5。

        Returns:
            格式化的检索结果文本，可用于 LLM 上下文。
        """
        results = self.vector_store.query(query, top_k=top_k)

        if not results:
            return "未检索到相关结果。"

        lines: list[str] = [f"检索到 {len(results)} 条相关结果：\n"]

        for i, r in enumerate(results, start=1):
            score = r.get("score", 0)
            source = r.get("source", "未知")
            content = r.get("content", "").strip()
            lines.append(f"[{i}] {source} (匹配度: {score:.2f})\n    {content}\n")

        return "\n".join(lines)
