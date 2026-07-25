"""异步数据库引擎 + 会话工厂"""

from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from ecoagent.config import load_config

_engine = None
_session_factory = None


def get_engine():
    """获取全局异步引擎（懒初始化）。"""
    global _engine
    if _engine is None:
        cfg = load_config()
        _engine = create_async_engine(
            cfg.database_url,
            pool_size=20,   # 池里最多 20 个连接
            max_overflow=10, # 偶尔爆发时还可以再多 10 个
            pool_timeout=30,
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """获取全局异步会话工厂。"""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            get_engine(),
            expire_on_commit=False,
        )
    return _session_factory


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """依赖注入用的会话生成器。"""
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def init_db():
    """创建所有表（如果尚不存在）。"""
    from ecoagent.data.models import Base

    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_db():
    """关闭数据库引擎。"""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None
