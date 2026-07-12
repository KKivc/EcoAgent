"""物流工具 — LogisticsTrackTool"""

import json

from sqlalchemy.ext.asyncio import AsyncSession

from ecoagent.data.repository import LogisticRepository, OrderRepository
from ecoagent.tools.base import BaseTool, ToolSpec

CARRIER_LABELS = {
    "in_transit": "运输中",
    "delivered": "已送达",
    "exception": "异常",
}


class LogisticsTrackTool(BaseTool):
    """通过订单号或运单号查询物流信息"""

    def __init__(self, session: AsyncSession):
        self._session = session

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="logistics_track",
            description="通过订单号或运单号查询物流信息",
            args_schema={
                "type": "object",
                "properties": {
                    "order_no": {"type": "string", "description": "订单号"},
                    "tracking_no": {"type": "string", "description": "运单号"},
                },
                "required": [],
            },
        )

    async def execute(self, **kwargs) -> str:
        order_no = kwargs.get("order_no")
        tracking_no = kwargs.get("tracking_no")

        if not order_no and not tracking_no:
            return "请提供订单号或运单号"

        logistic = None

        if tracking_no:
            repo = LogisticRepository(self._session)
            logistic = await repo.get_tracking(tracking_no)
            if logistic is None:
                return f"运单号 {tracking_no} 不存在"

        if order_no:
            order_repo = OrderRepository(self._session)
            order = await order_repo.get_by_order_no(order_no)
            if order is None:
                return f"订单 {order_no} 不存在"

            logistic_repo = LogisticRepository(self._session)
            logistic = await logistic_repo.get_by_order_id(order.id)

        if logistic is None:
            return "未找到物流信息"

        status_label = CARRIER_LABELS.get(logistic.status, logistic.status)

        lines = [
            "物流信息：\n",
            f"快递公司: {logistic.carrier}\n",
            f"运单号: {logistic.tracking_no}\n",
            f"状态: {status_label}\n",
        ]

        if logistic.current_location:
            lines.append(f"当前位置: {logistic.current_location}\n")

        if logistic.estimated_delivery:
            estimated = (
                logistic.estimated_delivery.isoformat()
                if hasattr(logistic.estimated_delivery, "isoformat")
                else logistic.estimated_delivery
            )
            lines.append(f"预计送达: {estimated}\n")

        # 解析物流事件
        if logistic.events:
            try:
                events = (
                    json.loads(logistic.events)
                    if isinstance(logistic.events, str)
                    else logistic.events
                )
                if events:
                    lines.append("\n物流轨迹：\n")
                    for evt in events:
                        time = evt.get("time", "")
                        desc = evt.get("desc", "")
                        lines.append(f"  {time}  {desc}\n")
            except (json.JSONDecodeError, TypeError):
                pass

        return "".join(lines)
