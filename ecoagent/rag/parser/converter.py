"""Unified document converter — delegates to MarkItDown for all formats"""

import os

from markitdown import MarkItDown

from ecoagent.rag.parser.base import BaseParser, ParseResult
from ecoagent.rag.parser._table_utils import _extract_tables


class DocumentConverter(BaseParser):
    """Unified parser backed by MarkItDown.

    Supports .md, .pdf, .docx / .doc via a single MarkItDown conversion
    call, then extracts tables from the resulting Markdown using the
    existing _extract_tables / _parse_table / _split_table_row helpers.
    """

    def parse(self, file_path: str) -> ParseResult:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        source = os.path.basename(file_path)
        ext = os.path.splitext(file_path)[1].lower()

        result = MarkItDown().convert(file_path)
        markdown = result.markdown

        tables = _extract_tables(markdown)
        # MarkItDown converters (especially mammoth for DOCX) may produce
        # tables with blank headers and all rows as data rows.  Promote the
        # first data row to headers when that happens — in real documents
        # the first row is almost always the header.
        for t in tables:
            if t["rows"] and all(not h.strip() for h in t["headers"]):
                t["headers"] = t["rows"].pop(0)
        images = self._extract_images(file_path, ext)
        metadata = self._build_metadata(file_path, ext, source)

        return ParseResult(
            content=markdown,
            tables=tables,
            images=images,
            metadata=metadata,
        )

    @staticmethod
    def _extract_images(file_path: str, ext: str) -> list[dict]:
        """Extract image placeholders for PDF; other formats return []."""
        if ext != ".pdf":
            return []
        try:
            import pymupdf

            doc = pymupdf.open(file_path)
            image_list = doc[0].get_images() if len(doc) > 0 else []
            images = []
            for img in image_list:
                images.append(
                    {
                        "description": "",  # Qwen-VL 异步填充
                        "page": 0,
                    }
                )
            doc.close()
            return images
        except Exception:
            return []

    @staticmethod
    def _build_metadata(file_path: str, ext: str, source: str) -> dict:
        metadata: dict = {"source": source}
        if ext == ".pdf":
            try:
                import pymupdf

                doc = pymupdf.open(file_path)
                metadata["page_count"] = len(doc)
                doc.close()
            except Exception:
                metadata["page_count"] = 0
        return metadata
