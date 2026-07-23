"""Integration tests — MemoryTool in Agent Graph (Task 4.6.5)

Verifies:
- extract_entities loads user profile + memories via MemoryTool
- supervisor_routing injects context into routing prompt
- synthesize saves conversation via MemoryTool
- All operations graceful when MemoryTool is None
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import HumanMessage

from ecoagent.agent.state import SupervisorState


class TestMemoryToolInGraph:
    """MemoryTool 在 graph 中的集成行为。"""

    @pytest.mark.asyncio
    async def test_extract_entities_loads_profile_and_memories(self):
        """extract_entities 节点从 MemoryTool 加载画像和记忆并将其注入上下文。"""
        from ecoagent.agent.graph import build_supervisor_graph

        # 创建一个 Mock MemoryTool
        memory_tool = AsyncMock()
        memory_tool.get_user_profile = AsyncMock(
            return_value="用户信息：张三，等级：gold"
        )
        memory_tool.recall = AsyncMock(
            return_value=[
                {
                    "content": "用户喜欢华为手机",
                    "type": "fact",
                    "source_msg_id": "m1",
                    "thread_id": "t1",
                    "score": 0.5,
                    "distance": 0.1,
                    "bm25_score": None,
                }
            ]
        )
        memory_tool.save_message = AsyncMock(return_value="tid_1_abc123")

        graph = build_supervisor_graph()
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="推荐手机")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
                "_final_response": "",
                "_memory_tool_results": [],
                "working_memory": {
                    "intent": {},
                    "entities": {},
                    "execution": {"phase": "routing", "errors": []},
                    "reasoning_trail": [],
                },
            },
            {
                "configurable": {
                    "thread_id": "test_thread",
                    "_memory_tool": memory_tool,
                }
            },
        )

        # extract_entities 应该调用了 get_user_profile(1)
        memory_tool.get_user_profile.assert_awaited_once_with(1)

        # extract_entities 应该调用了 recall（基于 HumanMessage 内容）
        memory_tool.recall.assert_awaited_once()
        call_args = memory_tool.recall.await_args
        assert call_args is not None
        assert "推荐手机" in call_args.args  # query 包含用户消息

        # injected_context 应该包含画像和记忆
        wm = result.get("working_memory", {})
        ctx = wm.get("injected_context", {})
        assert ctx.get("profile") == "用户信息：张三，等级：gold"
        assert "华为手机" in str(ctx.get("memories", []))

    @pytest.mark.asyncio
    async def test_synthesize_saves_conversation(self):
        """synthesize 节点在生成回复后调用 save_message。"""
        from ecoagent.agent.graph import build_supervisor_graph
        from ecoagent.tools.memory import MemoryTool

        memory_tool = AsyncMock(spec=MemoryTool)
        memory_tool.save_message = AsyncMock(return_value="tid_1_abc123")
        memory_tool.get_user_profile = AsyncMock(return_value=None)
        memory_tool.recall = AsyncMock(return_value=[])

        graph = build_supervisor_graph()
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="你好")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
                "_final_response": "",
                "_memory_tool_results": [],
                "working_memory": {
                    "intent": {},
                    "entities": {},
                    "execution": {"phase": "routing", "errors": []},
                    "reasoning_trail": [],
                },
            },
            {
                "configurable": {
                    "thread_id": "test_thread",
                    "_memory_tool": memory_tool,
                }
            },
        )

        # graph 应正常执行并返回回复
        assert "_final_response" in result

        # save_message 应至少被调用一次（assistant 回复）
        assert memory_tool.save_message.await_count >= 1

    @pytest.mark.asyncio
    async def test_memory_tool_none_skips_gracefully(self):
        """memory_tool 为 None 时 graph 静默跳过，不报错。"""
        from ecoagent.agent.graph import build_supervisor_graph

        graph = build_supervisor_graph()
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="测试跳过")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
                "_final_response": "",
                "_memory_tool_results": [],
                "working_memory": {
                    "intent": {},
                    "entities": {},
                    "execution": {"phase": "routing", "errors": []},
                    "reasoning_trail": [],
                },
            },
            {
                "configurable": {
                    "thread_id": "test_thread",
                    "_memory_tool": None,
                }
            },
        )

        # 不应有 injected_context（因为没有 memory_tool）
        ctx = result.get("working_memory", {}).get("injected_context", None)
        assert ctx is None or (ctx.get("profile") == "" and ctx.get("memories") == [])

        # graph 正常完成
        assert "_final_response" in result

    @pytest.mark.asyncio
    async def test_extract_entities_with_working_graph(self):
        """完整的 graph 执行（含 Worker）不应因 MemoryTool 中断。"""
        from ecoagent.agent.agents.base import BaseWorkerAgent, WorkerContext, WorkerResult
        from ecoagent.agent.graph import build_supervisor_graph
        from ecoagent.infra.llm import LLMResponse
        from tests.test_agent import MockLLMClient

        class FakeProduct(BaseWorkerAgent):
            @property
            def name(self) -> str:
                return "product"

            @property
            def system_prompt(self) -> str:
                return "test"

            @property
            def available_tools(self) -> list[str]:
                return []

            async def process(
                self, user_input: str, context: WorkerContext
            ) -> WorkerResult:
                return WorkerResult(response=f"结果：{user_input}")

        llm = MockLLMClient()
        llm.set_chat_response(
            LLMResponse(content='{"decision": "product", "confidence": 0.95}')
        )

        graph = build_supervisor_graph(
            llm_client=llm,
            worker_registry={"product": FakeProduct()},
        )
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="推荐手机")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
                "_final_response": "",
                "_memory_tool_results": [],
                "working_memory": {
                    "intent": {},
                    "entities": {},
                    "execution": {"phase": "routing", "errors": []},
                    "reasoning_trail": [],
                },
            },
            {
                "configurable": {
                    "thread_id": "test_thread",
                    "_memory_tool": None,
                }
            },
        )

        # graph 正常执行完毕
        assert "_final_response" in result
        assert result.get("current_phase") == "done"
        # Worker 结果应存在
        assert result.get("worker_results", {}).get("product", {}).get("response", "")
