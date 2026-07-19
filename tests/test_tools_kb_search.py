"""测试 — KBSearchTool（mock KBRAG 层）"""

from unittest.mock import MagicMock, patch

import pytest
import pytest_asyncio

from ecoagent.tools.kb_search import KBSearchTool
from ecoagent.tools.registry import ToolRegistry


_SAMPLE_RESULT = (
    "检索到 2 条相关结果：\n\n"
    "[1] return_policy.md (匹配度: 0.95)\n"
    "    退货政策：自签收之日起7天内可申请无理由退货\n\n"
    "[2] return_policy.md (匹配度: 0.88)\n"
    "    退货商品需保持包装完好\n"
)


@pytest_asyncio.fixture
async def kb_tool():
    """返回一个 mock 了 KBRAG 层的 KBSearchTool"""
    with patch("ecoagent.tools.kb_search.KBRAG") as mock_kbrg_cls:
        mock_instance = MagicMock()
        mock_instance.retrieve.return_value = _SAMPLE_RESULT
        mock_kbrg_cls.from_config.return_value = mock_instance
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
    with patch("ecoagent.tools.kb_search.KBRAG") as mock_kbrg_cls:
        mock_instance = MagicMock()
        mock_instance.retrieve.return_value = "未检索到相关结果。"
        mock_kbrg_cls.from_config.return_value = mock_instance
        tool = KBSearchTool()
        result = await tool.execute(query="zzz_unknown_xyz")
        assert "未检索到相关结果" in result


@pytest.mark.asyncio
async def test_kb_search_top_k_param():
    """top_k 参数正确传递到 KBRAG.retrieve"""
    with patch("ecoagent.tools.kb_search.KBRAG") as mock_kbrg_cls:
        mock_instance = MagicMock()
        mock_instance.retrieve.return_value = "检索到 5 条相关结果：\n\n..."
        mock_kbrg_cls.from_config.return_value = mock_instance
        tool = KBSearchTool()
        result = await tool.execute(query="test", top_k=5)
        mock_instance.retrieve.assert_called_once_with("test", top_k=5)
        assert isinstance(result, str)


@pytest.mark.asyncio
async def test_kb_search_rag_not_available():
    """KBRAG 初始化失败时返回友好提示"""
    with patch("ecoagent.tools.kb_search.KBRAG.from_config") as mock_from_config:
        mock_from_config.side_effect = Exception("API key not set")
        tool = KBSearchTool()
        result = await tool.execute(query="退货政策")
        assert "暂不可用" in result or "未就绪" in result or "知识库" in result


# ── Registry integration ──────────────────────────


@pytest.mark.asyncio
async def test_register_and_execute_via_registry():
    """工具通过 Registry 注册后可以正常执行"""
    with patch("ecoagent.tools.kb_search.KBRAG") as mock_kbrg_cls:
        mock_instance = MagicMock()
        mock_instance.retrieve.return_value = (
            "检索到 1 条相关结果：\n\n"
            "[1] membership.md (匹配度: 0.90)\n"
            "    会员权益信息\n"
        )
        mock_kbrg_cls.from_config.return_value = mock_instance
        registry = ToolRegistry()
        registry.register(KBSearchTool())
        result = await registry.execute("kb_search", query="会员")
        assert "会员权益" in result
