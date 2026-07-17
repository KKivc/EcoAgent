"""Markdown 解析器 — 基于 Python markdown 库"""

import os
import re

from markdown import markdown as md_to_html

from ecoagent.rag.parser.base import BaseParser, ParseResult


class MarkdownParser(BaseParser):
    """解析 .md 文件，提取文本内容与表格"""

    def parse(self, file_path: str) -> ParseResult:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        with open(file_path, encoding="utf-8") as f:
            raw = f.read()

        tables = _extract_tables(raw)
        content = self._extract_content(raw, tables)

        source = os.path.basename(file_path)
        return ParseResult(
            content=content,
            tables=tables,
            images=[],
            metadata={"source": source},
        )

    @staticmethod
    def _extract_content(raw: str, tables: list[dict]) -> str:
        """提取纯文本内容：将 markdown 转为 HTML 后去标签"""
        html = md_to_html(raw, extensions=["extra"])
        # 去 HTML 标签
        text = re.sub(r"<[^>]+>", "", html)
        # 解码 HTML 实体
        text = (
            text.replace("&amp;", "&")
            .replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace("&quot;", '"')
            .replace("&#39;", "'")
        )
        # 合并多余空行
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = text.strip()
        return text


def _extract_tables(raw: str) -> list[dict]:
    """从原始 markdown 中提取表格结构

    返回: [{headers: [str, ...], rows: [[str, ...], ...]}, ...]
    """
    tables: list[dict] = []
    lines = raw.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        # 检测表格起始行：以 | 开头且包含至少一个 |
        if line.startswith("|") and line.count("|") >= 3:
            table_data = _parse_table(lines, i)
            if table_data is not None:
                tables.append(table_data)
                # 跳过已解析的行（表头 + 分隔行 + 数据行）
                i += table_data["_line_count"]
                continue
        i += 1

    # 移除内部辅助字段
    for t in tables:
        t.pop("_line_count", None)
    return tables


def _parse_table(lines: list[str], start: int) -> dict | None:
    """从指定行开始解析一个 markdown 表格"""
    header_line = lines[start].strip()
    headers = _split_table_row(header_line)
    if len(headers) < 2:
        return None

    # 跳过分隔行 (|---|---|)
    if start + 1 >= len(lines):
        return None
    sep_line = lines[start + 1].strip()
    if not sep_line.startswith("|"):
        return None
    sep_cells = _split_table_row(sep_line)
    if not all(re.match(r"^[\s\-\:]+$", c) for c in sep_cells if c.strip()):
        return None

    # 解析数据行
    rows: list[list[str]] = []
    row_idx = start + 2
    while row_idx < len(lines):
        row_line = lines[row_idx].strip()
        if not row_line.startswith("|"):
            break
        cells = _split_table_row(row_line)
        if len(cells) != len(headers):
            break
        rows.append([c.strip() for c in cells])
        row_idx += 1

    return {
        "headers": [h.strip() for h in headers],
        "rows": rows,
        "_line_count": row_idx - start,
    }


def _split_table_row(line: str) -> list[str]:
    """按 | 分割表格行，忽略首尾空cell"""
    cells = line.split("|")
    # 去掉首尾空（第一和最后一个 | 前/后的空串）
    if cells and cells[0] == "":
        cells = cells[1:]
    if cells and cells[-1] == "":
        cells = cells[:-1]
    return cells
