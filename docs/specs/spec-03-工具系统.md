# Spec-03: 工具系统

> Feature: 工具系统（Tool Registry）
> 对应 S02
> 前置: Spec-02（依赖 LLM 层用于 Tool Schema 生成）+ Spec-01（依赖数据模型）
> 注意: Tool 本身不调 LLM，只调 repository + rag.retriever
> 进度: ✅ 类架构实现完成：BaseTool + ToolSpec + ToolRegistry + 7 个工具类，194 个测试通过，ruff clean

---

## 1. 功能概述

统一的工具注册和管理系统。所有 Agent 通过 Tool Registry 发现和调用工具。

---

## 2. 接口设计

### BaseTool

```python
"""ecoagent/tools/base.py"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class ToolSpec:
    name: str                           # 工具名（唯一）
    description: str                    # LLM 理解的功能描述
    args_schema: dict                   # JSON Schema 描述参数
    """
    {
        "type": "object",
        "properties": {
            "product_name": {"type": "string", "description": "商品名称或关键词"},
            "category": {"type": "string", "description": "品类筛选"},
        },
        "required": ["product_name"]
    }
    """


class BaseTool(ABC):
    @property
    @abstractmethod
    def spec(self) -> ToolSpec: ...

    @abstractmethod
    def execute(self, **kwargs) -> str:
        """执行工具，返回结构化文本结果"""

    def to_openai_tool(self) -> dict:
        """转换为 OpenAI function calling 格式"""
        return {
            "type": "function",
            "function": {
                "name": self.spec.name,
                "description": self.spec.description,
                "parameters": self.spec.args_schema,
            }
        }
```

### ToolRegistry

```python
"""ecoagent/tools/registry.py"""


class ToolRegistry:
    """工具注册表，单例"""

    def __init__(self):
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        self._tools[tool.spec.name] = tool

    def get(self, name: str) -> BaseTool | None: ...

    def list_specs(self) -> list[ToolSpec]:
        """返回所有工具规格"""

    def list_openai_tools(self) -> list[dict]:
        """返回所有工具的 OpenAI 格式，用于 bind_tools()"""

    def execute(self, name: str, **kwargs) -> str:
        """执行工具，带异常封装"""
```

**初始化时机：** 应用启动时注册，一次性完成。

```python
# ecoagent/tools/__init__.py

registry = ToolRegistry()
registry.register(ProductSearchTool())
registry.register(ProductDetailTool())
registry.register(OrderQueryTool())
registry.register(OrderReturnTool())
registry.register(LogisticsTrackTool())
registry.register(KBSearchTool())
registry.register(MembershipQueryTool())
```

---

## 3. 工具列表

### ProductSearchTool

| 项 | 值 |
|---|---|
| name | `product_search` |
| description | 根据关键词、品类、价格范围、品牌搜索商品，返回匹配的商品列表 |
| args_schema | keyword (可选), category (可选), min_price (可选), max_price (可选), brand (可选), sort_by (default/price_asc/price_desc/rating), limit (默认 5) |
| execute | 调 ProductRepository.search() → 格式化为文本列表 |

### ProductDetailTool

| 项 | 值 |
|---|---|
| name | `product_detail` |
| description | 根据商品 ID 查询详细信息，包括商品描述、参数、评分、库存 |
| args_schema | product_id (必填, int) |
| execute | 调 ProductRepository.get_by_id() → 格式化详细信息 |

### OrderQueryTool

| 项 | 值 |
|---|---|
| name | `order_query` |
| description | 通过订单号或用户 ID 查询订单信息，包括订单状态、商品、金额 |
| args_schema | order_no (必填, str), user_id (可选, int) |
| execute | 调 OrderRepository.get_by_order_no() 或 get_by_user_id() |

### OrderReturnTool

| 项 | 值 |
|---|---|
| name | `order_return` |
| description | 查询某订单的退换货状态、进度和所需材料 |
| args_schema | order_no (必填, str) |
| execute | 查订单状态 → 按状态返回退换货指引 |

### LogisticsTrackTool

| 项 | 值 |
|---|---|
| name | `logistics_track` |
| description | 通过订单号或运单号查询物流信息 |
| args_schema | order_no (可选, str), tracking_no (可选, str) |
| execute | 调 LogisticRepository.get_by_order_id() |

### KBSearchTool

| 项 | 值 |
|---|---|
| name | `kb_search` |
| description | 从知识库中检索相关信息，如退换货政策、配送说明、会员权益、FAQ、商品规格等 |
| args_schema | query (必填, str), top_k (可选, 默认 3) |
| execute | 调 rag.kb_rag.retrieve(query, top_k) → 返回相关片段 |

### MembershipQueryTool

| 项 | 值 |
|---|---|
| name | `membership_query` |
| description | 查询会员等级信息和对应权益 |
| args_schema | user_id (可选, int, 默认 1) |
| execute | 调 UserRepository.get_by_id() → 返回等级 + 权益描述 |

---

## 4. 输出格式约定

所有 Tool 的 `execute()` 返回 **结构化文本**（非 JSON），方便 LLM 直接消费：

```
商品名: iPhone 15 Pro
价格: ¥7999
评分: 4.8/5
库存: 有货
品类: 手机
品牌: Apple
描述: ...
```

不返回纯 JSON——LLM 读文本比读 JSON 更可靠。

---

## 5. 测试

| 测试 | 内容 |
|---|---|
| test_base.py | BaseTool 接口 / ToolSpec / to_openai_tool 格式 |
| test_registry.py | 注册 / 获取 / 列表 / execute 分发 |
| test_tools_product.py | ProductSearchTool / ProductDetailTool 在 mock db 上执行 |
| test_tools_order.py | OrderQueryTool / OrderReturnTool |
| test_tools_logistics.py | LogisticsTrackTool |
| test_tools_kb_search.py | KBSearchTool（mock rag 层） |
| test_tools_membership.py | MembershipQueryTool |

---

## 6. 验收标准

- [x] 全部 7 个 Tool 注册到 registry
- [x] 每个 Tool 的 `to_openai_tool()` 输出合法 OpenAI function calling schema
- [x] 每个 Tool 的 `execute()` 在 mock 数据下返回非空字符串
- [x] registry.execute("product_search", keyword="手机") 返回结果
- [x] Tool 输出格式为结构化文本（非 JSON）
- [x] 所有测试通过 + ruff clean
- [x] **审核门禁：本 spec 完成后须由人审核确认，确认后询问是否要 git commit，再进入下一个 spec**
