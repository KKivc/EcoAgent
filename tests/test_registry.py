"""测试 — ToolRegistry 工具注册表"""

import pytest

from ecoagent.tools.base import BaseTool, ToolSpec
from ecoagent.tools.registry import ToolRegistry


class EchoTool(BaseTool):
    """测试用工具，返回传入的参数文本"""

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="echo",
            description="Echo back the input",
            args_schema={
                "type": "object",
                "properties": {"msg": {"type": "string", "description": "Message to echo"}},
                "required": ["msg"],
            },
        )

    async def execute(self, **kwargs) -> str:
        return kwargs.get("msg", "")


class AddTool(BaseTool):
    """测试用工具，返回两数之和"""

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="add",
            description="Add two numbers",
            args_schema={
                "type": "object",
                "properties": {
                    "a": {"type": "integer"},
                    "b": {"type": "integer"},
                },
                "required": ["a", "b"],
            },
        )

    async def execute(self, **kwargs) -> str:
        return str(kwargs["a"] + kwargs["b"])


@pytest.fixture
def registry():
    r = ToolRegistry()
    r.register(EchoTool())
    r.register(AddTool())
    return r


# ── register ─────────────────────────────────────


def test_register_tool():
    """注册一个工具到注册表"""
    r = ToolRegistry()
    r.register(EchoTool())
    assert r.get("echo") is not None


def test_register_duplicate_name_raises():
    """重复注册同名工具抛 ValueError"""
    r = ToolRegistry()
    r.register(EchoTool())
    with pytest.raises(ValueError, match="already registered"):
        r.register(EchoTool())


# ── get ──────────────────────────────────────────


def test_get_tool_by_name(registry):
    """按名称获取已注册的工具"""
    tool = registry.get("echo")
    assert tool is not None
    assert isinstance(tool, EchoTool)


def test_get_tool_not_found(registry):
    """获取未注册的工具返回 None"""
    tool = registry.get("nonexistent")
    assert tool is None


# ── list_specs ───────────────────────────────────


def test_list_specs(registry):
    """返回所有注册工具的规格"""
    specs = registry.list_specs()
    assert len(specs) == 2
    names = {s.name for s in specs}
    assert names == {"echo", "add"}


def test_list_specs_empty():
    """空注册表返回空列表"""
    r = ToolRegistry()
    assert r.list_specs() == []


# ── list_openai_tools ────────────────────────────


def test_list_openai_tools(registry):
    """返回所有工具的 OpenAI function calling 格式"""
    tools = registry.list_openai_tools()
    assert len(tools) == 2
    for t in tools:
        assert t["type"] == "function"
        assert "name" in t["function"]
        assert "description" in t["function"]
        assert "parameters" in t["function"]


def test_list_openai_tools_empty():
    """空注册表返回空列表"""
    r = ToolRegistry()
    assert r.list_openai_tools() == []


# ── execute ──────────────────────────────────────


@pytest.mark.asyncio
async def test_execute_tool(registry):
    """按名称执行工具"""
    result = await registry.execute("echo", msg="Hello, World!")
    assert result == "Hello, World!"


@pytest.mark.asyncio
async def test_execute_tool_not_found(registry):
    """执行未注册的工具返回错误字符串"""
    result = await registry.execute("nonexistent", x=1)
    assert "未找到" in result or "not found" in result.lower()


@pytest.mark.asyncio
async def test_execute_tool_error_handling(registry):
    """工具执行内部异常时返回错误字符串而非抛异常"""

    class CrashTool(BaseTool):
        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="crash",
                description="Always crashes",
                args_schema={"type": "object", "properties": {}},
            )

        async def execute(self, **kwargs) -> str:
            raise RuntimeError("Something went wrong")

    r = ToolRegistry()
    r.register(CrashTool())
    result = await r.execute("crash")
    assert "错误" in result or "Error" in result or "crash" in result
