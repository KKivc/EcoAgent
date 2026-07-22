# Plan-04: FastAPI 后端 + Streamlit UI + Memory 集成

> 基于 Plan-01/02（RAG）和 Plan-03（Supervisor-Worker 架构）完成后，搭建 REST API 层和前端 UI。

---

## Context

Plan-01 和 Plan-02 完成了纯向量 RAG 和图谱增强检索。Plan-03 升级到 Supervisor-Worker 多 Agent 架构。当前系统只能通过 Python 代码直接调用（测试或脚本），没有 HTTP API 界面和用户交互界面。

Plan-04 的目标：构建 FastAPI REST 后端和 Streamlit 前端 UI，让整个系统可通过浏览器访问和交互。

---

## 架构分析：现有设计缺陷

在开始 plan 前，识别现有代码中与 Plan-04 相关的设计缺陷和架构问题：

### Defect 1: `CustomerServiceAgent.__init__` 每次创建完整图（Tight coupling）

**问题**: `CustomerServiceAgent.__init__()` 每次实例化都会：
- 调用 `create_llm_client(config)` 创建 LLM 客户端
- 调用 `create_registry(session)` 创建 7 个 Tool 实例
- 创建 3 个 Worker 实例
- 调用 `build_supervisor_graph(...)` 编译 StateGraph

对于 API 场景，每次 HTTP 请求都创建全量 Agent 实例（含图编译）非常浪费。虽然 demo 场景下可以接受，但需要提前识别。

**影响**: 中。API 响应时间会因图构建而增加 ~100-500ms。

**建议**: API 层启动时预编译图，每次请求只创建工具注册表 + 上下文。

### Defect 2: Trace 无持久化存储

**问题**: `TraceCollector` 和 `AgentTrace` 完全在内存中。API 需要提供 `GET /api/trace/{id}` 端点，但目前没有存储机制可以让后续请求检索之前会话的 trace。

**影响**: 高。Trace Dashboard 无法工作。

**建议**: 在内存中维护 `dict[str, AgentTrace]`（上限 1000 条），作为 demo 级 trace 存储。后续可扩展为 SQLite 持久化。

### Defect 3: ShortTermMemory 与 Agent 完全解耦

**问题**: `ecoagent/infra/memory.py` 的 `ShortTermMemory` 和 `LongTermMemory` 实现了，但 `CustomerServiceAgent` 中完全没有使用。Agent 独立维护 `self._messages`。对话历史管理存在重复设计。

**影响**: 中。API 需要 `GET /api/chat/history/{thread_id}` 端点时，只能通过 LangGraph checkpoint 获取，而 checkpoint 是二进制格式。

**建议**: 在 Agent 中集成 ShortTermMemory 作为对话历史的外部存储，同时利用 LangGraph checkpoint 作为内部状态。

### Defect 4: `KBRAG._run_async()` 线程桥接

**问题**: `kb_rag.py` 的 `_run_async()` 静态方法使用 `ThreadPoolExecutor` 来桥接 sync/async 边界。FastAPI 端点是 async 的，如果调用 KBRAG 的 sync 方法，会不必要地创建线程。

**影响**: 低。虽然能工作，但性能不是最优的。

**建议**: API 层使用 `asyncio.to_thread()` 调用 KBRAG 的 sync 方法，或在 KBRAG 中增加 async 别名。

### Defect 5: Settings 全量通过环境变量，无运行时覆盖机制

**问题**: `ecoagent/config.py` 的 `load_config()` 只读取环境变量。API 的 Settings 页面需要运行时修改配置，但没有任何机制支持。

**影响**: 高。Settings UI 作用有限。

**建议**: 新增 `RuntimeSettings` 层，支持内存级配置覆盖（重启后丢失，适合 demo）。

### Defect 6: 数据库会话全局单例 + 模块级状态

**问题**: `ecoagent/data/database.py` 使用模块级全局变量 `_engine` 和 `_session_factory`，通过 `get_engine()` 懒初始化。FastAPI 多 worker 模式下可能有问题。

**影响**: 低（demo 通常单 worker）。

**建议**: FastAPI lifespan 中显式初始化引擎，lifespan 结束时调用 `close_db()`。

### Defect 7: File upload 无存储目录

**问题**: 知识库文档上传需要一个存储目录（如 `data/uploads/`），目前不存在。

**影响**: 高。KB API 需要此功能。

**建议**: API 启动时自动创建 `data/uploads/` 目录。

### Defect 8: No CORS configuration

**问题**: FastAPI 无 CORS 中间件。Streamlit（默认 8501 端口）和 FastAPI（8000 端口）跨域请求会被浏览器拦截。

**影响**: 高。UI 无法调用 API。

**建议**: FastAPI lifespan 中配置 CORS。

---

---

## 缺陷→任务映射表

每个 Defect 的解决方案编排到具体 Task 中，确保不遗漏：

| Defect | 问题 | 解决方案 | 对应 Task | 解决方式 |
|--------|------|---------|-----------|---------|
| **D1** | `CustomerServiceAgent.__init__` 每次创建完整图 | API 启动时预编译图，每次请求只创建 tool_registry | **Task 4.1** | `build_supervisor_graph()` 在 lifespan 中执行一次；`create_tool_registry(session)` 每次请求创建 |
| **D2** | Trace 无持久化存储 | 内存 dict 存储 + 1000 条 LRU 淘汰 | **Task 4.4** | `ecoagent/api/deps.py` 的 `get_trace_store()` 返回有上限的 dict |
| **D3** | ShortTermMemory 与 Agent 完全解耦 | 新增 MemoryPlugin 在 chat 前后注入 | **Task 4.7** | `memory_integration.py` → chat 前注入用户画像，chat 后保存历史 |
| **D4** | `KBRAG._run_async()` 线程桥接 | 不调用 `_run_async()`，改用 `asyncio.to_thread()` | **Task 4.5** | `await asyncio.to_thread(kb.ingest_document, path)` 包装 sync 方法 |
| **D5** | Settings 全量环境变量，无运行时覆盖 | 新增 RuntimeSettings 内存覆盖层 | **Task 4.6** | `ecoagent/infra/settings.py` — `get()` 先查覆盖层，再查 env |
| **D6** | 数据库会话全局单例懒初始化 | lifespan 中显式初始化 + 关闭 | **Task 4.1** | `lifespan` startup → `get_engine()`, shutdown → `close_db()` |
| **D7** | File upload 无存储目录 | `data/uploads/` 自动创建 | **Task 4.1** | lifespan startup 中 `os.makedirs("data/uploads", exist_ok=True)` |
| **D8** | 无 CORS 配置 | FastAPI 添加 CORSMiddleware | **Task 4.1** | `app.add_middleware(CORSMiddleware, allow_origins=[...])` |
| **D9** | Worker 间上下文丢失 | process() 传入 chat_history + worker_context | **Task 4.2** | `base.py`: process 增加 chat_history 参数；`graph.py`: _execute 从 state 提取历史；`state.py`: 新增 worker_context 字段 |
| **D10** | LLM 路由不准无纠错 | Worker not_my_domain 拒绝 + 重新路由 | **Task 4.8** | WorkerResult 新增 not_my_domain 字段；graph 增加 re_route 条件边；re_route_count ≤ 2 |
| **D11** | 路由置信度低时未确认 | 多轮消歧，反问用户澄清意图 | **Task 4.9** | router.md 新增 clarify 类别；state 新增 clarity_question；synthesize 输出反问 |
| **D12** | MemorySaver 纯内存，跨请求/跨重启 checkpoint 全丢 | 改为 AsyncSqliteSaver 持久化到独立文件 | **Task 4.1** | `checkpoint.py` 用 `AsyncSqliteSaver.from_conn_string()` 替代 MemorySaver；存入 `data/.checkpoints/` |

---

## Architecture Decisions

### ADR-04-1: Agent 生命周期管理 — 延迟初始化 + 按需创建（修复 D1）

API 端不直接复用 `CustomerServiceAgent` 类。改为：

```
API Startup (一次):
  ├── 创建 LLMClient（共享）
  ├── 创建 WorkerRegistry（共享）
  ├── 编译 Supervisor Graph（共享，不含 session/tools）
  └── 创建 Checkpointer（按 thread_id 隔离）

Per Request:
  ├── 从 FastAPI 依赖注入获取 AsyncSession
  ├── 创建 ToolRegistry（含该 session 的 7 个 Tool）
  ├── 组装 config.configurable 字典
  └── 调用 graph.ainvoke(state, config)
```

这样做的好处：
- 图只编译一次
- 每个请求有独立的 session 和 tool_registry
- 通过 checkpoint 的 thread_id 隔离对话历史
- 不需要维护 Agent 实例池

### ADR-04-2: 对话历史 — LangGraph Checkpoint + Return messages

对话历史的存储使用 LangGraph 的 `MemorySaver` checkpoint 机制。每次 `chat()` 调用后，从 response state 提取完整 messages 列表返回给前端。

不额外使用 ShortTermMemory 存储历史。ShortTermMemory 在 Plan-04 中作为用户偏好和实体记忆的缓存层。

### ADR-04-3: Trace 存储 — 内存 dict + LRU 淘汰

Trace 使用进程内 `dict[str, AgentTrace]` 存储，上限 1000 条。超过上限时淘汰最早的 trace。

够用理由：
- Demo 场景 trace 数量有限
- 重启后 trace 丢失是可接受的（demo 性质）
- 不需要额外的数据库表

### ADR-04-4: Metrics — 从 Trace 实时计算

Metrics 不需要独立存储。每次请求从 trace_store 中聚合计算：
- 调用次数 = len(trace_store)
- 平均耗时 = sum(steps.latency_ms) / total_calls

### ADR-04-5: Config 覆盖 — 内存级 RuntimeSettings

新增 `RuntimeSettings` 类，维护一个 `dict[str, str]` 覆盖层：
- `get(key)` → 先查覆盖层，再查环境变量
- `set(key, value)` → 写入覆盖层
- 不影响 `.env` 文件
- 重启后覆盖丢失

### ADR-04-6: UI 状态管理 — Streamlit session_state + URL params

- 对话 thread_id 通过 URL query param 传递 (`?thread_id=xxx`)
- 对话历史存储在 Streamlit `session_state` 中
- Live Dissect 通过展开/折叠组件展示 Agent 推理步骤
- API base URL 通过 `session_state` 或环境变量配置

---

## 依赖关系

```
4.1 API 基础设施 ──→ 4.X Worker 上下文注入
                          │
                          ├──→ 4.2 Chat API ──→ 4.3 Trace/Metrics API
                          │                          │
4.1 ──────────────────────┤                          │
                          │                          │
4.1 ──→ 4.4 KB API ──────┤                          │
                          │                          │
4.1 ──→ 4.5 Settings API ┤                          │
                          │                          │
4.6 Memory 注入 ─────────┤                          │
                          │                          │
4.8 路由健壮性 ──────────┤                          │
                          │                          │
4.9 多轮消歧 ────────────┤                          │
4.8 路由健壮性 ──────────┤                          │
4.9 多轮消歧 ────────────┤                          │
                          │                          │
                          ↓                          ↓
                    4.10 Chat UI              4.11 Trace Dashboard
                                                    │
                    4.12 KB UI ─────────────────────┤
                                                    │
                    4.13 Settings UI ───────────────┤
                                                    │
                    4.14 回归 + 文档 ─────────────────┘
```

---

## Task 分解

### 任务大小评估标准
| 大小 | 文件数 | 范围 |
|------|--------|------|
| XS | 1 | 单函数或配置变更 |
| S | 1-2 | 一个组件或端点 |
| M | 3-5 | 一个功能切片 |
| L | 5-8 | 多组件功能 |
| XL | 8+ | 过大，需拆分 |

---

### Task 4.1: API 基础设施 — FastAPI app + CORS + 依赖注入 + 生命周期

**修复缺陷:** D1（预编译图）、D6（lifespan 引擎管理）、D7（uploads 目录）、D8（CORS）、**D12（Checkpoint 持久化）**

**Description:** 搭建 FastAPI 应用骨架：app 创建、CORS 配置、生命周期管理（引擎初始化/清理）、共享依赖注入（DB session、LLM client、graph、tool registry 工厂、trace store、KBRAG 实例）。

**Acceptance criteria:**
- [ ] `ecoagent/api/main.py` — FastAPI app 创建，含 lifespan 上下文管理器
  - lifespan 启动时：`init_db()` 建表、创建 `data/uploads/` + `data/.checkpoints/` 目录、编译 Supervisor graph（不含 session）、创建 KBRAG 实例（`KBRAG.from_config()`）、初始化 trace store
  - lifespan 结束时：`close_db()` 关闭引擎
- [ ] **Checkpoint 持久化（修复 D12）**：
  - `ecoagent/agent/checkpoint.py` 改用 `AsyncSqliteSaver` 替代 `MemorySaver`
  - 持久化路径: `data/.checkpoints/checkpoints.db`（与业务 DB `ecoagent.db` 独立）
  - 文件不存在时自动创建（SQLite 行为）
  - `AsyncSqliteSaver` 不可用时降级到 `MemorySaver`（不崩溃）
  ```python
  from langgraph.checkpoint.aiosqlite import AsyncSqliteSaver

  def create_checkpointer() -> Any:
      try:
          return AsyncSqliteSaver.from_conn_string(
              "sqlite+aiosqlite:///data/.checkpoints/checkpoints.db"
          )
      except Exception:
          return MemorySaver()  # 降级
  ```
  - 验证：同 thread_id 两次连续调用 `graph.ainvoke()`，第二次能加载第一次的 state
- [ ] CORS 中间件配置：允许 `http://localhost:8501`（Streamlit 默认端口）
- [ ] `ecoagent/api/deps.py` — 依赖注入函数：
  - `get_db()` — 数据库会话（从 session factory yield）
  - `get_llm_client()` — 共享 LLM 客户端
  - `get_graph()` — 预编译的 Supervisor graph
  - `get_trace_store()` — trace 存储字典（进程内）
  - `get_kbrag()` — 共享 KBRAG 实例
  - `get_settings()` — RuntimeSettings 实例
- [ ] `create_tool_registry(session)` — 工具注册表工厂函数（每次请求创建，绑定当前 session）
- [ ] `ecoagent/api/__init__.py` 更新导出

**边界条件：**
- 数据库文件路径 `data/ecoagent.db` 不存在时自动创建（SQLite 行为）
- `data/uploads/` 目录不存在时自动创建
- LLM API key 缺失时初始化空 LLMClient（后续调用报错，不崩溃）
- CORS 仅允许 `localhost:8501` + `localhost:8000`，不开放生产环境

**异常处理：**
- 数据库连接失败 → lifespan 启动失败，FastAPI 返回 500 启动错误
- LLM 初始化失败 → 降级为 None，端点调用时返回 503
- KBRAG 初始化失败 → 降级为 None，KB 端点禁用

**并发/一致性：**
- SQLAlchemy session pool 由 `get_engine()` 管理（pool_size=20, max_overflow=10）
- 每个请求独立 session，互不干扰
- Trace store 使用 `threading.Lock` 保护写入（防止并发请求同时更新）

**Verification:**
```bash
uv run pytest tests/test_api_main.py -x -v
# 手动验证：
uv run uvicorn ecoagent.api.main:app --reload
curl http://localhost:8000/health
```

**Files likely touched:**
- `ecoagent/api/__init__.py` — 更新
- `ecoagent/api/main.py` — 新建
- `ecoagent/api/deps.py` — 新建
- `ecoagent/api/routes/__init__.py` — 新建
- `tests/test_api_main.py` — 新建

**Estimated scope:** Medium (3 新建 + 1 更新 + 1 test)

---


### Task 4.2: Worker 间上下文传递 + 对话历史注入 Worker

**修复缺陷:** D8（Worker 间上下文丢失）

**Description:** 当前 Worker 只收到最后一条用户输入，不知道对话上下文，也无法感知其他 Worker 的执行结果。这导致代词解析失败（"它"、"那个"）、Worker 间重复搜索、多 Worker 回复矛盾等问题。本任务修复 `BaseWorkerAgent.process()` 和 `graph.py` 的 _execute node，将对话历史和其他 Worker 结果摘要注入到每个 Worker 的上下文中。

**Acceptance criteria:**
- [ ] `BaseWorkerAgent.process()` 增加 `chat_history: list[dict] | None = None` 参数
  - 格式: `[{"role": "user"/"assistant", "content": "..."}]`
  - 注入到 system prompt 之后、当前用户消息之前
  - 保留最近 4 轮（≤8 条消息），防止 token 超限
  - 历史为空时保持原有行为（兼容现有测试）
- [ ] `graph.py` _execute 节点在创建 WorkerContext 后、调用 process() 前，从 state.messages 中提取最近对话历史：
  ```python
  chat_history = []
  for m in messages[:-1]:  # 排除当前用户消息
      role = getattr(m, "type", "unknown")
      content = m.content or "" if hasattr(m, "content") else ""
      if content and role in ("human", "ai"):
          chat_history.append({"role": "user" if role == "human" else "assistant", "content": content})
  result = await _worker.process(user_input, context, chat_history=chat_history[-8:])
  ```
- [ ] `SupervisorState` 新增 `worker_context: dict[str, Any]` 字段（合并 reducer）
  - structure: `{"last_results": {"product": "找到华为Mate60 ¥6999", ...}}`
  - synthesize 节点合成后，将各 Worker 结果摘要写入 `worker_context`
  - 用于后续 Worker 了解其他 Worker 已获取的信息
- [ ] `graph.py` _execute 节点从 `state.worker_context.get("last_results", {})` 读取其他 Worker 的结果摘要，追加到 chat_history 尾部（标记 role="system", content="其他助手已查询到：..."）
- [ ] chat_history 注入不会影响没有历史的单轮对话（新 thread_id 第一轮）
- [ ] 历史注入不会导致 token 超限（上限 8 条，约 2000 tokens 上限）
- [ ] 现有 test_agents_base.py、test_agents_product.py、test_agents_order.py、test_agents_policy.py 全部通过（向后兼容）

**边界条件：**
| 场景 | 处理 |
|------|------|
| 纯新对话（history=[]） | 跳过历史注入，走原有单轮路径 |
| 历史 > 4 轮（>8 条） | 截取最近 4 轮（后 8 条） |
| 历史中含 tool 消息 | 跳过（只传 user/assistant） |
| 其他 Worker 无结果 | `worker_context` 空 → 不注入 |
| chat_history 包含非 ASCII（中文） | 正常传递（str 无编码问题） |
| Worker 内部 LLM 因上下文过长失败 | 由 Worker 自身的 Exception catch 降级 |

**异常处理：**
- chat_history 提取失败 → 跳过历史，走原有单轮路径（不阻塞 chat）
- worker_context 读取失败 → 同等降级
- Worker 内因历史导致 LLM 超时 → WorkerResult(error=...) 正常走降级

**并发/一致性：**
- chat_history 从 state.messages 读取，LangGraph 的 `add_messages` reducer 保证消息顺序
- `worker_context` 使用合并 reducer，多 Worker 间不会覆盖彼此的结果

**Verification:**
```bash
uv run pytest tests/test_agents_base.py -x -v
uv run pytest tests/test_agents_product.py -x -v
uv run pytest tests/test_agents_order.py -x -v
uv run pytest tests/test_agents_policy.py -x -v
# 新增 Worker 上下文测试
uv run pytest tests/test_worker_context.py -x -v
```

**Files likely touched:**
- `ecoagent/agent/agents/base.py` — process() 增加 chat_history 参数
- `ecoagent/agent/graph.py` — _execute 节点提取历史 + 注入其他 Worker 结果摘要
- `ecoagent/agent/state.py` — 新增 worker_context 字段
- `tests/test_worker_context.py` — 新建

**Estimated scope:** Small (3 更新 + 1 test)

---

### Task 4.3: Chat API — POST /api/chat + GET /api/chat/history/{thread_id}

**修复缺陷:** D1（共享 graph 不重复编译）

**Description:** 实现 Agent 对话 API。`POST /api/chat` 接受用户输入，通过 Supervisor graph 处理，返回 Agent 回复。同步返回完成时才响应（非流式，Streamlit 可以从长请求 spinner 回退），使用 60s timeout。

**Acceptance criteria:**
- [ ] `ecoagent/api/routes/chat.py` — POST /api/chat
  - Request body: `{"message": str, "thread_id": str | None, "user_id": int | None}`
  - 流程：
    1. 校验 `message` 非空（空 → 400）
    2. 获取或生成 `thread_id`（请求提供 vs 服务端生成）
    3. 获取共享 LLM client、Supervisor graph 实例、trace store
    4. 为此次请求创建 tool_registry（绑定当前 session）
    5. 构建初始 state：`messages=[HumanMessage(content=message)]`
    6. 配置 `configurable` 字典（tool_registry、llm_client、db_session、config）
    7. 调用 `graph.ainvoke(state, config={configurable: {...}})`, 60s 超时
    8. 从 result 中提取 `_final_response`
    9. 从 result 中提取 messages 列表（含用户输入 + AI 回复）
    10. 另存 trace_steps 到 trace store（对应 thread_id）
    11. Response: `{"response": str, "thread_id": str, "messages": [...]}`
- [ ] `ecoagent/api/schemas.py` — Pydantic 请求/响应模型：
  - `ChatRequest`, `ChatResponse`, `ChatHistoryResponse`
- [ ] POST /api/chat 超时处理：asyncio.wait_for(graph.ainvoke, timeout=60) → 504 Gateway Timeout
- [ ] `GET /api/chat/history/{thread_id}` — 获取对话历史
  - 从 LangGraph checkpoint 中加载 最近 state，提取 messages
  - Response: `{"thread_id": str, "messages": [...]}`
- [ ] POST /api/chat 同 thread_id 并发请求保护：
  - 使用 `asyncio.Lock` 保护每个 thread_id 的请求顺序（同一 thread_id 的并发请求排队，不并行）

**边界条件：**
| 场景 | 处理 |
|------|------|
| 空 message | 400: "消息不能为空" |
| message > 4000 tokens | 400: "消息过长"（估算 8000 字符） |
| 新 thread_id（首次对话） | 自动创建新对话 |
| 无效 thread_id | 自动创建新对话（checkpoint 不存在时视为新） |
| 超时（>60s） | 504: "服务暂时繁忙，请稍后重试" |
| LLM API key 缺失 | 503: "LLM 服务未配置" |
| Worker 全部失败 | 200: "非常抱歉，系统暂时无法处理您的问题" |
| 部分 Worker 失败 | 200: 正常回复 + 标注失败部分 |

**异常处理：**
- `graph.ainvoke` 抛出异常 → 500 + 日志记录 error
- 超时异常 → 504 响应
- LLM 调用失败 → 由 Supervisor 内部处理（各 Worker 自行降级）
- SQLite 锁定 → 重试 3 次（间隔 100ms），全失败返回 503

**并发：**
- **同一 thread_id 的并发请求**：使用 `dict[str, asyncio.Lock]` 按 thread_id 加锁。同一 thread_id 的请求排队执行，不并行。锁 60s 自动超时，防止死锁。
- **不同 thread_id**：完全并行，互不干扰。
- 锁字典需要定期清理已完成的 thread_id，防止内存泄漏。

**Verification:**
```bash
uv run pytest tests/test_api_chat.py -x -v
# 手动验证：
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "你好", "thread_id": "test-1"}'
```

**Files likely touched:**
- `ecoagent/api/schemas.py` — 新建
- `ecoagent/api/routes/__init__.py` — 更新
- `ecoagent/api/routes/chat.py` — 新建
- `tests/test_api_chat.py` — 新建

**Estimated scope:** Medium (3 新建 + 1 test)

---

### Task 4.4: Trace + Metrics API — GET /api/trace/{thread_id} + GET /api/metrics

**修复缺陷:** D2（Trace 持久化存储 — 内存 dict 1000 条 LRU）

**Description:** 提供 trace 详情和基本统计指标的 API。Trace 数据来自 Chat API 存入的内存 store。

**Acceptance criteria:**
- [ ] `ecoagent/api/routes/trace.py` — GET /api/trace/{thread_id}
  - 从 trace store 中查找对应 thread_id 的 trace
  - 找到 → 200 + AgentTrace.to_dict()
  - 未找到 → 404
  - Response 包含：steps 数组（每个 step 含 node_name, node_type, input, output, tool_calls, rag_results, latency_ms, token_count）
- [ ] `ecoagent/api/routes/metrics.py` — GET /api/metrics
  - 从 trace store 聚合计算：
    - `total_calls`: 总调用次数
    - `avg_latency_ms`: 平均响应耗时
    - `p95_latency_ms`: P95 耗时
    - `total_tokens`: 总 token 消耗
    - `avg_tokens_per_call`: 平均每次调用 token 数
    - `worker_call_counts`: {worker_name: count} 各 Worker 调用统计
    - `error_count`: 失败次数
  - 空 store 时返回全 0 统计数据
- [ ] `ecoagent/api/schemas.py` 增加 TraceResponse, MetricsResponse

**边界条件：**
| 场景 | 处理 |
|------|------|
| trace_id 不存在 | 404 |
| trace store 为空 | Metrics 返回全 0 |
| trace 含缺失字段 | 以空字符串/0 填充，不报错 |
| 大数据量（>1000 traces） | 限制遍历范围（最近 1000 条） |

**异常处理：**
- trace store 损坏 → 返回默认值
- metrics 计算错误 → 返回部分结果

**并发：**
- trace store 读取操作不需要锁（dict key 查找线程安全）
- metrics 聚合遍历时对 store 的快照操作（加读锁获取 `list(store.values())`）

**Verification:**
```bash
uv run pytest tests/test_api_trace.py -x -v
uv run pytest tests/test_api_metrics.py -x -v
curl http://localhost:8000/api/trace/some-thread-id
curl http://localhost:8000/api/metrics
```

**Files likely touched:**
- `ecoagent/api/routes/trace.py` — 新建
- `ecoagent/api/routes/metrics.py` — 新建
- `ecoagent/api/schemas.py` — 更新
- `tests/test_api_trace.py` — 新建
- `tests/test_api_metrics.py` — 新建

**Estimated scope:** Small (2 新建 + 2 tests)

---

### Task 4.5: Knowledge Base API — POST/DELETE /api/kb/documents + GET /api/kb/documents

**修复缺陷:** D4（KBRAG async — 用 `asyncio.to_thread()` 替代 `_run_async()` 线程桥接）

**Description:** 知识库文档上传、列表、删除 API。对接 KBRAG 管线。

**Acceptance criteria:**
- [ ] `ecoagent/api/routes/kb.py`:
  - `POST /api/kb/upload` — 上传文档
    - Content-Type: `multipart/form-data`
    - 接收文件字段: `file`（仅限 `.md`, `.pdf`, `.docx`, `.txt`）
    - 文件大小限制: 10MB
    - 保存到 `data/uploads/{filename}`
    - 调用 `KBRAG.ingest_document(file_path)` 入库
    - Response: `{"filename": str, "chunk_count": int, "entity_count": int, "relation_count": int}`
  - `GET /api/kb/documents` — 列出已入库文档
    - 扫描 `data/uploads/` 目录
    - Response: `{"documents": [{"filename": str, "size": int, "uploaded_at": str, "chunk_count": int}, ...]}`
  - `DELETE /api/kb/documents/{filename}` — 删除文档
    - 从 `data/uploads/` 删除文件
    - 从 VectorStore 删除对应 chunks
    - Response: `{"status": "deleted", "filename": str}`
- [ ] 上传文件类型白名单：`[".md", ".pdf", ".docx", ".txt"]`
- [ ] 文件名校验：防止路径穿越（`../../etc/passwd` → 400）

**边界条件：**
| 场景 | 处理 |
|------|------|
| 文件类型不支持 | 400: "不支持的文件格式" |
| 文件超过 10MB | 413: "文件过大" |
| 上传同名文件 | 覆盖旧文件（先删旧 chunk，再入新库） |
| 文件名含路径遍历字符 | 400: "非法的文件名" |
| KBRAG 不可用 | 503: "知识库服务不可用" |
| 空文件 | 400: "文件为空" |
| 删除不存在的文档 | 404: "文档不存在" |
| 上传中服务器重启 | 上传失败，文件可能残缺 → 下次启动 clean up |
| PDF 解析失败 | 200: 返回 chunk_count=0（不阻止入库） |
| 并发上传同一文件 | 正常覆盖（SQLite + ChromaDB 写入是原子的） |

**异常处理：**
- 文件写入异常 → 500 + 清理残留文件
- KBRAG ingest 异常（parse 阶段） → 200 + 错误信息在 response
- VectorStore 删除异常 → 仍删除文件，log warning

**并发：**
- ⚠️ **前置条件：必须先修复 KBRAG 基础设施的并发安全问题**，否则并发上传会出数据竞态
  - `VectorStore.add_documents()` 加 `asyncio.Lock`（ChromaDB 写入不安全）
  - `_run_async()` 的 `ThreadPoolExecutor(max_workers=1)` 改为共享的 `asyncio.to_thread()`
  - Retriever BM25 缓存失效用原子方法 `invalidate_cache()` 加锁，而不是直接写 `_bm25 = None`
- 上传操作涉及文件系统和 ChromaDB 两处写。如果上传同名文件：
  1. 先入库新文件
  2. 新文件入库成功后替换旧文件
  3. 删除旧文件的 chunks
- 使用文件级锁 `threading.Lock()` 来保护同一文件名的并发上传

**Verification:**
```bash
uv run pytest tests/test_api_kb.py -x -v
# 手动验证：
curl -X POST http://localhost:8000/api/kb/upload \
  -F "file=@test.md"
curl http://localhost:8000/api/kb/documents
```

**Files likely touched:**
- `ecoagent/api/routes/kb.py` — 新建
- `ecoagent/api/schemas.py` — 更新（UploadResponse, DocumentListResponse）
- `tests/test_api_kb.py` — 新建

**Estimated scope:** Medium (1 新建 + 1 test)

---

### Task 4.6: Settings API — GET/PUT /api/settings

**修复缺陷:** D5（RuntimeSettings 内存覆盖层，Env → RuntimeSettings → API）

**Description:** 运行时配置查看和更新 API。覆盖层不持久到文件，重启后丢失。

**Acceptance criteria:**
- [ ] `ecoagent/api/routes/settings.py` — GET /api/settings
  - 返回 RuntimeSettings 中所有可配置项：
    ```json
    {
      "llm_model": "deepseek-v4-flash",
      "llm_temperature": 0.7,
      "embedding_model": "BAAI/bge-large-zh-v1.5",
      "top_k": 5,
      "retrieval_mode": "hybrid"
    }
    ```
  - 不暴露敏感字段：API keys、passwords、connection strings
- [ ] `PUT /api/settings` — 更新配置
  - 仅接受白名单字段更新
  - 敏感字段拒绝写入 → 400
  - Response: `{"status": "updated", "updated_fields": [...], "not_updated": [...]}`
- [ ] `ecoagent/infra/settings.py` — RuntimeSettings 类（提取到单独模块）
  - 内部 `_overrides: dict[str, str]`
  - `get(key)` → `overrides.get(key) or os.getenv(key)`
  - `set(key, value)` → `overrides[key] = value`
  - 白名单: "llm_model", "llm_temperature", "top_k", "retrieval_mode"
  - 黑名单: 所有含 "KEY"、"PASSWORD"、"SECRET"、"TOKEN"、"URI" 的字段

**边界条件：**
| 场景 | 处理 |
|------|------|
| 设置黑名单字段 | 400: "不能修改此配置项" |
| 设置未知字段 | 400: "未知配置项" |
| 设置无效值（如 temperature 大于 1） | 400: "无效值" |
| 读取 while 部分字段未设置 | 返回默认值 |
| 并发设置 | 最后写入生效（无事务语义，用于 demo 足够） |

**异常处理：**
- 类型校验失败 → 400 + 错误信息
- RuntimeSettings 未初始化 → 500

**Verification:**
```bash
uv run pytest tests/test_api_settings.py -x -v
curl -X GET http://localhost:8000/api/settings
curl -X PUT http://localhost:8000/api/settings \
  -H "Content-Type: application/json" \
  -d '{"llm_temperature": 0.5}'
```

**Files likely touched:**
- `ecoagent/infra/settings.py` — 新建
- `ecoagent/api/routes/settings.py` — 新建
- `ecoagent/api/schemas.py` — 更新
- `ecoagent/api/main.py` — 更新（注入 RuntimeSettings）
- `tests/test_api_settings.py` — 新建
- `tests/test_settings.py` — 新建（单元测试）

**Estimated scope:** Small (2 新建 + 2 tests)

---

### Task 4.7: Memory → Agent 注入

**修复缺陷:** D3（ShortTermMemory/LongTermMemory 接入 Agent 流）

**Description:** 将 ShortTermMemory 和 LongTermMemory 集成到 Agent 执行流中。ShortTermMemory 作为对话历史的外部缓存（API 历史查询用），LongTermMemory 为用户画像注入。

**Acceptance criteria:**
- [ ] `ecoagent/agent/memory_integration.py` — AgentMemoryPlugin 类
  - `__init__(short_term: ShortTermMemory, long_term: LongTermMemory | None)`
  - `async inject_history(thread_id: str) → list[dict]` — 从 ShortTermMemory 加载最近对话历史
  - `async save_message(thread_id: str, role: str, content: str)` — 保存消息到 ShortTermMemory
  - `async inject_user_profile(user_id: int) → str | None` — 从 LongTermMemory 加载用户画像，格式化为提示文本
- [ ] `Chat API` 集成：
  - chat 调用前从 LongTermMemory 加载用户画像，注入到 system prompt 或作为 context 信息
  - chat 完成后保存消息到 ShortTermMemory
  - 如果 ShortTermMemory 不可用（Redis 未启动），降级为跳过
- [ ] ShortTermMemory 负责：
  - 存储最近 20 轮对话
  - 按 thread_id 隔离（key: `session:{thread_id}:messages`）
- [ ] LongTermMemory 负责：
  - 提供用户画像（name, level, preferences 等）
  - 搜索用户事实记忆（喜欢什么、问过什么）
  - 在 chat 调用前检索用户相关事实，注入到 Agent 上下文中
- [ ] Agent 维度的 Memory 集成不会影响现有测试（mock MemoryPlugin）
- [ ] General 意图时不需要注入用户画像（减少不必要的调用）

**边界条件：**
| 场景 | 处理 |
|------|------|
| Redis 不可用 | ShortTermMemory 降级为 fakeredis（已实现） |
| ChromaDB LongTermMemory 集合空 | 搜索返回空列表 |
| 用户不存在（user_id 无效） | 跳过用户画像注入 |
| User profile 字段不全 | 返回已有字段 |
| 并发写入同一 thread_id | Redis 列表操作是原子 rpush |

**异常处理：**
- MemoryPlugin 任何异常 → 降级跳过（不阻塞 chat）
- Redis 连接超时 → 降级为 fakeredis

**Verification:**
```bash
uv run pytest tests/test_memory_integration.py -x -v
# 集成验证
uv run pytest tests/test_api_chat.py -x -v  # 仍然通过
```

**Files likely touched:**
- `ecoagent/agent/memory_integration.py` — 新建
- `ecoagent/api/routes/chat.py` — 更新（集成 MemoryPlugin）
- `ecoagent/api/main.py` — 更新（创建 MemoryPlugin）
- `tests/test_memory_integration.py` — 新建

**Estimated scope:** Medium (1 新建 + 2 更新 + 1 test)

---

### Checkpoint: After Tasks 4.1–4.7 (API 层 + Memory + 路由健壮性)
- [ ] `uv run pytest tests/test_api_*.py -x -v` 全部通过
- [ ] `uv run pytest tests/test_routing_robustness.py -x -v` 全部通过
- [ ] `uv run uvicorn ecoagent.api.main:app` 正常启动
- [ ] `curl http://localhost:8000/health` 返回 200
- [ ] `curl -X POST http://localhost:8000/api/chat -H "Content-Type: application/json" -d '{"message":"你好"}'` 返回回复

---

### Task 4.8: 路由健壮性 — Worker not_my_domain 拒绝 + 重新路由

**修复缺陷:** LLM 路由不准时，Worker 自检后拒绝并触发 Supervisor 重新路由

**Description:** 当前 Supervisor 路由一次 LLM 调用后直接决定，没有纠错机制。当路由不准时，Worker 接收到不属于自己领域的问题会尝试回答但答错。本任务为 WorkerResult 增加 `not_my_domain` 返回码，graph 检测到此标记后不自转 synthesize，而是回到 supervisor_routing 重新路由（携带上下文 hint）。

**Acceptance criteria:**
- [ ] `BaseWorkerAgent.process()` 更新 — system prompt 末尾增加领域自检指令：
  ```md
  ## 领域自检
  在回答之前先判断：用户的问题是否属于{商品/订单/政策}范畴？
  - 如果是 → 正常回答
  - 如果不属于 → 整个回复中仅输出 [NOT_MY_DOMAIN] 并说明你认为正确的类别
  ```
- [ ] `WorkerResult` 增加 `not_my_domain: bool = False` 字段
  - `process()` 解析输出内容，如果检测到 `[NOT_MY_DOMAIN]` 标记，设置 `not_my_domain=True` 并从回复中提取 suggested_category
- [ ] `WorkerResult` 增加 `suggested_category: str | None` 字段（Worker 建议的正确路由目标）
- [ ] `graph.py` _execute 节点在 Worker 返回后检查 `not_my_domain`：
  - 为 False → 正常流程（更新 worker_results）
  - 为 True → 不将结果写入 worker_results，改为写入 `re_route_hint` 字段
- [ ] `SupervisorState` 增加 `re_route_hint: str | None` 字段
  - 格式：`"上次路由到 product 但 Worker 认为应是 order，请重新分类"`
- [ ] `graph.py` 增加 `re_route` 条件边出口：
  ```
  execute_product ──→ should_continue
       │ not_my_domain
       └──→ re_route → supervisor_routing (携带 hint)
  ```
- [ ] `supervisor_routing_node` 检测 `re_route_hint` 非空时，将 hint 附加到 LLM 路由 prompt 中
- [ ] `_should_continue` 条件路由函数增加 `re_route` 路径：
  ```python
  def _should_continue(state):
      # ... 现有逻辑 ...
      worker_results = state.get("worker_results", {})
      re_route_hint = state.get("re_route_hint")
      if re_route_hint:
          return "re_route_to_supervisor"
      # ... 原有 plan/synthesize 判断 ...
  ```
- [ ] 重新路由有次数限制（≤2 次），超过后强制走 synthesize（防止死循环）
- [ ] `SupervisorState` 增加 `re_route_count: int = 0` 字段
- [ ] 现有 `test_agents_base.py` 测试全部通过（not_my_domain 默认 False，不影响现有行为）

**边界条件：**
| 场景 | 处理 |
|------|------|
| Worker 正常回复（无[NOT_MY_DOMAIN]） | 原有流程不变 |
| Worker 误判（应该接但报了 NOT_MY_DOMAIN） | 重新路由后其他 Worker 也可能报 → 2 次上限后 synthesize |
| 所有 Worker 都报 NOT_MY_DOMAIN | 2 次上限 → synthesize → "请详细描述您的问题" |
| 同一意图反复 re-route | re_route_count ≥ 2 → 强制 synthesize |
| Worker LLM 调用失败 + NOT_MY_DOMAIN | Worker 异常优先（返回 error） |

**异常处理：**
- NOT_MY_DOMAIN 解析失败（Worker 输出了标记但格式不对）→ 当作普通回复
- suggested_category 超出可用 Worker 范围 → 忽略建议，走 general
- re_route_hint 拼接导致 prompt 过长 → 截断 hint 为 200 字符

**并发：**
- re_route_count 在单次 graph.ainvoke 中递增，不同 thread_id 互不干扰

**Verification:**
```bash
uv run pytest tests/test_routing_robustness.py -x -v
uv run pytest tests/test_agents_base.py -x -v  # 向后兼容
```

**Files likely touched:**
- `ecoagent/agent/agents/base.py` — WorkerResult 增加 not_my_domain/suggested_category
- `ecoagent/agent/supervisor.py` — route_intent 支持 re_route_hint
- `ecoagent/agent/state.py` — 新增 re_route_hint, re_route_count
- `ecoagent/agent/graph.py` — _execute 检查 not_my_domain + re_route 边
- `ecoagent/agent/agents/product.py` — system_prompt 追加领域自检
- `ecoagent/agent/agents/order.py` — system_prompt 追加领域自检
- `ecoagent/agent/agents/policy.py` — system_prompt 追加领域自检
- `tests/test_routing_robustness.py` — 新建

**Estimated scope:** Medium (4 更新 + 1 test)

---

### Task 4.9: 多轮消歧 — Supervisor 不确定意图时反问用户

**修复缺陷:** LLM 路由置信度低时直接 dispatch，可能导致 Worker 处理不相关问题

**Description:** 当 Supervisor 路由 LLM 对用户意图的置信度低于阈值（< 80%），不 dispatch Worker，而是生成一个反问句让用户澄清意图。用户在下一轮回答后，Supervisor 带着澄清上下文重新路由。

**State 变更流程:**
```
User: "我想问个事"
  → Route: confidence 0.3 → clarify
  → Synthesize: "请问您想咨询哪个方面？商品、订单还是退换货政策？"
  → Done, 等待用户回复
User: "查查我的订单到哪了"
  → Route: confidence 0.95 → order
  → Execute OrderAgent → Synthesize → Done
```

**Acceptance criteria:**
- [ ] 路由 prompt（`router.md`）增加 `clarify` 类别：
  ```json
  {"decision": "clarify", "question": "请问您想咨询订单还是商品？", "alternatives": ["order", "product"]}
  ```
- [ ] `SupervisorState` 新增 `clarity_question: str | None`, `routing_alternatives: list[str] | None` 字段
- [ ] `supervisor_routing_node` 处理 `clarify` 决策：
  - 设置 `current_phase = "clarifying"`
  - 设置 `clarity_question = data.get("question")`
  - 设置 `routing_alternatives = data.get("alternatives")`
  - 不 dispatch 任何 Worker
- [ ] `graph.py` 条件路由 `_decide_next` 增加 `"clarifying"` 路径：
  - `clarifying` → 直接走 `synthesize`
- [ ] `synthesize` 节点检测 `clarity_question` 非空时：
  - 输出 `clarity_question` 作为 `_final_response`
  - 不清除 `routing_alternatives`（下一轮路由时用作 hint）
- [ ] 下一轮用户输入到达时，`supervisor_routing_node` 检测历史中是否有 `clarity_question` + 用户回答：
  - 将上一轮的 `routing_alternatives` 作为 hint 注入路由 prompt
  - 如果新的路由决策在 `routing_alternatives` 中 → 高置信度执行
- [ ] 消歧对话不额外消耗 `times` 计数（clarity 轮不算在 10 轮上限中）
- [ ] 如果用户不直接回答反问，而是说 "算了" 或无关内容 → 降级为 general
- [ ] 现有路由测试全部通过（clarify 是新增类别，不影响现有 product/order/policy/mixed/general）

**边界条件：**
| 场景 | 处理 |
|------|------|
| LLM 返回 `clarify` 但没提供 question | 使用默认问句 "请问您需要什么帮助？" |
| 用户不回答反问（"没事了"） | 降级 general → friendly goodbye |
| 用户回答了但 LLM 仍然不确定 | 再次 clarify（最多 2 轮）→ 强制 general |
| 历史中有多轮 clarify | 仅使用最新一轮的 alternatives |
| 消歧后 routing_alternatives 为空 | 正常 LLM 路由（无 hint） |
| 对话历史长、clarify 被截断 | 保留最后的 clarify Q&A pair（最多保留 2 轮历史） |

**异常处理：**
- clarify 反问后 LLM 路由失败 → general
- clarify prompt 拼接出错 → 跳过消歧，走原有路由路径
- 连续 clarify 超过 2 轮 → 强制 general

**Verification:**
```bash
uv run pytest tests/test_supervisor_routing.py -x -v  # 路由测试仍通过
uv run pytest tests/test_clarify_routing.py -x -v     # 新增消歧测试
```

**Files likely touched:**
- `ecoagent/infra/prompts/router.md` — 增加 clarify 类别定义 + 示例
- `ecoagent/agent/state.py` — 新增 clarity_question, routing_alternatives
- `ecoagent/agent/supervisor.py` — route_intent 处理 clarify 决策
- `ecoagent/agent/graph.py` — _decide_next + synthesize 处理 clarifying 阶段
- `tests/test_clarify_routing.py` — 新建

**Estimated scope:** Medium (4 更新 + 1 test)

---

### Task 4.10: Streamlit Chat UI — Home.py（对话 + Live Dissect）

**Description:** 主对话页面，包含消息输入、对话展示、Agent 推理过程实时展示（Live Dissect）。

**Acceptance criteria:**
- [ ] `ui/Home.py` — Streamlit 主页面
  - 页面标题: "EcoAgent 电商客服"
  - 侧边栏: 新建对话按钮 + 对话历史列表
  - 主区域: 消息气泡展示（用户右对齐、AI 左对齐）
  - 消息输入框: 底部固定，支持回车发送 + 按钮发送
- [ ] 对话管理:
  - 每个对话由 thread_id 标识
  - 点击"新建对话"生成新 thread_id
  - 侧边栏显示当前 session 中的对话历史列表
  - Streamlit session_state 管理：current_thread_id, messages 列表
- [ ] 消息展示:
  - Markdown 渲染回复内容
  - 消息附带时间戳
  - 加载中 spinner 或 typing indicator
- [ ] **Live Dissect**: 每条 AI 回复下方的展开区域
  - 标题 "查看推理过程 ▼"
  - 展开后展示 Agent 内部步骤（每个 step 为 expander）：
    - Step node_name → node_type
    - 输入/输出内容（可复制）
    - 工具调用（name + args + result）
    - 耗时和 token 数
  - 样式: 等宽字体 + 浅灰背景框
- [ ] API 通信:
  - 调用 `POST /api/chat` 发送消息
  - 调用 `GET /api/trace/{thread_id}` 获取 trace 步骤
  - API base URL 从 `session_state` 或 `st.secrets` 读取
- [ ] 错误处理:
  - API 不可用时显示 "连接失败" → 重试按钮
  - 请求超时显示 "请求超时"
  - 网络错误时不丢失已发送的消息

**异常处理：**
- API 调用失败 → 前端提示 + 保留用户消息
- Session 过期 → st.rerun 重新初始化
- 无效 thread_id → 自动创建新对话
- 空的 API 响应 → 显示 "暂无回复"

**并发：**
- 同浏览器多 tab：不同 tab 独立 session_state → 独立对话
- 快速连续发送：上一个请求未完成时发起新请求 → 使用 `st.session_state.pending` 标记

**Verification:**
```bash
# 手动验证（Streamlit 测试困难）
uv run streamlit run ui/Home.py
# 端到端验证：
# 1. 打开浏览器
# 2. 输入消息
# 3. 验证回复展示
# 4. 展开 Live Dissect
# 5. 新建对话
# 6. 切换对话历史
```

**Files likely touched:**
- `ui/Home.py` — 新建
- `ui/__init__.py` — 新建（空文件）
- `ui/pages/__init__.py` — 新建（空文件）
- `.streamlit/config.toml` — 可选（Streamlit 主题配置）
- `.streamlit/secrets.toml` — 可选（API base URL）

**Estimated scope:** Large (1 文件 + 少量支撑文件)

---

### Task 4.11: Streamlit Trace Dashboard

**Description:** Trace 可视化页面，展示每个对话的 Agent 执行步骤、耗时、token 消耗。

**Acceptance criteria:**
- [ ] `ui/pages/01_Trace_Dashboard.py` — Streamlit 页面
  - 页面标题: "Trace Dashboard"
  - 页面路径: Streamlit 自动映射为 `Trace_Dashboard` tab
- [ ] 会话选择: 下拉列表选择 thread_id（从 API 获取最近对话列表）
- [ ] 步骤总览: 表格展示所有步骤
  - 列: 步骤名 | 类型 | 耗时(ms) | Token数 | 状态
  - 颜色标注: 正常(绿) / 有错误(红) / 超时(橙)
- [ ] 步骤详情: 点击某一步骤展开详情
  - node_name + node_type
  - 完整 input / output 文本（markdown 渲染）
  - 工具调用列表（展开显示 name, args, result）
  - 耗时条形图
- [ ] 汇总统计: 页面顶部
  - 总耗时、总 tokens、步骤数、错误数
  - 耗时分布柱状图（使用 `st.bar_chart`）
- [ ] 刷新按钮: 手动刷新 trace 数据

**边界条件：**
- 无 trace 数据 → 显示 "暂无 Trace 记录" 空状态
- API 不可用 → 显示 "连接后端失败"
- 部分字段缺失 → 以 "-" 填充显示

**Verification:**
```bash
# 手动验证
uv run streamlit run ui/Home.py
# 导航到 Trace Dashboard 页面
```

**Files likely touched:**
- `ui/pages/01_Trace_Dashboard.py` — 新建

**Estimated scope:** Medium (1 文件)

---

### Task 4.12: Streamlit Knowledge Base UI

**Description:** 知识库管理页面，支持文档上传、查看、删除。

**Acceptance criteria:**
- [ ] `ui/pages/03_Knowledge_Base.py` — Streamlit 页面
- [ ] 文档上传区域:
  - 文件拖拽 / 选择上传（`st.file_uploader`）
  - 支持: md, pdf, docx, txt
  - 大小限制: 10MB（前端初步校验 + API 后端校验）
  - 上传进度指示
  - 上传成功后显示 chunk/entity/relation 计数
- [ ] 文档列表:
  - 表格展示: 文件名 | 大小 | 上传时间 | Chunk数
  - 每行右侧删除按钮
  - 按上传时间倒序排列
- [ ] 上传状态:
  - 上传中: spinner + "正在处理文档..."
  - 上传成功/失败: toast 通知
  - 删除确认: 点击删除弹出确认
- [ ] 搜索测试区域:
  - 输入框: 输入检索关键词
  - 点击 "搜索" 调用 `GET /api/kb/search?query=...`
  - 显示检索结果（chunks + 关联实体）

**边界条件：**
- 无文档 → 显示 "知识库为空，请上传文档"
- 上传同名文档 → 覆盖旧文档
- 上传失败 → 显示错误信息
- 搜索无结果 → 显示 "未检索到相关结果"
- API 不可用 → 显示 "知识库服务不可用"

**Verification:**
```bash
# 手动验证
uv run streamlit run ui/Home.py
# 导航到 Knowledge Base 页面
```

**Files likely touched:**
- `ui/pages/03_Knowledge_Base.py` — 新建

**Estimated scope:** Medium (1 文件)

---

### Task 4.13: Streamlit Settings UI

**Description:** 配置查看和编辑页面。

**Acceptance criteria:**
- [ ] `ui/pages/04_Settings.py` — Streamlit 页面
- [ ] 配置展示:
  - 目前显示: LLM 模型、温度、Top-K、检索模式
  - 敏感字段只显示 "••••••" 不显示真实值
- [ ] 配置编辑:
  - 温度: slider (0.0 - 1.0)
  - LLM 模型: 文本输入
  - Top-K: number input (1-20)
  - 检索模式: selectbox ("hybrid" / "vector")
  - 保存按钮 → PUT /api/settings
- [ ] 系统状态面板:
  - 数据库连接状态 ✅/❌
  - Redis 连接状态 ✅/❌
  - Neo4j 连接状态 ✅/❌
  - ChromaDB 状态 ✅/❌
  - 上次启动时间

**边界条件：**
- 配置值无效 → 表单 inline 校验
- 保存失败 → 显示错误信息，保留表单状态
- 系统状态检查失败 → 显示 ❌ + 错误信息

**Verification:**
```bash
# 手动验证
uv run streamlit run ui/Home.py
# 导航到 Settings 页面
```

**Files likely touched:**
- `ui/pages/04_Settings.py` — 新建

**Estimated scope:** Small (1 文件)

---

### Task 4.14: 全量回归 + 文档 + 最终验证

**Description:** 全部测试回归、代码格式化、更新 spec/todo、撰写 README。

**Acceptance criteria:**
- [ ] `uv run pytest tests/ -x -v` 全部通过
- [ ] `uv run ruff check .` 0 errors
- [ ] `uv run ruff format . --check` 通过
- [ ] `docs/specs/spec-00-master.md` 更新：
  - FastAPI 后端 ✅
  - Streamlit UI ✅
  - Memory 注入 ✅
  - Trace Dashboard ✅
  - KB Management UI ✅
  - Settings UI ✅
- [ ] `tasks/todo.md` 标记 Plan-04 全部完成
- [ ] `README.md` 撰写：
  - 项目简介
  - 技术栈
  - 快速开始（安装、配置、运行）
  - 架构概览图（ASCII）
  - 功能列表
  - Demo 指南
- [ ] 端到端手动验证：
  1. 启动后端: `uv run uvicorn ecoagent.api.main:app`
  2. 启动前端: `uv run streamlit run ui/Home.py`
  3. 测试对话流程：输入消息 → 获得回复 → 查看 Live Dissect
  4. 测试 Trace Dashboard：查看对话 trace
  5. 测试 KB 上传：上传 PDF → 检索 → 删除
  6. 测试 Settings：修改配置 → 保存 → 确认

**Verification:**
```bash
uv run pytest tests/ -x -v
uv run ruff check .
uv run ruff format . --check
```

**Files likely touched:**
- `docs/specs/spec-00-master.md`
- `tasks/todo.md`
- `README.md` — 新建

**Estimated scope:** Small (3 文件)

---

## 完整文件清单

### 新建文件 (19+ 个):
```
ecoagent/api/main.py                    # FastAPI app
ecoagent/api/deps.py                    # 依赖注入
ecoagent/api/schemas.py                 # Pydantic 模型
ecoagent/api/routes/__init__.py         # router 聚合
ecoagent/api/routes/chat.py             # 对话 API
ecoagent/api/routes/trace.py            # Trace API
ecoagent/api/routes/metrics.py          # Metrics API
ecoagent/api/routes/kb.py               # KB API
ecoagent/api/routes/settings.py         # Settings API
ecoagent/infra/settings.py              # RuntimeSettings
ecoagent/agent/memory_integration.py    # MemoryPlugin
ui/__init__.py                          # ui 包
ui/Home.py                              # 主对话页
ui/pages/__init__.py                    # pages 包
ui/pages/01_Trace_Dashboard.py          # Trace 页面
ui/pages/03_Knowledge_Base.py           # KB 管理页面
ui/pages/04_Settings.py                 # 设置页面
README.md                               # 项目说明
```

### 更新文件 (6+ 个):
```
ecoagent/api/__init__.py                # 更新导出
ecoagent/api/routes/chat.py             # 集成 MemoryPlugin
ecoagent/api/main.py                    # 集成 RuntimeSettings
docs/specs/spec-00-master.md            # 更新状态
tasks/todo.md                           # 标记完成
ecoagent/api/schemas.py                 # 增量添加模型
```

### 测试文件 (12+ 个):
```
tests/test_api_main.py                  # App 初始化测试
tests/test_api_chat.py                  # Chat API 测试
tests/test_api_trace.py                 # Trace API 测试
tests/test_api_metrics.py               # Metrics API 测试
tests/test_api_kb.py                    # KB API 测试
tests/test_api_settings.py              # Settings API 测试
tests/test_settings.py                  # RuntimeSettings 单元测试
tests/test_memory_integration.py        # MemoryPlugin 测试
tests/test_worker_context.py            # Worker 上下文传递测试
tests/test_routing_robustness.py        # not_my_domain 重新路由测试
tests/test_clarify_routing.py           # 多轮消歧测试
```

---

## 后端 → 前端数据流

```
Streamlit UI                    FastAPI                        LangGraph
    │                               │                              │
    │  POST /api/chat                │                              │
    │  {"message":"...",             │                              │
    │   "thread_id":"t1"}            │                              │
    │ ──────────────────────►        │                              │
    │                               │  graph.ainvoke(state, config) │
    │                               │ ──────────────────────────►   │
    │                               │                              │
    │                               │  supervisor_routing           │
    │                               │  execute_product              │
    │                               │  synthesize                   │
    │                               │ ◄──────────────────────────   │
    │                               │                              │
    │  {"response":"...",           │                              │
    │   "thread_id":"t1",           │                              │
    │   "messages":[...]}           │                              │
    │ ◄─────────────────────        │                              │
    │                               │                              │
    │  GET /api/trace/t1            │                              │
    │ ──────────────────────►        │                              │
    │  {"steps":[...],              │                              │
    │   "total_tokens":1234}        │                              │
    │ ◄─────────────────────        │                              │
```

---

## 后端路由表

| 方法 | 路径 | 用途 | Request | Response |
|------|------|------|---------|----------|
| GET | `/health` | 健康检查 | — | `{"status": "ok"}` |
| POST | `/api/chat` | 发送消息 | `ChatRequest` | `ChatResponse` |
| GET | `/api/chat/history/{thread_id}` | 历史 | — | `ChatHistoryResponse` |
| GET | `/api/trace/{thread_id}` | Trace详情 | — | `TraceResponse` |
| GET | `/api/metrics` | 统计数据 | — | `MetricsResponse` |
| POST | `/api/kb/upload` | 上传文档 | multipart | `UploadResponse` |
| GET | `/api/kb/documents` | 文档列表 | — | `DocumentListResponse` |
| DELETE | `/api/kb/documents/{filename}` | 删文档 | — | `DeleteResponse` |
| GET | `/api/settings` | 读配置 | — | `SettingsResponse` |
| PUT | `/api/settings` | 改配置 | `SettingsUpdateRequest` | `SettingsUpdateResponse` |

---

## 并发保障矩阵

| 场景 | 风险 | 策略 |
|------|------|------|
| **同 thread_id 并发 chat** | 两请求同时写 checkpoint，state 不一致 | `dict[str, asyncio.Lock]` 按 thread_id 排队 |
| **不同 thread_id 并发 chat** | 多个 graph 并行执行 | 完全独立实例，无共享状态 |
| **并发 cancel_order** | 订单被取消两次 | 已有原子 UPDATE + WHERE status='pending' |
| **并发文档上传同名文件** | 新旧 chunks 混合 | 文件级锁 + 先入库后替换 |
| **并发 settings 写入** | 覆盖冲突 | 最后写入策略（demo 可接受） |
| **Session pool 耗尽** | 新请求等待连接 | pool_size=20 + max_overflow=10 |
| **Trace store 写并发** | 数据竞争 | `threading.Lock` 保护 |

---

## 风险与缓解

| 风险 | 影响 | 缓解 |
|------|------|------|
| Streamlit 与 FastAPI 整合复杂度 | 高 — UI 重度依赖 API，部署需同时启动两个进程 | 脚本一键启动（`start.sh`/`start.bat`）；单 command 启动两进程 |
| LangGraph 并发 lock 设计 | 中 — 同一 thread_id 并发需手动保护 | dict[str, asyncio.Lock]，60s 超时自动释放 |
| MemorySaver 跨请求丢失 | 中 — 重启后对话状态全丢 | 已修复: 改为 AsyncSqliteSaver 持久化到独立文件 `data/.checkpoints/checkpoints.db` |
| KBRAG `_run_async` 线程问题 | 中 — FastAPI async 端点中调用 sync 方法阻塞 event loop | 使用 `asyncio.to_thread()` 或直接调用 async 内部方法 |
| SQLite 写并发受限 | 中 — WAL 模式允许多读一写 | demo 场景下足够；后续可启用 aiosqlite 的 `check_same_thread=False` |
| 测试覆盖不足（UI 层） | 中 — Streamlit UI 难以自动化测试 | 手动测试 checklist + API 层完整自动化测试 |
| Config 覆盖层重启丢失 | 低 — demo 场景可接受 | 文档明确说明 |

---

## 开放问题

1. **Streamlit 会话管理**: streamlit 的 `session_state` 在页面刷新时会丢失。是否应该将 `thread_id` 存储在 URL query params 中，使得刷新页面后仍能恢复？
2. **Health check 端点**: 需要 `/health` 端点给 Streamlit 检测后端是否可用。应检查哪些依赖（DB、LLM、Redis）？
3. **API 版本前缀**: 是否应该加 `/api/v1/` 前缀？目前不必要（单一版本、demo 项目），但后续可考虑。

---

## 验证策略

1. **每 Task 独立验证**：对应测试文件通过
2. **Task 4.7 checkpoint**：API 层全部测试通过
3. **全量回归**：`pytest tests/ -x -v && ruff check . && ruff format . --check`
4. **端到端手动验证**：启动后端 + 前端，测试完整用户旅程
