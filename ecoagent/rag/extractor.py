"""EntityExtractor — LLM-based entity/relation extraction from document chunks.

Extracts 5 pre-defined entity types (Product, Category, Policy, Brand, Action)
and 4 pre-defined relation types (BELONGS_TO, HAS_POLICY, RELATED_TO, REQUIRES).

Gracefully skips when no LLM client is configured — returns ([], []) and
logs a warning at construction time.

Prompt templates live in ``ecoagent/prompt/extract_prompt.py``.
"""

from __future__ import annotations

import json
import logging
from enum import Enum

from ecoagent.infra.llm import LLMClient, Message
from ecoagent.infra.prompts import EXTRACT_SYSTEM_PROMPT
from ecoagent.rag.chunker import Chunk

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


def _build_user_message(chunks: list[Chunk]) -> str:
    """Build the user message containing all chunk contents."""
    parts: list[str] = ["请从以下文档内容中提取实体和关系：\n"]
    for i, chunk in enumerate(chunks):
        parts.append(f"[文档 {i + 1}] 来源: {chunk.source} (chunk {chunk.chunk_index})")
        parts.append(chunk.content)
        parts.append("---")
    return "\n".join(parts)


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

    # 每次 LLM 调用处理的 chunk 数量上限
    _BATCH_SIZE: int = 5

    async def extract(
        self,
        chunks: list[Chunk],
    ) -> tuple[list[dict], list[dict]]:
        """Extract entities and relations from document chunks.

        Chunks are processed in batches of :attr:`_BATCH_SIZE` to avoid
        oversized prompts. Results from all batches are merged and deduplicated.

        Args:
            chunks: List of :class:`Chunk` objects from the Chunker.

        Returns:
            A 2-tuple ``(entities, relations)`` where each entity is a dict
            ``{"type": ..., "name": ..., "properties": {...}}`` and each
            relation is ``{"subject_type": ..., "subject_name": ..., "type": ...,
            "object_type": ..., "object_name": ..., "properties": {...}}``.
        """
        if not self._enabled or not chunks:
            return [], []

        # 全局去重组
        seen_entities: set[tuple[str, str]] = set()
        seen_relations: set[tuple[str, str, str, str, str]] = set()
        all_entities: list[dict] = []
        all_relations: list[dict] = []

        for batch_start in range(0, len(chunks), self._BATCH_SIZE):
            batch = chunks[batch_start : batch_start + self._BATCH_SIZE]
            logger.debug(
                "Extracting entities from chunks %d-%d (%d total)",
                batch_start,
                batch_start + len(batch) - 1,
                len(chunks),
            )

            try:
                entities, relations = await self._extract_batch(batch)
            except Exception:
                logger.warning(
                    "Entity extraction failed for chunks %d-%d, skipping batch",
                    batch_start,
                    batch_start + len(batch) - 1,
                    exc_info=True,
                )
                continue

            # 全局去重合并
            for e in entities:
                key = (e.get("type", ""), e.get("name", ""))
                if key not in seen_entities:
                    seen_entities.add(key)
                    all_entities.append(e)

            for r in relations:
                key = (
                    r.get("subject_type", ""),
                    r.get("subject_name", ""),
                    r.get("type", ""),
                    r.get("object_type", ""),
                    r.get("object_name", ""),
                )
                if key not in seen_relations:
                    seen_relations.add(key)
                    all_relations.append(r)

        logger.info(
            "Entity extraction complete: %d entities, %d relations across %d batches",
            len(all_entities),
            len(all_relations),
            (len(chunks) + self._BATCH_SIZE - 1) // self._BATCH_SIZE,
        )
        return all_entities, all_relations

    async def _extract_batch(
        self,
        chunks: list[Chunk],
    ) -> tuple[list[dict], list[dict]]:
        """Extract entities from a single batch of chunks (one LLM call)."""
        messages = [
            Message(role="system", content=EXTRACT_SYSTEM_PROMPT),
            Message(role="user", content=_build_user_message(chunks)),
        ]

        response = await self._llm_client.chat(
            messages=messages,
            temperature=0,
        )

        if not response.content:
            return [], []

        # 清理 LLM 返回：去掉 markdown 代码块包裹（```json ... ```）
        raw = response.content.strip()
        if raw.startswith("```"):
            # 去掉开头的 ```json 或 ``` 以及结尾的 ```
            raw = raw.split("\n", 1)[-1] if "\n" in raw else raw
            raw = raw.rsplit("\n```", 1)[0] if "\n```" in raw else raw
            raw = raw.strip()

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("Failed to parse LLM response as JSON")
            return [], []

        entities = data.get("entities", [])
        relations = data.get("relations", [])

        # 类型校验
        valid_entity_types = {e.value for e in EntityType}
        entities = [e for e in entities if e.get("type") in valid_entity_types]

        valid_rel_types = {r.value for r in RelationType}
        relations = [
            r
            for r in relations
            if r.get("type") in valid_rel_types
            and r.get("subject_type") in valid_entity_types
            and r.get("object_type") in valid_entity_types
        ]

        return entities, relations
