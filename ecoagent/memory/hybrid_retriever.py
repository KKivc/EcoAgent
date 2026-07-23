"""Hybrid Retriever — Dense (ChromaDB) + BM25 (SQLite FTS5) RRF 融合检索。

用法::

    retriever = HybridRetriever(
        chroma_collection=chroma_collection,
        bm25_index=bm25_index,
        weights=(0.5, 0.5),
    )
    hits = await retriever.search(user_id=1, query="华为手机", top_k=5)
"""

from __future__ import annotations

import logging
from typing import Any, TypedDict

logger = logging.getLogger(__name__)


class MemoryHit(TypedDict):
    """混合检索单条结果。

    字段:
        content: 记忆内容文本。
        type: 记忆类型 — "fact" | "preference" | "summary" | "question"。
        source_msg_id: 来源消息 ID（可用于 L1 原文回跳）。
        thread_id: 来源会话 ID。
        score: RRF 融合得分。
        distance: ChromaDB 余弦距离（仅来自 dense 检索时有效）。
        bm25_score: BM25 原始分数（仅来自 BM25 检索时有效）。
    """
    content: str
    type: str
    source_msg_id: str
    thread_id: str
    score: float
    distance: float | None
    bm25_score: float | None


class HybridRetriever:
    """Dense + BM25 混合检索器。

    RRF（Reciprocal Rank Fusion）融合策略：
        score = 1/(k + rank_dense) * w_dense + 1/(k + rank_bm25) * w_bm25

    Args:
        chroma_collection: ChromaDB Collection 实例，用于向量检索。
        bm25_index: BM25Index 实例，用于全文检索。
        weights: (dense_weight, bm25_weight)，默认 (0.5, 0.5)。
        rrf_k: RRF 常数 k，默认 60。
    """

    def __init__(
        self,
        chroma_collection: Any,
        bm25_index: Any,
        weights: tuple[float, float] = (0.5, 0.5),
        rrf_k: int = 60,
    ) -> None:
        self._chroma_collection = chroma_collection
        self._bm25_index = bm25_index
        self._w_dense, self._w_bm25 = weights
        self._rrf_k = rrf_k

    async def search(
        self,
        user_id: int,
        query: str,
        top_k: int = 5,
    ) -> list[MemoryHit]:
        """混合检索：Dense + BM25 → RRF 融合排序。

        Args:
            user_id: 用户 ID（用于 ChromaDB 筛选）。
            query: 查询文本。
            top_k: 返回结果数量上限。

        Returns:
            按 RRF 融合得分降序排列的 ``MemoryHit`` 列表。
            无结果时返回空列表。
        """
        # Slice 2+ will implement the actual search logic
        return []
