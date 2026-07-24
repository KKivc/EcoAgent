"""API 依赖注入 — FastAPI Depends 函数。

用法：在 route handler 中通过 ``Depends(get_db)`` 等函数注入依赖。
"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from ecoagent.data.database import get_session_factory

logger = logging.getLogger(__name__)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """提供数据库会话的依赖注入。

    Yields:
        ``AsyncSession`` — 请求级数据库会话，请求结束后自动关闭。
    """
    factory = get_session_factory()
    async with factory() as session:
        yield session


def get_llm_client(request: Request) -> Any:
    """从 ``app.state`` 获取 LLM 客户端单例。"""
    return request.app.state.llm_client


def get_graph(request: Request) -> Any:
    """从 ``app.state`` 获取预编译的 SupervisorState graph。"""
    return request.app.state.graph


def get_trace_store(request: Request) -> dict[str, dict]:
    """从 ``app.state`` 获取 trace 存储。"""
    return request.app.state.trace_store


def get_kbrag(request: Request) -> Any:
    """从 ``app.state`` 获取 KBRAG 实例。"""
    return request.app.state.kbrag


def get_config(request: Request) -> Any:
    """从 ``app.state`` 获取运行时配置。"""
    return request.app.state.cfg


def get_memory_tool(request: Request) -> Any:
    """从 ``app.state`` 获取 MemoryTool 实例（可能为 None）。

    MemoryTool 供 graph 内部节点使用。
    """
    return getattr(request.app.state, "memory_tool", None)


def get_distiller(request: Request) -> Any:
    """从 ``app.state`` 获取 SessionDistiller 实例（可能为 None）。

    SessionDistiller 用于对话蒸馏到 L3 ChromaDB + BM25。
    """
    return getattr(request.app.state, "distiller", None)


def create_tool_registry(session: AsyncSession) -> Any:
    """创建工具注册表实例，绑定当前数据库会话。

    使用 ecoagent.tools.create_registry 注册所有业务工具
    （product_search, product_detail, order_query, kb_search 等）。

    Args:
        session: 当前请求的数据库会话。

    Returns:
        ``ToolRegistry`` 实例。
    """
    from ecoagent.tools import create_registry as _build_registry

    return _build_registry(session)
