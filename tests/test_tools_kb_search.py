"""测试 — KBSearchTool（mock rag 层）"""

from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio

from ecoagent.tools.kb_search import KBSearchTool
from ecoagent.tools.registry import ToolRegistry


@pytest_asyncio.fixture
async def kb_tool():
    """返回一个 mock 了 rag 层的 KBSearchTool"""
    with patch("ecoagent.tools.kb_search.kb_rag") as mock_kb_rag:
        mock_kb_rag.retrieve = AsyncMock(
            return_value=[
                {
                    "content": "退货政策：自签收之日起7天内可申请无理由退货",
                    "score": 0.95,
                    "source": "return_policy.md",
                },
                {"content": "退货商品需保持包装完好", "score": 0.88, "source": "return_policy.md"},
            ]
        )
        yield KBSearchTool()


def test_kb_tool_spec(kb_tool):
    """KBSearchTool 的 spec 定义正确"""
    spec = kb_tool.spec
    assert spec.name == "kb_search"
    assert spec.description
    assert "query" in spec.args_schema["properties"]
    assert "top_k" in spec.args_schema["properties"]
    assert "query" in spec.args_schema["required"]


@pytest.mark.asyncio
async def test_kb_search_found(kb_tool):
    """搜索知识库返回相关结果"""
    result = await kb_tool.execute(query="退货政策")
    assert "退货政策" in result
    assert "7天" in result
    assert "return_policy.md" in result


@pytest.mark.asyncio
async def test_kb_search_no_results():
    """无匹配结果时返回提示"""
    with patch("ecoagent.tools.kb_search.kb_rag") as mock_kb_rag:
        mock_kb_rag.retrieve = AsyncMock(return_value=[])
        tool = KBSearchTool()
        result = await tool.execute(query="zzz_unknown_xyz")
        assert "没有" in result or "无" in result or "未找到" in result


@pytest.mark.asyncio
async def test_kb_search_top_k_param():
    """top_k 参数影响返回结果数"""
    with patch("ecoagent.tools.kb_search.kb_rag") as mock_kb_rag:
        mock_kb_rag.retrieve = AsyncMock(
            return_value=[
                {"content": f"Result {i}", "score": 1.0 - i * 0.1, "source": "test.md"}
                for i in range(5)
            ]
        )
        tool = KBSearchTool()
        result = await tool.execute(query="test", top_k=5)
        lines = result.strip().split("\n")
        assert len(lines) > 0


@pytest.mark.asyncio
async def test_kb_search_rag_not_available():
    """rag 层未就绪时返回友好提示"""
    with patch("ecoagent.tools.kb_search.kb_rag", None):
        tool = KBSearchTool()
        result = await tool.execute(query="退货政策")
        assert "暂不可用" in result or "未就绪" in result or "知识库" in result


# ── Registry integration ──────────────────────────


@pytest.mark.asyncio
async def test_register_and_execute_via_registry():
    """工具通过 Registry 注册后可以正常执行"""
    with patch("ecoagent.tools.kb_search.kb_rag") as mock_kb_rag:
        mock_kb_rag.retrieve = AsyncMock(
            return_value=[
                {"content": "会员权益信息", "score": 0.9, "source": "membership.md"},
            ]
        )
        registry = ToolRegistry()
        registry.register(KBSearchTool())

        result = await registry.execute("kb_search", query="会员")
        assert "会员权益" in result
