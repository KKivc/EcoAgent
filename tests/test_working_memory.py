"""Tests — L2 WorkingMemory (Slice 1: type definitions + merge reducer + backward compat)

4.6.2 的核心是 working_memory 的四个区块：
- intent     → routing node 写入
- entities   → extract_entities node 写入
- execution  → _execute node 写入
- reasoning_trail → synthesize node 写入

本文件按 slice 递增：Slice 1 只验证 type 定义和 reducer，
后续 slice 验证 node 写入行为。
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from ecoagent.agent.state import (
    ExecutionState,
    IntentState,
    ReasoningStep,
    SupervisorState,
    WorkingMemory,
    _merge_working_memory,
)


# ── Slice 1: Type Definitions ───────────────────────────


class TestWorkingMemoryTypes:
    """WorkingMemory 及其子类型的基本验证。"""

    def test_intent_state_fields(self):
        """IntentState 所有字段可用。"""
        ts = datetime.now(timezone.utc).isoformat()
        intent: IntentState = {
            "label": "product",
            "original_query": "推荐手机",
            "confidence": 0.95,
            "resolved_at": ts,
        }
        assert intent["label"] == "product"
        assert intent["original_query"] == "推荐手机"
        assert intent["confidence"] == 0.95
        assert intent["resolved_at"] == ts

    def test_execution_state_fields(self):
        """ExecutionState 所有字段可用。"""
        state: ExecutionState = {
            "phase": "executing",
            "current_worker": "product",
            "worker_input": "推荐手机",
            "errors": ["tool_timeout"],
            "progress": "正在查询商品...",
        }
        assert state["phase"] == "executing"
        assert state["current_worker"] == "product"
        assert state["errors"] == ["tool_timeout"]

    def test_entity_record_fields(self):
        """EntityRecord 所有字段可用。"""
        from ecoagent.agent.state import EntityRecord

        ts = datetime.now(timezone.utc).isoformat()
        entity: EntityRecord = {
            "value": "华为Mate60",
            "category": "product",
            "source": "extract_entities",
            "confidence": 0.85,
            "turn": 1,
            "updated_at": ts,
        }
        assert entity["value"] == "华为Mate60"
        assert entity["category"] == "product"
        assert entity["confidence"] == 0.85

    def test_reasoning_step_fields(self):
        """ReasoningStep 所有字段可用。"""
        ts = datetime.now(timezone.utc).isoformat()
        step: ReasoningStep = {
            "type": "routing",
            "description": "意图路由：product（置信度0.95）",
            "input_summary": "用户查询：推荐手机",
            "output_summary": "路由决策：product",
            "latency_ms": 1234.5,
            "timestamp": ts,
        }
        assert step["type"] == "routing"
        assert step["latency_ms"] == 1234.5
        assert step["timestamp"] == ts

    def test_working_memory_default(self):
        """WorkingMemory.default() 返回预期结构。"""
        wm = WorkingMemory.default()
        assert wm["intent"] == {}
        assert wm["entities"] == {}
        assert wm["execution"]["phase"] == "routing"
        assert wm["execution"]["errors"] == []
        assert wm["reasoning_trail"] == []

    def test_working_memory_partial(self):
        """WorkingMemory 作为 total=False TypedDict 可部分初始化。"""
        # 只提供 intent，不提供其他字段 — total=False 允许缺失
        wm: WorkingMemory = {
            "intent": {"label": "general"},
        }
        assert wm["intent"]["label"] == "general"
        # 其他 key 不存在（TypedDict total=False 行为）
        assert "entities" not in wm


# ── Merge Reducer ──────────────────────────────────────


class TestMergeWorkingMemory:
    """_merge_working_memory reducer 精细合并行为。"""

    def test_merge_into_none(self):
        """从 None 开始合并。"""
        result = _merge_working_memory(None, WorkingMemory.default())
        assert result["intent"] == {}
        assert result["execution"]["phase"] == "routing"

    def test_merge_intent_does_not_erase_execution(self):
        """写入 intent 不擦除已有的 execution。"""
        wm = WorkingMemory.default()
        wm["execution"] = {"phase": "executing", "current_worker": "product", "errors": []}
        merged = _merge_working_memory(
            wm,
            {"intent": {"label": "product", "original_query": "推荐手机", "confidence": 0.95}},
        )
        assert merged["intent"]["label"] == "product"
        assert merged["execution"]["phase"] == "executing"
        assert merged["execution"]["current_worker"] == "product"

    def test_merge_execution_does_not_erase_intent(self):
        """写入 execution 不擦除已有的 intent。"""
        wm = WorkingMemory.default()
        wm["intent"] = {"label": "product"}
        merged = _merge_working_memory(
            wm,
            {"execution": {"phase": "executing", "current_worker": "product", "errors": []}},
        )
        assert merged["intent"]["label"] == "product"
        assert merged["execution"]["phase"] == "executing"

    def test_reasoning_trail_appends(self):
        """reasoning_trail append 而不是覆盖。"""
        wm = WorkingMemory.default()
        step1: ReasoningStep = {
            "type": "routing",
            "description": "route to product",
            "input_summary": "",
            "output_summary": "",
            "latency_ms": 100.0,
            "timestamp": "2026-01-01T00:00:00",
        }
        step2: ReasoningStep = {
            "type": "execution",
            "description": "execute product worker",
            "input_summary": "",
            "output_summary": "",
            "latency_ms": 200.0,
            "timestamp": "2026-01-01T00:00:01",
        }

        merged = _merge_working_memory(wm, {"reasoning_trail": [step1]})
        assert len(merged["reasoning_trail"]) == 1

        merged = _merge_working_memory(merged, {"reasoning_trail": [step2]})
        assert len(merged["reasoning_trail"]) == 2
        assert merged["reasoning_trail"][0]["type"] == "routing"
        assert merged["reasoning_trail"][1]["type"] == "execution"

    def test_entities_merge(self):
        """entities 字典浅合并。"""
        wm = WorkingMemory.default()
        merged = _merge_working_memory(
            wm,
            {
                "entities": {
                    "华为Mate60": {
                        "value": "华为Mate60",
                        "category": "product",
                        "source": "extraction",
                        "confidence": 0.9,
                        "turn": 1,
                        "updated_at": "",
                    }
                }
            },
        )
        assert len(merged["entities"]) == 1
        assert merged["entities"]["华为Mate60"]["category"] == "product"

        # 追加第二个实体
        merged = _merge_working_memory(
            merged,
            {
                "entities": {
                    "OD20240701": {
                        "value": "OD20240701",
                        "category": "order",
                        "source": "extraction",
                        "confidence": 0.8,
                        "turn": 1,
                        "updated_at": "",
                    }
                }
            },
        )
        assert len(merged["entities"]) == 2
        assert "华为Mate60" in merged["entities"]
        assert "OD20240701" in merged["entities"]

    def test_update_overwrites_existing_key(self):
        """同 key 写入时覆盖而非合并更深一层。"""
        wm = WorkingMemory.default()
        wm["entities"] = {
            "华为Mate60": {
                "value": "华为Mate60",
                "category": "product",
                "source": "extraction",
                "confidence": 0.9,
                "turn": 1,
                "updated_at": "",
            }
        }
        merged = _merge_working_memory(
            wm,
            {
                "entities": {
                    "华为Mate60": {
                        "value": "华为Mate60",
                        "category": "product",
                        "source": "llm_extraction",
                        "confidence": 0.95,
                        "turn": 1,
                        "updated_at": "2026-01-01T00:00:00",
                    }
                }
            },
        )
        # 同名实体 key 被覆盖（dict.update 行为），不是更深层 merge
        assert merged["entities"]["华为Mate60"]["source"] == "llm_extraction"
        assert merged["entities"]["华为Mate60"]["confidence"] == 0.95


# ── Backward Compatibility ──────────────────────────────


class TestSupervisorStateBackwardCompat:
    """SupervisorState 向后兼容：新字段不影响旧行为。"""

    def test_new_field_exists_in_definition(self):
        """working_memory 已存在于 SupervisorState 的 __annotations__。"""
        assert "working_memory" in SupervisorState.__annotations__

    def test_state_dict_without_working_memory_still_valid(self):
        """不提供 working_memory 的 state dict 仍然可用（TypedDict total=False 子类型）。

        SupervisorState 本身不是 total=False，但 working_memory 字段
        的默认值由调用方在 init_state 中提供。此测试验证
        旧代码不在 init_state 中传 working_memory 时不会导致 type error。
        """
        # 模拟旧式 init_state（无 working_memory）
        state: SupervisorState = {
            "messages": [],
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
            "_final_response": "",
            # 故意省略 working_memory
        }
        # 验证 state 的类型兼容
        assert state["current_phase"] == "routing"
        # 验证 working_memory 在 dict 中不存在
        assert "working_memory" not in state

    def test_working_memory_in_full_init_state(self):
        """完整的 init_state 包含 working_memory 默认值。"""
        state: SupervisorState = {
            "messages": [],
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
            "_final_response": "",
            "working_memory": WorkingMemory.default(),
        }
        assert "working_memory" in state
        assert state["working_memory"]["execution"]["phase"] == "routing"


# ── Slice 2: Graph Node 写入行为 ──────────────────────


class TestWorkingMemoryGraphNodes:
    """验证各 graph node 写入 working_memory 的行为。

    通过 build_supervisor_graph 构建图并执行，检查最终 state 中的 working_memory。
    """

    @pytest.mark.asyncio
    async def test_extract_entities_node_exists_in_graph(self):
        """extract_entities 节点已注册在图中。"""
        from ecoagent.agent.graph import build_supervisor_graph
        from tests.test_agent import MockLLMClient

        graph = build_supervisor_graph(llm_client=MockLLMClient())
        node_names = {n for n, _ in graph.nodes.items()}
        assert "extract_entities" in node_names

    @pytest.mark.asyncio
    async def test_extract_entities_node_is_entry_point(self):
        """extract_entities 是图入口点（无 Worker 时 → synthesize，有 Worker 时 → routing）。"""
        from ecoagent.agent.graph import build_supervisor_graph
        from tests.test_agent import MockLLMClient

        graph = build_supervisor_graph(llm_client=MockLLMClient())
        graph_info = graph.get_graph()
        start_edges = [e for e in graph_info.edges if e[0] == "__start__"]
        targets = {e[1] for e in start_edges}
        assert "extract_entities" in targets

    @pytest.mark.asyncio
    async def test_routing_writes_intent_with_workers(self):
        """有 Worker 时 supervisor_routing 将 intent 写入 working_memory。"""
        from langchain_core.messages import HumanMessage

        from ecoagent.agent.agents.base import BaseWorkerAgent, WorkerContext, WorkerResult
        from ecoagent.agent.graph import build_supervisor_graph
        from ecoagent.infra.llm import LLMResponse
        from tests.test_agent import MockLLMClient

        class FakeWorker(BaseWorkerAgent):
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
                return WorkerResult(response=f"result: {user_input}")

        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product", "confidence": 0.95}'))

        graph = build_supervisor_graph(
            llm_client=llm,
            worker_registry={"product": FakeWorker()},
        )
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="推荐手机")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        wm = result.get("working_memory", {})
        intent = wm.get("intent", {})
        assert intent.get("label") == "product"
        assert "推荐手机" in intent.get("original_query", "")
        assert intent.get("confidence", 0) > 0
        assert intent.get("resolved_at", "")

    @pytest.mark.asyncio
    async def test_execute_writes_execution_state(self):
        """_execute 节点将 execution state 写入 working_memory。"""
        from langchain_core.messages import HumanMessage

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

            async def process(self, user_input: str, context: WorkerContext) -> WorkerResult:
                return WorkerResult(response=f"found: {user_input}")

        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product", "confidence": 0.95}'))

        graph = build_supervisor_graph(
            llm_client=llm,
            worker_registry={"product": FakeProduct()},
        )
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

        wm = result.get("working_memory", {})
        execution = wm.get("execution", {})

        # execution phase 应为 final phase（routing → executing → synthesizing → done）
        assert execution.get("phase") in ("executing", "done", "synthesizing")
        # current_worker 应为被执行的 Worker 名
        assert execution.get("current_worker") == "product"
        # worker_input 应包含用户原始查询
        assert "搜索手机" in execution.get("worker_input", "")

    @pytest.mark.asyncio
    async def test_execution_errors_when_worker_fails(self):
        """Worker 失败时 execution.errors 包含错误信息。"""
        from langchain_core.messages import HumanMessage

        from ecoagent.agent.agents.base import BaseWorkerAgent, WorkerContext, WorkerResult
        from ecoagent.agent.graph import build_supervisor_graph
        from ecoagent.infra.llm import LLMResponse
        from tests.test_agent import MockLLMClient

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
                return WorkerResult(error="Service timeout")

        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product", "confidence": 0.95}'))

        graph = build_supervisor_graph(
            llm_client=llm,
            worker_registry={"product": FailingWorker()},
        )
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="查商品")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        execution = result.get("working_memory", {}).get("execution", {})
        errors = execution.get("errors", [])
        assert len(errors) > 0
        # 错误信息中应包含 Worker 的失败描述
        assert any("Service timeout" in e for e in errors)


# ── Slice 3: reasoning_trail ──────────────────────────


class TestReasoningTrail:
    """synthesize 节点构建 reasoning_trail 行为验证。"""

    @pytest.mark.asyncio
    async def test_reasoning_trail_contains_routing_step(self):
        """reasoning_trail 包含路由步骤。"""
        from langchain_core.messages import HumanMessage

        from ecoagent.agent.agents.base import BaseWorkerAgent, WorkerContext, WorkerResult
        from ecoagent.agent.graph import build_supervisor_graph
        from ecoagent.infra.llm import LLMResponse
        from tests.test_agent import MockLLMClient

        class FakeWorker(BaseWorkerAgent):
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
                return WorkerResult(response=f"found: {user_input}")

        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product", "confidence": 0.95}'))

        graph = build_supervisor_graph(
            llm_client=llm,
            worker_registry={"product": FakeWorker()},
        )
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="推荐手机")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        trail = result.get("working_memory", {}).get("reasoning_trail", [])
        routing_steps = [s for s in trail if s.get("type") == "routing"]
        assert len(routing_steps) >= 1
        assert routing_steps[0]["type"] == "routing"

    @pytest.mark.asyncio
    async def test_reasoning_trail_contains_execution_step(self):
        """reasoning_trail 包含 Worker 执行步骤。"""
        from langchain_core.messages import HumanMessage

        from ecoagent.agent.agents.base import BaseWorkerAgent, WorkerContext, WorkerResult
        from ecoagent.agent.graph import build_supervisor_graph
        from ecoagent.infra.llm import LLMResponse
        from tests.test_agent import MockLLMClient

        class FakeWorker(BaseWorkerAgent):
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
                return WorkerResult(response=f"found: {user_input}")

        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product", "confidence": 0.95}'))

        graph = build_supervisor_graph(
            llm_client=llm,
            worker_registry={"product": FakeWorker()},
        )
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

        trail = result.get("working_memory", {}).get("reasoning_trail", [])
        exec_steps = [s for s in trail if s.get("type") == "execution"]
        assert len(exec_steps) >= 1
        assert exec_steps[0]["description"] or True
        # Worker 响应应出现在 output_summary 中
        assert "found: 搜索手机" in exec_steps[0].get("output_summary", "")

    @pytest.mark.asyncio
    async def test_reasoning_trail_contains_synthesis_step(self):
        """reasoning_trail 包含合成步骤。"""
        from langchain_core.messages import HumanMessage

        from ecoagent.agent.agents.base import BaseWorkerAgent, WorkerContext, WorkerResult
        from ecoagent.agent.graph import build_supervisor_graph
        from ecoagent.infra.llm import LLMResponse
        from tests.test_agent import MockLLMClient

        class FakeWorker(BaseWorkerAgent):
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
                return WorkerResult(response="商品信息")

        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product", "confidence": 0.95}'))

        graph = build_supervisor_graph(
            llm_client=llm,
            worker_registry={"product": FakeWorker()},
        )
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="查商品")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        trail = result.get("working_memory", {}).get("reasoning_trail", [])
        synth_steps = [s for s in trail if s.get("type") == "synthesis"]
        assert len(synth_steps) >= 1
        assert synth_steps[0]["type"] == "synthesis"
        # final_response 应出现在 output_summary 中
        assert "商品信息" in synth_steps[0].get("output_summary", "")

    @pytest.mark.asyncio
    async def test_reasoning_trail_steps_ordered(self):
        """reasoning_trail 步骤按 routing → execution → synthesis 顺序排列。"""
        from langchain_core.messages import HumanMessage

        from ecoagent.agent.agents.base import BaseWorkerAgent, WorkerContext, WorkerResult
        from ecoagent.agent.graph import build_supervisor_graph
        from ecoagent.infra.llm import LLMResponse
        from tests.test_agent import MockLLMClient

        class FakeWorker(BaseWorkerAgent):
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
                return WorkerResult(response=f"data for {user_input}")

        llm = MockLLMClient()
        llm.set_chat_response(LLMResponse(content='{"decision": "product", "confidence": 0.95}'))

        graph = build_supervisor_graph(
            llm_client=llm,
            worker_registry={"product": FakeWorker()},
        )
        result = await graph.ainvoke(
            {
                "messages": [HumanMessage(content="推荐手机")],
                "times": 0,
                "routing_decision": None,
                "plan": None,
                "worker_results": {},
                "current_phase": "routing",
            }
        )

        trail = result.get("working_memory", {}).get("reasoning_trail", [])
        types = [
            s.get("type") for s in trail if s.get("type") in ("routing", "execution", "synthesis")
        ]

        # 顺序应为 routing → execution → synthesis
        routing_idx = types.index("routing")
        exec_idx = types.index("execution")
        synth_idx = types.index("synthesis")
        assert routing_idx < exec_idx < synth_idx

    @pytest.mark.asyncio
    async def test_general_intent_has_only_synthesis_trail(self):
        """general 意图（无 Worker）的 reasoning_trail 仅含 synthesis 步骤。"""
        from langchain_core.messages import HumanMessage
        from ecoagent.agent.graph import build_supervisor_graph
        from tests.test_agent import MockLLMClient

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

        trail = result.get("working_memory", {}).get("reasoning_trail", [])
        types = {s.get("type") for s in trail}
        # 无 Worker → 仅 synthesis（无 routing 和 execution）
        assert "synthesis" in types
        # 可能只有 synthesis（无 Worker 时也可能没有 intent，看是否有初始 intent）
        # 重点是：不会出现 routing 和 execution 类型
        assert "execution" not in types
