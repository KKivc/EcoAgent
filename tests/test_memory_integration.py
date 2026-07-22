"""测试 — MemoryPlugin：用户画像注入 + 事实搜索。"""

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

        plugin = AgentMemoryPlugin(Config(database_url="sqlite+aiosqlite://"))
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

        plugin = AgentMemoryPlugin(Config(database_url="sqlite+aiosqlite://"))
        mock_ltm = AsyncMock()
        mock_ltm.get_user_profile.return_value = None
        plugin.ltm = mock_ltm

        result = await plugin.inject_user_profile(999)

        assert result is None

    @pytest.mark.asyncio
    async def test_inject_profile_when_ltm_none(self):
        """LTM 不可用 → 返回 None。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        plugin = AgentMemoryPlugin(Config(database_url="sqlite+aiosqlite://"))
        plugin.ltm = None  # 模拟 LTM 初始化失败

        result = await plugin.inject_user_profile(1)

        assert result is None

    @pytest.mark.asyncio
    async def test_inject_profile_exception_returns_none(self):
        """get_user_profile 抛出异常 → 返回 None（不阻塞主流程）。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        plugin = AgentMemoryPlugin(Config(database_url="sqlite+aiosqlite://"))
        mock_ltm = AsyncMock()
        mock_ltm.get_user_profile.side_effect = RuntimeError("DB down")
        plugin.ltm = mock_ltm

        result = await plugin.inject_user_profile(1)

        assert result is None

    # ── inject_facts ────────────────────────────────────

    @pytest.mark.asyncio
    async def test_inject_facts_returns_content_list(self):
        """事实存在 → 返回内容列表。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        plugin = AgentMemoryPlugin(Config(database_url="sqlite+aiosqlite://"))
        mock_ltm = AsyncMock()
        mock_ltm.search_facts.return_value = [
            {"content": "用户喜欢华为手机", "metadata": {}, "distance": 0.1},
            {"content": "用户是铂金会员", "metadata": {}, "distance": 0.2},
        ]
        plugin.ltm = mock_ltm

        results = await plugin.inject_facts(1, "华为")

        assert results == ["用户喜欢华为手机", "用户是铂金会员"]
        mock_ltm.search_facts.assert_awaited_once_with(1, "华为")

    @pytest.mark.asyncio
    async def test_inject_facts_empty_when_no_results(self):
        """无事实 → 返回空列表。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        plugin = AgentMemoryPlugin(Config(database_url="sqlite+aiosqlite://"))
        mock_ltm = AsyncMock()
        mock_ltm.search_facts.return_value = []
        plugin.ltm = mock_ltm

        results = await plugin.inject_facts(1, "不存在的查询")

        assert results == []

    @pytest.mark.asyncio
    async def test_inject_facts_when_ltm_none(self):
        """LTM 不可用 → 返回空列表。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        plugin = AgentMemoryPlugin(Config(database_url="sqlite+aiosqlite://"))
        plugin.ltm = None

        results = await plugin.inject_facts(1, "测试")

        assert results == []

    @pytest.mark.asyncio
    async def test_inject_facts_exception_returns_empty(self):
        """search_facts 抛出异常 → 返回空列表。"""
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        plugin = AgentMemoryPlugin(Config(database_url="sqlite+aiosqlite://"))
        mock_ltm = AsyncMock()
        mock_ltm.search_facts.side_effect = RuntimeError("ChromaDB error")
        plugin.ltm = mock_ltm

        results = await plugin.inject_facts(1, "测试")

        assert results == []
