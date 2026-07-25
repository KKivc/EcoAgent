"""Mock 数据生成器 — 含 fallback 硬编码数据"""

from __future__ import annotations

import asyncio
import csv
from datetime import date
from pathlib import Path

from sqlalchemy import delete

from ecoagent.data.database import close_db, get_session
from ecoagent.data.database import init_db as ensure_db
from ecoagent.data.models import Category, Logistic, Order, Product, User

SEED_DATA_DIR = Path(__file__).resolve().parent.parent / "seed_data"


# ── Fallback 数据 ──────────────────────────────────────────────

FALLBACK_CATEGORIES = [
    {"id": 1, "name": "手机", "description": "智能手机及配件"},
    {"id": 2, "name": "笔记本", "description": "笔记本电脑"},
    {"id": 3, "name": "平板", "description": "平板电脑"},
    {"id": 4, "name": "耳机", "description": "耳机与音频设备"},
    {"id": 5, "name": "配件", "description": "充电器、数据线、保护壳等"},
]

FALLBACK_PRODUCTS = [
    {
        "id": 1,
        "name": "华为 Mate 70 Pro",
        "description": "搭载麒麟芯片旗舰手机，支持卫星通信",
        "price": 6999.0,
        "original_price": 7999.0,
        "category": "手机",
        "brand": "华为",
        "stock": 120,
        "rating": 4.8,
    },
    {
        "id": 2,
        "name": "iPhone 16 Pro Max",
        "description": "Apple A18 Pro 芯片，钛金属设计",
        "price": 9999.0,
        "original_price": 10999.0,
        "category": "手机",
        "brand": "Apple",
        "stock": 80,
        "rating": 4.7,
    },
    {
        "id": 3,
        "name": "小米 15 Pro",
        "description": "骁龙 8 Elite 处理器，徕卡光学",
        "price": 4999.0,
        "original_price": 5499.0,
        "category": "手机",
        "brand": "小米",
        "stock": 200,
        "rating": 4.5,
    },
    {
        "id": 4,
        "name": "联想 ThinkPad X1 Carbon",
        "description": "轻薄商务本，14英寸 2.8K OLED",
        "price": 10999.0,
        "original_price": 12999.0,
        "category": "笔记本",
        "brand": "联想",
        "stock": 45,
        "rating": 4.6,
    },
    {
        "id": 5,
        "name": "MacBook Air M4",
        "description": "Apple M4 芯片，13.6英寸 Liquid Retina",
        "price": 8999.0,
        "original_price": 9499.0,
        "category": "笔记本",
        "brand": "Apple",
        "stock": 60,
        "rating": 4.9,
    },
    {
        "id": 6,
        "name": "华为 MateBook X Pro",
        "description": "3.1K OLED 悬浮全面屏，超轻薄",
        "price": 12999.0,
        "original_price": 13999.0,
        "category": "笔记本",
        "brand": "华为",
        "stock": 30,
        "rating": 4.4,
    },
    {
        "id": 7,
        "name": "iPad Pro M4",
        "description": "Apple M4 芯片，11英寸 Ultra Retina XDR",
        "price": 7999.0,
        "original_price": 8499.0,
        "category": "平板",
        "brand": "Apple",
        "stock": 55,
        "rating": 4.8,
    },
    {
        "id": 8,
        "name": "华为 MatePad Pro 13.2",
        "description": "13.2英寸 OLED 柔性屏，天生会画",
        "price": 4999.0,
        "original_price": 5499.0,
        "category": "平板",
        "brand": "华为",
        "stock": 40,
        "rating": 4.5,
    },
    {
        "id": 9,
        "name": "小米平板 7 Pro",
        "description": "12.4英寸 3K 屏，骁龙 8+ Gen 1",
        "price": 2999.0,
        "original_price": 3299.0,
        "category": "平板",
        "brand": "小米",
        "stock": 90,
        "rating": 4.3,
    },
    {
        "id": 10,
        "name": "Sony WH-1000XM6",
        "description": "旗舰级降噪耳机，30小时续航",
        "price": 2999.0,
        "original_price": 3499.0,
        "category": "耳机",
        "brand": "Sony",
        "stock": 70,
        "rating": 4.7,
    },
    {
        "id": 11,
        "name": "AirPods Pro 3",
        "description": "Apple H3 芯片，自适应降噪",
        "price": 1999.0,
        "original_price": 1999.0,
        "category": "耳机",
        "brand": "Apple",
        "stock": 150,
        "rating": 4.6,
    },
    {
        "id": 12,
        "name": "华为 FreeBuds Pro 4",
        "description": "超感知降噪，星闪连接",
        "price": 1499.0,
        "original_price": 1699.0,
        "category": "耳机",
        "brand": "华为",
        "stock": 100,
        "rating": 4.4,
    },
    {
        "id": 13,
        "name": "小米 GaN 充电器 67W",
        "description": "氮化镓快充，兼容多种快充协议",
        "price": 129.0,
        "original_price": 149.0,
        "category": "配件",
        "brand": "小米",
        "stock": 500,
        "rating": 4.2,
    },
    {
        "id": 14,
        "name": "倍思 100W 数据线",
        "description": "Type-C to Type-C 快充线，1.5米",
        "price": 49.0,
        "original_price": 59.0,
        "category": "配件",
        "brand": "倍思",
        "stock": 800,
        "rating": 4.1,
    },
    {
        "id": 15,
        "name": "华为超级快充 120W",
        "description": "Type-C 双口充电器，支持笔记本充电",
        "price": 269.0,
        "original_price": 299.0,
        "category": "配件",
        "brand": "华为",
        "stock": 200,
        "rating": 4.3,
    },
]

FALLBACK_USERS = [
    {
        "id": 1,
        "name": "张三",
        "level": "platinum",
        "phone": "138****8888",
        "address": "北京市朝阳区建国路88号",
        "preferences": '{"shipping": "京东自营", "brand_preference": ["华为", "Apple"]}',
    },
    {
        "id": 2,
        "name": "李四",
        "level": "gold",
        "phone": "139****6666",
        "address": "上海市浦东新区张江路100号",
        "preferences": '{"shipping": "顺丰速运", "brand_preference": ["小米"]}',
    },
    {
        "id": 3,
        "name": "王五",
        "level": "silver",
        "phone": "137****5555",
        "address": "广州市天河区体育西路50号",
        "preferences": '{"shipping": "中通快递"}',
    },
    {
        "id": 4,
        "name": "赵六",
        "level": "regular",
        "phone": "136****2222",
        "address": "深圳市南山区科技园南路1号",
        "preferences": '{"brand_preference": ["Apple", "Sony"]}',
    },
    {
        "id": 5,
        "name": "钱七",
        "level": "regular",
        "phone": "135****9999",
        "address": "杭州市西湖区文三路200号",
        "preferences": "{}",
    },
]

FALLBACK_ORDERS = [
    {
        "id": 1,
        "order_no": "JD20240001",
        "user_id": 1,
        "product_id": 1,
        "quantity": 1,
        "total_price": 6999.0,
        "status": "delivered",
    },
    {
        "id": 2,
        "order_no": "JD20240002",
        "user_id": 1,
        "product_id": 5,
        "quantity": 1,
        "total_price": 8999.0,
        "status": "shipped",
    },
    {
        "id": 3,
        "order_no": "JD20240003",
        "user_id": 2,
        "product_id": 3,
        "quantity": 2,
        "total_price": 9998.0,
        "status": "delivered",
    },
    {
        "id": 4,
        "order_no": "JD20240004",
        "user_id": 2,
        "product_id": 13,
        "quantity": 1,
        "total_price": 129.0,
        "status": "pending",
    },
    {
        "id": 5,
        "order_no": "JD20240005",
        "user_id": 3,
        "product_id": 2,
        "quantity": 1,
        "total_price": 9999.0,
        "status": "returned",
    },
    {
        "id": 6,
        "order_no": "JD20240006",
        "user_id": 3,
        "product_id": 10,
        "quantity": 1,
        "total_price": 2999.0,
        "status": "delivered",
    },
    {
        "id": 7,
        "order_no": "JD20240007",
        "user_id": 4,
        "product_id": 7,
        "quantity": 1,
        "total_price": 7999.0,
        "status": "shipped",
    },
    {
        "id": 8,
        "order_no": "JD20240008",
        "user_id": 5,
        "product_id": 4,
        "quantity": 1,
        "total_price": 10999.0,
        "status": "delivered",
    },
    {
        "id": 9,
        "order_no": "JD20240009",
        "user_id": 5,
        "product_id": 11,
        "quantity": 2,
        "total_price": 3998.0,
        "status": "refunding",
    },
    {
        "id": 10,
        "order_no": "JD20240010",
        "user_id": 1,
        "product_id": 12,
        "quantity": 1,
        "total_price": 1499.0,
        "status": "delivered",
    },
]

FALLBACK_LOGISTICS = [
    {
        "id": 1,
        "order_id": 1,
        "carrier": "京东物流",
        "tracking_no": "JD001234567",
        "status": "delivered",
        "current_location": "北京通州分拣中心",
        "estimated_delivery": date(2024, 1, 15),
        "events": '[{"time": "2024-01-10 10:00", "location": "北京通州分拣中心", "status": "已签收"}]',
    },
    {
        "id": 2,
        "order_id": 2,
        "carrier": "顺丰速运",
        "tracking_no": "SF001234568",
        "status": "in_transit",
        "current_location": "深圳宝安中转站",
        "estimated_delivery": date(2024, 1, 20),
        "events": '[{"time": "2024-01-16 08:00", "location": "深圳宝安中转站", "status": "运输中"}]',
    },
    {
        "id": 3,
        "order_id": 3,
        "carrier": "京东物流",
        "tracking_no": "JD001234569",
        "status": "delivered",
        "current_location": "上海浦东配送站",
        "estimated_delivery": date(2024, 1, 12),
        "events": '[{"time": "2024-01-11 15:00", "location": "上海浦东配送站", "status": "已签收"}]',
    },
    {
        "id": 4,
        "order_id": 5,
        "carrier": "圆通速递",
        "tracking_no": "YT001234570",
        "status": "delivered",
        "current_location": "广州天河",
        "estimated_delivery": date(2024, 1, 14),
        "events": '[{"time": "2024-01-13 09:30", "location": "广州天河", "status": "已签收"}]',
    },
    {
        "id": 5,
        "order_id": 6,
        "carrier": "顺丰速运",
        "tracking_no": "SF001234571",
        "status": "delivered",
        "current_location": "广州天河",
        "estimated_delivery": date(2024, 1, 18),
        "events": '[{"time": "2024-01-17 11:00", "location": "广州天河", "status": "已签收"}]',
    },
    {
        "id": 6,
        "order_id": 7,
        "carrier": "京东物流",
        "tracking_no": "JD001234572",
        "status": "in_transit",
        "current_location": "深圳南山",
        "estimated_delivery": date(2024, 1, 22),
        "events": '[{"time": "2024-01-19 07:00", "location": "深圳南山", "status": "运输中"}]',
    },
    {
        "id": 7,
        "order_id": 8,
        "carrier": "中通快递",
        "tracking_no": "ZT001234573",
        "status": "delivered",
        "current_location": "杭州西湖",
        "estimated_delivery": date(2024, 1, 16),
        "events": '[{"time": "2024-01-15 14:00", "location": "杭州西湖", "status": "已签收"}]',
    },
    {
        "id": 8,
        "order_id": 9,
        "carrier": "中通快递",
        "tracking_no": "ZT001234574",
        "status": "delivered",
        "current_location": "杭州西湖",
        "estimated_delivery": date(2024, 1, 17),
        "events": '[{"time": "2024-01-16 10:00", "location": "杭州西湖", "status": "已签收"}]',
    },
    {
        "id": 9,
        "order_id": 10,
        "carrier": "京东物流",
        "tracking_no": "JD001234575",
        "status": "delivered",
        "current_location": "北京朝阳",
        "estimated_delivery": date(2024, 1, 13),
        "events": '[{"time": "2024-01-12 16:00", "location": "北京朝阳", "status": "已签收"}]',
    },
]


def _export_csv(table_name: str, rows: list[dict]):
    """导出数据到 CSV（UTF-8 BOM）。"""
    if not rows:
        return
    SEED_DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = SEED_DATA_DIR / f"{table_name}.csv"
    # 将 date 对象转字符串以便 CSV 导出
    serializable = []
    for row in rows:
        r = dict(row)
        for k, v in r.items():
            if isinstance(v, date):
                r[k] = v.isoformat()
        serializable.append(r)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(serializable[0].keys()))
        writer.writeheader()
        writer.writerows(serializable)
    print(f"    [OK] 已导出 {len(rows)} 行 -> {path}")


async def seed():
    """执行数据填充。"""
    await ensure_db()

    async for session in get_session():
        # 清空旧数据（注意外键顺序）
        for table in (Logistic, Order, Product, User, Category):
            await session.execute(delete(table))
        await session.flush()

        # 分类
        categories = [Category(**c) for c in FALLBACK_CATEGORIES]
        session.add_all(categories)
        await session.flush()

        # 商品
        products = [Product(**p) for p in FALLBACK_PRODUCTS]
        session.add_all(products)
        await session.flush()

        # 用户
        users = [User(**u) for u in FALLBACK_USERS]
        session.add_all(users)
        await session.flush()

        # 订单
        orders = [Order(**o) for o in FALLBACK_ORDERS]
        session.add_all(orders)
        await session.flush()

        # 物流
        logistics = [Logistic(**item) for item in FALLBACK_LOGISTICS]
        session.add_all(logistics)

        await session.commit()

        # 统计
        print("\n  [OK] 种子数据已写入：")
        print(f"     分类: {len(categories)}")
        print(f"     商品: {len(products)}")
        print(f"     用户: {len(users)}")
        print(f"     订单: {len(orders)}")
        print(f"     物流: {len(logistics)}")

        # 导出 CSV
        _export_csv("categories", FALLBACK_CATEGORIES)
        _export_csv("products", FALLBACK_PRODUCTS)
        _export_csv("users", FALLBACK_USERS)
        _export_csv("orders", FALLBACK_ORDERS)
        _export_csv("logistics", FALLBACK_LOGISTICS)

    await close_db()


def main():
    """CLI 入口。"""
    asyncio.run(seed())


if __name__ == "__main__":
    main()
