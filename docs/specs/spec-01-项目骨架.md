# Spec-01: 项目骨架

> Feature: 项目骨架
> 对应 S00 + S04
> 前置: 无

---

## 1. 功能概述

初始化 EcoAgent 项目的完整基础设施：项目配置、数据模型、Mock 数据生成。

任务分两步：
1. **S00** — pyproject.toml / .env / ruff / git / 包骨架
2. **S04** — SQLAlchemy 数据模型 / repository / seed 脚本

---

## 2. 技术选型

| 项 | 值 |
|---|---|
| 项目名 | ecoagent |
| 包名 | ecoagent |
| Python | ≥ 3.10 |
| 包管理 | uv |
| 数据 ORM | SQLAlchemy 2.0 + aiosqlite |
| 代码质量 | ruff (line-length=100, target-version=py310) |
| 测试 | pytest + pytest-cov |

---

## 3. 数据模型（SQLAlchemy）

### products

```python
class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))           # 商品名
    description: Mapped[str] = mapped_column(Text)           # 描述
    price: Mapped[float]                                     # 价格
    original_price: Mapped[float | None]                     # 原价（用于展示折扣）
    category: Mapped[str] = mapped_column(String(50))        # 品类
    brand: Mapped[str] = mapped_column(String(100))          # 品牌
    stock: Mapped[int]                                       # 库存
    rating: Mapped[float] = mapped_column(default=0.0)       # 评分
    image_url: Mapped[str | None]                            # 图片 URL（mock）
    created_at: Mapped[datetime] = mapped_column(default=func.now())
```

### orders

```python
class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_no: Mapped[str] = mapped_column(String(50), unique=True)  # 订单号 JD2024xxxx
    user_id: Mapped[int]
    product_id: Mapped[int]
    quantity: Mapped[int]
    total_price: Mapped[float]
    status: Mapped[str] = mapped_column(String(20))  # pending / shipped / delivered / returned / refunding
    created_at: Mapped[datetime] = mapped_column(default=func.now())
    updated_at: Mapped[datetime] = mapped_column(default=func.now(), onupdate=func.now())
```

### users

```python
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    level: Mapped[str] = mapped_column(String(20), default="regular")  # regular / silver / gold / platinum
    phone: Mapped[str | None]
    address: Mapped[str | None]
    preferences: Mapped[str | None] = mapped_column(Text)  # JSON: {"shipping": "京东自营", "brand_preference": ["华为", "小米"]}
    created_at: Mapped[datetime] = mapped_column(default=func.now())
```

### logistics

```python
class Logistic(Base):
    __tablename__ = "logistics"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int]
    carrier: Mapped[str] = mapped_column(String(50))        # 快递公司
    tracking_no: Mapped[str] = mapped_column(String(100))   # 运单号
    status: Mapped[str] = mapped_column(String(20))         # in_transit / delivered / exception
    current_location: Mapped[str | None]
    estimated_delivery: Mapped[date | None]
    events: Mapped[str | None] = mapped_column(Text)        # JSON: 物流轨迹 [{time, location, status}, ...]
    created_at: Mapped[datetime] = mapped_column(default=func.now())
```

### categories

```python
class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    description: Mapped[str | None]
```

---

## 4. Repository 层

```python
class ProductRepository:
    async def search(self, keyword: str | None = None, category: str | None = None,
                     min_price: float | None = None, max_price: float | None = None,
                     brand: str | None = None, sort_by: str = "default",
                     limit: int = 10) -> list[Product]: ...

    async def get_by_id(self, product_id: int) -> Product | None: ...
    async def get_by_ids(self, ids: list[int]) -> list[Product]: ...
    async def get_all_categories(self) -> list[Category]: ...

class OrderRepository:
    async def get_by_order_no(self, order_no: str) -> Order | None: ...
    async def get_by_user_id(self, user_id: int) -> list[Order]: ...
    async def get_with_logistics(self, order_no: str) -> dict | None: ...

class UserRepository:
    async def get_by_id(self, user_id: int) -> User | None: ...
    async def update_preferences(self, user_id: int, preferences: dict) -> None: ...

class LogisticRepository:
    async def get_by_order_id(self, order_id: int) -> Logistic | None: ...
    async def get_tracking(self, tracking_no: str) -> Logistic | None: ...
```

注意：`seed.py` 直接写裸数据不进 repository。种子数据由 `uv run python -m ecoagent.seed` 执行。

---

## 5. 配置文件结构

### pyproject.toml 关键配置

```toml
[project]
name = "ecoagent"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = [
    "langgraph>=0.4",
    "streamlit>=1.40",
    "chromadb>=0.6",
    "redis>=5.0",
    "fakeredis>=2.0",
    "openai>=1.60",
    "pymupdf>=1.25",
    "python-docx>=1.1",
    "sqlalchemy>=2.0",
    "aiosqlite>=0.20",
    "fastapi>=0.115",
    "uvicorn>=0.34",
    "httpx>=0.28",
]

[tool.ruff]
line-length = 100
target-version = "py310"

[tool.ruff.format]
quote-style = "double"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-x -v"
```

### .env.example

```bash
# LLM
LLM_API_KEY=
LLM_BASE_URL=https://api.siliconflow.cn/v1
LLM_MODEL=Qwen/Qwen3-8B

# LLM-as-Judge
JUDGE_API_KEY=
JUDGE_BASE_URL=https://api.siliconflow.cn/v1
JUDGE_MODEL=Qwen/Qwen3-30B

# Embedding
EMBEDDING_API_KEY=
EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1
EMBEDDING_MODEL=BAAI/bge-large-zh-v1.5

# Reranker
RERANKER_API_KEY=
RERANKER_BASE_URL=https://api.siliconflow.cn/v1
RERANKER_MODEL=BAAI/bge-reranker-v2-m3

# Qwen-VL（图表处理）
QWEN_VL_API_KEY=
QWEN_VL_BASE_URL=
QWEN_VL_MODEL=qwen-vl-max

# Redis
REDIS_URL=redis://localhost:6379/0

# ChromaDB
CHROMA_PATH=data/chromadb

# Database
DATABASE_URL=sqlite+aiosqlite:///data/ecoagent.db
```

---

## 6. 包骨架

```
ecoagent/
├── __init__.py          # __version__ = "0.1.0"
├── config.py            # load_config() → Config dataclass
├── data/
│   ├── __init__.py
│   ├── database.py      # async engine + session factory
│   ├── models.py        # 所有 SQLAlchemy 模型
│   ├── seed.py          # Mock 数据生成（CLI 入口）
│   └── repository.py    # 数据仓库
├── agent/__init__.py
├── api/__init__.py
├── tools/__init__.py
├── rag/__init__.py
├── infra/__init__.py
└── seed_data/           # 空目录，运行时生成 csv
```

---

## 7. 种子数据生成策略

使用 **LLM** 生成 Mock 数据，避免手写。

`seed.py` 实现：

```python
# 1. 检查 LLM API 是否可用
# 2. 如果可用 → 用 LLM 生成 JSON 数据（每个表生成 prompt + parse JSON）
# 3. 如果不可用 → 降级到内置的 fallback 数据
# 4. 写入 SQLite + 导出 CSV 到 seed_data/
# 5. 打印统计："已生成 50 个商品 / 20 个订单 / ..."
```

Fallback 数据（最少 10 个商品 5 个订单）直接写在 `seed.py` 硬编码。

---

## 8. 测试

| 测试 | 内容 |
|---|---|
| test_config.py | 加载配置 / 缺失 key 抛异常 |
| test_models.py | 模型字段正确，可创建 + 查询 |
| test_repository.py | repository CRUD mock db |
| test_seed.py | seed 脚本执行后数据库非空 |

---

## 9. 实施顺序

```
1. [x] pyproject.toml → uv sync → 验证安装
2. [x] .gitignore + .env.example
3. [x] ecoagent/__init__.py + config.py
4. [x] 6 个空 __init__.py 子模块
5. [x] SQLAlchemy 模型 (models.py)
6. [x] database.py + repository.py
7. [x] seed.py + fallback 数据
8. [x] tests/ 骨架 + test_config / test_models
9. [x] ruff format + ruff check → 验证通过
10. [x] uv run python -m ecoagent.seed → 验证数据生成
```

---

## 10. 验收标准

- [x] `uv sync` exit 0
- [x] `uv run pytest -x -v` ≥ 5 个测试通过（实际 19 个）
- [x] `uv run ruff check .` 0 errors
- [x] `uv run python -m ecoagent.seed` SQLite 数据库写入成功
- [x] `.env.example` 所有 key 占位符无实际值
- [x] `import ecoagent; ecoagent.__version__` 打印 0.1.0
- [ ] **审核门禁：本 spec 完成后须由人审核确认，确认后询问是否要 git commit，再进入下一个 spec**
