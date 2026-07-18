"""Chunker — content segmentation with VLM image description injection.

**Current scope (Task 1.4):** replaces ``[image_<sha8>]`` markers with
VLM-generated text descriptions.  Produces a single chunk per document.

**Planned (Task 2.1):** heading-aware splitting, max chunk size, overlap, etc.
The ``Chunk`` dataclass is already designed to be forward-compatible.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ecoagent.rag.parser.base import ParseResult

if TYPE_CHECKING:
    from ecoagent.rag.vlm_describer import VLMDescriber

logger = logging.getLogger(__name__)

# Matches image markers: [image_<hex>]
_IMAGE_MARKER_RE = re.compile(r"\[image_([a-f0-9]{8})\]")


@dataclass
class Chunk:
    """A single chunk of content with metadata.

    Attributes:
        content: Text content (image markers already resolved).
        source: Original filename.
        chunk_index: Zero-based position in the chunk sequence.
        heading_path: Hierarchical heading path (populated by Task 2.1).
        metadata: Arbitrary key-value metadata (page, tokens, etc.).
    """

    content: str
    source: str
    chunk_index: int = 0
    heading_path: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


class Chunker:
    """Splits parsed documents into chunks and injects VLM image descriptions.

    Args:
        vlm_describer: Optional :class:`VLMDescriber` instance.  When
            omitted, image markers are left as-is (no description).
    """

    def __init__(self, vlm_describer: VLMDescriber | None = None):
        self._vlm = vlm_describer

    # ── Public API ────────────────────────────────────────────

    def chunk(self, parse_result: ParseResult, source: str) -> list[Chunk]:
        """Convert a :class:`ParseResult` into a list of :class:`Chunk`.

        1. Describe any undecorated images via VLM.
        2. Replace ``[image_<sha8>]`` markers with descriptions.
        3. Split content by ``##`` / ``###`` headings.
        """
        images = parse_result.images

        # Build sha256 → description lookup (dedup VLM calls)
        desc_map = self._describe_images(images)

        content = parse_result.content

        # Inline the descriptions by marker
        def _replacer(match: re.Match) -> str:
            sha8 = match.group(1)
            return desc_map.get(sha8, match.group(0))

        content = _IMAGE_MARKER_RE.sub(_replacer, content)

        # ── heading-aware splitting ────────────────────────
        sections = self._split_by_headings(content)

        chunks: list[Chunk] = []
        for idx, (section_text, heading_path) in enumerate(sections):
            chunks.append(
                Chunk(
                    content=section_text,
                    source=source,
                    chunk_index=idx,
                    heading_path=heading_path,
                    metadata=parse_result.metadata.copy(),
                )
            )

        return chunks

    # ── Internals ─────────────────────────────────────────────

    @staticmethod
    def _split_by_headings(content: str) -> list[tuple[str, list[str]]]:
        """Split *content* at ``##`` / ``###`` heading boundaries.

        Returns ``[(section_text, heading_path), ...]`` where
        *heading_path* is the list of ancestor heading titles (empty
        for content before the first heading).
        """
        # Regexes matching markdown headings (atx-style).
        # Capture the title text after the heading marker.
        H2_RE = re.compile(r"^## (?!##)(.+)$")
        H3_RE = re.compile(r"^### (?!##)(.+)$")

        lines = content.split("\n")
        sections: list[list[str]] = []       # list of line-collections
        section_paths: list[list[str]] = []  # heading_path for each section
        current_lines: list[str] = []
        current_path: list[str] = []
        last_h2_title: str | None = None
        heading_detected: bool = False
        in_code_block: bool = False
        code_fence: str | None = None

        def _flush():
            if current_lines:
                sections.append(current_lines[:])
                section_paths.append(list(current_path))
                current_lines.clear()

        for line in lines:
            # ── fenced code block tracking ────────────────
            fence_match = re.match(r"^(```+|~~~+)\s*$", line)
            if fence_match:
                fence = fence_match.group(1)
                if not in_code_block:
                    in_code_block = True
                    code_fence = fence
                    current_lines.append(line)
                    continue
                if fence[0] == code_fence[0] and len(fence) >= len(code_fence):
                    in_code_block = False
                    code_fence = None
                current_lines.append(line)
                continue

            # ── heading check (only outside code blocks) ──
            if not in_code_block:
                h2_match = H2_RE.match(line)
                h3_match = H3_RE.match(line) if not h2_match else None
                if h2_match:
                    heading_detected = True
                    _flush()
                    title = h2_match.group(1).strip()
                    last_h2_title = title
                    current_path = [title]
                elif h3_match:
                    heading_detected = True
                    _flush()
                    title = h3_match.group(1).strip()
                    current_path = (
                        [last_h2_title, title] if last_h2_title else [title]
                    )

            current_lines.append(line)

        _flush()

        # ── Fallback: paragraph splitting when no headings ─
        # "无标题文档兜底" — apply only when NO heading markers (h1-h6) exist.
        if not heading_detected and len(sections) <= 1:
            has_any_heading = bool(re.search(r"^#{1,6}\s+\S", content, re.MULTILINE))
            if not has_any_heading:
                paragraphs = re.split(r"\n\n+", content.strip())
                paragraphs = [p.strip() for p in paragraphs if p.strip()]
                if len(paragraphs) > 1:
                    return [(p, []) for p in paragraphs]

        return list(zip(
            ("\n".join(sec).rstrip() for sec in sections),
            section_paths,
        ))

    def _describe_images(self, images: list[dict]) -> dict[str, str]:
        """Return ``{sha8: description}`` map, calling VLM once per unique sha256.

        Skips images that already have a ``"description"``.
        Descriptions are cached to avoid redundant API calls.
        """
        desc_map: dict[str, str] = {}

        # Collect unique sha256 values that need description
        pending: set[str] = set()
        for img in images:
            sha8 = img["sha256"][:8]
            if img.get("description"):
                desc_map[sha8] = img["description"]
            else:
                pending.add(sha8)

        if not pending:
            return desc_map

        if self._vlm is None:
            logger.info("No VLM describer configured; image markers left unresolved.")
            return desc_map

        # Describe each unique image via VLM
        for img in images:
            sha8 = img["sha256"][:8]
            if sha8 in pending and sha8 not in desc_map:
                desc = self._vlm.describe(img["path"])
                desc_map[sha8] = desc if desc else f"[image_{sha8}]"
                pending.discard(sha8)

        return desc_map
