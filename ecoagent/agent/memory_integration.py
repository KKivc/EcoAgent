"""MemoryPlugin — 将 ShortTermMemory/LongTermMemory 注入 Agent 执行流。

本模块提供 ``AgentMemoryPlugin``，作为记忆层与 Agent 之间的适配器。
所有方法均带异常保护：任何异常 → log warning + 返回 None/空列表，不阻塞主流程。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import asyncio

from ecoagent.config import Config

logger = logging.getLogger(__name__)


class AgentMemoryPlugin:
    """记忆插件 — 封装短期/长期记忆，为 Agent 提供用户画像和事实注入。

    用法::

        plugin = AgentMemoryPlugin(config)
        profile = await plugin.inject_user_profile(user_id=1)
        facts = await plugin.inject_facts(user_id=1, query="售后")
        await plugin.save_exchange(thread_id, "用户消息", "助手回复")
        history = await plugin.get_history(thread_id)
    """

    def __init__(self, config: Config, distiller: Any = None) -> None:
        """初始化记忆插件。

        Args:
            config: EcoAgent 全局配置。用于创建数据库引擎和 ChromaDB 客户端。
            distiller: 可选的 SessionDistiller 实例。传入后在 save_exchange 末尾
                       自动触发对话蒸馏（异步 fire-and-forget）。
        """
        from ecoagent.infra.memory import LongTermMemory, ShortTermMemory

        self._distiller = distiller

        # ShortTermMemory: 优先用真实 Redis，不可用降级 fakeredis
        self._redis_client: Any = None
        self.stm = ShortTermMemory()  # 先以 fakeredis 保底
        try:
            import redis.asyncio as aioredis
            import redis as redis_sync

            # 同步 ping 验证 Redis 真实可用（asyncio.from_url 是惰性的）
            probe = redis_sync.Redis.from_url(config.redis_url)
            probe.ping()
            probe.close()

            self._redis_client = aioredis.from_url(config.redis_url)
            self.stm = ShortTermMemory(client=self._redis_client)
        except Exception:
            logger.info("Redis not available — using fakeredis for STM")

        # LongTermMemory: 可选，初始化失败时设为 None
        self.ltm: Any = None  # Any = LongTermMemory | None (avoid import-only typing)
        self._engine: Any = None
        self._chroma_collection: Any = None
        try:
            self._engine = create_async_engine(config.database_url)
            session_factory = async_sessionmaker(self._engine, expire_on_commit=False)

            import chromadb

            chroma_client = chromadb.PersistentClient(path=config.chroma_path)
            self._chroma_collection = chroma_client.get_or_create_collection(
                "ecoagent_facts",
                metadata={"hnsw:space": "cosine"},
            )

            self.ltm = LongTermMemory(
                session_factory=session_factory,
                chroma_collection=self._chroma_collection,
            )
        except Exception:
            logger.warning("LongTermMemory init failed — running without long-term memory", exc_info=True)

        # HybridRetriever: 在 LTM 和 ChromaDB 之上构建，失败时降级为 Chroma-only
        self._hybrid_retriever: Any = None
        self._bm25_index: Any = None
        if self._chroma_collection is not None:
            try:
                from ecoagent.memory.bm25_index import BM25Index
                from ecoagent.memory.hybrid_retriever import HybridRetriever

                self._bm25_index = BM25Index()
                self._hybrid_retriever = HybridRetriever(
                    chroma_collection=self._chroma_collection,
                    bm25_index=self._bm25_index,
                )
            except Exception:
                logger.warning("HybridRetriever init failed — falling back to Chroma-only", exc_info=True)

    # ── 用户画像注入 ──────────────────────────────────

    async def inject_user_profile(self, user_id: int) -> str | None:
        """从长期记忆加载用户画像并格式化为提示文本。

        Args:
            user_id: 用户 ID。

        Returns:
            ``"用户信息：{name}，等级：{level}"`` 格式的字符串，
            或 ``None``（用户不存在 / LTM 不可用 / 异常）。
        """
        if self.ltm is None:
            return None
        try:
            profile = await self.ltm.get_user_profile(user_id)
            if profile is None:
                return None
            return f"用户信息：{profile.get('name', '')}，等级：{profile.get('level', '')}"
        except Exception:
            logger.warning("inject_user_profile failed for user %s", user_id, exc_info=True)
            return None

    # ── 事实搜索注入 ──────────────────────────────────

    async def inject_facts(self, user_id: int, query: str) -> list[str]:
        """从长期记忆搜索用户相关事实（HybridRetriever Dense+BM25 融合检索）。

        Args:
            user_id: 用户 ID（用于筛选）。
            query: 查询文本。

        Returns:
            事实内容列表，或空列表（无结果 / 检索器不可用 / 异常）。
        """
        # 优先使用 HybridRetriever（Dense + BM25 RRF 融合）
        if self._hybrid_retriever is not None:
            try:
                hits = await self._hybrid_retriever.search(user_id, query)
                return [h["content"] for h in hits]
            except Exception:
                logger.warning("inject_facts (hybrid) failed for user %s", user_id, exc_info=True)
                return []

        # 降级：纯 ChromaDB 检索（通过 LTM）
        if self.ltm is None:
            return []
        try:
            raw_facts = await self.ltm.search_facts(user_id, query)
            return [f["content"] for f in raw_facts]
        except Exception:
            logger.warning("inject_facts (ltm) failed for user %s", user_id, exc_info=True)
            return []

    # ── 对话保存 ──────────────────────────────────────

    async def save_exchange(self, thread_id: str, user_msg: str, assistant_msg: str) -> None:
        """保存一次对话到短期记忆。

        如果配置了 ``distiller``，在保存后异步触发对话蒸馏（fire-and-forget），
        蒸馏失败不阻塞主流程。

        Args:
            thread_id: 会话 ID。
            user_msg: 用户消息。
            assistant_msg: 助手回复。
        """
        user_mid: str | None = None
        asst_mid: str | None = None
        try:
            user_mid = await self.stm.append(thread_id, "user", user_msg)
            asst_mid = await self.stm.append(thread_id, "assistant", assistant_msg)
        except Exception:
            logger.warning("save_exchange failed for thread %s", thread_id, exc_info=True)
            return

        # ── 触发轻量蒸馏（fire-and-forget） ────────
        if self._distiller is not None:
            try:
                asyncio.create_task(
                    self._distiller.distill_one_turn(
                        thread_id=thread_id,
                        user_msg=user_msg,
                        assistant_msg=assistant_msg,
                        source_msg_ids=(user_mid or "", asst_mid or ""),
                    )
                )
            except Exception:
                logger.warning("save_exchange: distillation trigger failed for thread %s", thread_id, exc_info=True)

    # ── 历史读取 ──────────────────────────────────────

    async def get_history(self, thread_id: str, limit: int = 10) -> list[dict[str, str]]:
        """从短期记忆读取最近对话历史。

        Args:
            thread_id: 会话 ID。
            limit: 返回最近 N 条消息，默认 10。

        Returns:
            ``[{"role": ..., "content": ...}, ...]`` 格式的列表，
            或空列表（异常时）。
        """
        try:
            return await self.stm.get_history(thread_id, limit=limit)
        except Exception:
            logger.warning("get_history failed for thread %s", thread_id, exc_info=True)
            return []

    # ── 资源清理 ──────────────────────────────────────

    async def close(self) -> None:
        """释放数据库引擎和 Redis 客户端连接。"""
        # 1) BM25 索引
        if self._bm25_index is not None:
            try:
                await self._bm25_index.close()
            except Exception:
                logger.warning("BM25Index close failed", exc_info=True)

        # 2) Redis 客户端（真实 Redis 连接需要关闭）
        if self._redis_client is not None:
            try:
                await self.stm.close()
            except Exception:
                logger.warning("STM close failed", exc_info=True)

        # 3) SQLAlchemy 引擎
        if self._engine is not None:
            try:
                await self._engine.dispose()
            except Exception:
                logger.warning("Engine dispose failed", exc_info=True)
