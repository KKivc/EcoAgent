"""SQLAlchemy 数据模型 — Product / Order / User / Logistic / Category"""

from datetime import date, datetime

from sqlalchemy import String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    price: Mapped[float]
    original_price: Mapped[float | None]
    category: Mapped[str] = mapped_column(String(50))
    brand: Mapped[str] = mapped_column(String(100))
    stock: Mapped[int]
    rating: Mapped[float] = mapped_column(default=0.0)
    image_url: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(default=func.now())


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_no: Mapped[str] = mapped_column(String(50), unique=True)
    user_id: Mapped[int]
    product_id: Mapped[int]
    quantity: Mapped[int]
    total_price: Mapped[float]
    status: Mapped[str] = mapped_column(
        String(20)
    )  # pending / shipped / delivered / returned / refunding
    created_at: Mapped[datetime] = mapped_column(default=func.now())
    updated_at: Mapped[datetime] = mapped_column(default=func.now(), onupdate=func.now())


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    level: Mapped[str] = mapped_column(String(20), default="regular")
    phone: Mapped[str | None]
    address: Mapped[str | None]
    preferences: Mapped[str | None] = mapped_column(Text)  # JSON
    created_at: Mapped[datetime] = mapped_column(default=func.now())


class Logistic(Base):
    __tablename__ = "logistics"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int]
    carrier: Mapped[str] = mapped_column(String(50))
    tracking_no: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20))  # in_transit / delivered / exception
    current_location: Mapped[str | None]
    estimated_delivery: Mapped[date | None]
    events: Mapped[str | None] = mapped_column(Text)  # JSON array
    created_at: Mapped[datetime] = mapped_column(default=func.now())


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    description: Mapped[str | None]
