"""Retriever — BM25(jieba) + 向量 + RRF + Reranker 混合检索器。

用法:
    retriever = Retriever(vector_store=vs, embedding_service=emb)
    retriever.add_chunks(chunks)
    results = retriever.retrieve("退货政策是什么")

各组件 graceful skip，不阻塞核心流程。
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from ecoagent.rag.chunker import Chunk

logger = logging.getLogger(__name__)


class Retriever:
    """混合检索器，组合 BM25 稀疏检索 + 向量检索 + RRF 融合 + Reranker 重排。

    Args:
        vector_store: :class:`VectorStore` 实例，用于向量检索。
        embedding_service: :class:`EmbeddingService` 实例。
        reranker_api_key: Reranker API key。空则跳过重排。
        reranker_base_url: Reranker 服务地址。
        reranker_model: Reranker 模型名。
    """

    # ── RRF 常数 ──────────────────────────────────────────────
    RRF_K: int = 60

    def __init__(
        self,
        vector_store: Any,
        embedding_service: Any,
        *,
        reranker_api_key: str = "",
        reranker_base_url: str = "",
        reranker_model: str = "",
    ):
        self.vector_store = vector_store
        self.embedding_service = embedding_service
        self._reranker_api_key = reranker_api_key
        self._reranker_base_url = reranker_base_url
        self._reranker_model = reranker_model

        # 并发控制
        self._lock = threading.RLock()

        # BM25 状态
        self._bm25_chunks: list[Chunk] = []  # 所有已添加的 chunk，用于重建 BM25
        self._bm25: Any = None  # BM25Okapi 实例，lazy init
        self._bm25_corpus: list[str] = []  # 分词后的文本（辅助 debug）

    # ── Public API ────────────────────────────────────────────

    @classmethod
    def from_config(cls) -> Retriever:
        """从环境配置创建 Retriever 实例。

        快捷方法，内部调用 ``load_config()`` 读取配置。
        """
        from ecoagent.config import load_config
        from ecoagent.rag.embedding import EmbeddingService
        from ecoagent.rag.vector_store import VectorStore

        cfg = load_config()
        vs = VectorStore.from_config()
        emb = EmbeddingService.from_config()
        return cls(
            vector_store=vs,
            embedding_service=emb,
            reranker_api_key=cfg.reranker_api_key,
            reranker_base_url=cfg.reranker_base_url,
            reranker_model=cfg.reranker_model,
        )

    def add_chunks(self, chunks: list[Chunk]) -> None:
        """添加 Chunk 列表到 BM25 索引池。

        将 chunks 追加到内部列表。已有 BM25 索引被标记为脏（下次查询重建）。

        Thread-safe: 使用 ``_lock`` 保护 ``_bm25_chunks`` 和 ``_bm25``
        的读写一致性。

        Args:
            chunks: 待添加的 Chunk 列表。
        """
        with self._lock:
            self._bm25_chunks.extend(chunks)
            self._bm25 = None  # 标记索引失效
            logger.debug(
                "Retriever: added %d chunks (total: %d)", len(chunks), len(self._bm25_chunks)
            )

    def invalidate_cache(self) -> None:
        """原子失效 BM25 缓存。

        下次调用 :meth:`hybrid` 时，BM25 索引会被从 VectorStore 自动重建。
        用于文档入库后通知 Retriever 数据已更新。

        Thread-safe: 使用 ``_lock`` 保护状态变更。
        """
        with self._lock:
            self._bm25 = None
            self._bm25_chunks = []
            logger.debug("Retriever: BM25 cache invalidated")

    def hybrid(self, query: str, top_k: int = 5) -> list[dict]:
        """混合检索：向量 + BM25 → RRF → (可选) Reranker。

        这是 Retriever 的主入口，组合多种检索策略以获得最佳结果。
        与 ``retrieve()`` 纯向量检索不同，hybrid 同时使用 BM25 稀疏检索
        和向量稠密检索，并通过 RRF 融合 + 可选 Reranker 精排。

        Args:
            query: 查询文本。
            top_k: 最终返回结果数量上限。默认 5。

        Returns:
            ``[{content, score, source, chunk_index, metadata}, ...]``
        """
        if not self._bm25_chunks and not self._has_vector_capacity():
            return []

        # 1. 向量检索 (top_k * 2 作为召回池)
        vector_results: list[dict] = []
        if self._has_vector_capacity():
            vector_results = self._vector_retrieve(query, top_k=top_k * 2)

        # 2. BM25 检索 (top_k * 3 作为召回池，最少 10)
        bm25_top_k = max(top_k * 2, 10)
        bm25_results = self._bm25_retrieve(query, top_k=bm25_top_k)

        # 3. RRF 融合
        fused = self._rrf_fusion(vector_results, bm25_results, top_k=max(top_k * 3, 15))

        # 4. (可选) Reranker 重排
        if self._reranker_enabled():
            try:
                fused = self._rerank(query, fused, top_k=top_k)
            except Exception:
                logger.warning("Reranker failed, falling back to RRF top %d", top_k)
                fused = fused[:top_k]

        return _strip_tags(fused[:top_k])

    def retrieve(self, query: str, top_k: int = 5) -> list[dict]:
        """纯向量检索（向后兼容）。

        直接委托给 :meth:`VectorStore.query`。
        如需混合检索（BM25 + 向量 + RRF + Reranker），请使用 :meth:`hybrid`。

        Args:
            query: 查询文本。
            top_k: 返回结果数量上限。默认 5。

        Returns:
            ``[{content, score, source, chunk_index, metadata}, ...]``
        """
        return self.vector_store.query(query, top_k=top_k)

    # ── BM25 ──────────────────────────────────────────────────

    def _ensure_bm25_index(self) -> None:
        """Lazy-build BM25 索引。如果已存在则跳过。
        调用查询后才从chroma拉取构建bm25索引。

        当 ``_bm25_chunks`` 为空但 vector_store 有数据时，自动从
        vector_store 同步所有文档来构建 BM25 索引。保证 BM25 和向量库
        使用同一份数据源，无需调用者手动同步。

        Thread-safe: 使用 ``_lock`` 保护 BM25 索引的构建过程，防止
        并发查询导致重复构建或数据竞争。
        """
        with self._lock:
            if self._bm25 is not None:
                return
            if not self._bm25_chunks:  # 如果内存空了没有chunk
                self._auto_sync_from_vector_store()  # 从 chromaDB 同步所有chunk
                if not self._bm25_chunks:
                    self._bm25 = None
                    return

            import jieba
            from rank_bm25 import BM25Plus

            tokenized_corpus: list[list[str]] = []
            for chunk in self._bm25_chunks:
                tokens = list(jieba.cut(chunk.content))
                tokenized_corpus.append(tokens)

            self._bm25_corpus = [" ".join(t) for t in tokenized_corpus]
            # BM25Plus has a delta floor that prevents zero scores on small corpuses
            self._bm25 = BM25Plus(tokenized_corpus)
            logger.debug("BM25 index built: %d docs", len(self._bm25_chunks))

    def _auto_sync_from_vector_store(self) -> None:
        """从 vector_store 自动拉取所有文档来构建 BM25 索引。

        仅当 ``_bm25_chunks`` 为空且 vector_store 可用时执行。
        ``get_all_chunks`` 不存在时静默跳过（兼容 MagicMock 测试场景）。
        """
        if not self._has_vector_capacity():
            return
        try:
            get_all = getattr(self.vector_store, "get_all_chunks", None)
            if get_all is None:
                return
            chunks = get_all()
            # isinstance 检查：MagicMock 返回的不是 list，防止后续 jieba 崩溃
            if not isinstance(chunks, list):
                return
            if chunks:
                self._bm25_chunks = chunks
                logger.info(
                    "Auto-synced %d chunks from vector_store for BM25 index",
                    len(chunks),
                )
        except Exception:
            logger.warning("Failed to auto-sync chunks from vector_store", exc_info=True)

    def _bm25_retrieve(self, query: str, top_k: int = 15) -> list[dict]:
        """BM25 稀疏检索。

        返回格式与 :meth:`VectorStore.query` 一致，便于 RRF 融合。
        """
        if not self._bm25_chunks:
            return []

        self._ensure_bm25_index()
        if self._bm25 is None:
            return []

        import jieba

        query_tokens = list(jieba.cut(query))
        scores = self._bm25.get_scores(query_tokens)

        # 排序取 top_k（BM25 可能返回负分，全量保留）
        indexed_scores = [(i, scores[i]) for i in range(len(scores))]
        indexed_scores.sort(key=lambda x: x[1], reverse=True)
        indexed_scores = indexed_scores[:top_k]

        results: list[dict] = []
        for idx, score in indexed_scores:
            chunk = self._bm25_chunks[idx]
            results.append(
                {
                    "content": chunk.content,
                    "score": float(score),
                    "source": chunk.source,
                    "chunk_index": chunk.chunk_index,
                    "metadata": dict(chunk.metadata),
                }
            )
            # tag for RRF logging
            results[-1]["_retriever_tag"] = "bm25"

        return results

    # ── 向量检索 ───────────────────────────────────────────────

    def _vector_retrieve(self, query: str, top_k: int = 10) -> list[dict]:
        """向量检索，委托给 VectorStore.query。"""
        if not self._has_vector_capacity():
            return []
        results = self.vector_store.query(query, top_k=top_k)
        for r in results:
            r["_retriever_tag"] = "vector"
        return results

    def _has_vector_capacity(self) -> bool:
        """检查向量检索是否可用。

        检查以下条件：
        - ``vector_store`` 有 ``query`` 方法
        - ``embedding_service`` 有 ``_enabled`` 属性且为 True
        - 退化为 protected access 以保证兼容
        """
        if not hasattr(self.vector_store, "query"):
            return False
        # 检查 embedding_service._enabled（属性名保护）
        enabled = getattr(self.embedding_service, "_enabled", None)
        if enabled is False:  # 显式 disabled
            return False
        return True

    # ── RRF 融合 ──────────────────────────────────────────────

    @classmethod
    def _rrf_fusion(
        cls,
        vector_results: list[dict],
        bm25_results: list[dict],
        top_k: int = 15,
    ) -> list[dict]:
        """RRF（Reciprocal Rank Fusion）融合向量和 BM25 结果。

        ``score = 1 / (RRF_K + rank)``。

        Args:
            vector_results: 向量检索结果列表。
            bm25_results: BM25 检索结果列表。
            top_k: 融合后返回的结果数量上限。

        Returns:
            融合排序后的结果列表，去重。
        """
        if not vector_results:
            return _strip_tags(bm25_results[:top_k])
        if not bm25_results:
            return _strip_tags(vector_results[:top_k])

        rrf_scores: dict[str, float] = {}  # fingerprint → score
        chunk_by_index: dict[str, dict] = {}

        # 向量结果：按顺序排名
        for rank, r in enumerate(vector_results):
            idx = _make_fingerprint(r)
            rrf_scores[idx] = rrf_scores.get(idx, 0.0) + 1.0 / (cls.RRF_K + rank + 1)
            chunk_by_index[idx] = r

        # BM25 结果：按顺序排名
        for rank, r in enumerate(bm25_results):
            idx = _make_fingerprint(r)
            rrf_scores[idx] = rrf_scores.get(idx, 0.0) + 1.0 / (cls.RRF_K + rank + 1)
            chunk_by_index[idx] = r

        # 按 RRF 分数降序排列
        sorted_indices = sorted(rrf_scores.keys(), key=lambda i: rrf_scores[i], reverse=True)

        results: list[dict] = []
        for idx in sorted_indices[:top_k]:
            result = dict(chunk_by_index[idx])
            result["score"] = round(rrf_scores[idx], 6)
            result.pop("_retriever_tag", None)
            results.append(result)

        return results

    # ── Reranker ──────────────────────────────────────────────

    def _reranker_enabled(self) -> bool:
        """Reranker 是否可用（有 API key）。"""
        return bool(self._reranker_api_key) and bool(self._reranker_base_url)

    def _rerank(self, query: str, results: list[dict], top_k: int = 5) -> list[dict]:
        """调用 Reranker API 重排结果。

        POST ``{reranker_base_url}/rerank``，返回重排后的 top-k。
        """
        if not results:
            return []

        import httpx

        payload = {
            "model": self._reranker_model,
            "query": query,
            "documents": [r["content"] for r in results],
            "top_n": top_k,
        }
        headers = {
            "Authorization": f"Bearer {self._reranker_api_key}",
            "Content-Type": "application/json",
        }

        response = httpx.post(
            f"{self._reranker_base_url}/rerank",
            json=payload,
            headers=headers,
            timeout=30.0,
        )
        response.raise_for_status()
        data = response.json()

        # Reranker 响应约定格式：{"results": [{"index": 0, "relevance_score": 0.95}, ...]}
        raw_items = data.get("results", [])
        reranked: list[dict] = []
        for item in raw_items:
            idx = item.get("index", 0)
            if 0 <= idx < len(results):
                result = dict(results[idx])
                result["score"] = item.get("relevance_score", 0.0)
                result["_retriever_tag"] = "reranked"
                reranked.append(result)
            else:
                logger.warning(
                    "Reranker returned out-of-bounds index %d (max %d); skipped",
                    idx,
                    len(results) - 1,
                )

        # 按 relevance_score 降序
        reranked.sort(key=lambda r: r["score"], reverse=True)
        return reranked[:top_k]


def _make_fingerprint(result: dict) -> str:
    """为检索结果生成唯一指纹（用于 RRF 去重）。

    使用 source + chunk_index 作为标识。
    """
    return f"{result.get('source', '')}::{result.get('chunk_index', -1)}"


def _strip_tags(results: list[dict]) -> list[dict]:
    """Remove internal _retriever_tag from results."""
    for r in results:
        r.pop("_retriever_tag", None)
    return results
