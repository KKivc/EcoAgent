# Plan-03: Supervisor + Worker Agents 实现计划

## Context

Plan-01 和 Plan-02 已完成纯向量 RAG 和图谱增强检索。当前 Agent 是单 Agent 模式（CustomerServiceAgent），所有 8 个工具在同一 Agent 中。Plan-03 的目标是升级为 Supervisor-Worker 多 Agent 架构，增强可扩展性和领域隔离。

**需特别关注**：边界条件（路由不确定性/无匹配）、异常处理（Worker 崩溃/LLM 失败）、并发（多用户/共享状态）、数据库一致性（异步事务/竞争条件）、架构正确性。

---

## Architecture

### 模式选型: Supervisor + WorkerRegistry 可拔插链路 + 两层路由

```
WorkerRegistry (单例, 在 agents/__init__.py)
  ├── register("product", ProductAgent)
  ├── register("order", OrderAgent)
  └── register("policy", PolicyAgent)

Supervisor Graph (动态构建)
  │
  ├── Fast Path: 路由缓存 + 规则匹配 (零LLM)
  │     检查顺序: session缓存 → 关键词/正则 → 问候直回
  │     任一命中 → dispatch Worker 或 synthesize，不走 LLM
  │
  ├── Slow Path: LLM 路由 (仅当 Fast Path 无匹配)
  │     从 registry 读取可用 Worker 列表，LLM 分析意图
  │
  ├── execute_&lt;name&gt; nodes (动态生成, 每个 worker 一个)
  │     函数式子图: 独立 ReAct 循环, 独立 LLM + tools
  │
  └── synthesize node (汇总回复)
```

**为什么不是嵌套 StateGraph？** LangGraph 支持 StateGraph 嵌套，但嵌套图在 state 合并、trace 记录和错误传播方面都更复杂。使用 **函数式子图**（Worker 作为 graph 中的一个 node，内部跑自己的 LLM+tool 循环），每个 Worker 有独立的作用域和错误隔离，便于单元测试。

**可拔插设计**：Supervisor 不硬编码任何 Worker 名称。graph 构建时扫描 `WorkerRegistry`，为每个注册的 Worker 动态创建 `execute_<name>` 节点和路由边。Worker 的 tool 列表通过 `WORKER_TOOLS` 集中映射。增删 Worker 只需注册/注销一行代码。

**向后兼容**：保留 `CustomerServiceAgent` 类名，重新实现。所有现有测试的 mock 和断言保持不变。

---

## 边界条件分析

| 边界 | 策略 | 实现方式 |
|------|------|---------|
| **无法路由** (闲聊/无类别) | Supervisor 直接回复，不调度 Worker | 规则层：问候/感谢直接回。LLM 层：`general` 类别 fallback |
| **多类别混合** (e.g. 查订单+查商品) | Supervisor 先分派最相关 Worker，结果不满意再分派第二个 | `plan` 字段记录剩余待处理意图；每次 dispatch 后检查 plan |
| **Worker 无可用** (key 缺失) | graceful skip: Supervisor 记录 warning，继续其他 Worker | 同 VLMDescriber `_enabled` 模式 |
| **对话重置** | `reset()` 清空消息 + checkpoint | LangGraph MemorySaver checkpointer |
| **空输入/超长输入** | 输入校验在入口层 | chat() 保留现有 ValueError + 加 token 截断 |
| **推理循环超限** | Supervisor 10轮 + Worker 5轮 独立计数 | SupervisorState.iteration 双重限制 |
| **同轮次连续问题** | 复用已知 `routing_decision`，不调路由 LLM | `AgentState.routing_decision` 持久化，`should_continue` 从 state 读取 |

---

## 异常处理分析

| 异常场景 | 当前行为 | Plan-03 行为 |
|---------|---------|-------------|
| **Worker LLM 超时/失败** | 抛 RuntimeError | Worker 内 catch → 返回 `WorkerResult(error="LLM temporarily unavailable")` → Supervisor 继续 |
| **Tool 执行异常** | 返回错误 Message | 同现有模式：ToolExecutionError 作为结构化结果返回，LLM 下次调用解释 |
| **RAG 不可用** | graceful skip | Worker 感知不到 RAG 存在，kbtool 返回空 |
| **State 字段缺失/损坏** | AttributeError | 字段用 `.get()` + 默认值；Validator node 前置检查 |
| **Worker 死循环** | 硬限制 10 轮 | Worker 级 5 轮上限 + Supervisor 级 10 轮上限 |
| **并发 Order 取消竞争** | 未保护 | Task 3.5 加乐观锁或状态校验重试 |
| **Checkpoint 写入失败** | 未实现 | try/catch 降级到内存模式 |

---

## 并发与一致性

### 每个 Conversation 的隔离模型

```
User A (thread_id="a_001")    User B (thread_id="a_002")
    │                              │
    ▼                              ▼
SupervisorGraph.ainvoke()    SupervisorGraph.ainvoke()
    │                              │
    ▼                              ▼
agent_a_instance            agent_b_instance
    │                              │
    ▼                              ▼
db_session_pool ─────────── SQLite (WAL mode, single-writer)
```

- **无共享状态** — 每个 `chat()` 调用创建自己的 Agent 实例
- **Database session** — SQLAlchemy async session per request，由 session pool 管理
- **SQLite WAL** — 确认 `database.py` 连接字符串后附加 `?mode=wal`
- **原子操作** — `cancel_order` 加行级一致性检查（before-after 状态 validate）

### 潜在的竞争条件

1. **cancel_order 竞争**: 两个请求同时取消同一 pending 订单
   - **解法**: 读取 `order.status` → 检查 status == "pending" → 写入 `order.status = "cancelled"` 之间有空窗
   - **SQLite fix**: 使用原子 UPDATE + WHERE status='pending'，检查 affected_rows == 1
   - 见 Task 3.5

2. **ChromaDB 并发写入**: KBRAG 文档入库
   - ChromaDB client 是线程安全的，目前只有一个 KBRAG 实例

---

## 任务分解

### 依赖关系

```
3.1 State+Graph ──→ 3.2 BaseWorker ──→ 3.3 Worker Agents ──┐
                                                              ├──→ 3.4 Supervisor 集成 ──→ 3.5 Checkpoint ──→ 3.6 回归
3.1 ─────────────────────────────────────────────────────────┘
```

---

### Task 3.1: State & Graph 基础设施

**Description:** 创建 SupervisorState、SupervisorGraph 构建器、Supervisor Node。更新 `agent/__init__.py` 导出。

**Acceptance criteria:**

- [ ] `ecoagent/agent/state.py` — `SupervisorState`（继承/扩展现有 AgentState）
  ```python
  class SupervisorState(TypedDict):
      messages: Annotated[list, add_messages]    # 完整对话历史
      times: int                                   # 总循环计数
      routing_decision: str | None                 # product/order/policy/mixed/general
      plan: list[str] | None                       # [product, order] 待处理队列
      worker_results: dict[str, Any]               # {worker_name: result}
      current_phase: str                           # routing / executing / synthesizing / done
  ```
- [ ] `ecoagent/agent/graph.py` — `build_supervisor_graph(llm_client, checkpointer=None, worker_registry=None)` 返回 CompiledStateGraph
  - 当前 Nodes: `supervisor_routing`, `synthesize`
  - 当前 Edges: supervisor_routing → synthesize → END
  - Task 3.4: 添加 execute_\<name\> 节点 + should_continue 条件边
- [ ] Supervisor Node: 调用 LLM 路由，解析意图，填充 `plan` 字段。路由 prompt 从 `ecoagent/infra/prompts/router.md` 加载（已有文件，需更新加入可用 Worker 列表和 plan 队列逻辑）
- [ ] Supervisor Node 无法识别意图时 `routing_decision = "general"`，直接合成回复
- [ ] `supervisor_routing` 检测 worker 不可用时（config 缺失）跳过对应的 worker
- [ ] `agent/__init__.py` 更新导出：`SupervisorState`, `build_supervisor_graph`
- [ ] `CustomerServiceAgent.chat()` 保持签名不变，内部使用 Supervisor 图（Task 3.4 实现）
- [ ] 现有全部 `test_agent.py` 测试保持向后兼容（Task 3.4 切换图后验证）

**Verification:**
```bash
uv run pytest tests/test_agent.py -x -v
```

**Files likely touched:**
- `ecoagent/agent/__init__.py` — 更新
- `ecoagent/agent/state.py` — 新建
- `ecoagent/agent/graph.py` — 新建
- `ecoagent/agent/supervisor.py` — 新建
- `ecoagent/agent/agents/__init__.py` — 新建（WorkerRegistry）
- `ecoagent/infra/prompts/router.md` — 更新（路由 prompt + 可用 Worker 列表）

---

### Task 3.2: BaseWorkerAgent & Worker Registry

**Description:** 定义 Worker 接口，Worker 运行在独立的作用域中，有独立的 LLM 调用和工具循环。

**Acceptance criteria:**

- [ ] `ecoagent/agent/agents/base.py` — BaseWorkerAgent
  ```python
  @dataclass
  class WorkerContext:
      config: dict[str, Any]       # 运行时配置（LLM key, model 等）
      db_session: AsyncSession | None = None
      llm_client: LLMClient | None = None
      tool_registry: ToolRegistry | None = None
  
  @dataclass  
  class WorkerResult:
      response: str = ""
      messages: list[dict] = field(default_factory=list)
      error: str | None = None
      trace_steps: list[dict] = field(default_factory=list)
  
  class BaseWorkerAgent(ABC):
      """Worker 基类: domain-specific ReAct loop"""
      name: str  # product / order / policy
      # system_prompt 由 PromptManager 从 ecoagent/infra/prompts/{name}.md 加载
      available_tools: list[str]
      
      async def process(self, user_input: str, 
                        context: WorkerContext) -> WorkerResult
  ```
- [ ] Worker 内部 ReAct 循环：`call_llm → execute_tools → should_continue`（5轮上限）
- [ ] Worker 复用现有 `_TOOL_FUNCTIONS` 字典
- [ ] Worker tool 执行使用 ToolRegistry（含 timeout: 10s per tool）
- [ ] `Worker.process()` 捕获所有异常，返回 `WorkerResult(error=...)` 而非抛出
- [ ] Worker LLM API key 缺失时返回 `WorkerResult(error="LLM not configured")`
- [ ] 单元测试：WorkerResult 结构验证、异常降级验证、5 轮上限验证

**Verification:**
```bash
uv run pytest tests/test_agents_base.py -x -v
```

**Files likely touched:**
- `ecoagent/agent/agents/__init__.py` — 更新
- `ecoagent/agent/agents/base.py` — 新建
- `tests/test_agents_base.py` — 新建

---

### Task 3.3: Worker Agents — Product、Order、Policy

**Description:** 三个领域 Worker 实现，各自限定 tool 范围 + 独立 prompt。

**Acceptance criteria:**

- [ ] `ecoagent/agent/agents/product.py` — ProductAgent
  - tools: `search_products`, `get_product_detail`, `get_user_membership`, `kb_search`
  - prompt: 从 `ecoagent/infra/prompts/product.md` 加载（已有）

- [ ] `ecoagent/agent/agents/order.py` — OrderAgent
  - tools: `get_order_status`, `get_user_orders`, `cancel_order`, `logistics_track`, `kb_search`
  - prompt: 从 `ecoagent/infra/prompts/order.md` 加载（已有）

- [ ] `ecoagent/agent/agents/policy.py` — PolicyAgent
  - tools: `kb_search` only（政策知识全部来自 RAG）
  - prompt: 从 `ecoagent/infra/prompts/policy.md` 加载（已有）

- [ ] Worker 的 tool 列表通过 `WORKER_TOOLS` 集中映射（`agents/__init__.py`），Worker 类只声明 `name`，基类构造时自动加载对应工具子集
- [ ] 每个 Worker 使用独立的 LLM `chat_with_tools` 调用（没有跨 Worker 消息污染）
- [ ] 每个 Worker 的 `process()` 返回的 `WorkerResult.messages` 只包含该 Worker 内部消息
- [ ] 单元测试：每个 Worker 独立执行特定 tool、Worker 间隔离验证

**Verification:**
```bash
uv run pytest tests/test_agents_product.py -x -v
uv run pytest tests/test_agents_order.py -x -v
uv run pytest tests/test_agents_policy.py -x -v
```

**Files likely touched:**
- `ecoagent/agent/agents/product.py` — 新建
- `ecoagent/agent/agents/order.py` — 新建
- `ecoagent/agent/agents/policy.py` — 新建
- `ecoagent/agent/agents/__init__.py` — 更新
- `tests/test_agents_product.py` — 新建
- `tests/test_agents_order.py` — 新建
- `tests/test_agents_policy.py` — 新建

---

### Task 3.4: Supervisor 集成 — 路由、Dispatch、合成与异常

**Description:** 将 Supervisor Node、Workers 连接成完整图，处理路由、dispatch、结果合成和所有异常路径。

**Acceptance criteria:**

- [ ] `supervisor_routing` node:
  - **Level 1: 规则匹配**（零 LLM）：
    - 规则从 `ecoagent/infra/routing_rules.py` 加载（声明式列表，不硬编码）
    - 匹配类型：`greeting`（问候直回）、`keyword`（关键词）、`regex`（正则）
    - 命中规则且唯一意图 → 填充 `routing_decision`，不调 LLM
  - **Level 2: LLM 路由**（仅当 Level 1 无匹配或多意图时）：
    - 调用 LLM 分析用户意图，输出 routing_decision（product/order/policy/mixed/general）
    - 路由 prompt 从 `ecoagent/infra/prompts/router.md` 加载
  - **会话缓存**：如果已有 `routing_decision`（同轮次历史），直接复用，不重新路由
  - mixed 时填充 `plan` 队列（e.g. `["order", "product"]`）
  - `routing_decision="general"` 时直接跳转到 synthesize（不 dispatch Worker）

- [ ] `execute_<worker>` nodes:
  - 创建 `WorkerContext`（隔离的 llm_client 实例）
  - 调用 `Worker.process()`，结果存入 `worker_results[worker_name]`
  - Worker 返回 error 时：记录到 `worker_results[worker_name].error`，不抛异常
  - 更新 `current_phase = "executing"`
  - Worker 返回后检查 `plan` 队列，如有剩余意图，`routing_decision` 继续

- [ ] `should_continue` 条件路由：
  - 迭代超 10 轮 → END
  - `plan` 队列非空 → supervisor_routing（继续下一个意图）
  - Worker 刚执行完且无待处理 → synthesize
  - synthesize 完成 → END

- [ ] `synthesize` node:
  - 从 `worker_results` 读取各 Worker 回复
  - 调用 LLM 生成统一的最终回复，synthesize prompt 从 `ecoagent/infra/prompts/synthesize.md` 加载（新增）
  - 更新 `current_phase = "done"`

- [ ] 所有异常路径：
  - 所有 Worker 都 error → Supervisor 回复 "系统暂时无法处理，请稍后重试"
  - 部分 Worker error → indicate in response ("订单信息获取失败，以下是商品信息：...")
  - LLM 路由失败 → `routing_decision = "general"`，不调度 Worker

- [ ] Trace 集成：
  - 每个 Node 记录 TraceStep（node_type: router / worker / synthesizer）
  - Worker 内部 tool_calls 记录到 TraceStep.tool_calls
  - Supervisor 的 TraceCollector 收集所有步骤

- [ ] 向后兼容：CustomerServiceAgent.chat() 走 Supervisor 图
- [ ] 向后兼容：现有 `test_agent.py` 全部测试通过

**Verification:**
```bash
uv run pytest tests/test_agent.py -x -v
```

**Files likely touched:**
- `ecoagent/infra/router_rules.py` — 新增（路由规则声明式列表）
- `ecoagent/agent/supervisor.py` — 更新
- `ecoagent/agent/__init__.py` — 更新
- `ecoagent/agent/graph.py` — 更新
- `ecoagent/infra/prompts/router.md` — 更新（可用 Worker 列表注入）
- `ecoagent/infra/prompts/synthesize.md` — 新增
- `tests/test_agent.py` — 新增 Supervisor 集成测试类

---

### Task 3.5: Checkpoint + DB 一致性 + 并发保护

**Description:** 集成 LangGraph MemorySaver、修复 cancel_order 竞争条件、确认 SQLite WAL 模式。

**Acceptance criteria:**

- [ ] Checkpoint：
  - `build_supervisor_graph(checkpointer=MemorySaver())` 支持
  - SupervisorGraph 按 `thread_id` 恢复对话
  - `CustomerServiceAgent.__init__` 接受可选的 `thread_id` 参数
  - Checkpoint 写入失败时降级为内存模式（不崩溃）
  - `reset_conversation()` 清除 checkpoint

- [ ] DB 一致性：
  - SQLite 连接字符串更新为 `sqlite+aiosqlite:///data/ecoagent.db?mode=wal`
  - `cancel_order` 使用原子 UPDATE：
    ```sql
    UPDATE orders SET status='cancelled' WHERE order_no=? AND status='pending'
    ```
    然后检查 affected_rows == 1，非 1 时返回 "订单状态已变更，无法取消"
  - 所有写操作使用 `session.flush()` + 外层 `session.commit()`（已有模式）

- [ ] Order 取消竞争测试：模拟两个并发取消请求，仅第一个成功

**Verification:**
```bash
uv run pytest tests/test_checkpoint.py -x -v
uv run pytest tests/test_tools_order.py -x -v  # order 取消竞争测试
```

**Files likely touched:**
- `ecoagent/agent/checkpoint.py` — 新建
- `ecoagent/agent/graph.py` — 更新
- `ecoagent/agent/__init__.py` — 更新
- `ecoagent/tools/__init__.py` — `cancel_order` 原子更新
- `ecoagent/data/database.py` — SQLite WAL 模式
- `tests/test_checkpoint.py` — 新建
- `tests/test_tools_order.py` — 新增竞争测试

---

### Task 3.6: 全量回归 + Spec/Todo 更新

**Description:** 全量测试，更新 spec checkbox，完成 Plan-03。

**Acceptance criteria:**

- [ ] `uv run pytest tests/ -x -v` 全部通过
- [ ] `uv run ruff check .` 0 errors
- [ ] `uv run ruff format . --check` 通过
- [ ] `docs/specs/spec-00-master.md` 更新：
  - Supervisor 升级 ✅
  - Worker Agents ✅
  - Agent Checkpoint ✅
  - Trace 集成标注
- [ ] `tasks/todo.md` 标记 Plan-03 全部完成

**Verification:**
```bash
uv run pytest tests/ -x -v
uv run ruff check .
uv run ruff format .
```

**Files likely touched:**
- `docs/specs/spec-00-master.md`
- `tasks/todo.md`

---

## 向后兼容矩阵

| 接口 | 当前使用方 | 变更 | 兼容策略 |
|------|-----------|------|---------|
| `CustomerServiceAgent(config, session)` | test_agent.py, kb_search.py | 内部使用 Supervisor 图 | 签名不变，内部重构 |
| `CustomerServiceAgent.chat(input) → str` | test_agent.py, tools | 同签名 | 完全兼容 |
| `CustomerServiceAgent.get_conversation_history()` | test_agent.py | 同签名 | 完全兼容 |
| `CustomerServiceAgent.reset_conversation()` | test_agent.py | 同签名 | 完全兼容 |
| `TOOL_DEFINITIONS` | agent/__init__.py, tools/ | 不变 | 不变 |
| `_TOOL_FUNCTIONS` | agent/__init__.py | Worker 内部复用 | 不变 |
| `trace.py` TraceStep 格式 | infra/trace.py | 不变 | 不变 |
| `Config` | config.py | 不变（必要时加新字段） | 不变 |

---

## 验证策略

1. **每 Task 独立验证**：对应测试文件通过
2. **Task 3.4 checkpoint**：`test_agent.py` 全部通过（含新增 Supervisor 测试）
3. **Task 3.5 checkpoint**：并发测试 + order 竞争测试通过
4. **全量回归**：`pytest tests/ -x -v && ruff check . && ruff format . --check`

---

## 风险与缓解

| 风险 | 影响 | 缓解 |
|------|------|------|
| Supervisor LLM 路由不准 | 中 — 分错 Worker，需 Worker 纠正 | `plan` 兜底 + 支持 re-route；routing prompt 精调 |
| Worker 间上下文丢失 | 中 — 用户上下文不连贯 | Supervisor 保留全部 messages，Worker 输入包含裁剪后的 history |
| SQLite 写入竞争 | 低 — 仅 cancel_order 有状态变更 | 原子 UPDATE + affected_rows 检查 |
| MemorySaver SQLite 与业务 DB 同文件 | 低 — checkpoint 写入影响性能 | 默认使用独立 `.checkpoints/` 目录 |
| 测试规模膨胀 | 中 — 新增 4 个测试文件 | Worker 测试 mock LLM + mock DB |
