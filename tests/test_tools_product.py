"""测试 — ProductSearchTool / ProductDetailTool"""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from ecoagent.data.models import Base, Product
from ecoagent.tools.product import ProductDetailTool, ProductSearchTool
from ecoagent.tools.registry import ToolRegistry

TEST_DB_URL = "sqlite+aiosqlite://"


def _seed_products(session):
    session.add_all(
        [
            Product(
                id=1,
                name="华为Mate50手机",
                description="高端旗舰手机",
                price=6999.0,
                original_price=7999.0,
                category="手机",
                brand="华为",
                stock=10,
                rating=4.8,
            ),
            Product(
                id=2,
                name="小米14手机",
                description="性价比旗舰手机",
                price=3999.0,
                original_price=4299.0,
                category="手机",
                brand="小米",
                stock=20,
                rating=4.5,
            ),
            Product(
                id=3,
                name="华为MatePad平板",
                description="旗舰平板电脑",
                price=4999.0,
                original_price=5499.0,
                category="平板",
                brand="华为",
                stock=5,
                rating=4.6,
            ),
            Product(
                id=4,
                name="蓝牙耳机",
                description="无线降噪耳机",
                price=299.0,
                original_price=399.0,
                category="配件",
                brand="小米",
                stock=50,
                rating=4.3,
            ),
        ]
    )


@pytest_asyncio.fixture
async def seeded_session():
    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        _seed_products(s)
        await s.flush()
        yield s
    await engine.dispose()


@pytest_asyncio.fixture
async def search_tool(seeded_session):
    return ProductSearchTool(session=seeded_session)


@pytest_asyncio.fixture
async def detail_tool(seeded_session):
    return ProductDetailTool(session=seeded_session)


# ── ProductSearchTool ─────────────────────────────


def test_search_tool_spec(search_tool):
    """ProductSearchTool 的 spec 定义正确"""
    spec = search_tool.spec
    assert spec.name == "product_search"
    assert spec.description
    assert spec.args_schema["type"] == "object"
    props = spec.args_schema["properties"]
    assert "keyword" in props
    assert "category" in props
    assert "limit" in props
    assert "sort_by" in props


@pytest.mark.asyncio
async def test_search_tool_by_keyword(search_tool):
    """按关键词搜索商品"""
    result = await search_tool.execute(keyword="手机")
    assert "华为Mate50手机" in result
    assert "小米14手机" in result


@pytest.mark.asyncio
async def test_search_tool_by_category(search_tool):
    """按品类筛选"""
    result = await search_tool.execute(category="配件")
    assert "蓝牙耳机" in result
    assert "手机" not in result


@pytest.mark.asyncio
async def test_search_tool_by_brand(search_tool):
    """按品牌筛选"""
    result = await search_tool.execute(brand="华为")
    assert "华为Mate50手机" in result
    assert "小米14手机" not in result


@pytest.mark.asyncio
async def test_search_tool_no_results(search_tool):
    """无匹配结果返回提示信息"""
    result = await search_tool.execute(keyword="zzz_inexistent_x99")
    assert "未找到" in result or "没有" in result or "无" in result


@pytest.mark.asyncio
async def test_search_tool_empty_params(search_tool, seeded_session):
    """空参数时返回所有商品"""
    result = await search_tool.execute()
    assert "华为Mate50手机" in result
    assert "蓝牙耳机" in result


# ── ProductDetailTool ─────────────────────────────


def test_detail_tool_spec(detail_tool):
    """ProductDetailTool 的 spec 定义正确"""
    spec = detail_tool.spec
    assert spec.name == "product_detail"
    assert spec.description
    assert spec.args_schema["type"] == "object"
    assert "product_id" in spec.args_schema["properties"]
    assert "product_id" in spec.args_schema["required"]


@pytest.mark.asyncio
async def test_detail_tool_found(detail_tool):
    """查询存在商品返回格式化详情"""
    result = await detail_tool.execute(product_id=1)
    assert "华为Mate50手机" in result
    assert "6999" in result
    assert "4.8" in result
    assert "有货" in result or "库存" in result


@pytest.mark.asyncio
async def test_detail_tool_not_found(detail_tool):
    """不存在的商品返回提示"""
    result = await detail_tool.execute(product_id=99999)
    assert "不存在" in result or "未找到" in result


@pytest.mark.asyncio
async def test_detail_tool_invalid_id(detail_tool):
    """无效 ID 返回提示"""
    result = await detail_tool.execute(product_id=0)
    assert "不存在" in result or "未找到" in result or "无效" in result


# ── Registry integration ──────────────────────────


@pytest.mark.asyncio
async def test_register_and_execute_via_registry(seeded_session):
    """工具通过 Registry 注册后可以正常执行"""
    registry = ToolRegistry()
    registry.register(ProductSearchTool(session=seeded_session))
    registry.register(ProductDetailTool(session=seeded_session))

    result = await registry.execute("product_search", keyword="平板")
    assert "华为MatePad平板" in result

    result2 = await registry.execute("product_detail", product_id=4)
    assert "蓝牙耳机" in result2
