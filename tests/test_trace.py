"""测试 — Trace 全链路追踪数据结构"""

import json

from ecoagent.infra.trace import (
    AgentTrace,
    RAGResultRecord,
    ToolCallRecord,
    TraceCollector,
    TraceStep,
)


# ── ToolCallRecord ──────────────────────────────────────────


class TestToolCallRecord:
    def test_create_tool_call_record(self):
        record = ToolCallRecord(
            name="get_weather",
            args={"city": "北京"},
            result='{"temp": 25}',
            latency_ms=150,
        )
        assert record.name == "get_weather"
        assert record.args == {"city": "北京"}
        assert record.result == '{"temp": 25}'
        assert record.latency_ms == 150

    def test_default_values(self):
        record = ToolCallRecord(name="test", args={}, result="ok", latency_ms=0)
        assert record.latency_ms == 0
        assert record.args == {}


# ── RAGResultRecord ────────────────────────────────────────


class TestRAGResultRecord:
    def test_create_rag_result_record(self):
        chunks = [
            {"content": "华为手机保修期1年", "score": 0.95, "source": "policy.md"},
            {"content": "退换货政策说明", "score": 0.88, "source": "policy.md"},
        ]
        record = RAGResultRecord(query="保修政策", chunks=chunks, latency_ms=200)
        assert record.query == "保修政策"
        assert len(record.chunks) == 2
        assert record.chunks[0]["content"] == "华为手机保修期1年"
        assert record.latency_ms == 200

    def test_default_chunks_empty(self):
        record = RAGResultRecord(query="test", chunks=None, latency_ms=0)
        assert record.chunks is None or record.chunks == []


# ── TraceStep ──────────────────────────────────────────────


class TestTraceStep:
    def test_create_trace_step_minimal(self):
        step = TraceStep(
            node_name="Router",
            node_type="router",
            input="用户咨询退货",
            output="意图识别为售后",
        )
        assert step.node_name == "Router"
        assert step.node_type == "router"
        assert step.input == "用户咨询退货"
        assert step.output == "意图识别为售后"
        assert step.tool_calls == []
        assert step.rag_results == []
        assert step.latency_ms == 0
        assert step.token_count == 0
        assert step.model == ""
        assert step.error is None
        assert step.timestamp is not None  # auto-generated

    def test_trace_step_with_tool_calls(self):
        tcs = [ToolCallRecord(name="search", args={"q": "手机"}, result="...", latency_ms=50)]
        step = TraceStep(
            node_name="ProductAgent",
            node_type="agent",
            input="推荐手机",
            output="推荐华为",
            tool_calls=tcs,
            latency_ms=500,
            token_count=120,
            model="gpt-4o-mini",
        )
        assert len(step.tool_calls) == 1
        assert step.tool_calls[0].name == "search"
        assert step.latency_ms == 500
        assert step.token_count == 120
        assert step.model == "gpt-4o-mini"

    def test_trace_step_with_error(self):
        step = TraceStep(
            node_name="OrderAgent",
            node_type="agent",
            input="查询订单",
            output="",
            error="订单号不存在",
        )
        assert step.error == "订单号不存在"

    def test_trace_step_with_rag_results(self):
        chunks = [{"content": "知识片段", "score": 0.9, "source": "kb"}]
        rrs = [RAGResultRecord(query="退货政策", chunks=chunks, latency_ms=100)]
        step = TraceStep(
            node_name="PolicyAgent",
            node_type="agent",
            input="退货政策",
            output="7天无理由",
            rag_results=rrs,
        )
        assert len(step.rag_results) == 1
        assert step.rag_results[0].query == "退货政策"


# ── AgentTrace ─────────────────────────────────────────────


class TestAgentTrace:
    def test_create_agent_trace(self):
        trace = AgentTrace(
            trace_id="abc123def456",
            user_query="华为手机多少钱",
            final_response="华为Mate60售价6999元",
        )
        assert trace.trace_id == "abc123def456"
        assert trace.user_query == "华为手机多少钱"
        assert trace.final_response == "华为Mate60售价6999元"
        assert trace.steps == []
        assert trace.total_latency_ms == 0
        assert trace.total_tokens == 0
        assert trace.agent_type == "multi"
        assert trace.eval_score is None

    def test_agent_trace_with_steps(self):
        s1 = TraceStep(node_name="Router", node_type="router", input="hi", output="product")
        s2 = TraceStep(
            node_name="ProductAgent",
            node_type="agent",
            input="推荐手机",
            output="华为",
            latency_ms=300,
        )
        trace = AgentTrace(
            trace_id="trace_001",
            user_query="推荐手机",
            final_response="推荐华为手机",
            steps=[s1, s2],
            total_latency_ms=300,
            total_tokens=200,
            agent_type="single",
        )
        assert len(trace.steps) == 2
        assert trace.steps[0].node_name == "Router"
        assert trace.total_latency_ms == 300
        assert trace.agent_type == "single"

    def test_agent_trace_literal_type(self):
        trace = AgentTrace(trace_id="t1", user_query="q", final_response="r", agent_type="multi")
        assert trace.agent_type == "multi"

    def test_agent_trace_eval_score(self):
        trace = AgentTrace(
            trace_id="t1",
            user_query="q",
            final_response="r",
            eval_score={"accuracy": 0.95, "completeness": 0.8},
        )
        assert trace.eval_score is not None
        assert trace.eval_score["accuracy"] == 0.95


# ── AgentTrace JSON 序列化 ──────────────────────────────────


class TestAgentTraceSerialization:
    def test_to_dict_matches_fields(self):
        step = TraceStep(node_name="Router", node_type="router", input="in", output="out")
        trace = AgentTrace(trace_id="t1", user_query="q", final_response="r", steps=[step])
        d = trace.to_dict()
        assert d["trace_id"] == "t1"
        assert d["user_query"] == "q"
        assert d["final_response"] == "r"
        assert len(d["steps"]) == 1
        assert d["steps"][0]["node_name"] == "Router"
        # timestamp should stay as string
        assert isinstance(d["steps"][0]["timestamp"], str)

    def test_to_json_roundtrip(self):
        step = TraceStep(
            node_name="ProductAgent",
            node_type="agent",
            input="推荐手机",
            output="华为",
            latency_ms=300,
            token_count=150,
            model="gpt-4o-mini",
        )
        trace = AgentTrace(
            trace_id="trace_001",
            user_query="推荐手机",
            final_response="华为",
            steps=[step],
            total_latency_ms=300,
            total_tokens=150,
        )
        json_str = trace.to_json()
        parsed = json.loads(json_str)
        assert parsed["trace_id"] == "trace_001"
        assert len(parsed["steps"]) == 1
        assert parsed["steps"][0]["node_name"] == "ProductAgent"
        assert parsed["total_latency_ms"] == 300
        assert parsed["total_tokens"] == 150
        # tool_calls 和 rag_results 应该被序列化
        assert parsed["steps"][0]["tool_calls"] == []
        assert parsed["steps"][0]["rag_results"] == []


# ── TraceCollector ─────────────────────────────────────────


class TestTraceCollector:
    def test_create_collector(self):
        collector = TraceCollector(
            trace_id="tc_001",
            user_query="查一下我的订单",
            agent_type="multi",
        )
        assert collector._trace.trace_id == "tc_001"
        assert collector._trace.user_query == "查一下我的订单"
        assert collector._trace.agent_type == "multi"

    def test_add_step(self):
        collector = TraceCollector(trace_id="tc_001", user_query="查订单")
        step = TraceStep(node_name="Router", node_type="router", input="查订单", output="order")
        collector.add_step(step)
        assert len(collector._trace.steps) == 1
        assert collector._trace.steps[0].node_name == "Router"

    def test_add_multiple_steps(self):
        collector = TraceCollector(trace_id="tc_001", user_query="hi")
        collector.add_step(
            TraceStep(node_name="Router", node_type="router", input="hi", output="product")
        )
        collector.add_step(
            TraceStep(
                node_name="ProductAgent",
                node_type="agent",
                input="推荐手机",
                output="华为",
                latency_ms=300,
            )
        )
        assert len(collector._trace.steps) == 2
        assert collector._trace.steps[1].latency_ms == 300

    def test_finalize_sets_response_and_totals(self):
        collector = TraceCollector(trace_id="tc_001", user_query="推荐手机")
        collector.add_step(
            TraceStep(
                node_name="Router",
                node_type="router",
                input="推荐手机",
                output="product",
                latency_ms=50,
                token_count=30,
            )
        )
        collector.add_step(
            TraceStep(
                node_name="ProductAgent",
                node_type="agent",
                input="推荐手机",
                output="推荐华为Mate60",
                latency_ms=800,
                token_count=200,
            )
        )

        trace = collector.finalize(response="推荐华为Mate60")
        assert trace.final_response == "推荐华为Mate60"
        assert trace.total_latency_ms == 850  # 50 + 800
        assert trace.total_tokens == 230  # 30 + 200
        assert isinstance(trace, AgentTrace)

    def test_finalize_empty_steps(self):
        collector = TraceCollector(trace_id="tc_001", user_query="测试")
        trace = collector.finalize(response="无步骤")
        assert trace.final_response == "无步骤"
        assert trace.total_latency_ms == 0
        assert trace.total_tokens == 0

    def test_to_dict_includes_all_fields(self):
        collector = TraceCollector(trace_id="tc_001", user_query="查询订单")
        collector.add_step(
            TraceStep(
                node_name="Router",
                node_type="router",
                input="查询订单",
                output="order",
                latency_ms=30,
                token_count=15,
            )
        )
        collector.finalize(response="您的最新订单状态是已发货")
        d = collector.to_dict()
        assert d["trace_id"] == "tc_001"
        assert d["user_query"] == "查询订单"
        assert d["final_response"] == "您的最新订单状态是已发货"
        assert d["total_latency_ms"] == 30
        assert d["total_tokens"] == 15
        assert len(d["steps"]) == 1
        assert d["steps"][0]["node_name"] == "Router"

    def test_to_json_valid(self):
        collector = TraceCollector(trace_id="tc_001", user_query="测试")
        collector.add_step(
            TraceStep(node_name="Router", node_type="router", input="测试", output="done")
        )
        collector.finalize(response="完成")
        json_str = collector.to_json()
        parsed = json.loads(json_str)
        assert parsed["trace_id"] == "tc_001"
        assert parsed["final_response"] == "完成"


# ── Trace ID 生成 ────────────────────────────────────────


class TestTraceIDGeneration:
    def test_default_trace_id_length(self):
        """默认 trace_id 应为 12 字符（uuid4().hex[:12]）"""
        collector = TraceCollector(user_query="测试")
        assert len(collector._trace.trace_id) == 12

    def test_custom_trace_id(self):
        collector = TraceCollector(trace_id="custom_id", user_query="测试")
        assert collector._trace.trace_id == "custom_id"

    def test_unique_trace_ids(self):
        c1 = TraceCollector(user_query="a")
        c2 = TraceCollector(user_query="b")
        assert c1._trace.trace_id != c2._trace.trace_id
