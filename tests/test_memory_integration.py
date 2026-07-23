"""测试 — MemoryPlugin：用户画像注入 + 事实搜索 + 会话保存。"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from ecoagent.config import Config


class TestAgentMemoryPlugin:
    """AgentMemoryPlugin — 用户画像注入 & 事实搜索。"""

    # ── inject_user_profile ─────────────────────────────

    @pytest.mark.asyncio
    async def test_inject_profile_existing_user(self):
        """有 user profile → 返回格式化文本。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        mock_ltm = AsyncMock()
        mock_ltm.get_user_profile.return_value = {"name": "测试用户", "level": "gold"}
        plugin.ltm = mock_ltm

        result = await plugin.inject_user_profile(1)

        assert result == "用户信息：测试用户，等级：gold"
        mock_ltm.get_user_profile.assert_awaited_once_with(1)

    @pytest.mark.asyncio
    async def test_inject_profile_nonexistent_user(self):
        """无 user → 返回 None。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        mock_ltm = AsyncMock()
        mock_ltm.get_user_profile.return_value = None
        plugin.ltm = mock_ltm

        result = await plugin.inject_user_profile(999)

        assert result is None

    @pytest.mark.asyncio
    async def test_inject_profile_when_ltm_none(self):
        """LTM 不可用 → 返回 None。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        plugin.ltm = None  # 模拟 LTM 初始化失败

        result = await plugin.inject_user_profile(1)

        assert result is None

    @pytest.mark.asyncio
    async def test_inject_profile_exception_returns_none(self):
        """get_user_profile 抛出异常 → 返回 None（不阻塞主流程）。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        mock_ltm = AsyncMock()
        mock_ltm.get_user_profile.side_effect = RuntimeError("DB down")
        plugin.ltm = mock_ltm

        result = await plugin.inject_user_profile(1)

        assert result is None

    # ── inject_facts ────────────────────────────────────

    @pytest.mark.asyncio
    async def test_inject_facts_returns_content_list(self):
        """事实存在 → HybridRetriever 返回内容列表。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        mock_hr = AsyncMock()
        mock_hr.search.return_value = [
            {"content": "用户喜欢华为手机", "type": "fact",
             "source_msg_id": "m1", "thread_id": "t1",
             "score": 0.5, "distance": 0.1, "bm25_score": None},
            {"content": "用户是铂金会员", "type": "fact",
             "source_msg_id": "m2", "thread_id": "t1",
             "score": 0.4, "distance": 0.2, "bm25_score": None},
        ]
        plugin._hybrid_retriever = mock_hr

        results = await plugin.inject_facts(1, "华为")

        assert results == ["用户喜欢华为手机", "用户是铂金会员"]
        mock_hr.search.assert_awaited_once_with(1, "华为")

    @pytest.mark.asyncio
    async def test_inject_facts_empty_when_no_results(self):
        """无事实 → 返回空列表。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        mock_hr = AsyncMock()
        mock_hr.search.return_value = []
        plugin._hybrid_retriever = mock_hr

        results = await plugin.inject_facts(1, "不存在的查询")

        assert results == []

    @pytest.mark.asyncio
    async def test_inject_facts_when_retriever_none(self):
        """HybridRetriever 和 LTM 都不可用 → 返回空列表。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        plugin._hybrid_retriever = None
        plugin.ltm = None

        results = await plugin.inject_facts(1, "测试")

        assert results == []

    @pytest.mark.asyncio
    async def test_inject_facts_exception_returns_empty(self):
        """HybridRetriever 抛出异常 → 返回空列表。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        mock_hr = AsyncMock()
        mock_hr.search.side_effect = RuntimeError("HybridRetriever error")
        plugin._hybrid_retriever = mock_hr

        results = await plugin.inject_facts(1, "测试")

        assert results == []

    @pytest.mark.asyncio
    async def test_inject_facts_fallback_to_ltm(self):
        """HybridRetriever None → 降级到 LTM.search_facts。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        plugin._hybrid_retriever = None
        mock_ltm = AsyncMock()
        mock_ltm.search_facts.return_value = [
            {"content": "来自 LTM 的事实", "metadata": {}, "distance": 0.3},
        ]
        plugin.ltm = mock_ltm

        results = await plugin.inject_facts(1, "降级")

        assert results == ["来自 LTM 的事实"]
        mock_ltm.search_facts.assert_awaited_once_with(1, "降级")


# ── save_exchange / get_history ──────────────────────


class TestMemoryPluginExchange:
    """AgentMemoryPlugin — 对话保存 & 历史读取（基于 fakeredis）。"""

    @pytest.mark.asyncio
    async def test_save_and_get_history(self):
        """保存一次对话 → get_history 正确返回。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        await plugin.save_exchange("thread_1", "你好", "你好！请问有什么可以帮您的？")

        history = await plugin.get_history("thread_1")

        assert len(history) == 2
        # 返回消息包含 msg_id / timestamp 扩展字段
        assert history[0]["role"] == "user" and history[0]["content"] == "你好"
        assert history[0]["msg_id"] and history[0]["timestamp"]

    @pytest.mark.asyncio
    async def test_save_exchange_generates_msg_ids(self):
        """save_exchange 产生的消息带有有效 msg_id。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        await plugin.save_exchange("t_mid", "用户消息", "助手回复")

        history = await plugin.get_history("t_mid")
        assert len(history) == 2

        user_msg, asst_msg = history[0], history[1]
        # msg_id 格式正确
        assert user_msg["msg_id"].startswith("t_mid_1_")
        assert asst_msg["msg_id"].startswith("t_mid_2_")
        # role 正确
        assert user_msg["role"] == "user"
        assert asst_msg["role"] == "assistant"

    @pytest.mark.asyncio
    async def test_get_history_empty(self):
        """无消息 → 返回空列表。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        history = await plugin.get_history("nonexistent_thread")

        assert history == []

    @pytest.mark.asyncio
    async def test_get_history_respects_limit(self):
        """limit 参数限制返回最近 N 条消息。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        for i in range(5):
            await plugin.save_exchange(f"thread_l", f"msg_{i}", f"reply_{i}")

        history = await plugin.get_history("thread_l", limit=2)

        assert len(history) == 2
        assert history[0]["role"] == "user" and history[0]["content"] == "msg_4"
        assert history[-1]["role"] == "assistant" and history[-1]["content"] == "reply_4"

    @pytest.mark.asyncio
    async def test_session_isolation(self):
        """不同 thread_id 的数据互不干扰。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        await plugin.save_exchange("t_a", "A说", "回复A")
        await plugin.save_exchange("t_b", "B说", "回复B")

        hist_a = await plugin.get_history("t_a")
        hist_b = await plugin.get_history("t_b")

        assert len(hist_a) == 2
        assert hist_a[0]["content"] == "A说"
        assert len(hist_b) == 2
        assert hist_b[0]["content"] == "B说"

        # 跨 session 互不污染
        assert "B说" not in [m["content"] for m in hist_a]


# ── 异常安全：全部方法降级 ─────────────────────────


class TestMemoryPluginExceptionSafety:
    """AgentMemoryPlugin — 所有方法异常保护。"""

    @pytest.mark.asyncio
    async def test_save_exchange_exception_graceful(self):
        """save_exchange 内部异常 → 不传播异常。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        mock_stm = AsyncMock()
        mock_stm.append.side_effect = RuntimeError("Redis unavailable")
        plugin.stm = mock_stm

        # 不应抛出异常
        await plugin.save_exchange("t", "你好", "回复")

        assert mock_stm.append.call_count >= 1

    @pytest.mark.asyncio
    async def test_get_history_exception_returns_empty(self):
        """get_history 内部异常 → 返回空列表。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        mock_stm = AsyncMock()
        mock_stm.get_history.side_effect = RuntimeError("Redis gone")
        plugin.stm = mock_stm

        result = await plugin.get_history("t")

        assert result == []

    @pytest.mark.asyncio
    async def test_all_methods_graceful_on_failure(self):
        """所有方法在异常下均返回 None/[]/不抛异常。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        cfg = Config(database_url="sqlite+aiosqlite://", redis_url="")
        plugin = AgentMemoryPlugin(cfg)
        # 让所有底层都抛异常
        mock_stm = AsyncMock()
        mock_stm.append.side_effect = RuntimeError("stm fail")
        mock_stm.get_history.side_effect = RuntimeError("stm fail")
        plugin.stm = mock_stm

        mock_ltm = AsyncMock()
        mock_ltm.get_user_profile.side_effect = RuntimeError("ltm fail")
        plugin.ltm = mock_ltm

        mock_hr = AsyncMock()
        mock_hr.search.side_effect = RuntimeError("hybrid fail")
        plugin._hybrid_retriever = mock_hr

        # 全部不应传播异常
        profile = await plugin.inject_user_profile(1)
        facts = await plugin.inject_facts(1, "query")

        # None 或 [] 表示降级成功
        assert profile is None
        assert facts == []

        # save/get 不应抛出
        await plugin.save_exchange("t", "你好", "回复")
        history = await plugin.get_history("t")
        assert history == []

        # 验证所有底层方法都被调用（异常已捕获）
        mock_ltm.get_user_profile.assert_awaited_once()
        mock_hr.search.assert_awaited_once_with(1, "query")
        assert mock_stm.append.call_count >= 1
        mock_stm.get_history.assert_awaited_once()
