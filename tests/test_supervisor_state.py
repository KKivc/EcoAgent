"""测试 — SupervisorState 数据结构"""

from typing import Any

from ecoagent.agent.state import SupervisorState


class TestSupervisorStateStructure:
    """SupervisorState 字段结构验证"""

    def test_is_typeddict(self):
        """SupervisorState 是一个 TypedDict"""
        assert isinstance(SupervisorState, type)
        assert issubclass(SupervisorState, dict)

    def test_has_required_annotations(self):
        """包含所有必需字段"""
        hints = SupervisorState.__annotations__
        assert "messages" in hints
        assert "times" in hints
        assert "routing_decision" in hints
        assert "plan" in hints
        assert "worker_results" in hints
        assert "current_phase" in hints

    def test_messages_is_list(self):
        """messages 字段类型含 list"""
        hints = SupervisorState.__annotations__
        msg_type = hints["messages"]
        # Annotated[list, add_messages] → __origin__ 为 list
        assert hasattr(msg_type, "__origin__")
        assert msg_type.__origin__ is list

    def test_worker_results_is_dict(self):
        """worker_results 字段类型含 dict"""
        hints = SupervisorState.__annotations__
        wr_type = hints["worker_results"]
        assert hasattr(wr_type, "__origin__")
        assert wr_type.__origin__ is dict


class TestSupervisorStateDefaultConstruction:
    """SupervisorState 默认构造与使用"""

    def test_can_construct_minimal(self):
        """最少字段可构造"""
        state: SupervisorState = {
            "messages": [],
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
        }
        assert state["messages"] == []
        assert state["times"] == 0
        assert state["routing_decision"] is None
        assert state["plan"] is None
        assert state["worker_results"] == {}
        assert state["current_phase"] == "routing"

    def test_can_construct_with_routing_decision(self):
        """可构造 routing_decision 字段"""
        state: SupervisorState = {
            "messages": [],
            "times": 1,
            "routing_decision": "product",
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
        }
        assert state["routing_decision"] == "product"

    def test_can_construct_with_plan(self):
        """可构造 plan 字段"""
        state: SupervisorState = {
            "messages": [],
            "times": 1,
            "routing_decision": "mixed",
            "plan": ["order", "product"],
            "worker_results": {},
            "current_phase": "routing",
        }
        assert state["plan"] == ["order", "product"]

    def test_can_construct_with_worker_results(self):
        """可构造 worker_results 字段"""
        state: SupervisorState = {
            "messages": [],
            "times": 2,
            "routing_decision": "order",
            "plan": None,
            "worker_results": {"order": {"response": "已查询", "error": None}},
            "current_phase": "synthesizing",
        }
        assert state["worker_results"]["order"]["response"] == "已查询"

    def test_can_construct_with_messages(self):
        """可构造 messages 字段"""
        from langchain_core.messages import HumanMessage

        state: SupervisorState = {
            "messages": [HumanMessage(content="你好")],
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
        }
        assert len(state["messages"]) == 1
        assert state["messages"][0].content == "你好"

    def test_can_mutate_messages_list(self):
        """messages 列表可变"""
        from langchain_core.messages import AIMessage, HumanMessage

        state: SupervisorState = {
            "messages": [HumanMessage(content="你好")],
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
        }
        state["messages"].append(AIMessage(content="您好！"))
        assert len(state["messages"]) == 2
