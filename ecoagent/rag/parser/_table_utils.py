"""Table extraction helpers — shared between old parsers and DocumentConverter"""

import re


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
                i += table_data["_line_count"]
                continue
        i += 1
    for t in tables:
        t.pop("_line_count", None)
    return tables


def _parse_table(lines: list[str], start: int) -> dict | None:
    """从指定行开始解析一个 markdown 表格"""
    header_line = lines[start].strip()
    headers = _split_table_row(header_line)
    if len(headers) < 2:
        return None

    if start + 1 >= len(lines):
        return None
    sep_line = lines[start + 1].strip()
    if not sep_line.startswith("|"):
        return None
    sep_cells = _split_table_row(sep_line)
    if not all(re.match(r"^[\s\-\:]+$", c) for c in sep_cells if c.strip()):
        return None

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
    """按 | 分割表格行，忽略首尾空 cell"""
    cells = line.split("|")
    if cells and cells[0] == "":
        cells = cells[1:]
    if cells and cells[-1] == "":
        cells = cells[:-1]
    return cells
