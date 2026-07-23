"""Tests — MemoryTool (Slice 1: basic operations + state field)

MemoryTool wraps ShortTermMemory + LongTermMemory + HybridRetriever
and provides save_message / recall / get_user_profile for graph nodes.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from ecoagent.agent.state import SupervisorState, _merge_memory_tool_results


class TestMemoryToolConstructor:
    """MemoryTool 构造与基本接口。"""

    @pytest.mark.asyncio
    async def test_construct_with_all_deps(self):
        """MemoryTool 可接收 stm + ltm + hybrid_retriever。"""
        from ecoagent.tools.memory import MemoryTool

        stm = AsyncMock()
        ltm = AsyncMock()
        hr = AsyncMock()
        tool = MemoryTool(stm=stm, ltm=ltm, hybrid_retriever=hr)

        assert tool.stm is stm
        assert tool.ltm is ltm
        assert tool.hybrid_retriever is hr

    @pytest.mark.asyncio
    async def test_construct_minimal(self):
        """MemoryTool 可以只带 stm。"""
        from ecoagent.tools.memory import MemoryTool
        from ecoagent.infra.memory import ShortTermMemory

        # stm 不传时 auto-create fakeredis 实例
        tool = MemoryTool()
        assert tool.stm is not None
        # ltm 和 hybrid_retriever 默认 None
        assert tool.ltm is None
        assert tool.hybrid_retriever is None


class TestMemoryToolSaveMessage:
    """save_message — 存 L1 + 返回 msg_id。"""

    @pytest.mark.asyncio
    async def test_save_message_returns_msg_id(self):
        """save_message 调用 stm.append 并返回 msg_id。"""
        from ecoagent.tools.memory import MemoryTool

        stm = AsyncMock()
        stm.append.return_value = "t1_1_a1b2c3"
        tool = MemoryTool(stm=stm)

        msg_id = await tool.save_message("t1", "user", "你好")

        assert msg_id == "t1_1_a1b2c3"
        stm.append.assert_awaited_once_with("t1", "user", "你好")

    @pytest.mark.asyncio
    async def test_save_message_preserves_role(self):
        """save_message 保存 assistant 角色。"""
        from ecoagent.tools.memory import MemoryTool

        stm = AsyncMock()
        stm.append.return_value = "t2_1_xxxxxx"
        tool = MemoryTool(stm=stm)

        await tool.save_message("t2", "assistant", "回复内容")
        stm.append.assert_awaited_once_with("t2", "assistant", "回复内容")


class TestMemoryToolRecall:
    """recall — Hybrid 检索 L3。"""

    @pytest.mark.asyncio
    async def test_recall_returns_list_of_hits(self):
        """recall 调用 hybrid_retriever.search 并返回 MemoryHit 列表。"""
        from ecoagent.tools.memory import MemoryTool

        hr = AsyncMock()
        hr.search.return_value = [
            {"content": "用户喜欢华为手机", "type": "fact",
             "source_msg_id": "m1", "thread_id": "t1",
             "score": 0.5, "distance": 0.1, "bm25_score": None},
        ]
        tool = MemoryTool(stm=AsyncMock(), hybrid_retriever=hr)

        results = await tool.recall("t1", "华为", top_k=5)

        assert len(results) == 1
        assert results[0]["content"] == "用户喜欢华为手机"
        hr.search.assert_awaited_once_with(1, "华为", 5)

    @pytest.mark.asyncio
    async def test_recall_default_top_k(self):
        """recall 默认 top_k=3。"""
        from ecoagent.tools.memory import MemoryTool

        hr = AsyncMock()
        hr.search.return_value = []
        tool = MemoryTool(stm=AsyncMock(), hybrid_retriever=hr)

        await tool.recall("t1", "查询")
        hr.search.assert_awaited_once_with(1, "查询", 3)

    @pytest.mark.asyncio
    async def test_recall_no_hybrid_retriever(self):
        """hybrid_retriever 为 None → 返回空列表。"""
        from ecoagent.tools.memory import MemoryTool

        tool = MemoryTool(stm=AsyncMock())
        results = await tool.recall("t1", "测试")
        assert results == []

    @pytest.mark.asyncio
    async def test_recall_graceful_on_exception(self):
        """hybrid_retriever.search 异常 → 返回空列表。"""
        from ecoagent.tools.memory import MemoryTool

        hr = AsyncMock()
        hr.search.side_effect = RuntimeError("search failed")
        tool = MemoryTool(stm=AsyncMock(), hybrid_retriever=hr)

        results = await tool.recall("t1", "查询")
        assert results == []


class TestMemoryToolGetUserProfile:
    """get_user_profile — 读画像。"""

    @pytest.mark.asyncio
    async def test_get_user_profile_returns_formatted(self):
        """用户存在 → 返回格式化文本。"""
        from ecoagent.tools.memory import MemoryTool

        ltm = AsyncMock()
        ltm.get_user_profile.return_value = {"name": "张三", "level": "gold"}
        tool = MemoryTool(stm=AsyncMock(), ltm=ltm)

        result = await tool.get_user_profile(1)

        assert result == "用户信息：张三，等级：gold"
        ltm.get_user_profile.assert_awaited_once_with(1)

    @pytest.mark.asyncio
    async def test_get_user_profile_nonexistent(self):
        """用户不存在 → 返回 None。"""
        from ecoagent.tools.memory import MemoryTool

        ltm = AsyncMock()
        ltm.get_user_profile.return_value = None
        tool = MemoryTool(stm=AsyncMock(), ltm=ltm)

        result = await tool.get_user_profile(999)
        assert result is None

    @pytest.mark.asyncio
    async def test_get_user_profile_no_ltm(self):
        """ltm 为 None → 返回 None。"""
        from ecoagent.tools.memory import MemoryTool

        tool = MemoryTool(stm=AsyncMock())
        result = await tool.get_user_profile(1)
        assert result is None

    @pytest.mark.asyncio
    async def test_get_user_profile_graceful_on_exception(self):
        """ltm.get_user_profile 异常 → 返回 None。"""
        from ecoagent.tools.memory import MemoryTool

        ltm = AsyncMock()
        ltm.get_user_profile.side_effect = RuntimeError("DB error")
        tool = MemoryTool(stm=AsyncMock(), ltm=ltm)

        result = await tool.get_user_profile(1)
        assert result is None


class TestMemoryToolRegistry:
    """MemoryTool 可注册到 ToolRegistry。"""

    @pytest.mark.asyncio
    async def test_register_in_tool_registry(self):
        """MemoryTool 可作为 BaseTool 注册到 ToolRegistry。"""
        from ecoagent.tools.base import BaseTool, ToolSpec
        from ecoagent.tools.memory import MemoryTool
        from ecoagent.tools.registry import ToolRegistry

        stm = AsyncMock()
        tool = MemoryTool(stm=stm, ltm=AsyncMock(), hybrid_retriever=AsyncMock())

        # 验证 MemoryTool 是 BaseTool 的子类
        assert isinstance(tool, BaseTool)

        # 验证 spec 存在且可用
        spec = tool.spec
        assert spec.name == "memory"
        assert spec.description
        assert "action" in spec.args_schema.get("properties", {})

        # 验证可注册
        registry = ToolRegistry()
        registry.register(tool)
        assert registry.get("memory") is tool

    @pytest.mark.asyncio
    async def test_execute_save_message_via_registry(self):
        """通过 ToolRegistry.execute 调用 save_message。"""
        from ecoagent.tools.memory import MemoryTool
        from ecoagent.tools.registry import ToolRegistry

        stm = AsyncMock()
        stm.append.return_value = "tid_1_abc123"
        tool = MemoryTool(stm=stm, ltm=AsyncMock(), hybrid_retriever=AsyncMock())

        registry = ToolRegistry()
        registry.register(tool)

        result = await registry.execute(
            "memory",
            action="save_message",
            thread_id="tid",
            role="user",
            content="测试",
        )
        assert "tid_1_abc123" in result
        stm.append.assert_awaited_once_with("tid", "user", "测试")

    @pytest.mark.asyncio
    async def test_execute_recall_via_registry(self):
        """通过 ToolRegistry.execute 调用 recall。"""
        from ecoagent.tools.memory import MemoryTool
        from ecoagent.tools.registry import ToolRegistry

        hr = AsyncMock()
        hr.search.return_value = [
            {"content": "记忆内容", "type": "fact", "source_msg_id": "m1",
             "thread_id": "t1", "score": 0.5, "distance": 0.1, "bm25_score": None},
        ]
        tool = MemoryTool(stm=AsyncMock(), hybrid_retriever=hr)

        registry = ToolRegistry()
        registry.register(tool)

        result = await registry.execute("memory", action="recall", query="搜索")
        assert "记忆内容" in result

    @pytest.mark.asyncio
    async def test_execute_get_user_profile_via_registry(self):
        """通过 ToolRegistry.execute 调用 get_user_profile。"""
        from ecoagent.tools.memory import MemoryTool
        from ecoagent.tools.registry import ToolRegistry

        ltm = AsyncMock()
        ltm.get_user_profile.return_value = {"name": "测试用户", "level": "silver"}
        tool = MemoryTool(stm=AsyncMock(), ltm=ltm)

        registry = ToolRegistry()
        registry.register(tool)

        result = await registry.execute("memory", action="get_user_profile", user_id=1)
        assert "测试用户" in result
        assert "silver" in result


class TestMemoryToolResultsState:
    """SupervisorState._memory_tool_results 字段。"""

    def test_field_exists(self):
        """_memory_tool_results 在 SupervisorState.__annotations__ 中。"""
        assert "_memory_tool_results" in SupervisorState.__annotations__

    def test_merge_reducer_append(self):
        """_merge_memory_tool_results 追加条目。"""
        existing = [{"action": "save_message", "result": "msg_1"}]
        update = [{"action": "recall", "result": ["fact"]}]
        merged = _merge_memory_tool_results(existing, update)
        assert len(merged) == 2
        assert merged[0]["action"] == "save_message"
        assert merged[1]["action"] == "recall"

    def test_merge_into_none(self):
        """从 None 开始合并。"""
        merged = _merge_memory_tool_results(None, [{"action": "test", "result": "ok"}])
        assert len(merged) == 1
        assert merged[0]["result"] == "ok"

    def test_merge_empty_update(self):
        """空 update 不改变原有内容。"""
        existing = [{"action": "save", "result": "ok"}]
        merged = _merge_memory_tool_results(existing, [])
        assert len(merged) == 1
        assert merged[0]["action"] == "save"
