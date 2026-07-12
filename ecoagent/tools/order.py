"""订单工具 — OrderQueryTool / OrderReturnTool"""

from sqlalchemy.ext.asyncio import AsyncSession

from ecoagent.data.repository import OrderRepository
from ecoagent.tools.base import BaseTool, ToolSpec

STATUS_LABELS = {
    "pending": "待处理",
    "shipped": "已发货",
    "delivered": "已送达",
    "returned": "已退货",
    "refunding": "退款中",
    "cancelled": "已取消",
}


def _format_order(order) -> str:
    status_label = STATUS_LABELS.get(order.status, order.status)
    return (
        f"订单号: {order.order_no}\n"
        f"状态: {status_label}\n"
        f"商品 ID: {order.product_id}\n"
        f"数量: {order.quantity}\n"
        f"金额: ¥{order.total_price:.0f}\n"
    )


class OrderQueryTool(BaseTool):
    """查询订单信息"""

    def __init__(self, session: AsyncSession):
        self._session = session

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="order_query",
            description="通过订单号或用户 ID 查询订单信息，包括订单状态、商品、金额",
            args_schema={
                "type": "object",
                "properties": {
                    "order_no": {"type": "string", "description": "订单号"},
                    "user_id": {"type": "integer", "description": "用户 ID"},
                },
                "required": ["order_no"],
            },
        )

    async def execute(self, **kwargs) -> str:
        repo = OrderRepository(self._session)
        order_no = kwargs.get("order_no")
        user_id = kwargs.get("user_id")

        if order_no:
            order = await repo.get_by_order_no(order_no)
            if order is None:
                return f"订单 {order_no} 不存在"
            return _format_order(order)

        if user_id:
            orders = await repo.get_by_user_id(user_id)
            if not orders:
                return f"用户 {user_id} 没有订单记录"
            lines = [f"用户 {user_id} 的订单：\n"]
            for o in orders:
                lines.append(_format_order(o))
            return "\n".join(lines)

        return "请提供订单号或用户 ID"


class OrderReturnTool(BaseTool):
    """查询退换货状态"""

    def __init__(self, session: AsyncSession):
        self._session = session

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="order_return",
            description="查询某订单的退换货状态、进度和所需材料",
            args_schema={
                "type": "object",
                "properties": {
                    "order_no": {"type": "string", "description": "订单号"},
                },
                "required": ["order_no"],
            },
        )

    async def execute(self, **kwargs) -> str:
        order_no = kwargs.get("order_no")
        if not order_no:
            return "请提供订单号"

        repo = OrderRepository(self._session)
        order = await repo.get_by_order_no(order_no)

        if order is None:
            return f"订单 {order_no} 不存在"

        status_label = STATUS_LABELS.get(order.status, order.status)

        guide = {
            "pending": f"订单 {order_no}（{status_label}）\n当前订单尚未发货，您可以直接取消订单。",
            "shipped": f"订单 {order_no}（{status_label}）\n商品已在运输途中。如需退货，建议您先签收后再申请退换货。\n所需材料：商品完好、包装完整、发票或电子凭证。",
            "delivered": f"订单 {order_no}（{status_label}）\n商品已送达。如需退换货，请在签收后 7 天内申请。\n所需材料：商品完好、包装完整、发票或电子凭证。",
            "returned": f"订单 {order_no}（{status_label}）\n该订单已完成退货，如有疑问请联系客服。",
            "refunding": f"订单 {order_no}（{status_label}）\n退款正在处理中，请耐心等待。一般 3-7 个工作日到账。",
            "cancelled": f"订单 {order_no}（{status_label}）\n该订单已取消，无需进行退换货操作。",
        }

        return guide.get(
            order.status,
            f"订单 {order_no} 当前状态为「{status_label}」，请联系客服咨询退换货事宜。",
        )
