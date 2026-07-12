"""测试 — tools 层（工具注册与执行）"""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ecoagent.data.models import Base, Order, Product
from ecoagent.tools import (
    TOOL_DEFINITIONS,
    cancel_order,
    get_order_status,
    get_product_detail,
    get_user_orders,
    search_products,
)

TEST_DB_URL = "sqlite+aiosqlite://"


def _seed_data(session: AsyncSession):
    """插入测试数据"""
    session.add_all(
        [
            Product(
                id=1,
                name="华为Mate50手机",
                description="高端旗舰手机",
                price=6999.0,
                original_price=7999.0,
                category="手机",
                brand="华为",
                stock=10,
                rating=4.8,
            ),
            Product(
                id=2,
                name="小米14手机",
                description="性价比旗舰手机",
                price=3999.0,
                original_price=4299.0,
                category="手机",
                brand="小米",
                stock=20,
                rating=4.5,
            ),
            Product(
                id=3,
                name="华为MatePad平板",
                description="旗舰平板电脑",
                price=4999.0,
                original_price=5499.0,
                category="平板",
                brand="华为",
                stock=5,
                rating=4.6,
            ),
            Product(
                id=4,
                name="蓝牙耳机",
                description="无线降噪耳机",
                price=299.0,
                original_price=399.0,
                category="配件",
                brand="小米",
                stock=50,
                rating=4.3,
            ),
        ]
    )


@pytest_asyncio.fixture
async def seeded_session():
    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        _seed_data(s)
        await s.flush()
        yield s

    await engine.dispose()


# ── TOOL_DEFINITIONS ─────────────────────────────────


def test_tool_definitions_are_valid():
    """所有工具定义包含 OpenAI 兼容的 schema"""
    assert isinstance(TOOL_DEFINITIONS, list)
    assert len(TOOL_DEFINITIONS) > 0

    for tool in TOOL_DEFINITIONS:
        assert tool["type"] == "function"
        assert "name" in tool["function"]
        assert "description" in tool["function"]
        assert "parameters" in tool["function"]
        assert tool["function"]["parameters"]["type"] == "object"


def test_tool_definitions_include_required_tools():
    """包含预定义的核心工具"""
    names = {t["function"]["name"] for t in TOOL_DEFINITIONS}
    assert "search_products" in names
    assert "get_product_detail" in names
    assert "get_order_status" in names
    assert "get_user_orders" in names
    assert "cancel_order" in names


# ── search_products ────────────────────────────────


@pytest.mark.asyncio
async def test_search_products_by_keyword(seeded_session):
    """按关键词搜索商品"""
    results = await search_products(seeded_session, keyword="手机")
    assert len(results) > 0
    for p in results:
        assert "手机" in p.name or "手机" in p.description


@pytest.mark.asyncio
async def test_search_products_no_results(seeded_session):
    """无匹配结果返回空列表"""
    results = await search_products(seeded_session, keyword="zzz_inexistent_x99")
    assert results == []


# ── get_product_detail ────────────────────────────


@pytest.mark.asyncio
async def test_get_product_detail_found(seeded_session):
    """获取存在的商品详情"""
    product = await get_product_detail(seeded_session, product_id=1)
    assert product is not None
    assert product.id == 1
    assert product.name == "华为Mate50手机"


@pytest.mark.asyncio
async def test_get_product_detail_not_found(seeded_session):
    """不存在的商品返回 None"""
    product = await get_product_detail(seeded_session, product_id=99999)
    assert product is None


# ── get_order_status ──────────────────────────────


@pytest.mark.asyncio
async def test_get_order_status_found(seeded_session):
    """查询存在的订单状态"""
    order = Order(
        order_no="ORD-001",
        user_id=1,
        product_id=1,
        quantity=1,
        total_price=6999.0,
        status="pending",
    )
    seeded_session.add(order)
    await seeded_session.flush()

    result = await get_order_status(seeded_session, order_no="ORD-001")
    assert result is not None
    assert result.order_no == "ORD-001"
    assert result.status == "pending"


@pytest.mark.asyncio
async def test_get_order_status_not_found(seeded_session):
    """不存在的订单号返回 None"""
    result = await get_order_status(seeded_session, order_no="ORD-NONEXISTENT")
    assert result is None


# ── get_user_orders ───────────────────────────────


@pytest.mark.asyncio
async def test_get_user_orders_found(seeded_session):
    """查询用户的所有订单"""
    seeded_session.add_all(
        [
            Order(
                order_no="U1-O1",
                user_id=1,
                product_id=1,
                quantity=1,
                total_price=6999.0,
                status="pending",
            ),
            Order(
                order_no="U1-O2",
                user_id=1,
                product_id=2,
                quantity=2,
                total_price=7998.0,
                status="shipped",
            ),
        ]
    )
    await seeded_session.flush()

    orders = await get_user_orders(seeded_session, user_id=1)
    assert len(orders) == 2
    for o in orders:
        assert o.user_id == 1


@pytest.mark.asyncio
async def test_get_user_orders_not_found(seeded_session):
    """不存在的用户返回空列表"""
    orders = await get_user_orders(seeded_session, user_id=99999)
    assert orders == []


# ── cancel_order ─────────────────────────────────


@pytest.mark.asyncio
async def test_cancel_order_pending(seeded_session):
    """取消待处理订单成功"""
    seeded_session.add(
        Order(
            order_no="ORD-CANCEL-1",
            user_id=1,
            product_id=1,
            quantity=1,
            total_price=6999.0,
            status="pending",
        )
    )
    await seeded_session.flush()

    success, msg = await cancel_order(seeded_session, order_no="ORD-CANCEL-1")
    assert success is True

    result = await get_order_status(seeded_session, order_no="ORD-CANCEL-1")
    assert result.status == "cancelled"


@pytest.mark.asyncio
async def test_cancel_order_already_shipped(seeded_session):
    """已发货订单不可取消"""
    seeded_session.add(
        Order(
            order_no="ORD-CANCEL-2",
            user_id=1,
            product_id=1,
            quantity=1,
            total_price=6999.0,
            status="shipped",
        )
    )
    await seeded_session.flush()

    success, msg = await cancel_order(seeded_session, order_no="ORD-CANCEL-2")
    assert success is False


@pytest.mark.asyncio
async def test_cancel_order_not_found(seeded_session):
    """不存在的订单取消失败"""
    success, msg = await cancel_order(seeded_session, order_no="ORD-NONEXISTENT")
    assert success is False
