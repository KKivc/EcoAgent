"""记忆管理器 — ShortTermMemory（短期会话）+ LongTermMemory（长期画像/事实）"""

from __future__ import annotations

import json
import time
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import async_sessionmaker

from ecoagent.data.models import User


# ── ShortTermMemory ─────────────────────────────────────


class ShortTermMemory:
    """短期会话记忆 — 基于 fakeredis/Redis 存储对话上下文。

    用法:
        # 自动降级到 fakeredis（开发/测试）
        mem = ShortTermMemory()

        # 生产环境使用 Redis
        from redis.asyncio import Redis
        mem = ShortTermMemory(client=Redis.from_url("redis://localhost:6379/0"))

        await mem.append("session_id", "user", "消息内容")
        history = await mem.get_history("session_id")
    """

    SEPARATOR = "||"

    def __init__(self, client: Any = None):
        """初始化短期记忆。

        Args:
            client: Redis/fakeredis 客户端。为 None 时自动降级到 fakeredis。
        """
        if client is None:
            from fakeredis import FakeAsyncRedis

            client = FakeAsyncRedis()
        self._client = client

    async def trim(self, session_id: str, max_messages=20):
        """保存最近 20 轮对话，超出部分自动裁剪"""

        key = f"session:{session_id}:messages"
        await self._client.ltrim(key, -max_messages, -1)

    async def append(self, session_id: str, role: str, content: str) -> str:
        """追加一条消息到会话历史，并返回 msg_id。

        msg_id 格式: ``{session_id}_{turn}_{uuid4().hex[:6]}``
        消息以 JSON 格式存储，包含 ``msg_id``, ``role``, ``content``, ``timestamp``。

        Args:
            session_id: 会话 ID
            role: 角色（user/assistant/system）
            content: 消息内容

        Returns:
            新生成的消息 ID
        """
        key = f"session:{session_id}:messages"
        # turn = 当前列表长度 + 1
        turn = (await self._client.llen(key)) + 1
        msg_id = f"{session_id}_{turn}_{uuid4().hex[:6]}"
        payload = json.dumps(
            {
                "msg_id": msg_id,
                "role": role,
                "content": content,
                "timestamp": time.time(),
            },
            ensure_ascii=False,
        )
        await self._client.rpush(key, payload)
        await self.trim(session_id)  # 保留最近 20 条消息
        return msg_id

    async def get_history(self, session_id: str, limit: int = 10) -> list[dict[str, Any]]:
        """获取最近 N 条消息。

        Args:
            session_id: 会话 ID
            limit: 返回最近 N 条消息，默认 10

        Returns:
            ``[{"msg_id": ..., "role": ..., "content": ..., "timestamp": ...}, ...]``
        """
        key = f"session:{session_id}:messages"
        total = await self._client.llen(key)
        if total == 0:
            return []

        start = max(0, total - limit)
        raw = await self._client.lrange(key, start, total - 1)

        messages = []
        for item in raw:
            decoded = item.decode("utf-8") if isinstance(item, bytes) else item
            try:
                messages.append(json.loads(decoded))
            except (json.JSONDecodeError, KeyError):
                # 回退兼容旧格式 role||content
                role, sep, content = decoded.partition(self.SEPARATOR)
                messages.append({"role": role, "content": content})
        return messages

    async def get_message(self, msg_id: str) -> dict[str, Any] | None:
        """按 msg_id 获取单条消息原文。

        msg_id 格式: ``{session_id}_{turn}_{hex}``，从中提取 session_id。

        Args:
            msg_id: 消息 ID

        Returns:
            消息字典，或 None（不存在 / 格式错误）
        """
        # msg_id = {session_id}_{turn}_{hex}
        # rsplit 从右切 2 刀，session_id 段可含下划线
        parts = msg_id.rsplit("_", 2)
        if len(parts) != 3:
            return None
        session_id, turn, hex_part = parts
        if not turn.isdigit() or len(hex_part) != 6:
            return None

        key = f"session:{session_id}:messages"
        raw = await self._client.lrange(key, 0, -1)
        for item in raw:
            decoded = item.decode("utf-8") if isinstance(item, bytes) else item
            try:
                entry = json.loads(decoded)
                if entry.get("msg_id") == msg_id:
                    return entry
            except (json.JSONDecodeError, KeyError):
                continue
        return None

    @staticmethod
    def _parse_msg_id(msg_id: str) -> str | None:
        """从 msg_id 提取 session_id。

        msg_id 格式: ``{session_id}_{turn}_{hex}``
        """
        parts = msg_id.rsplit("_", 2)
        if len(parts) != 3:
            return None
        if not parts[1].isdigit() or len(parts[2]) != 6:
            return None
        return parts[0]

    async def add_tag(self, msg_id: str, tag: str, value: str) -> None:
        """给消息打标签。

        标签存储在 Redis hash ``session:{session_id}:tags`` 中，
        以 msg_id 为 key 的 JSON 对象。

        Args:
            msg_id: 消息 ID
            tag: 标签名（如 ``"chunk_ref"``）
            value: 标签值（如 ``"chunk_001"``）
        """
        session_id = self._parse_msg_id(msg_id)
        if session_id is None:
            return
        key = f"session:{session_id}:tags"
        # 读取现有该 msg_id 的标签 JSON，合并后写回
        raw = await self._client.hget(key, msg_id)
        if raw:
            raw_str = raw.decode("utf-8") if isinstance(raw, bytes) else raw
            try:
                tags = json.loads(raw_str)
            except (json.JSONDecodeError, TypeError):
                tags = {}
        else:
            tags = {}
        tags[tag] = value
        await self._client.hset(key, msg_id, json.dumps(tags, ensure_ascii=False))

    async def get_tag(self, msg_id: str, tag: str) -> str | None:
        """取消息的标签值。

        Args:
            msg_id: 消息 ID
            tag: 标签名

        Returns:
            标签值，或 None（标签不存在 / msg_id 无效）
        """
        session_id = self._parse_msg_id(msg_id)
        if session_id is None:
            return None
        key = f"session:{session_id}:tags"
        raw = await self._client.hget(key, msg_id)
        if raw is None:
            return None
        raw_str = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        try:
            tags = json.loads(raw_str)
            return tags.get(tag)
        except (json.JSONDecodeError, TypeError):
            return None

    async def clear(self, session_id: str) -> None:
        """清除指定会话的所有消息。"""
        key = f"session:{session_id}:messages"
        await self._client.delete(key)

    async def close(self) -> None:
        """关闭底层 Redis 客户端连接（fakeredis 下安全无操作）。"""
        try:
            await self._client.aclose()
        except Exception:
            pass


# ── LongTermMemory ──────────────────────────────────────


class LongTermMemory:
    """长期记忆 — SQLite（用户画像）+ ChromaDB（事实向量记忆）。

    用法:
        from sqlalchemy.ext.asyncio import async_sessionmaker
        import chromadb

        factory = async_sessionmaker(engine)
        client = chromadb.PersistentClient(path="./data/chromadb")
        collection = client.get_or_create_collection("ecoagent_facts")

        mem = LongTermMemory(session_factory=factory, chroma_collection=collection)

        await mem.update_user_profile(1, {"name": "张三", "level": "gold"})
        profile = await mem.get_user_profile(1)
        await mem.add_fact(1, "喜欢华为手机")
        facts = await mem.search_facts(1, "华为")
    """

    def __init__(
        self,
        session_factory: async_sessionmaker,
        chroma_collection: Any,
    ):
        """初始化长期记忆。

        Args:
            session_factory: SQLAlchemy async_sessionmaker，用于用户画像存储
            chroma_collection: ChromaDB Collection，用于事实向量记忆
        """
        self._session_factory = session_factory
        self._collection = chroma_collection

    async def get_user_profile(self, user_id: int) -> dict[str, Any] | None:
        """获取用户画像。

        Args:
            user_id: 用户 ID

        Returns:
            用户画像字典，或 None（用户不存在）
        """
        async with self._session_factory() as session:
            user = await session.get(User, user_id)
            if user is None:
                return None
            return {
                "id": user.id,
                "name": user.name,
                "level": user.level,
                "phone": user.phone,
                "address": user.address,
                "preferences": user.preferences,
            }

    async def update_user_profile(self, user_id: int, updates: dict[str, Any]) -> None:
        """更新用户画像（不存在则创建）。

        Args:
            user_id: 用户 ID
            updates: 要更新的字段字典
        """
        async with self._session_factory() as session:
            user = await session.get(User, user_id)
            if user is None:
                user = User(
                    id=user_id,
                    name=updates.get("name", f"用户{user_id}"),
                )
                session.add(user)

            if "name" in updates:
                user.name = updates["name"]
            if "level" in updates:
                user.level = updates["level"]
            if "phone" in updates:
                user.phone = updates["phone"]
            if "address" in updates:
                user.address = updates["address"]
            if "preferences" in updates:
                user.preferences = updates["preferences"]

            await session.commit()

    async def add_fact(
        self,
        user_id: int,
        fact: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """添加一条事实记忆到 ChromaDB。

        Args:
            user_id: 用户 ID
            fact: 事实文本
            metadata: 附加元数据（可选）
        """
        import hashlib

        fact_id = f"fact_{user_id}_{hashlib.md5(fact.encode()).hexdigest()[:8]}"
        metad: dict[str, Any] = {"user_id": user_id}
        if metadata:
            metad.update(metadata)

        self._collection.add(
            documents=[fact],
            ids=[fact_id],
            metadatas=[metad],
        )

    async def search_facts(
        self,
        user_id: int,
        query: str,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """搜索用户的事实记忆。

        Args:
            user_id: 用户 ID（用于筛选）
            query: 查询文本
            top_k: 返回结果数

        Returns:
            [{"content": ..., "metadata": ..., "distance": ...}, ...]
        """
        try:
            results = self._collection.query(
                query_texts=[query],
                n_results=top_k,
                where={"user_id": user_id},
            )
        except ValueError:
            # 集合为空时返回空列表
            return []

        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[None] * len(documents)])[0]

        if not documents:
            return []

        facts = []
        for i, doc in enumerate(documents):
            facts.append(
                {
                    "content": doc,
                    "metadata": metadatas[i] if metadatas and i < len(metadatas) else {},
                    "distance": distances[i] if distances and i < len(distances) else None,
                }
            )
        return facts
