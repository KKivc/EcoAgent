"""Tests for EntityExtractor — LLM-based entity/relation extraction.

Tests follow the VLMDescriber/GraphStore testing pattern:
- Disabled tests verify graceful skip (no LLM configured)
- Enabled tests use mocked LLM client
"""

from __future__ import annotations

import logging

import pytest

from ecoagent.rag.extractor import EntityExtractor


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


# ── Test helpers ─────────────────────────────────


class FakeChunk:
    """Minimal Chunk-like object for testing."""

    def __init__(self, content: str, source: str = "test.md", chunk_index: int = 0):
        self.content = content
        self.source = source
        self.chunk_index = chunk_index
        self.heading_path: list[str] = []
        self.metadata: dict = {}
