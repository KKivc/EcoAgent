"""会员工具 — MembershipQueryTool"""

from sqlalchemy.ext.asyncio import AsyncSession

from ecoagent.data.repository import UserRepository
from ecoagent.tools.base import BaseTool, ToolSpec

MEMBER_LEVELS = {
    "regular": "普通会员",
    "silver": "银牌会员",
    "gold": "金牌会员",
    "platinum": "铂金会员",
    "diamond": "钻石会员",
}


class MembershipQueryTool(BaseTool):
    """查询会员等级信息和对应权益"""

    def __init__(self, session: AsyncSession):
        self._session = session

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="membership_query",
            description="查询会员等级信息和对应权益",
            args_schema={
                "type": "object",
                "properties": {
                    "user_id": {
                        "type": "integer",
                        "description": "用户 ID",
                        "default": 1,
                    },
                },
                "required": [],
            },
        )

    async def execute(self, **kwargs) -> str:
        user_id = kwargs.get("user_id")
        if user_id is None:
            user_id = 1

        if not isinstance(user_id, int) or user_id <= 0:
            return "用户 ID 无效"

        repo = UserRepository(self._session)
        user = await repo.get_by_id(user_id)

        if user is None:
            return f"用户 {user_id} 不存在"

        level_label = MEMBER_LEVELS.get(user.level, user.level)

        benefits = {
            "regular": "享受基础购物保障（7天退换货、正品保证）",
            "silver": "享受基础购物保障 + 订单满99元包邮",
            "gold": "享受银牌权益 + 生日礼包 + 积分双倍",
            "platinum": "享受金牌权益 + 专属客服 + 新品优先购 + 免运费",
            "diamond": "享受铂金权益 + 私人购物顾问 + 年度礼品 + 专属折扣",
        }

        benefit = benefits.get(user.level, "请联系客服了解您的会员权益")

        return f"用户: {user.name}\n会员等级: {level_label}\n权益说明: {benefit}\n"
