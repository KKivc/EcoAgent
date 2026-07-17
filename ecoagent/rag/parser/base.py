"""Parser 核心抽象 — ParseResult / BaseParser"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ParseResult:
    """文档解析结果"""

    content: str = ""
    tables: list[dict] = field(default_factory=list)
    images: list[dict] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


class BaseParser(ABC):
    """所有解析器的基类"""

    @abstractmethod
    def parse(self, file_path: str) -> ParseResult:
        """解析文档，返回结构化结果"""
        ...
