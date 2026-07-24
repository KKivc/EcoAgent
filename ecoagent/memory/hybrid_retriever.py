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

        RRF 公式：
            score = 1/(k + rank_dense) * w_dense + 1/(k + rank_bm25) * w_bm25

        同一内容在 dense 和 BM25 中同时出现 → 合并为一条，score 为两者 RRF 之和。

        Args:
            user_id: 用户 ID（用于 ChromaDB 筛选）。
            query: 查询文本。
            top_k: 返回结果数量上限。

        Returns:
            按 RRF 融合得分降序排列的 ``MemoryHit`` 列表。
            无结果时返回空列表。
        """
        # Step 1: ChromaDB 密集向量检索（带 user_id 筛选）
        dense_hits = await self._search_dense(user_id, query, top_k)

        # Step 2: BM25 全文检索（按 user_id 过滤）
        bm25_hits = await self._search_bm25(user_id, query, top_k)

        # Step 3: RRF 融合
        return self._rrf_fuse(dense_hits, bm25_hits, top_k)

    @staticmethod
    def _rrf_fuse(
        dense_hits: list[MemoryHit],
        bm25_hits: list[MemoryHit],
        top_k: int,
        w_dense: float = 0.5,
        w_bm25: float = 0.5,
        k: int = 60,
    ) -> list[MemoryHit]:
        """RRF 融合 — 去重 + 融合得分 + 排序 + top_k 截断。

        Args:
            dense_hits: ChromaDB 命中列表（按距离升序，最近在前）。
            bm25_hits: BM25 命中列表（按 BM25 分数降序）。
            top_k: 返回条数上限。
            w_dense: 密集检索权重。
            w_bm25: BM25 权重。
            k: RRF 常数。

        Returns:
            按 RRF 分数降序排列的 ``MemoryHit`` 列表。
        """
        if not dense_hits and not bm25_hits:
            return []

        # 用 content 作为去重 key
        # 结构：{content: {"hit": MemoryHit, "dense_rank": int | None, "bm25_rank": int | None}}
        merged: dict[str, dict] = {}

        for rank, hit in enumerate(dense_hits):
            key = hit["content"]
            merged[key] = {
                "hit": dict(hit),  # 浅拷贝
                "dense_rank": rank,
                "bm25_rank": None,
            }

        for rank, hit in enumerate(bm25_hits):
            key = hit["content"]
            if key in merged:
                merged[key]["bm25_rank"] = rank
                # 合并 BM25 的 bm25_score（dense 的 hit 已有 source_msg_id，type 一致）
                merged[key]["hit"]["bm25_score"] = hit["bm25_score"]
            else:
                merged[key] = {
                    "hit": dict(hit),
                    "dense_rank": None,
                    "bm25_rank": rank,
                }

        # 计算 RRF 分数并排序
        scored = []
        for entry in merged.values():
            hit = entry["hit"]
            rrf_score = 0.0
            if entry["dense_rank"] is not None:
                rrf_score += (1.0 / (k + entry["dense_rank"])) * w_dense
            if entry["bm25_rank"] is not None:
                rrf_score += (1.0 / (k + entry["bm25_rank"])) * w_bm25
            hit["score"] = round(rrf_score, 6)
            scored.append(hit)

        scored.sort(key=lambda h: h["score"], reverse=True)
        return scored[:top_k]

    async def _search_dense(
        self,
        user_id: int,
        query: str,
        top_k: int,
    ) -> list[MemoryHit]:
        """ChromaDB 密集检索 — 按 user_id 筛选 + 余弦距离排序。"""
        try:
            raw = self._chroma_collection.query(
                query_texts=[query],
                n_results=top_k * 2,  # 多取一些供 RRF 融合
                where={"user_id": user_id},
            )
        except Exception:
            logger.warning("HybridRetriever: ChromaDB query failed", exc_info=True)
            return []

        documents = raw.get("documents", [[]])[0]
        metadatas = raw.get("metadatas", [[]])[0]
        distances = raw.get("distances", [[None] * len(documents)])[0]

        if not documents:
            return []

        hits: list[MemoryHit] = []
        for i, doc in enumerate(documents):
            md = metadatas[i] if metadatas and i < len(metadatas) else {}
            hits.append(
                {
                    "content": doc,
                    "type": md.get("type", "fact"),
                    "source_msg_id": md.get("source_msg_id", ""),
                    "thread_id": md.get("thread_id", ""),
                    "score": 0.0,  # Slice 4: RRF
                    "distance": distances[i] if distances and i < len(distances) else None,
                    "bm25_score": None,
                }
            )
        return hits

    async def _search_bm25(
        self,
        user_id: int,
        query: str,
        top_k: int,
    ) -> list[MemoryHit]:
        """BM25 全文检索（按 user_id 过滤，确保多用户数据隔离）。"""
        try:
            raw = await self._bm25_index.search(query, top_k=top_k, user_id=user_id)
        except Exception:
            logger.warning("HybridRetriever: BM25 search failed", exc_info=True)
            return []

        if not raw:
            return []

        return [
            {
                "content": r["content"],
                "type": r.get("type", "fact"),
                "source_msg_id": r.get("source_msg_id", ""),
                "thread_id": r.get("thread_id", ""),
                "score": 0.0,  # Slice 4: RRF
                "distance": None,
                "bm25_score": r.get("score"),
            }
            for r in raw
        ]
