"""Tests for Chunker — image description injection (Task 1.4 Slice 3)

Note: full heading-aware chunking will be added in Task 2.1.
This slice focuses on VLM description injection into content.
"""

from __future__ import annotations

import hashlib
import os
import struct

import pytest

from ecoagent.rag.chunker import Chunk, Chunker
from ecoagent.rag.parser.base import ParseResult


def _make_png_bytes() -> bytes:
    """Create a minimal valid 2×2 red PNG in memory and return bytes."""
    width, height = 2, 2
    raw = b""
    for _ in range(height):
        raw += b"\x00"  # filter byte
        for _ in range(width):
            raw += b"\xff\x00\x00"
    # Build valid PNG
    def chunk(chunk_type: bytes, data: bytes) -> bytes:
        c = chunk_type + data
        crc = struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
        return struct.pack(">I", len(data)) + c + crc

    import zlib

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(raw)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )


@pytest.fixture
def image_cache(tmp_path):
    """Create a temp dir and place a test PNG in it.

    Returns (cache_dir, sha256, path).
    """
    png_bytes = _make_png_bytes()
    sha256_hex = hashlib.sha256(png_bytes).hexdigest()
    dest = os.path.join(str(tmp_path), f"{sha256_hex}.png")
    with open(dest, "wb") as f:
        f.write(png_bytes)
    return str(tmp_path), sha256_hex, dest


class TestChunkDataclass:
    """Chunk dataclass has the expected fields."""

    def test_chunk_creation_minimal(self):
        """Chunk can be created with just content and source."""
        chunk = Chunk(content="Hello", source="test.md")
        assert chunk.content == "Hello"
        assert chunk.source == "test.md"
        assert chunk.chunk_index == 0
        assert chunk.heading_path == []
        assert chunk.metadata == {}

    def test_chunk_creation_full(self):
        """Chunk can be created with all fields."""
        chunk = Chunk(
            content="Hello",
            source="test.md",
            chunk_index=2,
            heading_path=["Section 1", "Subsection A"],
            metadata={"page": 1},
        )
        assert chunk.chunk_index == 2
        assert chunk.heading_path == ["Section 1", "Subsection A"]
        assert chunk.metadata == {"page": 1}


class TestChunkerBasic:
    """Basic chunking without images."""

    def test_empty_content_returns_single_chunk(self):
        """ParseResult with empty content → single chunk with empty content."""
        result = ParseResult(content="", tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 1
        assert chunks[0].content == ""
        assert chunks[0].source == "test.md"
        assert chunks[0].chunk_index == 0

    def test_chunk_parse_result_no_images(self):
        """ParseResult without images → single chunk with original content."""
        result = ParseResult(
            content="# Hello\n\nWorld.",
            tables=[],
            images=[],
            metadata={"source": "test.md", "page_count": 1},
        )
        describer = _mock_describer("")
        chunker = Chunker(vlm_describer=describer)
        chunks = chunker.chunk(result, source="test.md")

        assert len(chunks) == 1
        assert chunks[0].content == "# Hello\n\nWorld."
        assert chunks[0].source == "test.md"
        assert chunks[0].chunk_index == 0

    def test_chunk_with_images_no_vlm(self, image_cache):
        """Images with descriptions injected → [image_*] markers replaced."""
        cache_dir, sha256_hex, img_path = image_cache
        sha8 = sha256_hex[:8]

        content = f"# Document\n\nSome text.\n\n[image_{sha8}]"

        images = [
            {
                "description": "A red square.",
                "page": 1,
                "sha256": sha256_hex,
                "path": img_path,
            }
        ]
        result = ParseResult(
            content=content,
            tables=[],
            images=images,
            metadata={"source": "test.pdf", "page_count": 1},
        )

        describer = _mock_describer("A red square.")
        chunker = Chunker(vlm_describer=describer)
        chunks = chunker.chunk(result, source="test.pdf")

        assert len(chunks) == 1
        assert "[image_" not in chunks[0].content
        assert "A red square." in chunks[0].content


class TestChunkerVLM:
    """VLM description injection."""

    def test_chunk_describes_images_via_vlm(self, image_cache):
        """Chunker calls VLMDescriber for images with empty descriptions."""
        cache_dir, sha256_hex, img_path = image_cache
        sha8 = sha256_hex[:8]

        content = f"# Doc\n\n[image_{sha8}]"
        images = [
            {
                "description": "",
                "page": 1,
                "sha256": sha256_hex,
                "path": img_path,
            }
        ]
        result = ParseResult(
            content=content,
            tables=[],
            images=images,
            metadata={"source": "test.pdf", "page_count": 1},
        )

        # Mock VLM to return a description
        describer = _mock_describer("A red square on a white background.")
        chunker = Chunker(vlm_describer=describer)
        chunks = chunker.chunk(result, source="test.pdf")

        assert "[image_" not in chunks[0].content
        assert "A red square on a white background." in chunks[0].content

    def test_chunk_dedup_vlm_calls_by_sha256(self, image_cache):
        """Duplicate images (same sha256) only described once."""
        cache_dir, sha256_hex, img_path = image_cache
        sha8 = sha256_hex[:8]

        content = f"# Doc\n\nImage A: [image_{sha8}]\nImage B: [image_{sha8}]"
        images = [
            {
                "description": "",
                "page": 1,
                "sha256": sha256_hex,
                "path": img_path,
            },
            {
                "description": "",
                "page": 2,
                "sha256": sha256_hex,
                "path": img_path,
            },
        ]
        result = ParseResult(
            content=content,
            tables=[],
            images=images,
            metadata={"source": "test.pdf", "page_count": 2},
        )

        tracker = _CallTrackingDescriber("A red square.")
        chunker = Chunker(vlm_describer=tracker)
        chunks = chunker.chunk(result, source="test.pdf")

        # Only one describe() call, because both images have same sha256
        assert tracker.call_count == 1
        # Both markers replaced
        assert chunks[0].content.count("A red square.") == 2

    def test_chunk_multiple_unique_images(self, image_cache):
        """Multiple distinct images all get described."""
        cache_dir, sha256_hex, img_path = image_cache

        # Create a second (different) image
        png2 = _make_png_bytes()
        # Modify one byte so hash differs
        png2_list = bytearray(png2)
        png2_list[-5] = 0x01  # tweak last IDAT byte
        png2_bytes = bytes(png2_list)
        sha256_hex2 = hashlib.sha256(png2_bytes).hexdigest()
        img_path2 = os.path.join(cache_dir, f"{sha256_hex2}.png")
        with open(img_path2, "wb") as f:
            f.write(png2_bytes)

        sha8_1 = sha256_hex[:8]
        sha8_2 = sha256_hex2[:8]

        content = f"# Doc\n\nImg1: [image_{sha8_1}]\nImg2: [image_{sha8_2}]"
        images = [
            {"description": "", "page": 1, "sha256": sha256_hex, "path": img_path},
            {
                "description": "",
                "page": 1,
                "sha256": sha256_hex2,
                "path": img_path2,
            },
        ]
        result = ParseResult(
            content=content,
            tables=[],
            images=images,
            metadata={"source": "test.pdf", "page_count": 1},
        )

        tracker = _CallTrackingDescriber("A red thing.")
        chunker = Chunker(vlm_describer=tracker)
        chunker.chunk(result, source="test.pdf")

        # 2 unique images → 2 describe() calls
        assert tracker.call_count == 2

    def test_vlm_failure_preserves_marker(self, image_cache):
        """VLM returns empty → original [image_*] marker preserved in content."""
        cache_dir, sha256_hex, img_path = image_cache
        sha8 = sha256_hex[:8]
        content = f"# Doc\n\nSee [image_{sha8}] for details."
        images = [
            {"description": "", "page": 1, "sha256": sha256_hex, "path": img_path},
        ]
        result = ParseResult(content=content, tables=[], images=images, metadata={})
        describer = _mock_describer("")
        chunker = Chunker(vlm_describer=describer)
        chunks = chunker.chunk(result, source="test.pdf")
        assert f"[image_{sha8}]" in chunks[0].content

    def test_chunk_replaces_markers_in_order(self, image_cache):
        """Markers replaced in order they appear, even when descriptions are pre-filled."""
        cache_dir, sha256_hex, img_path = image_cache
        sha8_1 = sha256_hex[:8]

        # Second image with different content → different sha256
        png2 = _make_png_bytes()
        png2_list = bytearray(png2)
        png2_list[-5] = 0x02  # tweak one byte
        png2_bytes = bytes(png2_list)
        sha256_hex2 = hashlib.sha256(png2_bytes).hexdigest()
        sha8_2 = sha256_hex2[:8]
        img_path2 = os.path.join(cache_dir, f"{sha256_hex2}.png")
        with open(img_path2, "wb") as f:
            f.write(png2_bytes)

        content = f"A [image_{sha8_1}] B [image_{sha8_2}] C"
        images = [
            {"description": "IMG1", "page": 1, "sha256": sha256_hex, "path": img_path},
            {
                "description": "IMG2",
                "page": 2,
                "sha256": sha256_hex2,
                "path": img_path2,
            },
        ]
        result = ParseResult(content=content, tables=[], images=images, metadata={})

        describer = _CallTrackingDescriber("FIRST")
        chunker = Chunker(vlm_describer=describer)
        chunks = chunker.chunk(result, source="test.pdf")

        assert chunks[0].content == "A IMG1 B IMG2 C"


# ── Heading-aware splitting (Task 2.1) ────────────────────────


class TestChunkerHeadingSplit:
    """Heading-aware splitting — headings create chunk boundaries."""

    def test_no_headings_returns_single_chunk(self):
        """No ## or ### headings → single chunk with full content."""
        result = ParseResult(
            content="Just some plain text.\n\nNo headings here.\n\nJust paragraphs.",
            tables=[],
            images=[],
            metadata={},
        )
        chunker = Chunker()
        chunks = chunker.chunk(result, source="test.md")
        # Fallback: no # markers at all → paragraph split
        assert len(chunks) == 3
        assert "Just some plain text." in chunks[0].content

    def test_split_at_h2_headings(self):
        """Each ## heading starts a new chunk."""
        content = "## First\n\nContent 1.\n\n## Second\n\nContent 2.\n\n## Third\n\nContent 3."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunker = Chunker()
        chunks = chunker.chunk(result, source="test.md")
        assert len(chunks) == 3
        assert "Content 1." in chunks[0].content
        assert "Content 2." in chunks[1].content
        assert "Content 3." in chunks[2].content
        # Each chunk includes its own heading
        assert "First" in chunks[0].content
        assert "Second" in chunks[1].content
        assert "Third" in chunks[2].content

    def test_h3_under_h2_also_splits(self):
        """### headings also create chunk boundaries under a ## parent."""
        content = "## Section\n\nIntro.\n\n### Sub\n\nDetail.\n\n### Sub2\n\nMore."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunker = Chunker()
        chunks = chunker.chunk(result, source="test.md")
        assert len(chunks) == 3  # intro + sub + sub2

    def test_content_before_first_heading(self):
        """Content before any ##/### heading gets its own chunk."""
        content = "Preamble text.\n\n## Section 1\n\nBody."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunker = Chunker()
        chunks = chunker.chunk(result, source="test.md")
        assert len(chunks) == 2
        assert "Preamble text." in chunks[0].content
        assert "Section 1" in chunks[1].content

    def test_code_block_hash_not_treated_as_heading(self):
        """# inside fenced code block is NOT treated as a heading."""
        content = (
            "## Real Heading\n\nText.\n\n```\n"
            "# this is a comment in code\n"
            "## also not a heading\n"
            "```\n\n## Next Heading\n\nMore text."
        )
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunker = Chunker()
        chunks = chunker.chunk(result, source="test.md")
        assert len(chunks) == 2
        assert "Real Heading" in chunks[0].content
        assert "Next Heading" in chunks[1].content
        assert "comment in code" in chunks[0].content

    def test_h1_heading_splits_chunk(self):
        """# heading creates a chunk boundary."""
        content = "# First\n\nContent.\n\n# Second\n\nMore."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 2
        assert "First" in chunks[0].content
        assert "Second" in chunks[1].content

    def test_tilde_fenced_code_block_protected(self):
        """~~~ fenced code blocks also protect # signs."""
        content = "## Header\n\nText\n\n~~~\n# not a heading\n~~~\n\n## Header2\n\nText2"
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunker = Chunker()
        chunks = chunker.chunk(result, source="test.md")
        assert len(chunks) == 2

    def test_language_tagged_fence_protected(self):
        """```python etc. still treated as code fence (fix: loose regex)."""
        content = (
            "## Before\n\nText.\n\n```python\n"
            "# python comment\n"
            "## not a heading\n"
            "```\n\n## After\n\nMore text."
        )
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunker = Chunker()
        chunks = chunker.chunk(result, source="test.md")
        assert len(chunks) == 2
        assert "Before" in chunks[0].content
        assert "After" in chunks[1].content
        assert "python comment" in chunks[0].content

    def test_chunk_indices_sequential(self):
        """Chunk indices are 0, 1, 2, ..."""
        content = "## A\n\nA.\n\n## B\n\nB.\n\n## C\n\nC."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunker = Chunker()
        chunks = chunker.chunk(result, source="test.md")
        assert [c.chunk_index for c in chunks] == [0, 1, 2]


class TestChunkerHeadingPath:
    """heading_path hierarchy tracking."""

    def test_empty_path_before_first_heading(self):
        """Content before any ## or ### → empty heading_path."""
        content = "Preamble.\n\n## Section\n\nBody."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert chunks[0].heading_path == []

    def test_h2_sets_single_element_path(self):
        """## heading sets heading_path to [heading_title]."""
        content = "Pre.\n\n## First Section\n\nBody.\n\n## Second Section\n\nMore."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 3
        assert chunks[0].heading_path == []
        assert chunks[1].heading_path == ["First Section"]
        assert chunks[2].heading_path == ["Second Section"]

    def test_h3_under_h2_extends_path(self):
        """### under ## → heading_path = [h2_title, h3_title]."""
        content = "## Parent\n\nIntro.\n\n### Child\n\nDetail."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 2
        assert chunks[0].heading_path == ["Parent"]
        assert chunks[1].heading_path == ["Parent", "Child"]

    def test_h3_without_h2_parent(self):
        """### without preceding ## → path just has the h3 title."""
        content = "### Lone H3\n\nContent."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 1
        assert chunks[0].heading_path == ["Lone H3"]

    def test_new_h2_resets_stack(self):
        """New ## resets the heading stack (previous h3 not carried over)."""
        content = "## Section 1\n\nA.\n\n### Sub 1\n\nB.\n\n## Section 2\n\nC."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 3
        assert chunks[0].heading_path == ["Section 1"]
        assert chunks[1].heading_path == ["Section 1", "Sub 1"]
        assert chunks[2].heading_path == ["Section 2"]

    def test_multiple_h3_same_parent(self):
        """Multiple ### under same ## → each has [parent, child]."""
        content = "## Parent\n\nIntro.\n\n### A\n\nA body.\n\n### B\n\nB body."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 3
        assert chunks[1].heading_path == ["Parent", "A"]
        assert chunks[2].heading_path == ["Parent", "B"]

    def test_h1_sets_single_element_path(self):
        """# heading sets heading_path to [title]."""
        content = "Pre.\n\n# Top Level\n\nBody.\n\n# Next Top\n\nMore."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert chunks[0].heading_path == []
        assert chunks[1].heading_path == ["Top Level"]
        assert chunks[2].heading_path == ["Next Top"]

    def test_h2_under_h1_includes_h1_in_path(self):
        """## under # → heading_path = [h1_title, h2_title]."""
        content = "# Chapter\n\nIntro.\n\n## Section\n\nDetail."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 2
        assert chunks[0].heading_path == ["Chapter"]
        assert chunks[1].heading_path == ["Chapter", "Section"]

    def test_h3_under_h1_without_h2(self):
        """### after # (no ## in between) → path = [h1_title, h3_title]."""
        content = "# Doc\n\nIntro.\n\n### Point\n\nDetail."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 2
        assert chunks[0].heading_path == ["Doc"]
        assert chunks[1].heading_path == ["Doc", "Point"]

    def test_new_h1_resets_h2_stack(self):
        """New # resets heading stack so following ## no longer includes old #."""
        content = "# Old\n\nA.\n\n## Sub\n\nB.\n\n# New\n\n## Sub2\n\nC."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 4
        assert chunks[0].heading_path == ["Old"]
        assert chunks[1].heading_path == ["Old", "Sub"]
        assert chunks[2].heading_path == ["New"]
        assert chunks[3].heading_path == ["New", "Sub2"]

    def test_heading_path_images_unaffected(self, image_cache):
        """VLM description injection preserves heading_path."""
        cache_dir, sha256_hex, img_path = image_cache
        sha8 = sha256_hex[:8]
        content = f"## Header\n\nText.\n\n[image_{sha8}]"
        images = [
            {"description": "A red square.", "page": 1, "sha256": sha256_hex, "path": img_path},
        ]
        result = ParseResult(content=content, tables=[], images=images, metadata={})
        chunks = Chunker(_mock_describer("A red square.")).chunk(result, source="test.pdf")
        assert len(chunks) == 1
        assert chunks[0].heading_path == ["Header"]


class TestChunkerTableIntegrity:
    """Tables are kept whole within a single chunk."""

    def test_table_under_heading_stays_intact(self):
        """A full markdown table lives in one chunk under its heading."""
        content = (
            "## Comparison\n\n"
            "| Feature | Free | Pro |\n"
            "|--------|------|-----|\n"
            "| Export | No   | Yes |\n"
            "| API    | No   | Yes |\n\n"
            "## Pricing\n\nDetails."
        )
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 2
        assert chunks[0].heading_path == ["Comparison"]
        # All table rows in same chunk
        assert "| Feature | Free | Pro |" in chunks[0].content
        assert "| API    | No   | Yes |" in chunks[0].content
        assert chunks[1].heading_path == ["Pricing"]

    def test_table_cell_hash_not_heading(self):
        """A table cell containing ## is not treated as heading boundary."""
        content = (
            "## Config\n\n"
            "| Key   | Value |\n"
            "|-------|-------|\n"
            "| ##opt | true  |\n"
            "| debug | 1     |\n"
        )
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 1
        assert "##opt" in chunks[0].content

    def test_tables_before_and_after_heading(self):
        """Tables on both sides of a heading are in separate chunks."""
        content = (
            "| A | B |\n"
            "|---|---|\n"
            "| 1 | 2 |\n\n"
            "## Mid\n\n"
            "| C | D |\n"
            "|---|---|\n"
            "| 3 | 4 |\n"
        )
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 2
        assert "| A | B |" in chunks[0].content
        assert "| C | D |" in chunks[1].content


class TestChunkerFallback:
    """No-heading fallback: paragraph → sentence splitting."""

    def test_no_headings_paragraph_split(self):
        """Document without ##/### → split by paragraphs (blank lines)."""
        content = "First paragraph.\n\nSecond paragraph.\n\nThird paragraph."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 3
        assert "First paragraph." in chunks[0].content
        assert "Second paragraph." in chunks[1].content
        assert "Third paragraph." in chunks[2].content
        assert all(c.heading_path == [] for c in chunks)

    def test_no_headings_single_paragraph(self):
        """Single paragraph → single chunk."""
        content = "Just one paragraph with no blank lines."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 1

    def test_no_headings_multiple_blank_lines(self):
        """Multiple blank lines treated as single paragraph boundary."""
        content = "First.\n\n\n\nSecond."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 2

    def test_headings_still_take_priority(self):
        """If headings exist, heading split is used, not fallback."""
        content = "Pre.\n\n## Section\n\nBody."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 2
        assert chunks[1].heading_path == ["Section"]


class TestChunkerMaxSize:
    """max_chunk_size enforcement with overlap."""

    def test_small_chunk_untouched(self):
        """Chunk under max_chunk_size → returned as-is."""
        content = "## Small\n\nTiny content."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        # Use tiny max_chunk_size to verify parameter works
        chunks = Chunker(max_chunk_size=5000).chunk(result, source="test.md")
        assert len(chunks) == 1
        assert "Tiny content." in chunks[0].content

    def test_oversized_chunk_split(self):
        """Chunk exceeding max_chunk_size → split into pieces."""
        # 200+ chars (≈100+ tokens at 2:1) should be split by small limit
        content = (
            "## Big Section\n\n"
            + "This is a long paragraph that should be split. "
            * 20  # ~400 chars ≈ 200 tokens
        )
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker(max_chunk_size=50).chunk(result, source="test.md")
        assert len(chunks) >= 2
        assert all(isinstance(c.content, str) for c in chunks)

    def test_oversized_no_headings_fallback(self):
        """Fallback paragraph split also respects max_chunk_size."""
        # Single giant paragraph with no headings
        sentence = "This is a long sentence that exceeds the token limit. "
        content = sentence * 30  # ~1500 chars ≈ 750 tokens
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker(max_chunk_size=100).chunk(result, source="test.md")
        assert len(chunks) >= 2

    def test_chunk_metadata_has_token_count(self):
        """Each chunk metadata includes 'tokens' key."""
        content = "## Test\n\nSome content here for testing."
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker().chunk(result, source="test.md")
        assert len(chunks) == 1
        assert "tokens" in chunks[0].metadata
        assert isinstance(chunks[0].metadata["tokens"], int)
        assert chunks[0].metadata["tokens"] > 0

    def test_overlap_accuracy(self):
        """Adjacent oversized chunks share overlapping text."""
        sentence = "This is a test sentence. "
        content = "## Section\n\n" + sentence * 30
        result = ParseResult(content=content, tables=[], images=[], metadata={})
        chunks = Chunker(max_chunk_size=80, overlap=20).chunk(result, source="test.md")
        assert len(chunks) >= 2
        # Check that the end of chunk N overlaps with the start of chunk N+1
        for i in range(len(chunks) - 1):
            tail = chunks[i].content.split()[-3:]  # last ~3 words
            head = chunks[i + 1].content.split()[:3]  # first ~3 words
            overlap_count = len(set(tail) & set(head))
            assert overlap_count >= 1, (
                f"No overlap found between chunk {i} and chunk {i+1}\n"
                f"  chunk[{i}].content ends with: {' '.join(tail)}\n"
                f"  chunk[{i+1}].content starts with: {' '.join(head)}"
            )

    def test_default_constants(self):
        """Default max_chunk_size and overlap match spec."""
        assert Chunker.DEFAULT_MAX_CHUNK_SIZE == 1000
        assert Chunker.DEFAULT_OVERLAP == 200


# ── Mock helpers ──────────────────────────────────────────────


class _MockDescriber:
    """Returns a fixed description for any image."""

    def __init__(self, text: str):
        self._text = text

    def describe(self, image_path: str, prompt: str = "") -> str:
        return self._text

    def describe_images(self, images: list[dict]) -> list[dict]:
        for img in images:
            if not img.get("description"):
                img["description"] = self._text
        return images


class _CallTrackingDescriber:
    """Tracks how many times describe() is called."""

    def __init__(self, text: str):
        self._text = text
        self.call_count = 0

    def describe(self, image_path: str, prompt: str = "") -> str:
        self.call_count += 1
        return self._text

    def describe_images(self, images: list[dict]) -> list[dict]:
        for img in images:
            if not img.get("description"):
                img["description"] = self._text
                self.call_count += 1
        return images


def _mock_describer(text: str = ""):
    """Create a mock VLMDescriber that returns fixed text."""
    return _MockDescriber(text)
