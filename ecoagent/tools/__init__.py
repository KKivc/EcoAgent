"""Tool Registry — 工具注册与执行

为电商客服 Agent 提供可被 LLM 调用的工具函数列表及实现。
每个工具包含 OpenAI-compatible function calling schema 定义。
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ecoagent.data.models import Order, Product
from ecoagent.data.repository import OrderRepository, ProductRepository, UserRepository

# ── Class-based tools ──────────────────────────────

from ecoagent.tools.base import BaseTool, ToolSpec
from ecoagent.tools.kb_search import KBSearchTool
from ecoagent.tools.logistics import LogisticsTrackTool
from ecoagent.tools.membership import MembershipQueryTool
from ecoagent.tools.memory import MemoryTool
from ecoagent.tools.order import OrderQueryTool, OrderReturnTool
from ecoagent.tools.product import ProductDetailTool, ProductSearchTool
from ecoagent.tools.registry import ToolRegistry

__all__ = [
    "BaseTool",
    "ToolSpec",
    "ToolRegistry",
    "MemoryTool",
    "ProductSearchTool",
    "ProductDetailTool",
    "OrderQueryTool",
    "OrderReturnTool",
    "LogisticsTrackTool",
    "KBSearchTool",
    "MembershipQueryTool",
    # Legacy functional API
    "TOOL_DEFINITIONS",
    "search_products",
    "get_product_detail",
    "get_order_status",
    "get_user_orders",
    "cancel_order",
    "get_user_membership",
    "kb_search",
    "logistics_track",
]


def create_registry(session: AsyncSession) -> ToolRegistry:
    """创建一个预注册了所有工具的注册表实例。"""
    r = ToolRegistry()
    r.register(ProductSearchTool(session=session))
    r.register(ProductDetailTool(session=session))
    r.register(OrderQueryTool(session=session))
    r.register(OrderReturnTool(session=session))
    r.register(LogisticsTrackTool(session=session))
    r.register(KBSearchTool())
    r.register(MembershipQueryTool(session=session))
    r.register(MemoryTool())
    return r


# ── OpenAI-compatible 工具定义 ──────────────────────────


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "search_products",
            "description": "按关键词搜索商品，可选价格区间筛选",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {
                        "type": "string",
                        "description": "搜索关键词（匹配商品名称与描述）",
                    },
                    "price_min": {
                        "type": "number",
                        "description": "最低价格（含）",
                    },
                    "price_max": {
                        "type": "number",
                        "description": "最高价格（含）",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_product_detail",
            "description": "获取单个商品的详细信息",
            "parameters": {
                "type": "object",
                "properties": {
                    "product_id": {
                        "type": "integer",
                        "description": "商品 ID",
                    },
                },
                "required": ["product_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_status",
            "description": "查询订单当前状态",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_no": {
                        "type": "string",
                        "description": "订单号",
                    },
                },
                "required": ["order_no"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_user_orders",
            "description": "查询用户的所有订单",
            "parameters": {
                "type": "object",
                "properties": {
                    "user_id": {
                        "type": "integer",
                        "description": "用户 ID",
                    },
                },
                "required": ["user_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_order",
            "description": "取消待处理订单（已发货订单不可取消）",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_no": {
                        "type": "string",
                        "description": "订单号",
                    },
                },
                "required": ["order_no"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_user_membership",
            "description": "查询用户的会员等级",
            "parameters": {
                "type": "object",
                "properties": {
                    "user_id": {
                        "type": "integer",
                        "description": "用户 ID",
                    },
                },
                "required": ["user_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "kb_search",
            "description": "从知识库中检索相关信息，如退换货政策、配送说明、会员权益、FAQ、商品规格等",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "搜索查询语句"},
                    "top_k": {"type": "integer", "description": "返回结果数量"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "logistics_track",
            "description": "查询物流信息，支持按订单号或运单号查询",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_no": {"type": "string", "description": "订单号"},
                    "tracking_no": {"type": "string", "description": "运单号"},
                },
            },
        },
    },
]


# ── 工具函数实现 ────────────────────────────────────────


async def search_products(
    session: AsyncSession,
    keyword: str | None = None,
    price_min: float | None = None,
    price_max: float | None = None,
) -> list[Product]:
    """按关键词和价格区间搜索商品。"""
    repo = ProductRepository(session)
    return await repo.search(keyword=keyword, min_price=price_min, max_price=price_max)


async def get_product_detail(
    session: AsyncSession,
    product_id: int,
) -> Product | None:
    """获取商品详情。"""
    if product_id <= 0:
        return None
    repo = ProductRepository(session)
    return await repo.get_by_id(product_id)


async def get_order_status(
    session: AsyncSession,
    order_no: str,
) -> Order | None:
    """查询订单状态。"""
    if not order_no:
        return None
    repo = OrderRepository(session)
    return await repo.get_by_order_no(order_no)


async def get_user_orders(
    session: AsyncSession,
    user_id: int,
) -> list[Order]:
    """查询用户的所有订单。"""
    repo = OrderRepository(session)
    return await repo.get_by_user_id(user_id)


async def cancel_order(
    session: AsyncSession,
    order_no: str,
) -> tuple[bool, str]:
    """取消订单。使用原子 UPDATE + WHERE status='pending' 确保并发安全。"""
    if not order_no:
        return False, "订单号不能为空"

    # 原子 UPDATE：仅当订单处于 pending 状态时才更新
    stmt = text(
        "UPDATE orders SET status='cancelled', updated_at=CURRENT_TIMESTAMP "
        "WHERE order_no=:order_no AND status='pending'"
    )
    result = await session.execute(stmt, {"order_no": order_no})
    await session.flush()

    if result.rowcount == 0:
        # 未命中 → 检查原因
        repo = OrderRepository(session)
        order = await repo.get_by_order_no(order_no)
        if order is None:
            return False, f"订单 {order_no} 不存在"
        return False, f"订单当前状态为「{order.status}」，不可取消"

    return True, f"订单 {order_no} 已成功取消"


async def get_user_membership(
    session: AsyncSession,
    user_id: int,
) -> dict | None:
    """查询用户的会员等级"""
    repo = UserRepository(session)

    if user_id <= 0:
        return None

    user = await repo.get_by_id(user_id)

    if user is None:
        return None

    return {"user_id": user.id, "level": user.level}


async def kb_search(
    session: AsyncSession,
    query: str,
    top_k: int = 3,
) -> str:
    """从知识库中检索相关信息（session 参数为兼容 agent 接口保留）。"""
    tool = KBSearchTool()
    return await tool.execute(query=query, top_k=top_k)


async def logistics_track(
    session: AsyncSession,
    order_no: str | None = None,
    tracking_no: str | None = None,
) -> str:
    """查询物流信息（session 参数为兼容 agent 接口保留）。"""
    tool = LogisticsTrackTool()
    return await tool.execute(order_no=order_no, tracking_no=tracking_no)
