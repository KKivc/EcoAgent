"""测试 — LogisticsTrackTool"""

import json
from datetime import date

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from ecoagent.data.models import Base, Logistic, Order
from ecoagent.tools.logistics import LogisticsTrackTool
from ecoagent.tools.registry import ToolRegistry

TEST_DB_URL = "sqlite+aiosqlite://"


@pytest_asyncio.fixture
async def seeded_session():
    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        s.add_all(
            [
                Order(
                    order_no="ORD-LOG-001",
                    user_id=1,
                    product_id=1,
                    quantity=1,
                    total_price=6999.0,
                    status="shipped",
                ),
                Order(
                    order_no="ORD-LOG-002",
                    user_id=1,
                    product_id=2,
                    quantity=1,
                    total_price=3999.0,
                    status="delivered",
                ),
            ]
        )
        s.add_all(
            [
                Logistic(
                    order_id=1,
                    carrier="顺丰快递",
                    tracking_no="SF123456789",
                    status="in_transit",
                    current_location="上海中转站",
                    estimated_delivery=date(2026, 7, 15),
                    events=json.dumps(
                        [
                            {"time": "2026-07-12 10:00", "desc": "已揽收"},
                            {"time": "2026-07-12 14:00", "desc": "到达广州分拣中心"},
                            {"time": "2026-07-13 08:00", "desc": "离开广州分拣中心，发往上海"},
                        ],
                        ensure_ascii=False,
                    ),
                ),
                Logistic(
                    order_id=2,
                    carrier="京东物流",
                    tracking_no="JD987654321",
                    status="delivered",
                    current_location="已签收",
                    estimated_delivery=date(2026, 7, 10),
                    events=json.dumps(
                        [
                            {"time": "2026-07-08 09:00", "desc": "已揽收"},
                            {"time": "2026-07-09 12:00", "desc": "已送达"},
                        ],
                        ensure_ascii=False,
                    ),
                ),
            ]
        )
        await s.flush()
        yield s
    await engine.dispose()


@pytest_asyncio.fixture
async def track_tool(seeded_session):
    return LogisticsTrackTool(session=seeded_session)


# ── LogisticsTrackTool ────────────────────────────


def test_track_tool_spec(track_tool):
    """LogisticsTrackTool 的 spec 定义正确"""
    spec = track_tool.spec
    assert spec.name == "logistics_track"
    assert spec.description
    assert "order_no" in spec.args_schema["properties"]
    assert "tracking_no" in spec.args_schema["properties"]


@pytest.mark.asyncio
async def test_track_by_order_no(track_tool):
    """按订单号查询物流"""
    result = await track_tool.execute(order_no="ORD-LOG-001")
    assert "顺丰快递" in result
    assert "SF123456789" in result
    assert "上海中转站" in result
    assert "已揽收" in result


@pytest.mark.asyncio
async def test_track_by_tracking_no(track_tool):
    """按运单号查询物流"""
    result = await track_tool.execute(tracking_no="JD987654321")
    assert "京东物流" in result
    assert "JD987654321" in result
    assert "已送达" in result


@pytest.mark.asyncio
async def test_track_order_not_found(track_tool):
    """不存在的订单号返回提示"""
    result = await track_tool.execute(order_no="ORD-NONEXISTENT")
    assert "不存在" in result or "未找到" in result


@pytest.mark.asyncio
async def test_track_tracking_not_found(track_tool):
    """不存在的运单号返回提示"""
    result = await track_tool.execute(tracking_no="ZZZ999999")
    assert "不存在" in result or "未找到" in result


@pytest.mark.asyncio
async def test_track_no_params(track_tool):
    """无参数时返回提示"""
    result = await track_tool.execute()
    assert "订单号" in result or "运单号" in result


# ── Registry integration ──────────────────────────


@pytest.mark.asyncio
async def test_register_and_execute_via_registry(seeded_session):
    """工具通过 Registry 注册后可以正常执行"""
    registry = ToolRegistry()
    registry.register(LogisticsTrackTool(session=seeded_session))

    result = await registry.execute("logistics_track", order_no="ORD-LOG-001")
    assert "顺丰快递" in result
