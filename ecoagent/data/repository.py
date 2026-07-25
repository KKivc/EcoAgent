"""数据仓库层 — CRUD 操作"""

from __future__ import annotations

import json

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ecoagent.data.models import Category, Logistic, Order, Product, User


class ProductRepository:
    """商品数据仓库"""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def search(
        self,
        keyword: str | None = None,
        category: str | None = None,
        min_price: float | None = None,
        max_price: float | None = None,
        brand: str | None = None,
        sort_by: str = "default",
        limit: int = 10,
    ) -> list[Product]:
        """多条件商品搜索。"""
        stmt = select(Product)

        if keyword:
            pattern = f"%{keyword}%"
            # 同时匹配去空格后的版本，处理 "华为Mate" vs "华为 Mate" 等空格差异
            no_space_kw = keyword.replace(" ", "")
            stmt = stmt.where(
                Product.name.ilike(pattern)
                | Product.description.ilike(pattern)
                | func.replace(Product.name, " ", "").ilike(f"%{no_space_kw}%")
                | func.replace(Product.description, " ", "").ilike(f"%{no_space_kw}%")
            )
        if category:
            stmt = stmt.where(Product.category == category)
        if min_price is not None:
            stmt = stmt.where(Product.price >= min_price)
        if max_price is not None:
            stmt = stmt.where(Product.price <= max_price)
        if brand:
            stmt = stmt.where(Product.brand.ilike(f"%{brand}%"))

        # 排序
        if sort_by == "price_asc":
            stmt = stmt.order_by(Product.price)
        elif sort_by == "price_desc":
            stmt = stmt.order_by(Product.price.desc())
        elif sort_by == "rating":
            stmt = stmt.order_by(Product.rating.desc())
        else:
            stmt = stmt.order_by(Product.id)

        stmt = stmt.limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id(self, product_id: int) -> Product | None:
        """按 ID 查询商品。"""
        return await self.session.get(Product, product_id)

    async def get_by_ids(self, ids: list[int]) -> list[Product]:
        """批量查询商品。"""
        stmt = select(Product).where(Product.id.in_(ids))
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_all_categories(self) -> list[Category]:
        """获取所有分类。"""
        stmt = select(Category).order_by(Category.id)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())


class OrderRepository:
    """订单数据仓库"""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_order_no(self, order_no: str) -> Order | None:
        """按订单号查询订单。"""
        stmt = select(Order).where(Order.order_no == order_no)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_user_id(self, user_id: int) -> list[Order]:
        """按用户 ID 查询所有订单。"""
        stmt = select(Order).where(Order.user_id == user_id).order_by(Order.created_at.desc())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_with_logistics(self, order_no: str) -> dict | None:
        """查询订单及其物流信息。"""
        stmt = (
            select(Order)
            .where(Order.order_no == order_no)
        )
        result = await self.session.execute(stmt)
        order = result.scalar_one_or_none()
        if order is None:
            return None

        # 查询物流
        logistics_stmt = select(Logistic).where(Logistic.order_id == order.id)
        logistics_result = await self.session.execute(logistics_stmt)
        logistics = logistics_result.scalar_one_or_none()

        return {
            "order": order,
            "logistics": logistics,
        }


class UserRepository:
    """用户数据仓库"""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, user_id: int) -> User | None:
        """按 ID 查询用户。"""
        return await self.session.get(User, user_id)

    async def update_preferences(self, user_id: int, preferences: dict) -> None:
        """更新用户偏好设置（JSON）。"""
        user = await self.session.get(User, user_id)
        if user is None:
            raise ValueError(f"User {user_id} not found")
        user.preferences = json.dumps(preferences, ensure_ascii=False)
        await self.session.flush()
        await self.session.commit()
    
    async def get_by_level(self, level: str) -> list[User]:
        """按用户级别查询用户。"""
        stmt = select(User).where(User.level == level)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
    
    async def get_by_phone(self, phone: str) -> User | None:
        """按手机号查询用户。"""
        stmt = select(User).where(User.phone == phone)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

class LogisticRepository:
    """物流数据仓库"""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_order_id(self, order_id: int) -> Logistic | None:
        """按订单 ID 查询物流。"""
        stmt = select(Logistic).where(Logistic.order_id == order_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_tracking(self, tracking_no: str) -> Logistic | None:
        """按运单号查询物流。"""
        stmt = select(Logistic).where(Logistic.tracking_no == tracking_no)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
