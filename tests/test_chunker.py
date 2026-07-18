"""Tests for Chunker — image description injection (Task 1.4 Slice 3)

Note: full heading-aware chunking will be added in Task 2.1.
This slice focuses on VLM description injection into content.
"""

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
