"""Unified document converter — delegates to MarkItDown for all formats"""

import hashlib
import os

from markitdown import MarkItDown

from ecoagent.rag.parser.base import BaseParser, ParseResult
from ecoagent.rag.parser._table_utils import _extract_tables

IMAGE_CACHE_DIR = "data/images"


class DocumentConverter(BaseParser):
    """Unified parser backed by MarkItDown.

    Supports .md, .pdf, .docx / .doc via a single MarkItDown conversion
    call, then extracts tables from the resulting Markdown using the
    existing _extract_tables / _parse_table / _split_table_row helpers.
    """

    # Allow tests to override per-instance
    image_cache_dir: str = IMAGE_CACHE_DIR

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
        images = self._extract_images(file_path, ext, self.image_cache_dir)
        metadata = self._build_metadata(file_path, ext, source)

        # Append image markers for downstream VLM description injection
        for img in images:
            marker = f"[image_{img['sha256'][:8]}]"
            markdown += f"\n\n{marker}"

        return ParseResult(
            content=markdown,
            tables=tables,
            images=images,
            metadata=metadata,
        )

    @staticmethod
    def _extract_images(
        file_path: str, ext: str, cache_dir: str = IMAGE_CACHE_DIR
    ) -> list[dict]:
        """Extract embedded images from PDF and save as PNG files.

        Each image saved to ``{cache_dir}/{sha256}.png`` with content-hash
        dedup (file not re-written if it already exists).

        Returns list of dicts:
            {"description": "", "page": int, "sha256": str, "path": str}

        Non-PDF files return [].

        注意: description 由下游 Chunker + VLM 异步填充 (Task 1.4)。
        """
        if ext != ".pdf":
            return []
        try:
            import pymupdf

            doc = pymupdf.open(file_path)
            images: list[dict] = []
            os.makedirs(cache_dir, exist_ok=True)

            for page_num, page in enumerate(doc, start=1):
                for img in page.get_images(full=True):
                    xref = img[0]
                    pix = pymupdf.Pixmap(doc, xref)
                    # CMYK → RGB for PNG output
                    if pix.n - (pix.alpha or 0) > 3:
                        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                    png_bytes = pix.tobytes("png")

                    sha256 = hashlib.sha256(png_bytes).hexdigest()
                    dest = os.path.join(cache_dir, f"{sha256}.png")

                    # content-hash dedup: skip if already on disk
                    if not os.path.isfile(dest):
                        with open(dest, "wb") as f:
                            f.write(png_bytes)

                    images.append(
                        {
                            "description": "",
                            "page": page_num,
                            "sha256": sha256,
                            "path": dest,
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
