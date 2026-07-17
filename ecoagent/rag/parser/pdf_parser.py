"""PDF 解析器 — 基于 PyMuPDF (fitz)"""

import os

import pymupdf

from ecoagent.rag.parser.base import BaseParser, ParseResult


class PDFParser(BaseParser):
    """解析 .pdf 文件，提取文本、表格与图片"""

    def parse(self, file_path: str) -> ParseResult:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        doc = pymupdf.open(file_path)
        source = os.path.basename(file_path)

        paragraphs: list[str] = []
        tables: list[dict] = []
        images: list[dict] = []

        for page_num, page in enumerate(doc, start=1):
            # ── 文本 ──
            text = page.get_text().strip()
            if text:
                paragraphs.append(f"--- Page {page_num} ---")
                paragraphs.append(text)

            # ── 表格 ──
            found = page.find_tables()
            for table in found:
                extracted = table.extract()
                if not extracted:
                    continue
                headers = [str(c) for c in extracted[0]]
                rows = [[str(c) for c in row] for row in extracted[1:]]
                tables.append({"headers": headers, "rows": rows})

            # ── 图片占位（Qwen-VL 描述由外部调用注入）──
            image_list = page.get_images()
            for img in image_list:
                images.append(
                    {
                        "description": "",  # Qwen-VL 异步填充
                        "page": page_num,
                    }
                )

        page_count = len(doc)
        doc.close()

        return ParseResult(
            content="\n\n".join(paragraphs),
            tables=tables,
            images=images,
            metadata={
                "source": source,
                "page_count": page_count,
            },
        )
