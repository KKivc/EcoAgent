# Todo: Plan-03 详细任务

Plan-03 目标：升级到 Supervisor-Worker 多 Agent 架构，实现领域隔离、检查点持久化、异常恢复和数据库一致性保证。

**范围边界**：
- 不做 FastAPI / UI 集成（Plan-04）
- Worker 固定 3 个（ProductAgent / OrderAgent / PolicyAgent），不扩展
- 不做 Agent 间 RAG 共享（已有 KBRAG 注入模式）
- Supervisor 轮次上限 10，Worker 上限 5

**横向关切**（每个 Task 都要验证）：
- ✅ 边界条件 → Task AC 中显式覆盖
- ✅ 异常处理 → Worker/LLM/Tool 异常有降级路径
- ✅ 并发隔离 → 每个 conversation 独立实例 + thread_id
- ✅ 数据库一致性 → Task 3.5 修复 cancel_order 竞争
- ✅ 向后兼容 → CustomerServiceAgent 签名不变

---

## 依赖关系

```
3.1 ──→ 3.2 ──→ 3.3 ──→ 3.4 ──→ 3.5 ──→ 3.6
```

---

## Task 3.1: State & Graph 基础设施

**Description:** 创建 SupervisorState、SupervisorGraph 构建器、Supervisor 路由 Node。更新 `agent/__init__.py` 导出。

**Acceptance criteria:**
- [x] `ecoagent/agent/state.py` — SupervisorState（扩展现有 AgentState：routing_decision, plan, worker_results, current_phase）
- [x] `ecoagent/agent/graph.py` — build_supervisor_graph(llm_client, checkpointer=None, worker_registry=None) → CompiledStateGraph
  - 基础骨架: supervisor_routing → synthesize → END
  - Task 3.4: 添加 execute_\<name\> 节点和 should_continue 条件边
- [x] Supervisor 路由 Node：LLM 分析意图 → routing_decision（product/order/policy/mixed/general），无法识别时 general
- [x] mixed 意图填充 plan 队列，逐步 dispatch
- [x] routing_decision=general 时直接跳 synthesize（不做 dispatch）
- [x] 检测 Worker 不可用（config 缺失）时跳过 dispatch
- [x] `agent/__init__.py` 导出 SupervisorState, build_supervisor_graph（CustomerServiceAgent 签名保留，Task 3.4 切换图）
- [x] 现有 test_agent.py 全部测试通过

**Verification:**
- [x] `uv run pytest tests/test_agent.py -x -v` 通过

**Dependencies:** None

**Files likely touched:**
- `ecoagent/agent/__init__.py` — 更新
- `ecoagent/agent/state.py` — 新建
- `ecoagent/agent/graph.py` — 新建
- `ecoagent/agent/supervisor.py` — 新建
- `ecoagent/agent/agents/__init__.py` — 新建

**Estimated scope:** Medium (5 文件)

---

## Task 3.2: BaseWorkerAgent & Worker Registry

**Description:** 定义 Worker 接口 WorkerContext/WorkerResult，Worker 有独立 ReAct 循环（5 轮上限）和工具执行。

**Acceptance criteria:**
- [x] `BaseWorkerAgent` 抽象类：`name`, `system_prompt`, `available_tools`, `async process(input, context) → WorkerResult`
- [x] `WorkerContext` dataclass：config(dict), db_session(可选), llm_client(可选), tool_registry(可选)
- [x] `WorkerResult` dataclass：response, messages, error, trace_steps
- [x] Worker 内部 ReAct 循环：call_llm → execute_tools → should_continue（5 轮上限）
- [x] Worker.process() 捕获所有异常，返回 WorkerResult(error=...) 而非抛出
- [x] Worker LLM API key 缺失时返回 WorkerResult(error="LLM not configured")
- [x] Worker 使用 ToolRegistry 执行工具（10s 超时）
- [x] Worker 不抛出异常：全部转为 error 字段

**Verification:**
- [x] `uv run pytest tests/test_agents_base.py -x -v` 通过

**Dependencies:** Task 3.1

**Files likely touched:**
- `ecoagent/agent/agents/__init__.py` — 更新
- `ecoagent/agent/agents/base.py` — 新建
- `tests/test_agents_base.py` — 新建

**Estimated scope:** Small (2 文件 + 1 test)

---

## Task 3.3: Worker Agents — Product、Order、Policy

**Description:** 三个领域 Worker 实现，各自限定 tool 范围 + 独立 prompt。

**Acceptance criteria:**
- [x] ProductAgent：tools = search_products, get_product_detail, get_user_membership, kb_search；prompt 复用 prompts/product.md
- [x] OrderAgent：tools = get_order_status, get_user_orders, cancel_order, logistics_track, kb_search；prompt 复用 prompts/order.md
- [x] PolicyAgent：tools = kb_search only；prompt 复用 prompts/policy.md
- [x] Worker 的 tool 列表通过 `WORKER_TOOLS` 集中映射（`agents/__init__.py`），不散落在每个类中
- [x] Worker 使用独立 LLM chat_with_tools 调用，无跨 Worker 消息污染
- [x] Worker.process() 返回的 messages 只包含该 Worker 内部消息
- [x] 异常降级：Worker 内部 LLM 调用失败 → WorkerResult(error=...)
- [x] 每个 Worker 可独立测试

**Verification:**
- [x] `uv run pytest tests/test_agents_product.py -x -v` 通过
- [x] `uv run pytest tests/test_agents_order.py -x -v` 通过
- [x] `uv run pytest tests/test_agents_policy.py -x -v` 通过

**Dependencies:** Task 3.2

**Files likely touched:**
- `ecoagent/agent/agents/product.py` — 新建
- `ecoagent/agent/agents/order.py` — 新建
- `ecoagent/agent/agents/policy.py` — 新建
- `ecoagent/agent/agents/__init__.py` — 更新
- `tests/test_agents_product.py` — 新建
- `tests/test_agents_order.py` — 新建
- `tests/test_agents_policy.py` — 新建

**Estimated scope:** Medium (4 文件 + 3 tests)

---

## Task 3.4: Supervisor 集成 — 路由、Dispatch、合成与异常

**Description:** 完整 Supervisor 图（routing → dispatch → synthesize）、异常路径覆盖、Trace 集成。

**Acceptance criteria:**
- [x] routing → execute_\* → synthesize 完整流程
- [x] 两层路由：Level 1 规则匹配（关键词/正则）零 LLM；Level 2 LLM 路由处理模糊/混合意图
- [x] Session cache：同轮次连续问题复用已有 `routing_decision`，不重复调路由 LLM
- [x] 问候/感谢等 general 意图直接回复，不 dispatch Worker 也不调路由 LLM
- [x] should_continue：10 轮上限；plan 有剩余继续 routing；否则 synthesize → END
- [x] 所有 Worker 不可用 → 回复 "系统暂时无法处理"
- [x] 部分 Worker 失败 → 回复中标注失败部分
- [x] LLM 路由失败 → general，不调度 Worker
- [x] 所有 LLM prompt（路由/Worker/synthesize）从 `ecoagent/infra/prompts/*.md` 加载，不硬编码
- [ ] Trace 集成：每个 Node 记录 TraceStep，Worker tool_calls 嵌入
- [x] CustomerServiceAgent.chat() 走 Supervisor 图
- [x] 向后兼容：现有测试全部通过

**Verification:**
- [x] `uv run pytest tests/test_agent.py -x -v` 通过

**Dependencies:** Task 3.3

**Files likely touched:**
- `ecoagent/agent/__init__.py` — 更新
- `ecoagent/agent/graph.py` — 更新
- `ecoagent/agent/supervisor.py` — 更新
- `ecoagent/infra/router_rules.py` — 新增
- `ecoagent/infra/prompts/router.md` — 更新
- `ecoagent/infra/prompts/synthesize.md` — 新建
- `tests/test_agent.py` — 新增 Supervisor 集成测试类

**Estimated scope:** Medium (3 文件)

---

### Checkpoint: After Tasks 3.1–3.4
- [x] `uv run pytest tests/test_agent.py -x -v` 通过
- [x] `uv run pytest tests/test_agents_base.py -x -v` 通过
- [x] `uv run pytest tests/test_agents_product.py -x -v` 通过
- [x] `uv run pytest tests/test_agents_order.py -x -v` 通过
- [x] `uv run pytest tests/test_agents_policy.py -x -v` 通过
- [x] `uv run pytest tests/test_supervisor_graph.py -x -v` 通过
- [x] `uv run pytest tests/test_supervisor_routing.py -x -v` 通过
- [x] `uv run pytest tests/test_router_rules.py -x -v` 通过
- [x] `uv run ruff check .` 0 errors

---

## Task 3.5: Checkpoint + DB 一致性 + 并发保护

**Description:** LangGraph MemorySaver 集成、cancel_order 竞争条件修复、SQLite WAL 模式。

**Acceptance criteria:**
- [ ] build_supervisor_graph(checkpointer=MemorySaver()) 按 thread_id 恢复对话
- [ ] CustomerServiceAgent.__init__ 接受可选 thread_id 参数
- [ ] Checkpoint 写入失败时降级为内存模式（不崩溃）
- [ ] reset_conversation() 清除 checkpoint
- [ ] SQLite WAL 模式：`database_url` 加 `?mode=wal`
- [ ] cancel_order 原子 UPDATE: `UPDATE orders SET status=? WHERE order_no=? AND status='pending'`，检查 affected_rows
- [ ] 两并发请求取消同一 pending 订单，仅第一个成功

**Verification:**
- [ ] `uv run pytest tests/test_checkpoint.py -x -v` 通过
- [ ] `uv run pytest tests/test_tools_order.py -x -v` 含竞争测试通过

**Dependencies:** Task 3.4

**Files likely touched:**
- `ecoagent/agent/checkpoint.py` — 新建
- `ecoagent/agent/graph.py` — 更新
- `ecoagent/agent/__init__.py` — 更新（thread_id 参数）
- `ecoagent/tools/__init__.py` — cancel_order 原子更新
- `ecoagent/data/database.py` — WAL 模式
- `tests/test_checkpoint.py` — 新建
- `tests/test_tools_order.py` — 新增竞争测试

**Estimated scope:** Medium (5 文件 + 2 tests)

---

## Task 3.6: 全量回归 + Spec/Todo 更新

**Description:** 全量测试回归，更新 spec/todo，格式化代码。

**Acceptance criteria:**
- [ ] `uv run pytest tests/ -x -v` 全部通过（含新增 Plan-03 测试）
- [ ] `uv run ruff check .` 0 errors
- [ ] `uv run ruff format . --check` 通过
- [ ] `docs/specs/spec-00-master.md` 更新：
  - Supervisor 升级 ✅
  - Worker Agents (Product/Order/Policy) ✅
  - Agent Checkpoint ✅
- [ ] `tasks/todo.md` 全部标记完成

**Verification:**
- [ ] 全量 pytest 通过
- [ ] ruff clean

**Dependencies:** Task 3.5

**Files likely touched:**
- `docs/specs/spec-00-master.md`
- `tasks/todo.md`

**Estimated scope:** Small (2 files)

---

## 当前状态

- Task 3.1 ✅ (State & Graph 基础设施) — 2026-07-20
- Task 3.2 ✅ (BaseWorkerAgent & Worker Registry) — 2026-07-21
- Task 3.3 ✅ (Product/Order/Policy Worker Agents) — 2026-07-21
- Task 3.4 ✅ (Supervisor 集成 — 路由/Dispatch/合成/异常) — 2026-07-21
- Task 3.5 ⬜ (Checkpoint + DB 一致性 + 并发保护)
- Task 3.6 ⬜ (全量回归 + Spec 更新)
