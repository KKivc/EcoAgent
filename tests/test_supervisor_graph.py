"""测试 — build_supervisor_graph Supervisor 图"""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END

from ecoagent.agent.graph import build_supervisor_graph
from ecoagent.agent.supervisor import supervisor_routing_node
from ecoagent.agent.state import SupervisorState
from ecoagent.infra.llm import LLMResponse
from tests.test_agent import MockLLMClient


class TestBuildSupervisorGraph:
    """build_supervisor_graph 编译与结构验证"""

    def test_graph_compiles(self):
        """图可编译"""
        llm = MockLLMClient()
        graph = build_supervisor_graph(llm_client=llm)
        assert graph is not None

    def test_graph_has_required_nodes(self):
        """图包含必需节点"""
        llm = MockLLMClient()
        graph = build_supervisor_graph(llm_client=llm)
        nodes = {name for name, _ in graph.nodes.items()}
        assert "supervisor_routing" in nodes
        assert "synthesize" in nodes

    def test_entry_point_is_supervisor_routing(self):
        """入口点为 supervisor_routing"""
        llm = MockLLMClient()
        graph = build_supervisor_graph(llm_client=llm)
        graph_info = graph.get_graph()
        start_edges = [e for e in graph_info.edges if e[0] == "__start__"]
        assert len(start_edges) > 0
        targets = {e[1] for e in start_edges}
        assert "supervisor_routing" in targets

    def test_synthesize_has_edge_to_end(self):
        """synthesize → END 边存在"""
        llm = MockLLMClient()
        graph = build_supervisor_graph(llm_client=llm)
        graph_info = graph.get_graph()
        synth_out_edges = [e for e in graph_info.edges if e[0] == "synthesize"]
        assert len(synth_out_edges) > 0
        targets = {e[1] for e in synth_out_edges}
        assert "__end__" in targets or END in targets


class TestSupervisorGraphE2E:
    """Supervisor 图端到端验证"""

    @pytest.mark.asyncio
    async def test_general_intent_goes_through_synthesize(self):
        """general 意图：supervisor_routing → synthesize → END"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "general"}'))

        graph = build_supervisor_graph(llm_client=llm)
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="你好")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        # 最终 state 应标记为 done
        assert result["current_phase"] == "done"
        assert result["routing_decision"] == "general"

    @pytest.mark.asyncio
    async def test_product_intent_without_worker_goes_to_synthesize(self):
        """product 意图（无 Worker）→ synthesize → END"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product"}'))

        graph = build_supervisor_graph(llm_client=llm)
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="搜索手机")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        assert result["current_phase"] == "done"
        assert result["routing_decision"] == "product"

    @pytest.mark.asyncio
    async def test_graph_preserves_messages(self):
        """消息历史在图中传递"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "general"}'))

        graph = build_supervisor_graph(llm_client=llm)
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="第一句"), HumanMessage(content="第二句")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        assert len(result["messages"]) == 2
        assert result["messages"][0].content == "第一句"
        assert result["messages"][1].content == "第二句"

    @pytest.mark.asyncio
    async def test_graph_with_mixed_intent(self):
        """mixed 意图：plan 被填充，仍走到 synthesize"""
        llm = MockLLMClient()
        llm.set_chat_response(
            LLMResponse(content='{"decision": "mixed", "plan": ["order", "product"]}')
        )

        graph = build_supervisor_graph(llm_client=llm)
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="退货并看看手机")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        assert result["routing_decision"] == "mixed"
        assert result["plan"] == ["order", "product"]
        # 无 Worker 时走 synthesize → done
        assert result["current_phase"] == "done"

    @pytest.mark.asyncio
    async def test_graph_increments_times(self):
        """times 在路由阶段递增"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "general"}'))

        graph = build_supervisor_graph(llm_client=llm)
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="你好")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        assert result["times"] >= 1

    @pytest.mark.asyncio
    async def test_graph_handles_plan_queue_no_workers(self):
        """plan 队列非空但无 Worker：走 synthesize → END"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "mixed", "plan": ["order"]}'))

        graph = build_supervisor_graph(llm_client=llm)
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="查订单并问政策")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        assert result["current_phase"] == "done"
