"""FastAPI 应用 — 入口 + 生命周期 + CORS + 健康检查。

使用方式::

    uvicorn ecoagent.api.main:app --reload

或::

    from ecoagent.api.main import app
"""
from __future__ import annotations

import logging
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ecoagent.api.routes import router as routes_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """应用生命周期管理。

    启动时：
    - 初始化数据库表（``init_db``）
    - 创建 ``data/uploads`` 目录
    - 初始化 LLM 客户端（单例）
    - 编译 Supervisor graph
    - 初始化 KBRAG
    - 初始化 trace store 和 settings

    关闭时：
    - 清理数据库连接（``close_db``）
    """
    # ── Startup ──
    from ecoagent.config import load_config
    from ecoagent.data.database import close_db, init_db
    from ecoagent.infra.llm import create_llm_client

    await init_db()
    os.makedirs("data/uploads", exist_ok=True)

    # LLM 客户端
    cfg = load_config()
    app.state.llm_client = create_llm_client(cfg)

    # Trace store
    app.state.trace_store = {}

    # Supervisor graph
    try:
        from ecoagent.agent.graph import build_supervisor_graph

        app.state.graph = build_supervisor_graph(llm_client=app.state.llm_client)
    except Exception:
        logger.warning("Failed to build supervisor graph", exc_info=True)
        app.state.graph = None

    # KBRAG
    try:
        from ecoagent.rag.kb_rag import KBRAG

        app.state.kbrag = KBRAG.from_config()
    except Exception:
        logger.warning("Failed to initialize KBRAG", exc_info=True)
        app.state.kbrag = None

    # 运行时配置（供 graph 执行上下文使用）
    app.state.cfg = cfg

    # MemoryPlugin（容错：初始化失败 = None）
    try:
        from ecoagent.agent.memory_integration import AgentMemoryPlugin

        app.state.memory_plugin = AgentMemoryPlugin(
            cfg,
            llm_client=app.state.llm_client,
        )
    except Exception:
        logger.warning("Failed to initialize AgentMemoryPlugin", exc_info=True)
        app.state.memory_plugin = None

    # MemoryTool（供 graph 内部使用，逐步取代 AgentMemoryPlugin）
    try:
        from ecoagent.infra.memory import LongTermMemory, ShortTermMemory
        from ecoagent.memory.bm25_index import BM25Index
        from ecoagent.memory.hybrid_retriever import HybridRetriever
        from ecoagent.tools.memory import MemoryTool

        # ShortTermMemory
        stm: ShortTermMemory | None = None
        try:
            import redis as redis_sync
            import redis.asyncio as aioredis

            probe = redis_sync.Redis.from_url(cfg.redis_url)
            probe.ping()
            probe.close()
            redis_client = aioredis.from_url(cfg.redis_url)
            stm = ShortTermMemory(client=redis_client)
        except Exception:
            stm = ShortTermMemory()  # fakeredis 降级

        # LongTermMemory + ChromaDB + BM25 + HybridRetriever
        ltm = None
        hybrid_retriever = None
        try:
            from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

            import chromadb

            engine = create_async_engine(cfg.database_url)
            session_factory = async_sessionmaker(engine, expire_on_commit=False)
            chroma_client = chromadb.PersistentClient(path=cfg.chroma_path)
            chroma_collection = chroma_client.get_or_create_collection(
                "ecoagent_facts",
                metadata={"hnsw:space": "cosine"},
            )
            ltm = LongTermMemory(
                session_factory=session_factory,
                chroma_collection=chroma_collection,
            )
            bm25_index = BM25Index()
            hybrid_retriever = HybridRetriever(
                chroma_collection=chroma_collection,
                bm25_index=bm25_index,
            )
            app.state._memory_engine = engine
            app.state._bm25_index = bm25_index
        except Exception:
            logger.warning("LongTermMemory init failed for MemoryTool", exc_info=True)

        app.state.memory_tool = MemoryTool(
            stm=stm,
            ltm=ltm,
            hybrid_retriever=hybrid_retriever,
        )
    except Exception:
        logger.warning("Failed to initialize MemoryTool", exc_info=True)
        app.state.memory_tool = None

    yield

    # ── Shutdown ──
    memory_plugin = getattr(app.state, "memory_plugin", None)
    if memory_plugin is not None:
        try:
            await memory_plugin.close()
        except Exception:
            logger.warning("Failed to close AgentMemoryPlugin", exc_info=True)

    # MemoryTool 清理
    memory_tool = getattr(app.state, "memory_tool", None)
    if memory_tool is not None:
        try:
            await memory_tool.stm.close()
        except Exception:
            logger.warning("MemoryTool STM close failed", exc_info=True)
    _mem_engine = getattr(app.state, "_memory_engine", None)
    if _mem_engine is not None:
        try:
            await _mem_engine.dispose()
        except Exception:
            pass
    _bm25 = getattr(app.state, "_bm25_index", None)
    if _bm25 is not None:
        try:
            await _bm25.close()
        except Exception:
            pass
    await close_db()


app = FastAPI(
    lifespan=lifespan,
    title="EcoAgent API",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8501",
        "http://localhost:8000",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_router, prefix="/api")
