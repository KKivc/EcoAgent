"""测试 — BaseTool 抽象基类与 ToolSpec"""

import pytest

from ecoagent.tools.base import BaseTool, ToolSpec


def test_tool_spec_creation():
    """ToolSpec 可正常创建，包含 name/description/args_schema"""
    spec = ToolSpec(
        name="test_tool",
        description="A test tool",
        args_schema={"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]},
    )
    assert spec.name == "test_tool"
    assert spec.description == "A test tool"
    assert spec.args_schema["type"] == "object"


def test_base_tool_cannot_instantiate():
    """BaseTool 是抽象类，不能直接实例化"""
    with pytest.raises(TypeError):
        BaseTool()  # type: ignore[abstract]


def test_concrete_tool_has_spec():
    """具体工具子类必须实现 spec 属性和 execute 方法"""

    class ConcreteTool(BaseTool):
        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="concrete",
                description="A concrete tool",
                args_schema={"type": "object", "properties": {}},
            )

        async def execute(self, **kwargs) -> str:
            return f"executed with {kwargs}"

    tool = ConcreteTool()
    assert tool.spec.name == "concrete"
    assert tool.spec.description == "A concrete tool"


def test_to_openai_tool_format():
    """to_openai_tool() 返回合法的 OpenAI function calling schema"""

    class SimpleTool(BaseTool):
        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="simple_tool",
                description="A simple tool for testing",
                args_schema={
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "Name to greet"},
                    },
                    "required": ["name"],
                },
            )

        async def execute(self, **kwargs) -> str:
            return f"Hello, {kwargs['name']}!"

    tool = SimpleTool()
    result = tool.to_openai_tool()

    assert result["type"] == "function"
    assert result["function"]["name"] == "simple_tool"
    assert result["function"]["description"] == "A simple tool for testing"
    assert result["function"]["parameters"]["type"] == "object"
    assert "name" in result["function"]["parameters"]["properties"]
    assert result["function"]["parameters"]["properties"]["name"]["type"] == "string"


def test_to_openai_tool_no_required():
    """to_openai_tool() 处理无必需参数的情况"""

    class OptionalTool(BaseTool):
        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="optional_tool",
                description="Tool with no required params",
                args_schema={
                    "type": "object",
                    "properties": {
                        "x": {"type": "integer", "description": "Optional param"},
                    },
                    "required": [],
                },
            )

        async def execute(self, **kwargs) -> str:
            return str(kwargs)

    tool = OptionalTool()
    result = tool.to_openai_tool()

    assert "required" in result["function"]["parameters"]
    assert result["function"]["parameters"]["required"] == []


def test_subclass_must_implement_spec():
    """未实现 spec 的子类在实例化时抛 TypeError"""

    class MissingSpec(BaseTool):
        async def execute(self, **kwargs) -> str:
            return "done"

    with pytest.raises(TypeError):
        MissingSpec()


def test_subclass_must_implement_execute():
    """未实现 execute 的子类在实例化时抛 TypeError"""

    class MissingExecute(BaseTool):
        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="no_exec", description="", args_schema={"type": "object", "properties": {}}
            )

    with pytest.raises(TypeError):
        MissingExecute()
