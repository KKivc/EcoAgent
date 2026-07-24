"""配置加载模块 — 从环境变量读取配置"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass
class Config:
    """EcoAgent 全局配置"""

    # LLM
    llm_api_key: str = ""
    llm_base_url: str = "https://opencode.ai/zen/go/v1"
    llm_model: str = "deepseek-v4-flash"
    llm_provider: str = "openai"

    # LLM-as-Judge
    judge_api_key: str = ""
    judge_base_url: str = "https://api.siliconflow.cn/v1"
    judge_model: str = "Qwen/Qwen3-30B"

    # Embedding
    embedding_api_key: str = ""
    embedding_base_url: str = "https://api.siliconflow.cn/v1"
    embedding_model: str = "BAAI/bge-large-zh-v1.5"

    # Reranker
    reranker_api_key: str = ""
    reranker_base_url: str = "https://api.siliconflow.cn/v1"
    reranker_model: str = "BAAI/bge-reranker-v2-m3"

    # Qwen-VL
    qwen_vl_api_key: str = ""
    qwen_vl_base_url: str = (
        "https://llm-g17ihm9quj4rg5vk.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
    )
    qwen_vl_model: str = "qwen-image-2.0-pro-2026-04-22"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Neo4j
    neo4j_uri: str = ""
    neo4j_user: str = "neo4j"
    neo4j_password: str = "ecoagent2024"

    # ChromaDB
    chroma_path: str = "data/chromadb"

    # Database
    database_url: str = "sqlite+aiosqlite:///data/ecoagent.db?mode=wal"


def load_config() -> Config:
    """从环境变量加载配置，缺失的 key 保持默认值。"""
    return Config(
        llm_api_key=os.getenv("OPENCODE_API_KEY", ""),
        llm_base_url=os.getenv("LLM_BASE_URL", "https://opencode.ai/zen/go/v1"),
        llm_model=os.getenv("LLM_MODEL", "deepseek-v4-flash"),
        llm_provider=os.getenv("LLM_PROVIDER", "openai"),
        judge_api_key=os.getenv("JUDGE_API_KEY", ""),
        judge_base_url=os.getenv("JUDGE_BASE_URL", "https://api.siliconflow.cn/v1"),
        judge_model=os.getenv("JUDGE_MODEL", "Qwen/Qwen3-30B"),
        embedding_api_key=os.getenv("SILICONFLOW_API_KEY", ""),
        embedding_base_url=os.getenv("EMBEDDING_BASE_URL", "https://api.siliconflow.cn/v1"),
        embedding_model=os.getenv("EMBEDDING_MODEL", "BAAI/bge-large-zh-v1.5"),
        reranker_api_key=os.getenv("SILICONFLOW_API_KEY", ""),
        reranker_base_url=os.getenv("RERANKER_BASE_URL", "https://api.siliconflow.cn/v1"),
        reranker_model=os.getenv("RERANKER_MODEL", "BAAI/bge-reranker-v2-m3"),
        qwen_vl_api_key=os.getenv("DASHSCOPE_API_KEY", ""),
        qwen_vl_base_url=os.getenv(
            "QWEN_VL_BASE_URL",
            "https://llm-g17ihm9quj4rg5vk.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
        ),
        qwen_vl_model=os.getenv("QWEN_VL_MODEL", "qwen-image-2.0-pro-2026-04-22"),
        redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        neo4j_uri=os.getenv("NEO4J_URI", ""),
        neo4j_user=os.getenv("NEO4J_USER", "neo4j"),
        neo4j_password=os.getenv("NEO4J_PASSWORD", "ecoagent2024"),
        chroma_path=os.getenv("CHROMA_PATH", "data/chromadb"),
        database_url=os.getenv("DATABASE_URL", "sqlite+aiosqlite:///data/ecoagent.db?mode=wal"),
    )
