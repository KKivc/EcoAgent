"""测试 — Worker Agents 包结构"""

from __future__ import annotations


class TestAgentsPackage:
    """ecoagent.agent.agents 包可以导入"""

    def test_package_importable(self):
        """包可导入"""
        import ecoagent.agent.agents  # noqa: F401

    def test_package_has_all(self):
        """包有 __all__ 导出列表"""
        from ecoagent.agent.agents import __all__

        assert isinstance(__all__, list)
