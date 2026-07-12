"""测试 — SQLAlchemy 数据模型"""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ecoagent.data.models import Base, Category, Logistic, Order, Product, User

TEST_DB_URL = "sqlite+aiosqlite://"


@pytest_asyncio.fixture
async def session():
    """内存 SQLite 的测试会话。"""
    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        yield s

    await engine.dispose()


class TestModels:
    """模型字段与基础 CRUD 验证"""

    @pytest.mark.asyncio
    async def test_create_product(self, session: AsyncSession):
        p = Product(
            name="测试商品",
            description="描述",
            price=99.0,
            category="配件",
            brand="测试牌",
            stock=10,
        )
        session.add(p)
        await session.commit()

        result = await session.get(Product, p.id)
        assert result is not None
        assert result.name == "测试商品"
        assert result.price == 99.0
        assert result.category == "配件"

    @pytest.mark.asyncio
    async def test_create_order(self, session: AsyncSession):
        o = Order(
            order_no="TEST001",
            user_id=1,
            product_id=1,
            quantity=2,
            total_price=198.0,
            status="pending",
        )
        session.add(o)
        await session.commit()

        result = await session.get(Order, o.id)
        assert result is not None
        assert result.order_no == "TEST001"
        assert result.status == "pending"

    @pytest.mark.asyncio
    async def test_create_user(self, session: AsyncSession):
        u = User(name="测试用户", level="gold", phone="13800138000")
        session.add(u)
        await session.commit()

        result = await session.get(User, u.id)
        assert result is not None
        assert result.level == "gold"

    @pytest.mark.asyncio
    async def test_create_logistic(self, session: AsyncSession):
        log = Logistic(order_id=1, carrier="顺丰", tracking_no="SF001", status="in_transit")
        session.add(log)
        await session.commit()

        result = await session.get(Logistic, log.id)
        assert result is not None
        assert result.carrier == "顺丰"
        assert result.status == "in_transit"

    @pytest.mark.asyncio
    async def test_create_category(self, session: AsyncSession):
        c = Category(name="测试分类", description="测试描述")
        session.add(c)
        await session.commit()

        result = await session.get(Category, c.id)
        assert result is not None
        assert result.name == "测试分类"
