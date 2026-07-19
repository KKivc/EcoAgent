"""Tests for GraphStore — Neo4j-backed entity/relation storage.

Tests follow the VLMDescriber testing pattern:
- Missing config tests verify graceful skip (no API key / no URI)
- Enabled tests use mocked neo4j driver
"""

from __future__ import annotations

import logging

import pytest

from ecoagent.rag.graph_store import GraphStore


class TestGraphStoreDisabled:
    """Tests when Neo4j URI is NOT configured — graceful skip."""

    def test_init_disabled_when_uri_empty(self):
        """Empty neo4j_uri → _enabled = False."""
        store = GraphStore(uri="")
        assert not store._enabled

    def test_init_disabled_when_uri_none(self):
        """None neo4j_uri → _enabled = False."""
        store = GraphStore(uri=None)  # type: ignore[arg-type]
        assert not store._enabled

    def test_disabled_methods_return_empty(self):
        """All public methods return [] / 0 when disabled."""
        store = GraphStore(uri="")
        assert store.query_entities() == []
        assert store.query_related("Product", "iPhone") == []
        assert store.close() is None

    def test_warning_logged_when_uri_empty(self, caplog):
        """Warning is logged when Neo4j URI is not configured."""
        caplog.set_level(logging.WARNING)
        GraphStore(uri="")
        assert "NEO4J_URI" in caplog.text


class TestGraphStoreConstructor:
    """Tests for GraphStore construction with a valid URI."""

    def test_init_enabled_with_uri(self, monkeypatch):
        """Valid URI string → _enabled = True."""
        _mock_neo4j_driver()

        store = GraphStore(uri="bolt://localhost:7687", user="neo4j", password="test")
        assert store._enabled

    def test_init_stores_params(self, monkeypatch):
        """Constructor stores uri/user/password."""
        _mock_neo4j_driver()

        store = GraphStore(
            uri="bolt://localhost:7687",
            user="neo4j",
            password="test123",
        )
        assert store._uri == "bolt://localhost:7687"
        assert store._user == "neo4j"
        assert store._password == "test123"

    def test_init_connection_failure_sets_disabled(self, monkeypatch):
        """Connection failure → _enabled = False, graceful skip."""
        _mock_neo4j_driver(side_effect=ConnectionError("Neo4j refused"))

        store = GraphStore(uri="bolt://localhost:7687")
        assert not store._enabled
        assert store._driver is None

    def test_close_releases_driver(self, graph_store):
        """close() sets driver to None."""
        store = graph_store
        assert store._driver is not None
        store.close()
        assert store._driver is None

    def test_close_idempotent(self, graph_store):
        """Calling close() twice does not crash."""
        store = graph_store
        store.close()
        store.close()  # should not raise

    def test_from_config_with_env(self, monkeypatch):
        """from_config() reads env vars."""
        _mock_neo4j_driver()
        monkeypatch.setenv("NEO4J_URI", "bolt://localhost:7687")
        monkeypatch.setenv("NEO4J_USER", "test_user")
        monkeypatch.setenv("NEO4J_PASSWORD", "test_pass")
        store = GraphStore.from_config()
        assert store._uri == "bolt://localhost:7687"
        assert store._user == "test_user"

    def test_from_config_disabled_when_no_uri(self, monkeypatch, clear_env):
        """from_config() returns disabled GraphStore when NEO4J_URI unset."""
        store = GraphStore.from_config()
        assert not store._enabled


# ── Mock helpers ──────────────────────────────────────────────


def _mock_neo4j_driver(side_effect=None):
    """Monkey-patch neo4j.GraphDatabase.driver to return a MagicMock.

    Use ``side_effect`` to simulate connection failure::

        _mock_neo4j_driver(side_effect=ConnectionError("..."))
        store = GraphStore(uri="bolt://...")
        assert not store._enabled
    """
    import unittest.mock as mock

    mock_instance = mock.MagicMock()
    if side_effect:
        mock_instance.verify_connectivity.side_effect = side_effect

    patcher = mock.patch("neo4j.GraphDatabase.driver", return_value=mock_instance)
    patcher.start()

    class PatcherContext:
        def __enter__(self2):
            return mock_instance

        def __exit__(self2, *args):
            patcher.stop()

    return PatcherContext()


# ── Conftest-style fixtures for this module ──────────────────────


@pytest.fixture
def graph_store():
    """Create a GraphStore with mocked neo4j driver."""
    with _mock_neo4j_driver():
        store = GraphStore(
            uri="bolt://localhost:7687", user="neo4j", password="test"
        )
        yield store
        store.close()
