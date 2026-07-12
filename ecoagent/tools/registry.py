"""工具注册表 — ToolRegistry"""

from ecoagent.tools.base import BaseTool, ToolSpec


class ToolRegistry:
    """工具注册表，单例模式"""

    def __init__(self):
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        """注册一个工具。同名工具重复注册会抛 ValueError。"""
        name = tool.spec.name
        if name in self._tools:
            raise ValueError(f"Tool '{name}' already registered")
        self._tools[name] = tool

    def get(self, name: str) -> BaseTool | None:
        """按名称获取已注册的工具，不存在则返回 None。"""
        return self._tools.get(name)

    def list_specs(self) -> list[ToolSpec]:
        """返回所有已注册工具的规格列表。"""
        return [tool.spec for tool in self._tools.values()]

    def list_openai_tools(self) -> list[dict]:
        """返回所有工具的 OpenAI function calling 格式列表。"""
        return [tool.to_openai_tool() for tool in self._tools.values()]

    async def execute(self, name: str, **kwargs) -> str:
        """按名称执行工具，自动处理异常。"""
        tool = self._tools.get(name)
        if tool is None:
            return f"工具 '{name}' 未找到 (not found)"

        try:
            return await tool.execute(**kwargs)
        except Exception as e:
            return f"工具 '{name}' 执行错误: {e}"
