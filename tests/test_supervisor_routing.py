"""测试 — Supervisor 路由 Node"""

from __future__ import annotations

import pytest
from langchain_core.messages import HumanMessage

from ecoagent.agent.state import SupervisorState
from ecoagent.agent.supervisor import route_intent, supervisor_routing_node
from ecoagent.infra.llm import LLMClient, LLMResponse
from tests.test_agent import MockLLMClient


class TestRouteIntent:
    """route_intent 路由逻辑验证"""

    @pytest.mark.asyncio
    async def test_route_intent_returns_decision_and_plan(self):
        """route_intent 返回 (decision, plan) 元组"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product"}'))

        decision, confidence, plan = await route_intent(
            messages=[HumanMessage(content="搜索手机")],
            llm_client=llm,
        )

        assert decision == "product"
        assert plan is None

    @pytest.mark.asyncio
    async def test_routes_to_product(self):
        """商品咨询路由到 product"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product"}'))

        decision, _confidence, plan = await route_intent(
            messages=[HumanMessage(content="有没有华为手机")],
            llm_client=llm,
        )
        assert decision == "product"

    @pytest.mark.asyncio
    async def test_routes_to_order(self):
        """订单售后路由到 order"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "order"}'))

        decision, _confidence, plan = await route_intent(
            messages=[HumanMessage(content="我要退货")],
            llm_client=llm,
        )
        assert decision == "order"

    @pytest.mark.asyncio
    async def test_routes_to_policy(self):
        """政策咨询路由到 policy"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "policy"}'))

        decision, _confidence, plan = await route_intent(
            messages=[HumanMessage(content="退换货政策是什么")],
            llm_client=llm,
        )
        assert decision == "policy"

    @pytest.mark.asyncio
    async def test_routes_to_general(self):
        """闲聊路由到 general"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "general"}'))

        decision, _confidence, plan = await route_intent(
            messages=[HumanMessage(content="你好呀")],
            llm_client=llm,
        )
        assert decision == "general"

    @pytest.mark.asyncio
    async def test_routes_to_mixed_with_plan(self):
        """混合意图路由到 mixed 并填充 plan"""
        llm = MockLLMClient()
        llm.set_chat_response(
            LLMResponse(content='{"decision": "mixed", "plan": ["order", "product"]}')
        )

        decision, _confidence, plan = await route_intent(
            messages=[HumanMessage(content="我要退货顺便看看手机")],
            llm_client=llm,
        )
        assert decision == "mixed"
        assert plan == ["order", "product"]

    @pytest.mark.asyncio
    async def test_fallback_to_general_on_garbage_response(self):
        """LLM 返回无法解析的内容时降级为 general"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content="我不太理解"))

        decision, _confidence, plan = await route_intent(
            messages=[HumanMessage(content="blah blah")],
            llm_client=llm,
        )
        assert decision == "general"
        assert plan is None

    @pytest.mark.asyncio
    async def test_fallback_to_general_on_empty_response(self):
        """LLM 返回空内容时降级为 general"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content=""))

        decision, _confidence, plan = await route_intent(
            messages=[HumanMessage(content="测试")],
            llm_client=llm,
        )
        assert decision == "general"

    @pytest.mark.asyncio
    async def test_passes_chat_history_to_llm(self):
        """route_intent 将对话历史传给 LLM"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product"}'))

        await route_intent(
            messages=[
                HumanMessage(content="之前聊过手机"),
                HumanMessage(content="再帮我看看"),
            ],
            llm_client=llm,
        )

        # LLM 应该收到了消息
        assert len(llm.chat_calls) == 1
        sent = llm.chat_calls[0]
        assert len(sent) == 1
        # 消息内容应包含对话历史
        assert "之前聊过手机" in sent[0].content

    @pytest.mark.asyncio
    async def test_uses_chat_not_chat_with_tools(self):
        """路由使用 chat（不传工具定义）"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "general"}'))

        await route_intent(
            messages=[HumanMessage(content="你好")],
            llm_client=llm,
        )

        assert len(llm.chat_calls) == 1
        assert len(llm.chat_with_tools_calls) == 0


class TestSupervisorRoutingNode:
    """supervisor_routing_node 作为图 Node 的行为验证"""

    @pytest.mark.asyncio
    async def test_node_returns_state_update(self):
        """Node 返回 state update dict"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product"}'))

        node = supervisor_routing_node(llm_client=llm)
        state: SupervisorState = {
            "messages": [HumanMessage(content="搜索手机")],
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
        }

        result = await node(state)
        assert isinstance(result, dict)
        assert "routing_decision" in result

    @pytest.mark.asyncio
    async def test_node_sets_executing_phase_for_routable(self):
        """routable 意图设置 current_phase = executing"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "order"}'))

        node = supervisor_routing_node(llm_client=llm)
        state: SupervisorState = {
            "messages": [HumanMessage(content="查订单")],
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
        }

        result = await node(state)
        assert result["routing_decision"] == "order"
        assert result["current_phase"] == "executing"

    @pytest.mark.asyncio
    async def test_node_sets_synthesizing_phase_for_general(self):
        """general 意图设置 current_phase = synthesizing（跳过 Worker 执行）"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "general"}'))

        node = supervisor_routing_node(llm_client=llm)
        state: SupervisorState = {
            "messages": [HumanMessage(content="你好")],
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
        }

        result = await node(state)
        assert result["routing_decision"] == "general"
        assert result["current_phase"] == "synthesizing"

    @pytest.mark.asyncio
    async def test_node_sets_plan_for_mixed(self):
        """mixed 意图填充 plan"""
        llm = MockLLMClient()
        llm.set_chat_response(
            LLMResponse(content='{"decision": "mixed", "plan": ["order", "product"]}')
        )

        node = supervisor_routing_node(llm_client=llm)
        state: SupervisorState = {
            # "之前那个项目的状况" — 不匹配 Level 1 关键词，让 LLM 处理
            "messages": [HumanMessage(content="之前那个项目的状况")],
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
        }

        result = await node(state)
        assert result["routing_decision"] == "mixed"
        assert result["plan"] == ["order", "product"]
        assert result["current_phase"] == "executing"

    @pytest.mark.asyncio
    async def test_node_increments_times(self):
        """Node 递增 times"""
        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product"}'))

        node = supervisor_routing_node(llm_client=llm)
        state: SupervisorState = {
            "messages": [HumanMessage(content="搜索手机")],
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
        }

        result = await node(state)
        assert result["times"] == 1

    @pytest.mark.asyncio
    async def test_node_fallback_to_general_on_error(self):
        """LLM 调用失败时降级为 general"""

        class FailingLLM(LLMClient):
            async def chat(self, messages, temperature=0.7, max_tokens=None, **kwargs):
                raise RuntimeError("LLM 暂时不可用")

            async def chat_stream(self, messages, temperature=0.7, max_tokens=None, **kwargs):
                yield ""  # pragma: no cover

            async def chat_with_tools(
                self, messages, tools, temperature=0.7, max_tokens=None, **kwargs
            ):
                raise RuntimeError("LLM 暂时不可用")

            def count_tokens(self, text):
                return 0

        node = supervisor_routing_node(llm_client=FailingLLM())
        state: SupervisorState = {
            "messages": [HumanMessage(content="你好")],
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
        }

        result = await node(state)
        assert result["routing_decision"] == "general"
        assert result["current_phase"] == "synthesizing"
