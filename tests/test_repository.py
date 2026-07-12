"""测试 — Repository CRUD 操作"""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ecoagent.data.models import Base, Logistic, Order, Product, User
from ecoagent.data.repository import (
    LogisticRepository,
    OrderRepository,
    ProductRepository,
    UserRepository,
)

TEST_DB_URL = "sqlite+aiosqlite://"


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        yield s

    await engine.dispose()


@pytest.fixture
def product_repo(session):
    return ProductRepository(session)


@pytest.fixture
def order_repo(session):
    return OrderRepository(session)


@pytest.fixture
def user_repo(session):
    return UserRepository(session)


@pytest.fixture
def logistic_repo(session):
    return LogisticRepository(session)


class TestProductRepository:
    @pytest.mark.asyncio
    async def test_search_by_keyword(self, session: AsyncSession, product_repo: ProductRepository):
        session.add_all(
            [
                Product(
                    name="华为手机",
                    description="旗舰手机",
                    price=6999.0,
                    category="手机",
                    brand="华为",
                    stock=10,
                ),
                Product(
                    name="小米手机",
                    description="性价比手机",
                    price=3999.0,
                    category="手机",
                    brand="小米",
                    stock=20,
                ),
                Product(
                    name="华为平板",
                    description="平板电脑",
                    price=4999.0,
                    category="平板",
                    brand="华为",
                    stock=5,
                ),
            ]
        )
        await session.flush()

        results = await product_repo.search(keyword="华为")
        assert len(results) == 2
        assert all("华为" in r.name or "华为" in r.description for r in results)

    @pytest.mark.asyncio
    async def test_search_by_price_range(
        self, session: AsyncSession, product_repo: ProductRepository
    ):
        session.add_all(
            [
                Product(
                    name="低价品", description="a", price=100.0, category="配件", brand="A", stock=1
                ),
                Product(
                    name="中价品", description="b", price=500.0, category="配件", brand="B", stock=1
                ),
                Product(
                    name="高价品",
                    description="c",
                    price=1000.0,
                    category="配件",
                    brand="C",
                    stock=1,
                ),
            ]
        )
        await session.flush()

        results = await product_repo.search(min_price=200.0, max_price=800.0)
        assert len(results) == 1
        assert results[0].name == "中价品"

    @pytest.mark.asyncio
    async def test_get_by_id_not_found(self, product_repo: ProductRepository):
        result = await product_repo.get_by_id(999)
        assert result is None

    @pytest.mark.asyncio
    async def test_get_by_ids(self, session: AsyncSession, product_repo: ProductRepository):
        p1 = Product(name="A", description="a", price=10.0, category="配件", brand="A", stock=1)
        p2 = Product(name="B", description="b", price=20.0, category="配件", brand="B", stock=1)
        session.add_all([p1, p2])
        await session.flush()

        results = await product_repo.get_by_ids([p1.id, p2.id])
        assert len(results) == 2


class TestOrderRepository:
    @pytest.mark.asyncio
    async def test_get_by_order_no(self, session: AsyncSession, order_repo: OrderRepository):
        o = Order(
            order_no="ORD001",
            user_id=1,
            product_id=1,
            quantity=1,
            total_price=100.0,
            status="pending",
        )
        session.add(o)
        await session.flush()

        result = await order_repo.get_by_order_no("ORD001")
        assert result is not None
        assert result.order_no == "ORD001"

    @pytest.mark.asyncio
    async def test_get_by_order_no_not_found(self, order_repo: OrderRepository):
        result = await order_repo.get_by_order_no("NONEXIST")
        assert result is None

    @pytest.mark.asyncio
    async def test_get_by_user_id(self, session: AsyncSession, order_repo: OrderRepository):
        session.add_all(
            [
                Order(
                    order_no="O1",
                    user_id=1,
                    product_id=1,
                    quantity=1,
                    total_price=10.0,
                    status="pending",
                ),
                Order(
                    order_no="O2",
                    user_id=1,
                    product_id=2,
                    quantity=2,
                    total_price=20.0,
                    status="shipped",
                ),
                Order(
                    order_no="O3",
                    user_id=2,
                    product_id=1,
                    quantity=1,
                    total_price=10.0,
                    status="pending",
                ),
            ]
        )
        await session.flush()

        results = await order_repo.get_by_user_id(1)
        assert len(results) == 2


class TestUserRepository:
    @pytest.mark.asyncio
    async def test_get_by_id(self, session: AsyncSession, user_repo: UserRepository):
        u = User(name="李四", level="gold")
        session.add(u)
        await session.flush()

        result = await user_repo.get_by_id(u.id)
        assert result is not None
        assert result.name == "李四"


class TestLogisticRepository:
    @pytest.mark.asyncio
    async def test_get_by_order_id(self, session: AsyncSession, logistic_repo: LogisticRepository):
        log = Logistic(order_id=1, carrier="顺丰", tracking_no="SF001", status="in_transit")
        session.add(log)
        await session.flush()

        result = await logistic_repo.get_by_order_id(1)
        assert result is not None
        assert result.carrier == "顺丰"

    @pytest.mark.asyncio
    async def test_get_tracking(self, session: AsyncSession, logistic_repo: LogisticRepository):
        log = Logistic(order_id=1, carrier="京东物流", tracking_no="JD001", status="delivered")
        session.add(log)
        await session.flush()

        result = await logistic_repo.get_tracking("JD001")
        assert result is not None
        assert result.carrier == "京东物流"
