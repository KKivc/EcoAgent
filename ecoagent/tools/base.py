"""Tool 抽象基类与 ToolSpec"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class ToolSpec:
    """工具的定义规范"""

    name: str
    description: str
    args_schema: dict  # JSON Schema


class BaseTool(ABC):
    """所有工具的基类"""

    @property
    @abstractmethod
    def spec(self) -> ToolSpec:
        """返回工具定义"""
        ...

    @abstractmethod
    async def execute(self, **kwargs) -> str:
        """执行工具，返回结构化文本结果"""
        ...

    def to_openai_tool(self) -> dict:
        """转换为 OpenAI function calling 格式"""
        return {
            "type": "function",
            "function": {
                "name": self.spec.name,
                "description": self.spec.description,
                "parameters": self.spec.args_schema,
            },
        }
