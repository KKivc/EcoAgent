"""Parser 包 — 根据文件扩展名创建对应解析器"""

from ecoagent.rag.parser.base import BaseParser, ParseResult
from ecoagent.rag.parser.converter import DocumentConverter

_PARSER_MAP: dict[str, type[BaseParser]] = {}


def _ensure_parsers() -> None:
    """延迟加载 parser 类"""
    if _PARSER_MAP:
        return

    _PARSER_MAP.update(
        {
            ".md": DocumentConverter,
            ".pdf": DocumentConverter,
            ".docx": DocumentConverter,
            ".doc": DocumentConverter,
        }
    )


def create_parser(filename: str) -> BaseParser:
    """根据文件扩展名创建对应 parser

    .md  → MarkdownParser
    .pdf → PDFParser
    .docx / .doc → DocxParser
    """
    _ensure_parsers()

    ext = _get_extension(filename)
    parser_cls = _PARSER_MAP.get(ext)
    if parser_cls is None:
        msg = f"Unsupported file extension: {ext} (filename: {filename})"
        raise ValueError(msg)
    return parser_cls()


def _get_extension(filename: str) -> str:
    """提取文件扩展名，统一小写"""
    idx = filename.rfind(".")
    if idx == -1:
        return ""
    return filename[idx:].lower()


__all__ = [
    "BaseParser",
    "ParseResult",
    "DocumentConverter",
    "create_parser",
]
