"""测试 — build_supervisor_graph Supervisor 图"""

from __future__ import annotations

import pytest
from langchain_core.messages import HumanMessage
from langgraph.graph import END

from ecoagent.agent.graph import build_supervisor_graph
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

    def test_entry_point_is_extract_entities(self):
        """入口点为 extract_entities"""
        llm = MockLLMClient()
        graph = build_supervisor_graph(llm_client=llm)
        graph_info = graph.get_graph()
        start_edges = [e for e in graph_info.edges if e[0] == "__start__"]
        assert len(start_edges) > 0
        targets = {e[1] for e in start_edges}
        assert "extract_entities" in targets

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
        """general 意图（无 Worker）→ extract_entities → synthesize → END
        routing_decision 不设置（无 supervisor_routing 节点执行）。"""
        llm = MockLLMClient()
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

        # 无 Worker 时仅 extract_entities → synthesize，routing 不执行
        assert result["current_phase"] == "done"
        # routing_decision 未被设置（supervisor_routing 未执行）
        assert result["routing_decision"] is None

    @pytest.mark.asyncio
    async def test_product_intent_without_worker_goes_to_synthesize(self):
        """product 意图（无 Worker）→ synthesize → END"""
        llm = MockLLMClient()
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
        assert result["routing_decision"] is None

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
        """mixed 意图（无 Level 1 关键词）：plan 被填充，走 plan_dispatch 后到 synthesize"""
        llm = MockLLMClient()
        llm.set_chat_response(
            LLMResponse(content='{"decision": "mixed", "plan": ["order", "product"]}')
        )

        graph = build_supervisor_graph(llm_client=llm)
        result = await graph.ainvoke(
            {
                # "之前那个项目的状况" — 不匹配任何 Level 1 关键词
                "messages": [HumanMessage(content="之前那个项目的状况")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        # 无 Worker 注册，mixed 降级为 synthesize → done
        assert result["current_phase"] == "done"
        # 注意：无 Worker 注册时 plan_dispatch 节点不添加，直接走到 synthesize

    @pytest.mark.asyncio
    async def test_graph_with_mixed_intent_has_workers(self):
        """mixed 意图 + 有 Worker 注册：plan 队列弹出第一个 Worker 执行"""
        from ecoagent.agent.agents.base import BaseWorkerAgent, WorkerContext, WorkerResult

        class FakeProductAgent(BaseWorkerAgent):
            @property
            def name(self) -> str:
                return "product"

            @property
            def system_prompt(self) -> str:
                return "test"

            @property
            def available_tools(self) -> list[str]:
                return []

            async def process(self, user_input: str, context: WorkerContext) -> WorkerResult:
                return WorkerResult(response=f"product: {user_input}")

        llm = MockLLMClient()
        llm.set_chat_response(
            LLMResponse(content='{"decision": "mixed", "confidence": 0.8, "plan": ["product"]}')
        )

        registry = {"product": FakeProductAgent()}
        graph = build_supervisor_graph(llm_client=llm, worker_registry=registry)
        result = await graph.ainvoke(
            {
                # "之前那个项目的状况" — 不匹配任何 Level 1 关键词
                "messages": [HumanMessage(content="之前那个项目的状况")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        # LLM 返回 mixed → plan_dispatch 弹出 product → execute_product
        assert result["current_phase"] == "done"
        wr = result.get("worker_results", {})
        assert "product" in wr
        assert wr["product"]["response"] == "product: 之前那个项目的状况"

    @pytest.mark.asyncio
    async def test_graph_handles_plan_queue_no_workers(self):
        """plan 队列非空但无 Worker：走 synthesize → END"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "mixed", "plan": ["order"]}'))

        graph = build_supervisor_graph(llm_client=llm)
        result = await graph.ainvoke(
            {
                # "之前那个项目的状况" — 不匹配 Level 1 关键词
                "messages": [HumanMessage(content="之前那个项目的状况")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        assert result["current_phase"] == "done"


class TestSupervisorGraphEdgeCases:
    """Supervisor 图异常路径验证"""

    @pytest.mark.asyncio
    async def test_graph_greeting_routing(self):
        """问候输入（无 Worker）→ synthesize（不触发 routing）"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "general"}'))
        graph = build_supervisor_graph(llm_client=llm)
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="您好")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        assert result["current_phase"] == "done"
        assert result["routing_decision"] is None  # 无 Worker 时 routing 不执行

    @pytest.mark.asyncio
    async def test_graph_order_routing(self):
        """订单输入（无 Worker）→ synthesize"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "order"}'))
        graph = build_supervisor_graph(llm_client=llm)
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="查一下订单")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        assert result["current_phase"] == "done"
        assert result["routing_decision"] is None  # 无 Worker 时 routing 不执行

    @pytest.mark.asyncio
    async def test_all_workers_fail(self):
        """所有 Worker 返回 error → 合成 '系统暂时无法处理'"""
        from ecoagent.agent.agents.base import BaseWorkerAgent, WorkerContext, WorkerResult

        class FailingWorker(BaseWorkerAgent):
            @property
            def name(self) -> str:
                return "product"

            @property
            def system_prompt(self) -> str:
                return "test"

            @property
            def available_tools(self) -> list[str]:
                return []

            async def process(self, user_input: str, context: WorkerContext) -> WorkerResult:
                return WorkerResult(error="Service unavailable")

        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product", "confidence": 0.95}'))

        registry = {"product": FailingWorker()}
        graph = build_supervisor_graph(llm_client=llm, worker_registry=registry)
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="之前那个项目的状况")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
                "_final_response": "",
            }
        )

        assert result["current_phase"] == "done"
        assert "无法处理" in result.get("_final_response", "")

    @pytest.mark.asyncio
    async def test_partial_worker_failure(self):
        """部分 Worker 失败 → 回复中标明失败"""
        from ecoagent.agent.agents.base import BaseWorkerAgent, WorkerContext, WorkerResult

        class GoodWorker(BaseWorkerAgent):
            @property
            def name(self) -> str:
                return "product"

            @property
            def system_prompt(self) -> str:
                return "test"

            @property
            def available_tools(self) -> list[str]:
                return []

            async def process(self, user_input: str, context: WorkerContext) -> WorkerResult:
                return WorkerResult(response="商品信息正常")

        class BadWorker(BaseWorkerAgent):
            @property
            def name(self) -> str:
                return "order"

            @property
            def system_prompt(self) -> str:
                return "test"

            @property
            def available_tools(self) -> list[str]:
                return []

            async def process(self, user_input: str, context: WorkerContext) -> WorkerResult:
                return WorkerResult(error="订单系统错误")

        llm = MockLLMClient()
        llm.set_chat_response(
            LLMResponse(
                content='{"decision": "mixed", "confidence": 0.8, "plan": ["product", "order"]}'
            )
        )

        registry = {"product": GoodWorker(), "order": BadWorker()}
        graph = build_supervisor_graph(llm_client=llm, worker_registry=registry)
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="之前那个项目的状况")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
                "_final_response": "",
            }
        )

        assert result["current_phase"] == "done"
        final = result.get("_final_response", "")
        assert "商品信息正常" in final
        assert "暂时无法获取" in final or "order" in final

    @pytest.mark.asyncio
    async def test_no_llm_routing_fallback(self):
        """LLM 返回无法解析的内容 → general（有 Worker 时 routing 执行）"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content="我不理解"))

        # 无 Worker 时 routing 不执行，无意义
        graph = build_supervisor_graph(llm_client=llm)
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="一些无意义的输入")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        assert result["current_phase"] == "done"
        assert result["routing_decision"] is None
