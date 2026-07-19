"""测试配置 — conftest.py"""

import pytest


@pytest.fixture
def clear_env(monkeypatch):
    """清除 LLM/DB/Neo4j 相关环境变量，确保测试隔离。"""
    for key in (
        "OPENCODE_API_KEY",
        "LLM_API_KEY",
        "LLM_BASE_URL",
        "LLM_MODEL",
        "DATABASE_URL",
        "REDIS_URL",
        "CHROMA_PATH",
        "NEO4J_URI",
        "NEO4J_USER",
        "NEO4J_PASSWORD",
        "SILICONFLOW_API_KEY",
        "EMBEDDING_BASE_URL",
        "RERANKER_BASE_URL",
    ):
        monkeypatch.delenv(key, raising=False)
    return monkeypatch
