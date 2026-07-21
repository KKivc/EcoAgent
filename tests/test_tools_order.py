"""测试 — OrderQueryTool / OrderReturnTool"""

import asyncio

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from ecoagent.data.models import Base, Order
from ecoagent.tools import cancel_order
from ecoagent.tools.order import OrderQueryTool, OrderReturnTool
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
                Order(
                    order_no="ORD-001",
                    user_id=1,
                    product_id=1,
                    quantity=1,
                    total_price=6999.0,
                    status="pending",
                ),
                Order(
                    order_no="ORD-002",
                    user_id=1,
                    product_id=2,
                    quantity=2,
                    total_price=7998.0,
                    status="shipped",
                ),
                Order(
                    order_no="ORD-003",
                    user_id=2,
                    product_id=3,
                    quantity=1,
                    total_price=4999.0,
                    status="delivered",
                ),
                Order(
                    order_no="ORD-004",
                    user_id=2,
                    product_id=1,
                    quantity=1,
                    total_price=6999.0,
                    status="returned",
                ),
            ]
        )
        await s.flush()
        yield s
    await engine.dispose()


@pytest_asyncio.fixture
async def query_tool(seeded_session):
    return OrderQueryTool(session=seeded_session)


@pytest_asyncio.fixture
async def return_tool(seeded_session):
    return OrderReturnTool(session=seeded_session)


# ── OrderQueryTool ────────────────────────────────


def test_query_tool_spec(query_tool):
    """OrderQueryTool 的 spec 定义正确"""
    spec = query_tool.spec
    assert spec.name == "order_query"
    assert spec.description
    assert "order_no" in spec.args_schema["properties"]
    assert "user_id" in spec.args_schema["properties"]
    assert "order_no" in spec.args_schema["required"]


@pytest.mark.asyncio
async def test_query_by_order_no(query_tool):
    """按订单号查询订单"""
    result = await query_tool.execute(order_no="ORD-001")
    assert "ORD-001" in result
    assert "pending" in result or "待处理" in result
    assert "6999" in result


@pytest.mark.asyncio
async def test_query_not_found(query_tool):
    """不存在的订单号返回提示"""
    result = await query_tool.execute(order_no="ORD-NONEXISTENT")
    assert "不存在" in result or "未找到" in result


@pytest.mark.asyncio
async def test_query_by_user_id(seeded_session):
    """按用户 ID 查询订单列表"""
    tool = OrderQueryTool(session=seeded_session)
    result = await tool.execute(user_id=1)
    assert "ORD-001" in result
    assert "ORD-002" in result
    assert "ORD-003" not in result


@pytest.mark.asyncio
async def test_query_user_no_orders(seeded_session):
    """无订单的用户返回提示"""
    tool = OrderQueryTool(session=seeded_session)
    result = await tool.execute(user_id=99999)
    assert "没有" in result or "无" in result or "未找到" in result


# ── OrderReturnTool ───────────────────────────────


def test_return_tool_spec(return_tool):
    """OrderReturnTool 的 spec 定义正确"""
    spec = return_tool.spec
    assert spec.name == "order_return"
    assert spec.description
    assert "order_no" in spec.args_schema["properties"]
    assert "order_no" in spec.args_schema["required"]


@pytest.mark.asyncio
async def test_return_pending_order(return_tool):
    """待处理订单显示可取消"""
    result = await return_tool.execute(order_no="ORD-001")
    assert "ORD-001" in result
    assert "取消" in result or "cancel" in result.lower()


@pytest.mark.asyncio
async def test_return_shipped_order(return_tool):
    """已发货订单显示退换货指引"""
    result = await return_tool.execute(order_no="ORD-002")
    assert "ORD-002" in result
    assert "退货" in result or "退换" in result


@pytest.mark.asyncio
async def test_return_delivered_order(return_tool):
    """已送达订单显示退换货指引"""
    result = await return_tool.execute(order_no="ORD-003")
    assert "ORD-003" in result
    assert "退货" in result or "退换" in result


@pytest.mark.asyncio
async def test_return_already_returned(return_tool):
    """已退货订单提示已退货"""
    result = await return_tool.execute(order_no="ORD-004")
    assert "已退货" in result or "returned" in result.lower()


@pytest.mark.asyncio
async def test_return_not_found(return_tool):
    """不存在的订单返回提示"""
    result = await return_tool.execute(order_no="ORD-NONEXISTENT")
    assert "不存在" in result or "未找到" in result


# ── Registry integration ──────────────────────────


@pytest.mark.asyncio
async def test_register_and_execute_via_registry(seeded_session):
    """工具通过 Registry 注册后可以正常执行"""
    registry = ToolRegistry()
    registry.register(OrderQueryTool(session=seeded_session))
    registry.register(OrderReturnTool(session=seeded_session))

    result = await registry.execute("order_query", user_id=2)
    assert "ORD-003" in result

    result2 = await registry.execute("order_return", order_no="ORD-002")
    assert "退货" in result2 or "退换" in result2


# ── 并发取消竞争测试 ─────────────────────────


@pytest_asyncio.fixture
async def seeded_session_factory():
    """创建独立的 session factory，用于并发测试。"""
    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        # 插入种子数据
        s.add_all(
            [
                Order(
                    order_no="ORD-001",
                    user_id=1,
                    product_id=1,
                    quantity=1,
                    total_price=6999.0,
                    status="pending",
                ),
                Order(
                    order_no="ORD-002",
                    user_id=1,
                    product_id=2,
                    quantity=2,
                    total_price=7998.0,
                    status="shipped",
                ),
            ]
        )
        await s.flush()
        yield factory
    await engine.dispose()


@pytest.mark.asyncio
async def test_cancel_order_concurrent(seeded_session_factory):
    """两个并发取消请求仅第一个成功（原子 UPDATE 竞争保护）。"""
    async with seeded_session_factory() as s1:
        async with seeded_session_factory() as s2:
            result1, result2 = await asyncio.gather(
                cancel_order(s1, "ORD-001"),
                cancel_order(s2, "ORD-001"),
            )

    successes = [r for r in (result1, result2) if r[0] is True]
    failures = [r for r in (result1, result2) if r[0] is False]

    assert len(successes) == 1, f"期望 1 个成功，实际 {len(successes)}"
    assert len(failures) == 1, f"期望 1 个失败，实际 {len(failures)}"
    assert "已成功" in successes[0][1]
    assert "不可取消" in failures[0][1] or "状态已变更" in failures[0][1]
