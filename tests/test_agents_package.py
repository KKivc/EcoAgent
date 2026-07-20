"""Tests — Worker Agents 包结构 & Worker Registry"""
from __future__ import annotations

from ecoagent.agent.agents import (
    WORKER_TOOLS,
    BaseWorkerAgent,
    build_worker_registry,
    get_worker_names,
    get_worker_tools,
)
from ecoagent.agent.agents.base import WorkerContext, WorkerResult


class TestAgentsPackage:
    """ecoagent.agent.agents 包可以导入"""

    def test_package_importable(self):
        """包可导入"""
        import ecoagent.agent.agents  # noqa: F401

    def test_package_has_all(self):
        """包有 __all__ 导出列表"""
        from ecoagent.agent.agents import __all__

        assert isinstance(__all__, list)


class TestWorkerTools:
    """WORKER_TOOLS 映射验证。"""

    def test_worker_tools_is_dict(self):
        """WORKER_TOOLS 是 dict。"""
        assert isinstance(WORKER_TOOLS, dict)

    def test_worker_tools_has_expected_keys(self):
        """包含 product / order / policy 三个 Worker。"""
        assert "product" in WORKER_TOOLS
        assert "order" in WORKER_TOOLS
        assert "policy" in WORKER_TOOLS

    def test_worker_tools_values_are_lists(self):
        """每个 Worker 的工具列表是 list[str]。"""
        for name, tools in WORKER_TOOLS.items():
            assert isinstance(tools, list), f"{name} tools should be list"
            for t in tools:
                assert isinstance(t, str), f"{name} tool '{t}' should be str"

    def test_product_tools_include_expected(self):
        """product Worker 包含搜索、详情、会员、知识库工具。"""
        tools = WORKER_TOOLS["product"]
        assert "search_products" in tools
        assert "get_product_detail" in tools
        assert "get_user_membership" in tools
        assert "kb_search" in tools

    def test_order_tools_include_expected(self):
        """order Worker 包含订单状态、列表、取消、物流、知识库工具。"""
        tools = WORKER_TOOLS["order"]
        assert "get_order_status" in tools
        assert "get_user_orders" in tools
        assert "cancel_order" in tools
        assert "logistics_track" in tools
        assert "kb_search" in tools

    def test_policy_tools_include_kb_search(self):
        """policy Worker 仅包含 kb_search。"""
        tools = WORKER_TOOLS["policy"]
        assert "kb_search" in tools
        assert len(tools) == 1


class TestWorkerRegistry:
    """build_worker_registry 与 WorkerRegistry 类型。"""

    def test_empty_registry(self):
        """无参数时返回空注册表。"""
        registry = build_worker_registry()
        assert registry == {}

    def test_registry_with_workers(self):
        """传入 worker 实例后注册表包含它们。"""

        class FakeWorker(BaseWorkerAgent):
            @property
            def name(self) -> str:
                return "fake"
            @property
            def system_prompt(self) -> str:
                return ""
            @property
            def available_tools(self) -> list[str]:
                return []
            async def process(self, user_input: str, context: WorkerContext) -> WorkerResult:
                return WorkerResult(response="ok")

        w = FakeWorker()
        registry = build_worker_registry({"fake": w})
        assert "fake" in registry
        assert registry["fake"] is w


class TestGetWorkerTools:
    """get_worker_tools 查询辅助。"""

    def test_known_worker_returns_tools(self):
        """已知 Worker 返回对应工具列表。"""
        tools = get_worker_tools("product")
        assert "search_products" in tools

    def test_unknown_worker_returns_empty(self):
        """未知 Worker 名称返回空列表。"""
        tools = get_worker_tools("nonexistent")
        assert tools == []


class TestGetWorkerNames:
    """get_worker_names 查询辅助。"""

    def test_empty_registry_returns_empty(self):
        """空注册表返回空列表。"""
        assert get_worker_names({}) == []

    def test_registry_with_entries(self):
        """返回注册表中所有 Worker 的名称。"""
        registry = {"product": "dummy", "order": "dummy"}  # type: ignore
        names = get_worker_names(registry)
        assert "product" in names
        assert "order" in names
        assert len(names) == 2
