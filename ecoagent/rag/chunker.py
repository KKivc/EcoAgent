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
        3. Return a single chunk (splitting will be added in Task 2.1).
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

        return [
            Chunk(
                content=content,
                source=source,
                chunk_index=0,
                metadata=parse_result.metadata.copy(),
            )
        ]

    # ── Internals ─────────────────────────────────────────────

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
