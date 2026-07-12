"""测试 — MembershipQueryTool"""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from ecoagent.data.models import Base, User
from ecoagent.tools.membership import MembershipQueryTool
from ecoagent.tools.registry import ToolRegistry

TEST_DB_URL = "sqlite+aiosqlite://"


@pytest_asyncio.fixture
async def seeded_session():
    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        s.add_all(
            [
                User(id=1, name="张三", level="platinum"),
                User(id=2, name="李四", level="gold"),
                User(id=3, name="王五", level="regular"),
            ]
        )
        await s.flush()
        yield s
    await engine.dispose()


@pytest_asyncio.fixture
async def member_tool(seeded_session):
    return MembershipQueryTool(session=seeded_session)


# ── MembershipQueryTool ──────────────────────────


def test_member_tool_spec(member_tool):
    """MembershipQueryTool 的 spec 定义正确"""
    spec = member_tool.spec
    assert spec.name == "membership_query"
    assert spec.description
    assert "user_id" in spec.args_schema["properties"]
    assert spec.args_schema["properties"]["user_id"]["default"] == 1


@pytest.mark.asyncio
async def test_member_query_found(member_tool):
    """查询存在的会员信息"""
    result = await member_tool.execute(user_id=1)
    assert "张三" in result
    assert "铂金" in result or "platinum" in result


@pytest.mark.asyncio
async def test_member_query_default_user(member_tool):
    """不传 user_id 时默认查询用户 1"""
    result = await member_tool.execute()
    assert "张三" in result


@pytest.mark.asyncio
async def test_member_query_not_found(member_tool):
    """不存在的用户返回提示"""
    result = await member_tool.execute(user_id=99999)
    assert "不存在" in result or "未找到" in result


@pytest.mark.asyncio
async def test_member_query_invalid_id(member_tool):
    """无效 ID 返回提示"""
    result = await member_tool.execute(user_id=-1)
    assert "不存在" in result or "未找到" in result or "无效" in result


# ── Registry integration ──────────────────────────


@pytest.mark.asyncio
async def test_register_and_execute_via_registry(seeded_session):
    """工具通过 Registry 注册后可以正常执行"""
    registry = ToolRegistry()
    registry.register(MembershipQueryTool(session=seeded_session))

    result = await registry.execute("membership_query", user_id=2)
    assert "李四" in result
    assert "金牌" in result or "gold" in result
