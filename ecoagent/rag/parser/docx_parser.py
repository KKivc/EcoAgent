"""Word 文档解析器 — 基于 python-docx"""

import os

from docx import Document

from ecoagent.rag.parser.base import BaseParser, ParseResult


class DocxParser(BaseParser):
    """解析 .docx 文件，提取段落与表格"""

    def parse(self, file_path: str) -> ParseResult:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        doc = Document(file_path)
        source = os.path.basename(file_path)

        paragraphs: list[str] = []
        tables: list[dict] = []

        # ── 段落 ──
        for para in doc.paragraphs:
            text = para.text.strip()
            if text:
                paragraphs.append(text)

        # ── 表格 ──
        for table in doc.tables:
            rows_data: list[list[str]] = []
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                rows_data.append(cells)

            if not rows_data:
                continue

            headers = rows_data[0]
            data_rows = rows_data[1:]
            tables.append({"headers": headers, "rows": data_rows})

        return ParseResult(
            content="\n\n".join(paragraphs),
            tables=tables,
            images=[],
            metadata={"source": source},
        )
