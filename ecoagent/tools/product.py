"""商品工具 — ProductSearchTool / ProductDetailTool"""

from sqlalchemy.ext.asyncio import AsyncSession

from ecoagent.data.repository import ProductRepository
from ecoagent.tools.base import BaseTool, ToolSpec


class ProductSearchTool(BaseTool):
    """按关键词、品类、价格区间、品牌搜索商品"""

    def __init__(self, session: AsyncSession):
        self._session = session

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="product_search",
            description="根据关键词、品类、价格范围、品牌搜索商品，返回匹配的商品列表",
            args_schema={
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "商品名称或关键词"},
                    "category": {"type": "string", "description": "品类筛选"},
                    "min_price": {"type": "number", "description": "最低价格（含）"},
                    "max_price": {"type": "number", "description": "最高价格（含）"},
                    "brand": {"type": "string", "description": "品牌筛选"},
                    "sort_by": {
                        "type": "string",
                        "enum": ["default", "price_asc", "price_desc", "rating"],
                        "description": "排序方式",
                    },
                    "limit": {"type": "integer", "description": "返回数量上限"},
                },
                "required": [],
            },
        )

    async def execute(self, **kwargs) -> str:
        repo = ProductRepository(self._session)
        products = await repo.search(
            keyword=kwargs.get("keyword"),
            category=kwargs.get("category"),
            min_price=kwargs.get("min_price"),
            max_price=kwargs.get("max_price"),
            brand=kwargs.get("brand"),
            sort_by=kwargs.get("sort_by", "default"),
            limit=kwargs.get("limit", 5),
        )

        if not products:
            return "未找到匹配的商品"

        lines = ["为您找到以下商品：\n"]
        for p in products:
            lines.append(
                f"商品名: {p.name}\n"
                f"价格: ¥{p.price:.0f}\n"
                f"评分: {p.rating}/5\n"
                f"库存: {'有货' if p.stock > 0 else '缺货'}\n"
                f"品类: {p.category}\n"
                f"品牌: {p.brand}\n"
                f"描述: {p.description}\n"
            )
        return "\n".join(lines)


class ProductDetailTool(BaseTool):
    """查询单个商品的详细信息"""

    def __init__(self, session: AsyncSession):
        self._session = session

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="product_detail",
            description="根据商品 ID 查询详细信息，包括商品描述、参数、评分、库存",
            args_schema={
                "type": "object",
                "properties": {
                    "product_id": {
                        "type": "integer",
                        "description": "商品 ID",
                    },
                },
                "required": ["product_id"],
            },
        )

    async def execute(self, **kwargs) -> str:
        product_id = kwargs.get("product_id")
        if not product_id or product_id <= 0:
            return "商品 ID 无效"

        repo = ProductRepository(self._session)
        product = await repo.get_by_id(product_id)

        if product is None:
            return f"商品 ID {product_id} 不存在"

        original = f"¥{product.original_price:.0f}" if product.original_price is not None else "无"
        return (
            f"商品名: {product.name}\n"
            f"价格: ¥{product.price:.0f}\n"
            f"原价: {original}\n"
            f"评分: {product.rating}/5\n"
            f"库存: {'有货' if product.stock > 0 else '缺货'}\n"
            f"品类: {product.category}\n"
            f"品牌: {product.brand}\n"
            f"描述: {product.description}\n"
        )
