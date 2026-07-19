"""EntityExtractor — LLM-based entity/relation extraction from document chunks.

Extracts 5 pre-defined entity types (Product, Category, Policy, Brand, Action)
and 4 pre-defined relation types (BELONGS_TO, HAS_POLICY, RELATED_TO, REQUIRES).

Gracefully skips when no LLM client is configured — returns ([], []) and
logs a warning at construction time.
"""

from __future__ import annotations

import json
import logging
from enum import Enum
from typing import Any

from ecoagent.infra.llm import LLMClient, Message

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

# ── LLM prompt templates ─────────────────────────────────────

_SYSTEM_PROMPT = """你是一个知识图谱实体关系提取助手。请从用户提供的文档内容中提取实体和关系。

## 实体类型（仅使用以下5种）
- **Product** — 商品/产品（如 iPhone 15, 华为 Mate 60）
- **Category** — 品类/分类（如 手机, 笔记本电脑）
- **Policy** — 政策/规则/条款（如 7天无理由退货, 一年保修）
- **Brand** — 品牌（如 Apple, 华为）
- **Action** — 动作/操作（如 退货, 换货, 申请退款）

## 关系类型（仅使用以下4种）
- **BELONGS_TO** — 属于（商品→品类, 商品→品牌）
- **HAS_POLICY** — 有政策（商品/品类→政策）
- **RELATED_TO** — 相关（商品→商品, 品类→品类）
- **REQUIRES** — 需要（动作→政策, 商品→动作）

## 输出格式
请严格按以下 JSON 格式输出，不要添加任何其他文字：

```json
{{
  "entities": [
    {{"type": "Product", "name": "iPhone 15", "properties": {{"price": 699}}}}
  ],
  "relations": [
    {{"subject_type": "Product", "subject_name": "iPhone 15", "type": "BELONGS_TO", "object_type": "Category", "object_name": "手机", "properties": {{}}}}
  ]
}}
```

要求：
- type/relation_type 必须严格使用上面定义的枚举值，不要发明新类型
- 每个实体只出现一次，不要重复
- 如果没有任何实体或关系，返回空的列表：{{"entities": [], "relations": []}}
- 只输出 JSON，不要任何解释"""


def _build_user_message(chunks: list[Any]) -> str:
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
        """Build prompt, call LLM, parse JSON, deduplicate."""
        if not chunks:
            return [], []

        messages = [
            Message(role="system", content=_SYSTEM_PROMPT),
            Message(role="user", content=_build_user_message(chunks)),
        ]

        try:
            response = await self._llm_client.chat(
                messages=messages,
                temperature=0,
            )
        except Exception:
            logger.warning("LLM call failed during entity extraction", exc_info=True)
            return [], []

        if not response.content:
            return [], []

        try:
            data = json.loads(response.content)
        except json.JSONDecodeError:
            logger.warning("Failed to parse LLM response as JSON")
            return [], []

        entities = data.get("entities", [])
        relations = data.get("relations", [])

        # Validate types match the schema — silent skip on mismatches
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

        # Deduplicate entities by (type, name)
        seen: set[tuple[str, str]] = set()
        deduped_entities: list[dict] = []
        for e in entities:
            key = (e.get("type", ""), e.get("name", ""))
            if key not in seen:
                seen.add(key)
                deduped_entities.append(e)

        return deduped_entities, relations
