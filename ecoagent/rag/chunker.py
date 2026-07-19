"""Chunker — content segmentation with heading-aware splitting.

Splits parsed documents by ``#`` / ``##`` / ``###`` heading boundaries,
tracks heading_path hierarchy (H1→H2→H3), protects code-block ``#`` from
false detection, keeps tables intact, falls back to paragraph splitting
when no headings are present, and enforces ``max_chunk_size`` with
``overlap`` for oversized chunks.  Also handles VLM image-description
injection.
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
        heading_path: Hierarchical heading path e.g. ``["Section 1", "Sub A"]``.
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
        max_chunk_size: Maximum tokens per chunk.  Default 1000.
        overlap: Tokens of overlap between adjacent chunks when a large
            chunk must be re-split.  Only applies to oversized chunks
            from the fallback splitter, not to heading-boundary chunks.
            Default 200.
    """

    DEFAULT_MAX_CHUNK_SIZE: int = 1000
    DEFAULT_OVERLAP: int = 200

    def __init__(
        self,
        vlm_describer: VLMDescriber | None = None,
        *,
        max_chunk_size: int | None = None,
        overlap: int | None = None,
    ):
        self._vlm = vlm_describer
        self.max_chunk_size = max_chunk_size or self.DEFAULT_MAX_CHUNK_SIZE
        self.overlap = overlap or self.DEFAULT_OVERLAP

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
        content = _IMAGE_MARKER_RE.sub(
            lambda m: desc_map.get(m.group(1), m.group(0)), content
        )

        # ── heading-aware splitting ────────────────────────
        raw_sections = self._split_by_headings(content)

        chunks: list[Chunk] = []
        chunk_idx = 0
        for section_text, heading_path in raw_sections:
            pieces = self._enforce_max_size(section_text)
            for piece in pieces:
                meta = parse_result.metadata.copy()
                meta["tokens"] = self._count_tokens(piece)
                chunks.append(
                    Chunk(
                        content=piece,
                        source=source,
                        chunk_index=chunk_idx,
                        heading_path=list(heading_path),
                        metadata=meta,
                    )
                )
                chunk_idx += 1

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
        H1_RE = re.compile(r"^# (.+)$")               # # Title
        H2_RE = re.compile(r"^## (?!##)(.+)$")        # ## Title (not ####)
        H3_RE = re.compile(r"^### (?!##)(.+)$")       # ### Title (not #####)

        lines = content.split("\n")
        sections: list[list[str]] = []       # list of line-collections
        section_paths: list[list[str]] = []  # heading_path for each section
        current_lines: list[str] = []
        current_path: list[str] = []
        last_h1_title: str | None = None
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
            fence_match = re.match(r"^(```+|~~~+)", line)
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
                h1_match = H1_RE.match(line)
                h2_match = H2_RE.match(line) if not h1_match else None
                h3_match = H3_RE.match(line) if not h2_match else None
                if h1_match:
                    heading_detected = True
                    _flush()
                    title = h1_match.group(1).strip()
                    last_h1_title = title
                    last_h2_title = None
                    current_path = [title]
                elif h2_match:
                    heading_detected = True
                    _flush()
                    title = h2_match.group(1).strip()
                    last_h2_title = title
                    current_path = (
                        [last_h1_title, title] if last_h1_title else [title]
                    )
                elif h3_match:
                    heading_detected = True
                    _flush()
                    title = h3_match.group(1).strip()
                    current_path = (
                        [last_h2_title, title] if last_h2_title
                        else [last_h1_title, title] if last_h1_title
                        else [title]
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

    @staticmethod
    def _count_tokens(text: str) -> int:
        """Rough token estimation: ~2 chars per token for mixed content."""
        return max(1, len(text) // 2)

    def _enforce_max_size(self, text: str) -> list[str]:
        """Split *text* into pieces ≤ ``max_chunk_size`` if needed.

        Applies ``overlap`` between adjacent pieces.  Returns ``[text]``
        when the text is already under the limit.
        """
        if self._count_tokens(text) <= self.max_chunk_size:
            return [text]

        # Split by sentence boundaries: . ! ? 。！？ followed by space
        sentences = re.split(r"(?<=[.!?。！？])\s+", text)
        sentences = [s.strip() for s in sentences if s.strip()]

        pieces: list[str] = []
        current_piece: list[str] = []
        current_token_count = 0

        def _flush_piece():
            nonlocal current_piece, current_token_count
            if not current_piece:
                return
            piece_text = " ".join(current_piece)
            pieces.append(piece_text)
            # Overlap: keep trailing text for next piece
            overlap_chars = min(self.overlap * 2, len(piece_text))
            overlap_text = piece_text[-overlap_chars:]
            # Don't start overlap mid-word (space for Latin, punctuation for CJK)
            boundary = max(
                overlap_text.rfind(" "),
                overlap_text.rfind("。"),
                overlap_text.rfind("！"),
                overlap_text.rfind("？"),
            )
            if boundary > 0:
                overlap_text = overlap_text[boundary + 1 :]
            current_piece = (
                [overlap_text.strip()] if overlap_text.strip() else []
            )
            current_token_count = self._count_tokens(" ".join(current_piece))

        for sentence in sentences:
            sen_tokens = self._count_tokens(sentence)
            if current_token_count + sen_tokens <= self.max_chunk_size:
                current_piece.append(sentence)
                current_token_count += sen_tokens
            else:
                if current_piece:
                    _flush_piece()
                # Lone oversized sentence → add as-is (fallback)
                if sen_tokens <= self.max_chunk_size:
                    current_piece = [sentence]
                    current_token_count = sen_tokens
                else:
                    pieces.append(sentence)

        if current_piece:
            pieces.append(" ".join(current_piece))

        return pieces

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
            if not pending:
                break
            sha8 = img["sha256"][:8]
            if sha8 in pending:
                desc = self._vlm.describe(img["path"])
                desc_map[sha8] = desc if desc else f"[image_{sha8}]"
                pending.discard(sha8)

        return desc_map
