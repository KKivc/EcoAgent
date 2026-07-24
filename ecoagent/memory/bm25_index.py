"""BM25 倒排索引 — 基于 SQLite FTS5 的全文检索。

用法::

    index = BM25Index(db_path="data/memory.db")
    await index.add_documents([
        {"doc_id": "1", "content": "华为手机", "source_msg_id": "mid_1",
         "thread_id": "t1", "type": "fact", "timestamp": "2025-01-01"},
    ])
    results = await index.search("华为", top_k=5)
    await index.close()
"""

from __future__ import annotations

import logging
import os
from typing import Any

import aiosqlite

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts
USING fts5(
    doc_id UNINDEXED,
    content,
    source_msg_id UNINDEXED,
    thread_id UNINDEXED,
    type UNINDEXED,
    timestamp UNINDEXED,
    user_id UNINDEXED,
    tokenize='unicode61'
);
"""


class BM25Index:
    """基于 SQLite FTS5 的 BM25 倒排索引。

    文档字段:
        doc_id: 文档唯一 ID
        content: 搜索内容主体
        source_msg_id: 来源消息 ID（L1 回跳用）
        thread_id: 会话 ID
        type: 文档类型（fact / preference / summary / question）
        timestamp: 时间戳
    """

    def __init__(self, db_path: str = "data/memory.db") -> None:
        """初始化 BM25 索引。

        Args:
            db_path: SQLite 数据库文件路径。默认为 ``data/memory.db``。
        """
        self._db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def _ensure_connection(self) -> aiosqlite.Connection:
        """确保数据库连接已建立且表存在。"""
        if self._conn is None:
            db_dir = os.path.dirname(self._db_path)
            if db_dir:
                os.makedirs(db_dir, exist_ok=True)
            self._conn = await aiosqlite.connect(self._db_path)
            await self._conn.execute("PRAGMA journal_mode=WAL")
            await self._conn.execute(SCHEMA_SQL)
            await self._conn.commit()
        return self._conn

    async def add_documents(self, docs: list[dict[str, Any]]) -> None:
        """批量添加文档到 FTS 索引。

        Args:
            docs: 文档字典列表。每项至少需 ``doc_id`` 和 ``content``，
                  其余字段可选（缺失时填入空字符串）。
        """
        if not docs:
            return
        conn = await self._ensure_connection()
        try:
            for doc in docs:
                await conn.execute(
                    "INSERT INTO memory_fts (doc_id, content, source_msg_id, thread_id, type, timestamp, user_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        doc.get("doc_id", ""),
                        doc.get("content", ""),
                        doc.get("source_msg_id", ""),
                        doc.get("thread_id", ""),
                        doc.get("type", ""),
                        doc.get("timestamp", ""),
                        doc.get("user_id", ""),
                    ),
                )
            await conn.commit()
        except Exception:
            logger.warning("BM25Index.add_documents failed", exc_info=True)
            raise

    async def search(
        self,
        query: str,
        top_k: int = 5,
        user_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """BM25 全文检索。

        Args:
            query: 查询文本（空字符串返回空列表）。
            top_k: 返回结果数量上限。
            user_id: 可选用户 ID。传入则按 user_id 过滤（用于多用户隔离）。

        Returns:
            按 BM25 分数降序排列的文档字典列表，包含 ``score`` 和 ``user_id`` 字段。
            空索引或空查询返回 ``[]``。
        """
        if not query or not query.strip():
            return []

        conn = await self._ensure_connection()
        results = []

        # 构建 user_id 过滤子句
        user_clause = ""
        user_params: list[str | int] = []
        if user_id is not None:
            user_clause = "AND user_id = ?"
            user_params.append(str(user_id))

        # 策略 1: FTS5 MATCH（适用于英文、数字、空格分割的文本）
        try:
            cursor = await conn.execute(
                f"SELECT doc_id, content, source_msg_id, thread_id, type, timestamp, user_id, rank "
                f"FROM memory_fts WHERE content MATCH ? {user_clause} "
                f"ORDER BY rank LIMIT ?",
                [query, *user_params, top_k],
            )
            rows = await cursor.fetchall()
            for row in rows:
                rank_val = row[7] if row[7] is not None else 0.0
                score = -rank_val if rank_val < 0 else 0.0
                results.append(
                    {
                        "doc_id": row[0],
                        "content": row[1],
                        "source_msg_id": row[2],
                        "thread_id": row[3],
                        "type": row[4],
                        "timestamp": row[5],
                        "user_id": row[6],
                        "score": round(score, 4),
                    }
                )
        except aiosqlite.OperationalError:
            logger.warning(
                "BM25Index.search FTS5 MATCH failed for query '%s' — falling back to LIKE",
                query[:50],
            )

        # 策略 2: 如果 MATCH 无结果，降级为 LIKE 子串匹配（支持中文等 CJK 文本）
        if not results:
            try:
                like_pattern = f"%{query}%"
                cursor = await conn.execute(
                    f"SELECT doc_id, content, source_msg_id, thread_id, type, timestamp, user_id "
                    f"FROM memory_fts WHERE content LIKE ? {user_clause} "
                    f"LIMIT ?",
                    [like_pattern, *user_params, top_k],
                )
                rows = await cursor.fetchall()
                for row in rows:
                    results.append(
                        {
                            "doc_id": row[0],
                            "content": row[1],
                            "source_msg_id": row[2],
                            "thread_id": row[3],
                            "type": row[4],
                            "timestamp": row[5],
                            "user_id": row[6],
                            "score": 0.5,  # LIKE 无 BM25 分数，给固定值
                        }
                    )
            except aiosqlite.OperationalError as e:
                logger.warning("BM25Index.search LIKE fallback error: %s", e)

        return results

    async def close(self) -> None:
        """关闭数据库连接。可多次调用。"""
        if self._conn is not None:
            try:
                await self._conn.close()
            except Exception:
                logger.warning("BM25Index.close error", exc_info=True)
            finally:
                self._conn = None
