"""VectorStore — ChromaDB-backed vector storage for RAG pipeline.

用法:
    store = VectorStore.from_config()
    count = store.add_documents(chunks)
    results = store.query("退货政策是什么", top_k=5)

EmbeddingService disabled 时 add/query 返回 0/[]，不报错。
"""

from __future__ import annotations

import json
import logging
import threading
from typing import Any

from ecoagent.rag.chunker import Chunk
from ecoagent.rag.embedding import EmbeddingService

logger = logging.getLogger(__name__)


class VectorStore:
    """ChromaDB 向量存储，管理文档的写入、检索与删除。

    Args:
        chroma_path: ChromaDB 持久化目录路径。
        embedding_service: :class:`EmbeddingService` 实例。
        _client: 可选 ChromaDB 客户端（用于测试注入 EphemeralClient）。
    """

    COLLECTION_NAME: str = "documents"

    def __init__(
        self,
        chroma_path: str,
        embedding_service: EmbeddingService,
        _client: Any = None,
    ):
        self._chroma_path = chroma_path
        self._embedding_service = embedding_service
        self._client: Any = _client  # None = lazy init on first use
        # ChromaDB 写入不提供内置并发保护，使用 threading.Lock 确保
        # add_documents / delete_document 不会同时写入
        self._write_lock = threading.Lock()

    # ── Public API ────────────────────────────────────────────

    @classmethod
    def from_config(cls) -> VectorStore:
        """从环境配置创建 VectorStore。

        内部调用 ``load_config()`` 读取 ``chroma_path`` 和 embedding 配置。
        """
        from ecoagent.config import load_config

        cfg = load_config()
        embedding_service = EmbeddingService.from_config()
        return cls(
            chroma_path=cfg.chroma_path,
            embedding_service=embedding_service,
        )

    def add_documents(self, chunks: list[Chunk]) -> int:
        """批量写入文档 Chunk。

        将 chunk 内容通过 EmbeddingService 向量化后写入 ChromaDB。
        当 EmbeddingService disabled 时返回 0 并不写数据库。

        Args:
            chunks: 待写入的 Chunk 列表。

        Returns:
            实际写入的 Chunk 数量。
        """
        if not chunks:
            return 0

        with self._write_lock:
            texts = [c.content for c in chunks]
            embeddings = self._embedding_service.embed_batch(texts)
            if not embeddings:
                logger.warning(
                    "VectorStore.add_documents skipped: EmbeddingService returned empty."
                )
                return 0

            # 幂等：写入前删除同源旧 chunks（仅当有 embedding 时才操作集合）
            sources = {c.source for c in chunks}
            for source in sources:
                try:
                    self._get_collection().delete(where={"source": source})
                except Exception:
                    pass

            ids = [f"{c.source}::{c.chunk_index}" for c in chunks]
            metadatas = [
                {
                    "source": c.source,
                    "chunk_index": c.chunk_index,
                    "heading_path": json.dumps(c.heading_path, ensure_ascii=False),
                }
                for c in chunks
            ]

            collection = self._get_collection()
            collection.add(
                ids=ids,
                embeddings=embeddings,
                metadatas=metadatas,
                documents=texts,
            )
            return len(chunks)

    def query(self, query_text: str, top_k: int = 5) -> list[dict]:
        """向量检索。按语义相似度返回 Top-K Chunk。

        当 EmbeddingService disabled 时返回空列表。

        Args:
            query_text: 查询文本。
            top_k: 返回结果数量上限。默认 5。

        Returns:
            ``[{content, score, source, chunk_index, metadata}, ...]``
        """
        embedding = self._embedding_service.embed(query_text)
        if not embedding:
            return []

        collection = self._get_collection()
        results = collection.query(
            query_embeddings=[embedding],
            n_results=top_k,
            include=["documents", "distances", "metadatas"],
        )

        # ChromaDB returns batch-of-queries structure:
        #   ids[0], distances[0], metadatas[0], documents[0]
        if not results["ids"] or not results["ids"][0]:
            return []

        formatted: list[dict] = []
        for i in range(len(results["ids"][0])):
            distance = results["distances"][0][i]
            score = 1.0 / (1.0 + distance)  # L2 distance → [0, 1] score
            meta = results["metadatas"][0][i] if results["metadatas"] else {}

            formatted.append(
                {
                    "content": results["documents"][0][i],
                    "score": score,
                    "source": meta.get("source", ""),
                    "chunk_index": meta.get("chunk_index", -1),
                    "metadata": dict(meta),
                }
            )

        return formatted

    def delete_document(self, source: str) -> None:
        """删除指定来源的所有 Chunk。

        Args:
            source: 文档来源文件名。
        """
        with self._write_lock:
            collection = self._get_collection()
            collection.delete(where={"source": source})

    def list_documents(self) -> list[str]:
        """列出所有已索引的文档来源。

        Returns:
            来源文件名列表，按字母序排序。
        """
        collection = self._get_collection()
        all_items = collection.get(include=["metadatas"])
        sources: set[str] = set()
        if all_items and all_items.get("metadatas"):
            for m in all_items["metadatas"]:
                if m and "source" in m:
                    sources.add(m["source"])
        return sorted(sources)

    def get_all_chunks(self) -> list[Chunk]:
        """从 ChromaDB 获取所有已存储的文档块，用于构建 BM25 索引。

        Returns:
            所有 Chunk 的列表。heading_path 从 metadata 中恢复。
        """
        collection = self._get_collection()
        data = collection.get(include=["documents", "metadatas"])
        if not data or not data.get("documents"):
            return []

        chunks: list[Chunk] = []
        for i, doc in enumerate(data["documents"]):
            meta = data["metadatas"][i] if data.get("metadatas") else {}
            heading_path = json.loads(meta.get("heading_path", "[]"))
            chunks.append(
                Chunk(
                    content=doc,
                    source=meta.get("source", ""),
                    chunk_index=meta.get("chunk_index", 0),
                    heading_path=heading_path,
                )
            )
        return chunks

    # ── Internals ─────────────────────────────────────────────

    def _ensure_client(self) -> None:
        """延迟初始化 ChromaDB PersistentClient。连接 ChromaDB 数据库文件"""
        if self._client is None:
            import chromadb

            self._client = chromadb.PersistentClient(path=self._chroma_path)

    def _get_collection(self) -> Any:
        """获取或创建 ``documents`` 集合。

        始终使用 ``embedding_function=None``，由调用方传入显式 embedding。
        """
        self._ensure_client()
        return self._client.get_or_create_collection(
            name=self.COLLECTION_NAME,
            embedding_function=None,
        )
