"""测试 — seed 脚本"""

import pytest
from sqlalchemy import select

from ecoagent.data.database import get_engine, init_db
from ecoagent.data.models import Category, Logistic, Order, Product, User
from ecoagent.data.seed import seed


@pytest.mark.asyncio
async def test_seed_fills_database():
    """seed 执行后各表非空"""
    await init_db()
    await seed()

    engine = get_engine()
    async with engine.connect() as conn:
        for table, label in [
            (Product, "products"),
            (Order, "orders"),
            (User, "users"),
            (Logistic, "logistics"),
            (Category, "categories"),
        ]:
            result = await conn.execute(select(table).limit(1))
            row = result.scalar_one_or_none()
            assert row is not None, f"Table {label} is empty after seed"

    await engine.dispose()
