"""Neo4j GraphStore — entity/relation graph storage for KBRAG.

Gracefully degrades when Neo4j is not configured or unavailable,
returning empty results without raising exceptions.

Usage:
    store = GraphStore.from_config()           # via env vars
    nid = store.upsert_entity("Product", "iPhone 15")
    rel = store.upsert_relation(...)
    entities = store.query_entities("Product")
    related = store.query_related("Product", "iPhone 15")
    store.close()
"""

from __future__ import annotations

import logging
from typing import Any

from ecoagent.rag.extractor import RelationType

# 抑制 Neo4j 5.x 中 id() 弃用警告（功能不受影响）
logging.getLogger("neo4j.notifications").setLevel(logging.ERROR)

logger = logging.getLogger(__name__)


VALID_RELATION_TYPES: frozenset[str] = frozenset(r.value for r in RelationType)


class GraphStore:
    """Neo4j-backed graph storage for entities and relations.

    When ``uri`` is empty or connection fails, all operations silently
    return empty results — no exceptions are raised.
    """

    def __init__(
        self,
        uri: str = "",
        user: str = "neo4j",
        password: str = "",
    ):
        self._uri = uri
        self._user = user
        self._password = password
        self._driver: Any = None
        self._enabled: bool = False
        self._check_enabled()

    # ── Public API ────────────────────────────────────────────

    @classmethod
    def from_config(cls) -> GraphStore:
        """Create a :class:`GraphStore` from environment configuration.

        Shortcut that calls ``load_config()`` and passes Neo4j settings
        to the constructor.  Use this in production code::

            store = GraphStore.from_config()

        For tests, construct directly with the desired parameters.
        """
        from ecoagent.config import load_config

        cfg = load_config()
        return cls(
            uri=cfg.neo4j_uri,
            user=cfg.neo4j_user,
            password=cfg.neo4j_password,
        )

    def upsert_entity(
        self,
        entity_type: str,
        name: str,
        properties: dict | None = None,
    ) -> int:
        """Create or update an entity node.

        Returns the internal node ID (0 if disabled).
        """
        if not self._enabled:
            return 0

        driver = self._get_driver()
        if driver is None:
            return 0

        props = dict(properties or {})
        props["type"] = entity_type
        props["name"] = name

        records, _, _ = driver.execute_query(
            (
                "MERGE (n:Entity {type: $entity_type, name: $name}) "
                "SET n += $props "
                "RETURN id(n) AS node_id"
            ),
            entity_type=entity_type,
            name=name,
            props=props,
        )
        return records[0]["node_id"] if records else 0

    def upsert_relation(
        self,
        subject_type: str,  # 实体起点类型
        subject_name: str,  # 实体起点名称
        relation_type: str,  # 关系类型
        object_type: str,  # 实体目标类型
        object_name: str,  # 实体目标名称
        properties: dict | None = None,  # 关系自身的属性（
    ) -> bool:
        """Create or update a relation between two entities.

        Returns True on success, False if disabled or failed.
        """
        if not self._enabled:
            return False

        driver = self._get_driver()
        if driver is None:
            return False

        if relation_type not in VALID_RELATION_TYPES:
            logger.warning("Invalid relation type: %s; ignored.", relation_type)
            return False

        # Defense in depth: ensure no backtick (Cypher injection vector)
        if "`" in relation_type or ";" in relation_type:
            logger.warning("Suspicious characters in relation_type %r; ignored.", relation_type)
            return False

        props = dict(properties or {})

        # Note: Neo4j does not support parameterized relationship types,
        # so we use f-string after validation against VALID_RELATION_TYPES.
        # This is safe because VALID_RELATION_TYPES is a frozen set of
        # hard-coded enum values.
        driver.execute_query(
            (
                "MATCH (s:Entity {type: $subj_type, name: $subj_name}) "
                "MATCH (o:Entity {type: $obj_type, name: $obj_name}) "
                f"MERGE (s)-[r:{relation_type}]->(o) "
                "SET r += $props"
            ),
            subj_type=subject_type,
            subj_name=subject_name,
            obj_type=object_type,
            obj_name=object_name,
            props=props,
        )
        return True

    def query_entities(
        self,
        entity_type: str | None = None,
        name: str | None = None,
    ) -> list[dict]:
        """Query entities matching the given filters.

        Returns a list of dicts with keys ``id``, ``type``, ``name``,
        and ``properties``.
        """
        if not self._enabled:
            return []

        driver = self._get_driver()
        if driver is None:
            return []

        where_clauses = []
        params: dict[str, Any] = {}
        if entity_type is not None:
            where_clauses.append("n.type = $entity_type")
            params["entity_type"] = entity_type
        if name is not None:
            where_clauses.append("n.name = $name")
            params["name"] = name

        where_str = " AND ".join(where_clauses) if where_clauses else "true"

        records, _, _ = driver.execute_query(
            (
                "MATCH (n:Entity) "
                f"WHERE {where_str} "
                "RETURN id(n) AS node_id, n.type AS type, "
                "n.name AS name, properties(n) AS props"
            ),
            **params,
        )
        return [
            {
                "id": rec["node_id"],
                "type": rec["type"],
                "name": rec["name"],
                "properties": {k: v for k, v in rec["props"].items() if k not in ("type", "name")},
            }
            for rec in records
        ]

    def query_related(
        self,
        entity_type: str,  # 实体起点类型
        name: str,  # 实体起点名称
        rel_types: list[str] | None = None,  # 可选过滤
        depth: int = 2,  # 查询深度 depth=1 只看直接邻居，depth=2 看"朋友的朋友"
    ) -> list[dict]:
        """Query entities related to the given entity.

        Returns a list of dicts describing each relationship found.
        """
        if not self._enabled:
            return []

        driver = self._get_driver()
        if driver is None:
            return []

        params: dict[str, Any] = {
            "entity_type": entity_type,
            "name": name,
        }

        rel_filter = ""
        if rel_types:
            rel_filter = ":" + "|".join(rel_types)

        if depth == 1:
            query = (
                "MATCH (s:Entity {type: $entity_type, name: $name})"
                f"-[r{rel_filter}]->(o:Entity) "
                "RETURN s.type AS subject_type, s.name AS subject_name, "
                "type(r) AS relation_type, "
                "o.type AS object_type, o.name AS object_name, "
                "properties(r) AS props"
            )
        else:
            query = (
                "MATCH (s:Entity {type: $entity_type, name: $name})"
                f"-[r{rel_filter}*1..$depth]->(o:Entity) "
                "RETURN s.type AS subject_type, s.name AS subject_name, "
                "type(last(r)) AS relation_type, "
                "o.type AS object_type, o.name AS object_name, "
                "properties(last(r)) AS props"
            )
            params["depth"] = depth

        records, _, _ = driver.execute_query(query, **params)
        return [
            {
                "subject_type": rec["subject_type"],
                "subject_name": rec["subject_name"],
                "relation_type": rec["relation_type"],
                "object_type": rec["object_type"],
                "object_name": rec["object_name"],
                "properties": {k: v for k, v in rec["props"].items()},
            }
            for rec in records
        ]

    def close(self) -> None:
        """Release the Neo4j driver connection."""
        if self._driver is not None:
            self._driver.close()
            self._driver = None

    # ── Internals ─────────────────────────────────────────────

    def _check_enabled(self) -> None:
        """Check configuration and cache the result.

        Logs a warning only at construction time, not on every call.
        """
        if not self._uri:
            logger.warning(
                "NEO4J_URI not set; graph features disabled. Set NEO4J_URI env var to enable."
            )
            return

        try:
            import neo4j

            driver = neo4j.GraphDatabase.driver(
                self._uri,
                auth=(self._user, self._password),
            )
            # Verify connectivity before marking enabled
            driver.verify_connectivity()
            self._driver = driver
            self._enabled = True
        except Exception as exc:
            logger.warning(
                "Neo4j connection failed (%s); graph features disabled.",
                exc,
            )
            self._enabled = False
            self._driver = None

    def _get_driver(self):
        """Return the neo4j driver, or None if disabled/unavailable."""
        return self._driver
