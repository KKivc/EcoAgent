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


class TestEntityOperations:
    """Tests for entity CRUD operations with mocked driver."""

    def test_upsert_entity_returns_id(self, graph_store):
        """upsert_entity() returns the node ID from Neo4j."""
        store = graph_store
        # configure mock to return a node ID
        store._driver.execute_query.return_value = (
            [{"node_id": 42}],
            None,
            None,
        )
        nid = store.upsert_entity("Product", "iPhone 15")
        assert nid == 42

    def test_upsert_entity_calls_merge(self, graph_store):
        """upsert_entity() sends MERGE Cypher query."""
        store = graph_store
        store._driver.execute_query.return_value = ([{"node_id": 1}], None, None)

        store.upsert_entity("Product", "iPhone 15", {"price": 699})

        call_args = store._driver.execute_query.call_args
        query = call_args[0][0]
        assert "MERGE" in query.upper()
        assert ":Entity" in query

    def test_upsert_entity_passes_params(self, graph_store):
        """upsert_entity() passes type, name, and props as params."""
        store = graph_store
        store._driver.execute_query.return_value = ([{"node_id": 1}], None, None)

        store.upsert_entity("Product", "iPhone 15", {"price": 699})

        call_kwargs = store._driver.execute_query.call_args[1]
        assert call_kwargs["entity_type"] == "Product"
        assert call_kwargs["name"] == "iPhone 15"
        assert call_kwargs["props"]["price"] == 699

    def test_upsert_entity_disabled_returns_zero(self):
        """When disabled, upsert_entity() returns 0."""
        store = GraphStore(uri="")
        assert store.upsert_entity("Product", "test") == 0

    def test_query_entities_returns_list(self, graph_store):
        """query_entities() returns parsed entity dicts."""
        store = graph_store
        store._driver.execute_query.return_value = (
            [
                {
                    "node_id": 1,
                    "type": "Product",
                    "name": "iPhone 15",
                    "props": {"price": 699, "color": "black"},
                },
                {
                    "node_id": 2,
                    "type": "Product",
                    "name": "iPhone 15 Pro",
                    "props": {"price": 999},
                },
            ],
            None,
            None,
        )

        results = store.query_entities("Product")
        assert len(results) == 2
        assert results[0]["id"] == 1
        assert results[0]["type"] == "Product"
        assert results[0]["name"] == "iPhone 15"
        assert results[0]["properties"]["price"] == 699
        assert "type" not in results[0]["properties"]  # filtered out
        assert "name" not in results[0]["properties"]  # filtered out

    def test_query_entities_with_name_filter(self, graph_store):
        """query_entities(name=...) filters results."""
        store = graph_store
        store._driver.execute_query.return_value = (
            [
                {
                    "node_id": 1,
                    "type": "Product",
                    "name": "iPhone 15",
                    "props": {},
                },
            ],
            None,
            None,
        )

        results = store.query_entities(entity_type="Product", name="iPhone 15")
        assert len(results) == 1
        assert results[0]["name"] == "iPhone 15"

        call_kwargs = store._driver.execute_query.call_args[1]
        assert call_kwargs["entity_type"] == "Product"
        assert call_kwargs["name"] == "iPhone 15"

    def test_query_entities_empty_result(self, graph_store):
        """query_entities() returns empty list when no matches."""
        store = graph_store
        store._driver.execute_query.return_value = ([], None, None)

        assert store.query_entities("UnknownType") == []

    def test_query_entities_disabled_returns_empty(self):
        """When disabled, query_entities() returns []."""
        store = GraphStore(uri="")
        assert store.query_entities() == []


class TestRelationOperations:
    """Tests for relation CRUD operations with mocked driver."""

    def test_upsert_relation_returns_true(self, graph_store):
        """upsert_relation() returns True on success."""
        store = graph_store
        store._driver.execute_query.return_value = ([], None, None)

        result = store.upsert_relation(
            "Product", "iPhone 15", "BELONGS_TO", "Category", "手机"
        )
        assert result is True

    def test_upsert_relation_sends_cypher(self, graph_store):
        """upsert_relation() sends MATCH/MERGE Cypher query."""
        store = graph_store
        store._driver.execute_query.return_value = ([], None, None)

        store.upsert_relation(
            "Product", "iPhone 15", "BELONGS_TO", "Category", "手机"
        )

        call_args = store._driver.execute_query.call_args
        query = call_args[0][0]
        assert "MATCH (s:Entity" in query
        assert "MATCH (o:Entity" in query
        assert "MERGE (s)-[r:" in query

    def test_upsert_relation_passes_params(self, graph_store):
        """upsert_relation() passes type, name params correctly."""
        store = graph_store
        store._driver.execute_query.return_value = ([], None, None)

        store.upsert_relation(
            "Product", "iPhone 15", "BELONGS_TO", "Category", "手机",
            {"since": "2024"},
        )

        call_kwargs = store._driver.execute_query.call_args[1]
        assert call_kwargs["subj_type"] == "Product"
        assert call_kwargs["subj_name"] == "iPhone 15"
        assert call_kwargs["obj_type"] == "Category"
        assert call_kwargs["obj_name"] == "手机"
        assert call_kwargs["props"]["since"] == "2024"

    def test_upsert_relation_disabled_returns_false(self):
        """When disabled, upsert_relation() returns False."""
        store = GraphStore(uri="")
        result = store.upsert_relation("P", "a", "R", "P", "b")
        assert result is False

    def test_query_related_returns_list(self, graph_store):
        """query_related() returns parsed relation dicts."""
        store = graph_store
        store._driver.execute_query.return_value = (
            [
                {
                    "subject_type": "Product",
                    "subject_name": "iPhone 15",
                    "relation_type": "BELONGS_TO",
                    "object_type": "Category",
                    "object_name": "手机",
                    "props": {},
                },
            ],
            None,
            None,
        )

        results = store.query_related("Product", "iPhone 15")
        assert len(results) == 1
        assert results[0]["subject_type"] == "Product"
        assert results[0]["relation_type"] == "BELONGS_TO"
        assert results[0]["object_name"] == "手机"

    def test_query_related_with_rel_types(self, graph_store):
        """query_related(rel_types=...) filters by relationship type."""
        store = graph_store
        store._driver.execute_query.return_value = ([], None, None)

        store.query_related(
            "Product", "iPhone 15", rel_types=["BELONGS_TO", "HAS_POLICY"]
        )

        call_args = store._driver.execute_query.call_args
        query = call_args[0][0]
        # Cypher relationship type filter syntax
        assert "BELONGS_TO|HAS_POLICY" in query

    def test_query_related_with_depth(self, graph_store):
        """query_related(depth=N) uses variable-length Cypher match."""
        store = graph_store
        store._driver.execute_query.return_value = ([], None, None)

        store.query_related("Product", "iPhone 15", depth=2)

        call_args = store._driver.execute_query.call_args
        query = call_args[0][0]
        assert "*1..$depth" in query

    def test_query_related_disabled_returns_empty(self):
        """When disabled, query_related() returns []."""
        store = GraphStore(uri="")
        assert store.query_related("Product", "test") == []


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
