"""测试 — 记忆管理器（ShortTermMemory + LongTermMemory）"""

from __future__ import annotations

import hashlib
import re

import chromadb
import numpy as np
import pytest
import pytest_asyncio
from chromadb import EmbeddingFunction
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from ecoagent.data.models import Base


# ── ChromaDB 测试用确定性嵌入函数 ─────────────────────────


class DeterministicEmbedding(EmbeddingFunction):
    """使用文本 hash 作为种子的确定性嵌入函数，避免模型下载"""

    def __init__(self) -> None:
        super().__init__()

    def __call__(self, input: chromadb.Documents) -> chromadb.Embeddings:
        result = []
        for text in input:
            h = hashlib.md5(text.encode("utf-8"))
            seed = int(h.hexdigest()[:8], 16)
            rng = np.random.RandomState(seed)
            result.append(rng.rand(384).tolist())
        return result


# ═══════════════════════════════════════════════════════════
# ShortTermMemory 测试
# ═══════════════════════════════════════════════════════════


class TestShortTermMemory:
    """ShortTermMemory — 基于 fakeredis 的短期会话记忆"""

    @pytest.mark.asyncio
    async def test_append_and_get_history(self):
        """append 一条消息后，get_history 返回该消息（含 msg_id / timestamp）"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        msg_id = await mem.append("session_1", "user", "你好")
        history = await mem.get_history("session_1")

        assert len(history) == 1
        entry = history[0]
        assert entry["msg_id"] == msg_id
        assert entry["role"] == "user"
        assert entry["content"] == "你好"
        assert isinstance(entry["timestamp"], float)

    @pytest.mark.asyncio
    async def test_get_history_empty(self):
        """没有消息的 session 返回空列表"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        history = await mem.get_history("non_existent")
        assert history == []

    @pytest.mark.asyncio
    async def test_get_history_limit(self):
        """limit 参数限制返回的消息数量（最近 N 条）"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        for i in range(5):
            await mem.append("session_l", "user", f"msg_{i + 1}")

        history = await mem.get_history("session_l", limit=3)
        assert len(history) == 3
        assert history[0]["content"] == "msg_3"
        assert history[-1]["content"] == "msg_5"
        # 每个条目都包含新字段
        for entry in history:
            assert "msg_id" in entry and isinstance(entry["msg_id"], str)
            assert "timestamp" in entry and isinstance(entry["timestamp"], float)

    @pytest.mark.asyncio
    async def test_append_multiple_messages_maintains_order(self):
        """多条消息按追加顺序返回"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        await mem.append("session_o", "user", "第一条")
        await mem.append("session_o", "assistant", "回复一")
        await mem.append("session_o", "user", "第二条")

        history = await mem.get_history("session_o")
        assert len(history) == 3
        assert history[0]["role"] == "user" and history[0]["content"] == "第一条"
        assert history[1]["role"] == "assistant" and history[1]["content"] == "回复一"
        assert history[2]["role"] == "user" and history[2]["content"] == "第二条"

    @pytest.mark.asyncio
    async def test_clear_removes_all_messages(self):
        """clear 后 get_history 返回空列表"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        await mem.append("session_c", "user", "内容")
        assert len(await mem.get_history("session_c")) > 0

        await mem.clear("session_c")
        assert await mem.get_history("session_c") == []

    @pytest.mark.asyncio
    async def test_session_isolation(self):
        """不同 session 的数据互不干扰"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        await mem.append("session_a", "user", "A的消息")
        await mem.append("session_b", "user", "B的消息")

        history_a = await mem.get_history("session_a")
        history_b = await mem.get_history("session_b")

        assert len(history_a) == 1
        assert history_a[0]["content"] == "A的消息"
        assert len(history_b) == 1
        assert history_b[0]["content"] == "B的消息"

    @pytest.mark.asyncio
    async def test_auto_fallback_to_fakeredis(self):
        """不传 redis_url 时自动使用 fakeredis"""
        from ecoagent.infra.memory import ShortTermMemory

        mem = ShortTermMemory()
        await mem.append("auto", "user", "auto_fallback")
        history = await mem.get_history("auto")
        assert len(history) == 1
        assert history[0]["content"] == "auto_fallback"

    # ── 4.6.1 增强: msg_id ─────────────────────────────

    @pytest.mark.asyncio
    async def test_append_returns_msg_id(self):
        """append 返回 msg_id 字符串，格式为 {session}_{turn}_{hex}"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        msg_id = await mem.append("sess", "user", "你好")
        assert isinstance(msg_id, str)
        parts = msg_id.rsplit("_", 2)
        assert len(parts) == 3, f"unexpected msg_id format: {msg_id}"
        assert parts[0] == "sess"
        assert parts[1].isdigit()
        assert len(parts[2]) == 6

    @pytest.mark.asyncio
    async def test_append_msg_id_turn_increments(self):
        """同一 session 每次 append 的 turn 部分递增"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        id1 = await mem.append("s_turn", "user", "a")
        id2 = await mem.append("s_turn", "user", "b")
        # msg_id = {session}_{turn}_{hex} — rsplit 取倒数第二段为 turn
        turn1 = int(id1.rsplit("_", 2)[1])
        turn2 = int(id2.rsplit("_", 2)[1])
        assert turn2 == turn1 + 1

    @pytest.mark.asyncio
    async def test_append_stores_structured_data(self):
        """存储的消息包含 msg_id / role / content / timestamp 字段"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        msg_id = await mem.append("s_struct", "user", "你好世界")
        history = await mem.get_history("s_struct")
        assert len(history) == 1
        entry = history[0]
        assert entry["msg_id"] == msg_id
        assert entry["role"] == "user"
        assert entry["content"] == "你好世界"
        assert isinstance(entry["timestamp"], float)

    # ── 4.6.1 增强: get_message ─────────────────────────

    @pytest.mark.asyncio
    async def test_get_message_by_msg_id(self):
        """get_message 按 msg_id 取回单条消息原文"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        mid = await mem.append("s_get", "user", "查我")
        entry = await mem.get_message(mid)
        assert entry is not None
        assert entry["msg_id"] == mid
        assert entry["role"] == "user"
        assert entry["content"] == "查我"

    @pytest.mark.asyncio
    async def test_get_message_nonexistent(self):
        """不存在的 msg_id 返回 None"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        result = await mem.get_message("no_such_id_1_abcdef")
        assert result is None

    @pytest.mark.asyncio
    async def test_get_message_wrong_session(self):
        """msg_id 格式合法但 session 不存在 → 返回 None"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        await mem.append("real_sess", "user", "存在")
        result = await mem.get_message("ghost_1_abc123")
        assert result is None

    # ── 4.6.1 增强: add_tag / get_tag ───────────────────

    @pytest.mark.asyncio
    async def test_add_and_get_tag(self):
        """add_tag 后 get_tag 返回对应值"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        mid = await mem.append("s_tag", "user", "带标签")
        await mem.add_tag(mid, "chunk_ref", "chunk_001")
        val = await mem.get_tag(mid, "chunk_ref")
        assert val == "chunk_001"

    @pytest.mark.asyncio
    async def test_get_tag_nonexistent(self):
        """未打标签的 msg_id 返回 None"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        mid = await mem.append("s_tag2", "user", "无标签")
        val = await mem.get_tag(mid, "chunk_ref")
        assert val is None

    @pytest.mark.asyncio
    async def test_get_tag_wrong_name(self):
        """标签名不匹配返回 None"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        mid = await mem.append("s_tag3", "user", "多标签")
        await mem.add_tag(mid, "chunk_ref", "chunk_002")
        val = await mem.get_tag(mid, "another_tag")
        assert val is None

    @pytest.mark.asyncio
    async def test_tag_isolation_between_sessions(self):
        """不同 session 的标签互不干扰"""
        from ecoagent.infra.memory import ShortTermMemory
        from fakeredis import FakeAsyncRedis

        mem = ShortTermMemory(client=FakeAsyncRedis())
        mid_a = await mem.append("s_ta", "user", "A")
        mid_b = await mem.append("s_tb", "user", "B")
        await mem.add_tag(mid_a, "chunk_ref", "chunk_a")
        await mem.add_tag(mid_b, "chunk_ref", "chunk_b")
        assert await mem.get_tag(mid_a, "chunk_ref") == "chunk_a"
        assert await mem.get_tag(mid_b, "chunk_ref") == "chunk_b"


# ═══════════════════════════════════════════════════════════
# LongTermMemory 测试
# ═══════════════════════════════════════════════════════════


@pytest_asyncio.fixture
async def ltm_session_factory():
    """创建一个内存 SQLite 引擎 + session factory，建好所有表"""
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    await engine.dispose()


@pytest.fixture
def ltm_chroma_collection():
    """创建一个 ChromaDB 集合（确定性嵌入，无需模型下载）"""
    client = chromadb.EphemeralClient()
    collection = client.create_collection(
        "ecoagent_facts",
        embedding_function=DeterministicEmbedding(),
    )
    yield collection
    client.delete_collection("ecoagent_facts")


class TestLongTermMemory:
    """LongTermMemory — SQLite（画像）+ ChromaDB（事实）"""

    @pytest.mark.asyncio
    async def test_get_user_profile_not_found(self, ltm_session_factory, ltm_chroma_collection):
        """不存在的 user_id 返回 None"""
        from ecoagent.infra.memory import LongTermMemory

        mem = LongTermMemory(
            session_factory=ltm_session_factory,
            chroma_collection=ltm_chroma_collection,
        )
        profile = await mem.get_user_profile(999)
        assert profile is None

    @pytest.mark.asyncio
    async def test_update_and_get_user_profile(self, ltm_session_factory, ltm_chroma_collection):
        """update_user_profile 后 get_user_profile 返回更新后的数据"""
        from ecoagent.infra.memory import LongTermMemory

        mem = LongTermMemory(
            session_factory=ltm_session_factory,
            chroma_collection=ltm_chroma_collection,
        )
        await mem.update_user_profile(1, {"name": "张三", "level": "gold", "phone": "13800138000"})

        profile = await mem.get_user_profile(1)
        assert profile is not None
        assert profile["name"] == "张三"
        assert profile["level"] == "gold"
        assert profile["phone"] == "13800138000"

    @pytest.mark.asyncio
    async def test_update_user_profile_partial(self, ltm_session_factory, ltm_chroma_collection):
        """update_profile 只更新指定字段，其他字段不变"""
        from ecoagent.infra.memory import LongTermMemory

        mem = LongTermMemory(
            session_factory=ltm_session_factory,
            chroma_collection=ltm_chroma_collection,
        )
        await mem.update_user_profile(2, {"name": "李四", "address": "北京市"})
        profile = await mem.get_user_profile(2)
        assert profile["name"] == "李四"
        assert profile["address"] == "北京市"

        # 只更新 phone，name 应保持不变
        await mem.update_user_profile(2, {"phone": "13900139000"})
        profile = await mem.get_user_profile(2)
        assert profile["name"] == "李四"
        assert profile["phone"] == "13900139000"

    @pytest.mark.asyncio
    async def test_add_fact_and_search(self, ltm_session_factory, ltm_chroma_collection):
        """添加事实后可以通过搜索检索到"""
        from ecoagent.infra.memory import LongTermMemory

        mem = LongTermMemory(
            session_factory=ltm_session_factory,
            chroma_collection=ltm_chroma_collection,
        )
        await mem.add_fact(1, "用户喜欢华为手机")
        await mem.add_fact(1, "用户是铂金会员")
        await mem.add_fact(2, "用户经常购买小米产品")

        # 搜索用户1的事实
        facts = await mem.search_facts(1, "用户喜欢华为手机", top_k=5)
        assert len(facts) >= 1
        assert any("华为" in f["content"] for f in facts)

    @pytest.mark.asyncio
    async def test_search_facts_respects_user_filter(
        self, ltm_session_factory, ltm_chroma_collection
    ):
        """search_facts 只返回指定用户的事实"""
        from ecoagent.infra.memory import LongTermMemory

        mem = LongTermMemory(
            session_factory=ltm_session_factory,
            chroma_collection=ltm_chroma_collection,
        )
        await mem.add_fact(10, "用户10买了iPhone")
        await mem.add_fact(20, "用户20买了华为手机")

        facts_user10 = await mem.search_facts(10, "用户10买了iPhone", top_k=5)
        for f in facts_user10:
            assert "用户20" not in f["content"]

    @pytest.mark.asyncio
    async def test_search_facts_empty(self, ltm_session_factory, ltm_chroma_collection):
        """没有事实时返回空列表"""
        from ecoagent.infra.memory import LongTermMemory

        mem = LongTermMemory(
            session_factory=ltm_session_factory,
            chroma_collection=ltm_chroma_collection,
        )
        facts = await mem.search_facts(999, "任何内容", top_k=5)
        assert facts == []

    @pytest.mark.asyncio
    async def test_search_facts_top_k(self, ltm_session_factory, ltm_chroma_collection):
        """top_k 参数限制返回结果数"""
        from ecoagent.infra.memory import LongTermMemory

        mem = LongTermMemory(
            session_factory=ltm_session_factory,
            chroma_collection=ltm_chroma_collection,
        )
        for i in range(10):
            await mem.add_fact(50, f"用户50的事实{i + 1}")

        facts = await mem.search_facts(50, "用户50的事实1", top_k=3)
        assert len(facts) <= 3
