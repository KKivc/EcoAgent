"""Tests for EntityExtractor — LLM-based entity/relation extraction.

Tests follow the VLMDescriber/GraphStore testing pattern:
- Disabled tests verify graceful skip (no LLM configured)
- Enabled tests use mocked LLM client
"""

from __future__ import annotations

import json
import logging

import pytest

from ecoagent.infra.llm import LLMResponse
from ecoagent.rag.extractor import (
    RELATION_TYPES,
    EntityExtractor,
    EntityType,
    RelationType,
)


class TestSchemaConstants:
    """Tests for the pre-defined entity and relation type constants."""

    def test_entity_types_count(self):
        """Exactly 5 entity types defined."""
        assert len(EntityType) == 5

    def test_entity_types_values(self):
        """EntityType enum values match spec."""
        values = {e.value for e in EntityType}
        assert values == {"Product", "Category", "Policy", "Brand", "Action"}

    def test_relation_types_count(self):
        """Exactly 4 relation types defined."""
        assert len(RelationType) == 4

    def test_relation_types_values(self):
        """RelationType enum values match spec."""
        values = {r.value for r in RelationType}
        assert values == {"BELONGS_TO", "HAS_POLICY", "RELATED_TO", "REQUIRES"}

    def test_relation_types_matches_list(self):
        """RELATION_TYPES list matches RelationType enum values."""
        expected = [r.value for r in RelationType]
        assert RELATION_TYPES == expected

    def test_entity_types_value_access(self):
        """EntityType members accessed by .value give the expected string."""
        assert EntityType.Product.value == "Product"
        assert EntityType.Category.value == "Category"


class TestEntityExtractorDisabled:
    """Tests when LLM is NOT configured — graceful skip."""

    def test_init_disabled_when_llm_none(self):
        """None llm_client → _enabled = False."""
        extractor = EntityExtractor(llm_client=None)
        assert not extractor._enabled

    def test_init_disabled_when_llm_omitted(self):
        """No llm_client argument → _enabled = False."""
        extractor = EntityExtractor()
        assert not extractor._enabled

    @pytest.mark.asyncio
    async def test_extract_returns_empty_when_disabled(self):
        """extract() returns ([], []) when not enabled."""
        extractor = EntityExtractor()
        entities, relations = await extractor.extract([])
        assert entities == []
        assert relations == []

    @pytest.mark.asyncio
    async def test_extract_with_chunks_returns_empty_when_disabled(self):
        """Even with real chunks, disabled extractor returns empty."""
        extractor = EntityExtractor()
        chunks = [
            FakeChunk("iPhone 15 是一款出色的手机", "products.md", 0),
            FakeChunk("华为 Mate 60 是竞品", "products.md", 1),
        ]
        entities, relations = await extractor.extract(chunks)
        assert entities == []
        assert relations == []

    def test_warning_logged_when_llm_none(self, caplog):
        """Warning is logged when LLM client is not configured."""
        caplog.set_level(logging.WARNING)
        EntityExtractor(llm_client=None)
        assert "LLM client" in caplog.text


class TestEntityExtractorLLMCall:
    """Tests for LLM invocation, JSON parsing, dedup, aggregation.

    These tests mock ``llm_client.chat()`` to return controlled responses.
    """

    @pytest.mark.asyncio
    async def test_calls_llm_with_system_and_user_messages(self, mock_llm_client):
        """LLM is called with system prompt and chunk content."""
        mock_llm_client.chat.return_value = LLMResponse(
            content='{"entities": [], "relations": []}',
        )

        extractor = EntityExtractor(llm_client=mock_llm_client)
        chunks = [
            FakeChunk("iPhone 15 是一款出色的智能手机", "products.md", 0),
        ]
        await extractor.extract(chunks)

        # Verify the LLM was called
        mock_llm_client.chat.assert_called_once()
        call_args = mock_llm_client.chat.call_args

        # Extract messages from kwargs or positional args
        if "messages" in call_args[1]:
            messages = call_args[1]["messages"]
        else:
            messages = call_args[0][0]

        # Should have at least 2 messages: system + user
        assert len(messages) >= 2
        assert messages[0].role == "system"
        assert messages[-1].role == "user"

        # System message should mention entity types
        system_content = messages[0].content
        assert "Product" in system_content
        assert "BELONGS_TO" in system_content

        # User message should contain chunk content
        user_content = messages[-1].content
        assert "iPhone 15" in user_content

    @pytest.mark.asyncio
    async def test_returns_parsed_entities(self, mock_llm_client):
        """LLM response JSON is parsed into entities and relations."""
        mock_llm_client.chat.return_value = LLMResponse(
            content=json.dumps(
                {
                    "entities": [
                        {"type": "Product", "name": "iPhone 15", "properties": {"price": 699}},
                        {"type": "Brand", "name": "Apple", "properties": {}},
                    ],
                    "relations": [
                        {
                            "subject_type": "Product",
                            "subject_name": "iPhone 15",
                            "type": "BELONGS_TO",
                            "object_type": "Brand",
                            "object_name": "Apple",
                            "properties": {},
                        },
                    ],
                }
            ),
        )

        extractor = EntityExtractor(llm_client=mock_llm_client)
        chunks = [FakeChunk("iPhone 15 by Apple", "products.md")]
        entities, relations = await extractor.extract(chunks)

        assert len(entities) == 2
        assert entities[0]["type"] == "Product"
        assert entities[0]["name"] == "iPhone 15"
        assert entities[0]["properties"]["price"] == 699
        assert entities[1]["type"] == "Brand"
        assert entities[1]["name"] == "Apple"

        assert len(relations) == 1
        assert relations[0]["subject_type"] == "Product"
        assert relations[0]["subject_name"] == "iPhone 15"
        assert relations[0]["type"] == "BELONGS_TO"
        assert relations[0]["object_type"] == "Brand"
        assert relations[0]["object_name"] == "Apple"

    @pytest.mark.asyncio
    async def test_json_parse_failure_returns_empty(self, mock_llm_client):
        """Invalid JSON from LLM → returns ([], []), no exception."""
        mock_llm_client.chat.return_value = LLMResponse(content="not valid json{{{")

        extractor = EntityExtractor(llm_client=mock_llm_client)
        chunks = [FakeChunk("some content", "test.md")]
        entities, relations = await extractor.extract(chunks)

        assert entities == []
        assert relations == []

    @pytest.mark.asyncio
    async def test_llm_api_error_returns_empty(self, mock_llm_client):
        """LLM API raises RuntimeError → returns ([], []), no exception."""
        mock_llm_client.chat.side_effect = RuntimeError("API timeout")

        extractor = EntityExtractor(llm_client=mock_llm_client)
        chunks = [FakeChunk("some content", "test.md")]
        entities, relations = await extractor.extract(chunks)

        assert entities == []
        assert relations == []

    @pytest.mark.asyncio
    async def test_llm_returns_none_content_returns_empty(self, mock_llm_client):
        """LLM response has None content → returns ([], [])."""
        mock_llm_client.chat.return_value = LLMResponse(content=None)

        extractor = EntityExtractor(llm_client=mock_llm_client)
        chunks = [FakeChunk("some content", "test.md")]
        entities, relations = await extractor.extract(chunks)

        assert entities == []
        assert relations == []

    @pytest.mark.asyncio
    async def test_dedup_same_entity_name(self, mock_llm_client):
        """Same entity (type + name) appearing twice → deduplicated.

        The LLM response doesn't carry per-entity source info, so we
        deduplicate by (type, name) regardless of source file.
        """
        mock_llm_client.chat.return_value = LLMResponse(
            content=json.dumps(
                {
                    "entities": [
                        {"type": "Product", "name": "iPhone 15", "properties": {}},
                        {"type": "Product", "name": "iPhone 15", "properties": {}},
                        {"type": "Brand", "name": "Apple", "properties": {}},
                    ],
                    "relations": [],
                }
            ),
        )

        extractor = EntityExtractor(llm_client=mock_llm_client)
        chunks = [FakeChunk("iPhone 15 by Apple", "products.md")]
        entities, relations = await extractor.extract(chunks)

        # "iPhone 15" appears twice → deduplicated to 1
        # "Apple" is unique → total 2
        assert len(entities) == 2
        names = [e["name"] for e in entities]
        assert sorted(names) == sorted(["iPhone 15", "Apple"])

    @pytest.mark.asyncio
    async def test_dedup_cross_file_same_name(self, mock_llm_client):
        """Same entity (type + name) from different chunks → deduplicated."""
        mock_llm_client.chat.return_value = LLMResponse(
            content=json.dumps(
                {
                    "entities": [
                        {"type": "Product", "name": "iPhone 15", "properties": {}},
                        {"type": "Product", "name": "iPhone 15", "properties": {}},
                    ],
                    "relations": [],
                }
            ),
        )

        extractor = EntityExtractor(llm_client=mock_llm_client)
        # Two chunks from different sources, but LLM returned same entity twice
        chunks = [
            FakeChunk("iPhone 15 details", "phones.md", 0),
            FakeChunk("iPhone 15 review", "reviews.md", 0),
        ]
        entities, relations = await extractor.extract(chunks)

        # Same (type, name) → deduplicated
        assert len(entities) == 1

    @pytest.mark.asyncio
    async def test_dedup_relations(self, mock_llm_client):
        """Same relation appearing twice → deduplicated."""
        mock_llm_client.chat.return_value = LLMResponse(
            content=json.dumps(
                {
                    "entities": [
                        {"type": "Product", "name": "iPhone 15", "properties": {}},
                        {"type": "Brand", "name": "Apple", "properties": {}},
                    ],
                    "relations": [
                        {
                            "subject_type": "Product",
                            "subject_name": "iPhone 15",
                            "type": "BELONGS_TO",
                            "object_type": "Brand",
                            "object_name": "Apple",
                            "properties": {},
                        },
                        {
                            "subject_type": "Product",
                            "subject_name": "iPhone 15",
                            "type": "BELONGS_TO",
                            "object_type": "Brand",
                            "object_name": "Apple",
                            "properties": {},
                        },
                    ],
                }
            ),
        )

        extractor = EntityExtractor(llm_client=mock_llm_client)
        chunks = [FakeChunk("iPhone 15 by Apple", "products.md")]
        entities, relations = await extractor.extract(chunks)

        # Same relation twice → deduplicated to 1
        assert len(relations) == 1
        assert relations[0]["subject_name"] == "iPhone 15"
        assert relations[0]["object_name"] == "Apple"

    @pytest.mark.asyncio
    async def test_dedup_relations_preserves_different(self, mock_llm_client):
        """Different relations with same subject but different type/object → preserved."""
        mock_llm_client.chat.return_value = LLMResponse(
            content=json.dumps(
                {
                    "entities": [
                        {"type": "Product", "name": "iPhone 15", "properties": {}},
                        {"type": "Brand", "name": "Apple", "properties": {}},
                        {"type": "Policy", "name": "一年保修", "properties": {}},
                    ],
                    "relations": [
                        {
                            "subject_type": "Product",
                            "subject_name": "iPhone 15",
                            "type": "BELONGS_TO",
                            "object_type": "Brand",
                            "object_name": "Apple",
                            "properties": {},
                        },
                        {
                            "subject_type": "Product",
                            "subject_name": "iPhone 15",
                            "type": "HAS_POLICY",
                            "object_type": "Policy",
                            "object_name": "一年保修",
                            "properties": {},
                        },
                    ],
                }
            ),
        )

        extractor = EntityExtractor(llm_client=mock_llm_client)
        chunks = [FakeChunk("iPhone 15 with 一年保修 by Apple", "products.md")]
        entities, relations = await extractor.extract(chunks)

        # Two different relations → both preserved
        assert len(relations) == 2

    @pytest.mark.asyncio
    async def test_aggregates_multiple_chunks(self, mock_llm_client):
        """All chunks content is included in the LLM prompt."""
        mock_llm_client.chat.return_value = LLMResponse(
            content=json.dumps({"entities": [], "relations": []}),
        )

        extractor = EntityExtractor(llm_client=mock_llm_client)
        chunks = [
            FakeChunk("iPhone 15 是苹果手机", "products.md", 0),
            FakeChunk("华为 Mate 60 是竞品", "products.md", 1),
            FakeChunk("退货政策是 7 天无理由", "policy.md", 0),
        ]
        await extractor.extract(chunks)

        call_args = mock_llm_client.chat.call_args
        if "messages" in call_args[1]:
            messages = call_args[1]["messages"]
        else:
            messages = call_args[0][0]

        user_content = messages[-1].content
        # All chunk sources should be mentioned
        assert "products.md" in user_content
        assert "iPhone 15" in user_content
        assert "华为 Mate 60" in user_content
        assert "退货政策" in user_content

    @pytest.mark.asyncio
    async def test_uses_low_temperature(self, mock_llm_client):
        """EntityExtractor uses temperature=0 for deterministic extraction."""
        mock_llm_client.chat.return_value = LLMResponse(
            content=json.dumps({"entities": [], "relations": []}),
        )

        extractor = EntityExtractor(llm_client=mock_llm_client)
        chunks = [FakeChunk("content", "test.md")]
        await extractor.extract(chunks)

        call_kwargs = mock_llm_client.chat.call_args[1]
        assert call_kwargs.get("temperature") == 0


# ── Sliding window tests ─────────────────────────


class TestSlidingWindow:
    """超过 _WINDOW_SIZE 时自动分批提取"""

    @pytest.mark.asyncio
    async def test_extract_splits_into_windows(self, mock_llm_client):
        """30 个 chunk 分 2 批调用 LLM"""
        from ecoagent.rag.extractor import _WINDOW_SIZE

        assert _WINDOW_SIZE == 15

        chunks = [FakeChunk(f"content {i}", "test.md", i) for i in range(30)]

        extractor = EntityExtractor(llm_client=mock_llm_client)
        mock_llm_client.chat.return_value = LLMResponse(
            content=json.dumps({"entities": [], "relations": []}),
        )

        await extractor.extract(chunks)

        assert mock_llm_client.chat.call_count == 2

    @pytest.mark.asyncio
    async def test_small_batch_no_window_overhead(self, mock_llm_client):
        """10 个 chunk（<=15）只调一次 LLM"""
        chunks = [FakeChunk(f"content {i}", "test.md", i) for i in range(10)]

        extractor = EntityExtractor(llm_client=mock_llm_client)
        mock_llm_client.chat.return_value = LLMResponse(
            content=json.dumps({"entities": [], "relations": []}),
        )

        await extractor.extract(chunks)

        assert mock_llm_client.chat.call_count == 1

    @pytest.mark.asyncio
    async def test_multiwindow_dedup(self, mock_llm_client):
        """跨窗口出现相同实体→全局去重"""
        side_effects = [
            LLMResponse(
                content=json.dumps(
                    {
                        "entities": [{"type": "Product", "name": "iPhone 15", "properties": {}}],
                        "relations": [],
                    }
                )
            ),
            LLMResponse(
                content=json.dumps(
                    {
                        "entities": [{"type": "Product", "name": "iPhone 15", "properties": {}}],
                        "relations": [],
                    }
                )
            ),
        ]
        mock_llm_client.chat.side_effect = side_effects

        chunks = [FakeChunk(f"content {i}", "test.md", i) for i in range(20)]
        extractor = EntityExtractor(llm_client=mock_llm_client)

        entities, relations = await extractor.extract(chunks)

        assert len(entities) == 1
        assert entities[0]["name"] == "iPhone 15"


# ── Test helpers ─────────────────────────────────


class FakeChunk:
    """Minimal Chunk-like object for testing."""

    def __init__(self, content: str, source: str = "test.md", chunk_index: int = 0):
        self.content = content
        self.source = source
        self.chunk_index = chunk_index
        self.heading_path: list[str] = []
        self.metadata: dict = {}


@pytest.fixture
def mock_llm_client():
    """Create a mock LLM client for testing."""
    import unittest.mock as mock

    client = mock.AsyncMock()
    return client
