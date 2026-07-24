# ADR-006: Tool Abstraction and Worker Security Isolation

## Status

Accepted

## Date

2026-07-24

## Context

EcoAgent 有多个 Worker（ProductAgent / OrderAgent / PolicyAgent），每个 Worker 需要调用不同领域的工具。工具系统面临以下设计约束：

1. **工具需要明确的定义规范** — LLM 通过 function calling 调用工具，需要一个标准契约（名称、描述、参数 schema）
2. **工具必须隔离** — OrderAgent 不能调用 `product_search`，PolicyAgent 不能调用 `order_query`
3. **工具注册要防冲突** — 同名工具不应重复注册
4. **容易扩展** — 添加新工具只需实现接口 + 注册
5. **统一错误处理** — 工具执行异常不应传播到 Agent 层

## Decision

采用 **BaseTool 抽象基类 + ToolRegistry 注册表 + Per-Worker 工具列表** 的三层工具架构。

### Layer 1: ToolSpec + BaseTool

每个工具由两部分组成：

**ToolSpec**（定义规范）：
- `name`: 唯一的工具名称（如 `product_search`）
- `description`: LLM 能理解的描述（决定了 LLM 何时选择这个工具）
- `args_schema`: JSON Schema 参数定义

**BaseTool**（执行逻辑）：
- `spec`: 返回 ToolSpec
- `execute(**kwargs) -> str`: 异步执行方法，返回结构化文本
- `to_openai_tool()`: 转换为 OpenAI function calling 格式

这个分离让 LLM 看到的"工具定义"（ToolSpec）和实际执行逻辑解耦——可以独立修改描述而不改执行代码。

### Layer 2: ToolRegistry 注册表

```python
class ToolRegistry:
    def register(self, tool: BaseTool) -> None
    def get(self, name: str) -> BaseTool | None
    def list_specs(self) -> list[ToolSpec]
    def list_openai_tools(self) -> list[dict]
    async def execute(self, name: str, **kwargs) -> str
```

关键设计：
- **单例模式**：整个进程使用一个 ToolRegistry
- **同名检测**：重复注册抛 `ValueError`
- **统一异常处理**：`execute()` 内部捕获所有异常，返回错误文本而非抛出调用链

### Layer 3: Per-Worker 工具隔离

每个 Worker 在构建时从全量工具列表中选取自己能使用的工具：

```python
PRODUCT_TOOLS = ["product_search", "product_detail", "membership", "kb_search"]
ORDER_TOOLS = ["order_query", "order_return", "logistics_track", "kb_search"]
POLICY_TOOLS = ["kb_search"]
```

- Worker 构建时只将自己的工具列表传给 LLM 的 function calling
- **即使 LLM 产生了错误的工具调用（例如 OrderAgent 调用了 product_search），工具层也会返回"未找到工具"**
- `kb_search` 是所有 Worker 共享的唯一工具——但它经过不同的 Prompt 上下文注入，行为不同

### 工具清单

| 工具 | Worker | 行为 | 安全约束 |
|---|---|---|---|
| `product_search` | Product | 商品搜索 | 只读，不修改数据 |
| `product_detail` | Product | 商品详情 | 只读 |
| `membership` | Product | 会员等级/积分查询 | 只读 |
| `order_query` | Order | 订单状态查询 | 必须验证订单归属（用户 ID 匹配） |
| `order_return` | Order | 退换货申请 | 必须验证订单归属 |
| `logistics_track` | Order | 物流追踪 | 只读 |
| `kb_search` | All | RAG 知识库检索 | 只读 |
| `memory_tool` | All | 记忆读写 | 只读共享 |

## Alternatives Considered

### 工具作为普通函数直接注册（Rejected）
- 没有统一的 `execute` 契约，异常处理散落在各个 Agent 中
- 没有 `ToolSpec`，LLM function calling 的参数描述写在 Agent Prompt 中
- **决策**：BaseTool + ToolSpec 提供标准契约

### 单 Agent + if-else 工具路由（Rejected）
- 一种思路：所有工具注册给一个 Agent，在工具内部做 if-else 判断当前 Worker 是否可以调用
- 但这样工具隔离逻辑和 Worker 逻辑耦合在一起
- **决策**：在 Worker 构建时通过工具列表静态隔离

### 动态权限检查（Rejected）
- 在 ToolRegistry.execute() 中检查调用方 Worker 的身份
- 增加了额外参数传递和运行时检查
- 静态的工具列表隔离更简单、更明确
- **决策**：静态列表，无运行时权限检查

## Consequences

### Positive

- 工具定义和执行分离：修改 ToolSpec（例如优化 LLM 选择工具的描述）不需要改 execute 代码
- 新增工具流程标准化：继承 BaseTool → 实现 execute → 注册到 registry → 加到对应 Worker 的列表
- `list_openai_tools()` 自动化产出 OpenAI function calling 格式，Agent 层无需手动构造
- 工具执行异常被 registry 统一捕获，不会导致整个 Agent 崩溃

### Negative

- 每个 Worker 的工具列表需要**显式维护**——新增工具时需要确认哪些 Worker 可以使用
- 工具返回值目前全是 `str`，结构化返回需要额外的类型定义
- 工具注册顺序有影响：如果两个工具相互依赖，需要确保按正确顺序注册

### Mitigations

- Worker 工具列表集中声明在 `tools/__init__.py` 的 `TOOL_DEFINITIONS` 中，一处维护
- 工具间不相互调用（每个工具独立查询数据库或 RAG），避免了依赖顺序问题
- 工具返回 `str` 降低了 Agent 解析成本——所有工具结果以自然语言（结构化文本）返回，LLM 理解成本最低

## References

- [BaseTool / ToolSpec 定义](ecoagent/tools/base.py)
- [ToolRegistry 实现](ecoagent/tools/registry.py)
- [工具注册入口（TOOL_DEFINITIONS）](ecoagent/tools/__init__.py)
- [Worker 构建时的工具隔离](ecoagent/agent/__init__.py)
- [Product 工具实现](ecoagent/tools/product.py)
- [Order 工具实现](ecoagent/tools/order.py)
- [Memory 工具实现](ecoagent/tools/memory.py)
