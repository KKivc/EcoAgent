"""EntityExtractor — LLM-based entity/relation extraction from document chunks.

Extracts 5 pre-defined entity types (Product, Category, Policy, Brand, Action)
and 4 pre-defined relation types (BELONGS_TO, HAS_POLICY, RELATED_TO, REQUIRES).

Gracefully skips when no LLM client is configured — returns ([], []) and
logs a warning at construction time.
"""

from __future__ import annotations

import logging
from enum import Enum
from typing import Any

from ecoagent.infra.llm import LLMClient

logger = logging.getLogger(__name__)


# ── Schema constants ─────────────────────────────────────────


class EntityType(str, Enum):
    """Pre-defined entity types for knowledge graph extraction.

    Exactly 5 types — fixed by design per Plan-02 scope.
    """

    Product = "Product"
    Category = "Category"
    Policy = "Policy"
    Brand = "Brand"
    Action = "Action"


class RelationType(str, Enum):
    """Pre-defined relation types for knowledge graph extraction.

    Exactly 4 types — fixed by design per Plan-02 scope.
    """

    BELONGS_TO = "BELONGS_TO"
    HAS_POLICY = "HAS_POLICY"
    RELATED_TO = "RELATED_TO"
    REQUIRES = "REQUIRES"


RELATION_TYPES: list[str] = [r.value for r in RelationType]
"""Convenience list of relation type strings for prompt construction."""


class EntityExtractor:
    """Extract entities and relations from document chunks using LLM.

    When ``llm_client`` is *None*, the extractor is **disabled** and every
    call to :meth:`extract` returns ``([], [])``, with a warning logged at
    construction time.
    """

    def __init__(self, llm_client: LLMClient | None = None):
        self._llm_client = llm_client
        self._enabled: bool = llm_client is not None

        if not self._enabled:
            logger.warning(
                "LLM client not configured; entity extraction will be skipped. "
                "Set LLM_API_KEY / OPENCODE_API_KEY to enable."
            )

    @classmethod
    def from_config(cls) -> EntityExtractor:
        """Create an :class:`EntityExtractor` from environment configuration.

        Returns a disabled extractor when ``llm_api_key`` is unset, so callers
        never need to branch — just call ``from_config()`` and use the result.

        Usage::

            extractor = EntityExtractor.from_config()
            entities, relations = await extractor.extract(chunks)
        """
        from ecoagent.config import load_config

        cfg = load_config()
        if not cfg.llm_api_key:
            return cls(llm_client=None)

        from ecoagent.infra.llm import create_llm_client

        return cls(llm_client=create_llm_client(cfg))

    async def extract(
        self,
        chunks: list[Any],
    ) -> tuple[list[dict], list[dict]]:
        """Extract entities and relations from document chunks.

        Args:
            chunks: List of chunk-like objects (must have ``.content``, ``.source``).

        Returns:
            A 2-tuple ``(entities, relations)`` where each entity is a dict
            ``{"type": ..., "name": ..., "properties": {...}}`` and each
            relation is ``{"subject_type": ..., "subject_name": ..., "type": ...,
            "object_type": ..., "object_name": ..., "properties": {...}}``.
        """
        if not self._enabled:
            return [], []

        return await self._extract_impl(chunks)

    async def _extract_impl(
        self,
        chunks: list[Any],
    ) -> tuple[list[dict], list[dict]]:
        """Actual extraction implementation — overridden in future slices."""
        return [], []
