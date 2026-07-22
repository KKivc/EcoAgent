# Todo: Plan-04 FastAPI 后端 + Streamlit UI + Memory 集成

Plan-04 目标：搭建 REST API 和 Web UI，使 EcoAgent 可通过浏览器访问。

**横向关切**（每个 Task 都要验证）：
- ✅ 边界条件 → Task AC 中显式覆盖
- ✅ 异常处理 → 每个端点有降级路径
- ✅ 并发隔离 → thread_id 隔离 + asyncio.Lock
- ✅ 数据库一致性 → 原子 UPDATE + 会话 per request
- ✅ 向后兼容 → 现有 571 测试不受影响
- ✅ 测试膨胀控制 → 不测 UI 渲染，不重复测底层逻辑，边界用 parametrize

---

## 依赖关系

```
4.1 ──→ 4.2 ──→ 4.3
4.1 ──→ 4.4
4.1 ──→ 4.5
4.6 ──→ 4.2
4.2 ──→ 4.7
4.3 ──→ 4.8
4.4 ──→ 4.9
4.5 ──→ 4.10
4.7, 4.8, 4.9, 4.10 ──→ 4.11
```

---

## Task 4.1: API 基础设施 — FastAPI app + CORS + DI + 生命周期

**Description:** FastAPI 骨架：app 创建、CORS、lifespan（init_db、创建目录、编译 graph、初始化 KBRAG、初始化 trace store）。
**测试策略:** 1 个测试文件，~30 行，测 app 创建 + 路由注册 + CORS header。

**Acceptance criteria:**
- [x] `ecoagent/api/__init__.py` 更新 docstring
- [x] `ecoagent/api/routes/__init__.py` 创建，聚合所有 route module 的 router
- [x] `ecoagent/api/deps.py` 创建，实现以下依赖注入函数：
  - `get_db()` — `async_sessionmaker` yield `AsyncSession`（复用 `ecoagent/data/database.py`）
  - `get_llm_client()` — 单例 `create_llm_client(config)`，缓存在 `app.state`
  - `get_graph()` — 预编译 SupervisorState graph，缓存在 `app.state`
  - `get_trace_store()` — `dict[str, dict]` 实例，缓存在 `app.state`
  - `get_kbrag()` — `KBRAG.from_config()` 实例，缓存在 `app.state`
  - `get_settings()` — `RuntimeSettings` 实例，缓存在 `app.state`
  - `create_tool_registry(session)` — 工具注册表工厂，每次请求创建，绑定当前 session
- [x] `ecoagent/api/main.py` 创建，实现：
  - `@asynccontextmanager lifespan(app)` — 启动时 init_db、makedirs("data/uploads")、初始化 app.state 各依赖；关闭时 close_db
  - `app = FastAPI(lifespan=lifespan)` + `app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:8501", "http://localhost:8000"], allow_methods=["*"], allow_headers=["*"])`
  - 注册所有 route modules：`app.include_router(routes.router, prefix="/api")`
  - `GET /health` — 返回 `{"status": "ok"}`
- [x] `tests/test_api_main.py` 创建：
  - `test_app_creates_successfully` — app 创建正常
  - `test_cors_headers_present` — OPTIONS 请求返回 CORS header
  - `test_health_endpoint_returns_200` — GET /health → 200

**Verification:**
```bash
uv run pytest tests/test_api_main.py -x -v
```

**Files likely touched:**
- `ecoagent/api/__init__.py` — 更新
- `ecoagent/api/main.py` — 新建
- `ecoagent/api/deps.py` — 新建
- `ecoagent/api/routes/__init__.py` — 新建
- `tests/test_api_main.py` — 新建

---

## Task 4.2: Chat API

**Description:** `POST /api/chat` 对话接口 + `GET /api/chat/history/{thread_id}` 历史查询。
**测试策略:** 1 个测试文件，mock graph + mock LLM，测输入校验、超时、并发锁。

**Acceptance criteria:**
- [x] `ecoagent/api/schemas.py` 创建，Pydantic v2 模型：
  - `class ChatRequest(BaseModel): message: str = Field(..., min_length=1); thread_id: str | None = None`
  - `class ChatResponse(BaseModel): response: str; thread_id: str`
  - `class ErrorResponse(BaseModel): detail: str; code: str = "UNKNOWN"`
  - `class ChatHistoryResponse(BaseModel): thread_id: str; messages: list[MessageItem]`
  - `class MessageItem(BaseModel): role: str; content: str`
- [x] `ecoagent/api/routes/chat.py` 创建，实现 `router = APIRouter(prefix="/chat")`：
  - `POST /` — `chat_handler(request: ChatRequest, db=Depends(get_db), graph=Depends(get_graph), llm=Depends(get_llm_client), trace_store=Depends(get_trace_store), settings=Depends(get_settings))`
    - thread_id 为 None 时生成 `uuid4().hex[:12]`
    - 创建 tool_registry: `create_tool_registry(db)`
    - 构建 init_state: `{messages: [HumanMessage(content=message)], times: 0, routing_decision: None, plan: None, worker_results: {}, current_phase: "routing", _final_response: ""}`
    - 构建 config: `{configurable: {thread_id, _tool_registry, _llm_client, _db_session, _config: {api_key, model}}}`
    - `asyncio.wait_for(graph.ainvoke(init_state, config), timeout=60)` → 超时返回 504
    - 从 result 提取 `_final_response` 和 `messages`
    - 保存 trace 到 trace_store
    - 返回 ChatResponse
  - `GET /history/{thread_id}` — 从 graph checkpoint 加载该 thread_id 最近的 messages
- [x] 同 thread_id 并发保护：
  - `_thread_locks: dict[str, asyncio.Lock]` + 60s 超时
  - 请求结束后清理锁（`_thread_locks.pop(thread_id, None)`）
- [x] `tests/test_api_chat.py` 创建：
  - `test_chat_empty_message_returns_400` — 空 message → 422（Pydantic）→ 处理为 400
  - `test_chat_valid_message_returns_200` — 正常消息 → 200
  - `test_chat_without_thread_id_generates_new` — 无 thread_id → 服务端生成
  - `test_chat_timeout_returns_504` — mock 超时 → 504
  - `test_chat_history_existing_thread` — 查询已有 thread_id → 200 + messages
  - `test_chat_history_nonexistent_thread` — 不存在 thread_id → 200 + 空列表

**Verification:**
```bash
uv run pytest tests/test_api_chat.py -x -v
```

**Files likely touched:**
- `ecoagent/api/schemas.py` — 新建
- `ecoagent/api/routes/chat.py` — 新建
- `tests/test_api_chat.py` — 新建

---

## Task 4.3: Trace + Metrics API

**Description:** `GET /api/trace/{thread_id}` trace 详情 + `GET /api/metrics` 统计。
**测试策略:** 2 个测试文件，mock trace_store，测边界。

**Acceptance criteria:**
- [x] `ecoagent/api/routes/trace.py` 创建，实现 `router = APIRouter(prefix="/trace")`：
  - `GET /{thread_id}` — 从 trace_store 查找 → 找到返回 TraceResponse / 未找到 404
- [x] `ecoagent/api/routes/metrics.py` 创建，实现 `router = APIRouter(prefix="/metrics")`：
  - `GET /` — 从 trace_store 聚合：total_calls, avg_latency_ms, p95_latency_ms, total_tokens, avg_tokens_per_call, worker_call_counts, error_count
  - 空 store → 全 0
  - 聚合时加锁 snapshot `list(store.values())` 避免迭代中变更
- [x] `tests/test_api_trace.py` 创建：
  - `test_get_existing_trace_returns_200` — 存在 → 200 + 完整字段
  - `test_get_nonexistent_trace_returns_404` — 不存在 → 404
- [x] `tests/test_api_metrics.py` 创建：
  - `test_empty_store_returns_zeros` — 空 → 全 0
  - `test_store_with_data_returns_aggregated` — 有数据 → 正确聚合

**Verification:**
```bash
uv run pytest tests/test_api_trace.py -x -v
uv run pytest tests/test_api_metrics.py -x -v
```

**Files likely touched:**
- `ecoagent/api/routes/trace.py` — 新建
- `ecoagent/api/routes/metrics.py` — 新建
- `tests/test_api_trace.py` — 新建
- `tests/test_api_metrics.py` — 新建

---

## Task 4.4: Knowledge Base API

**Description:** 文档上传/列表/删除 API。
**测试策略:** 1 个测试文件，mock KBRAG，用 tmp_path 模拟文件操作。

**⚠️ 前置条件：先修复 KBRAG 基础设施并发安全**
- `KBRAG.ingest_document()` 同步方法 → 改为 async，直接使用 `await` 而不是 `_run_async()` 线程桥接
- `VectorStore.add_documents()` 加 `asyncio.Lock`（ChromaDB 写入不安全）
- `_run_async()` 的 `ThreadPoolExecutor(max_workers=1)` 替换为 `asyncio.to_thread()` 或共享线程池
- `Retriever.invalidate_cache()` 原子方法加锁，替代直接写 `_bm25 = None`

**Acceptance criteria:**
- [ ] `ecoagent/api/routes/kb.py` 创建，实现 `router = APIRouter(prefix="/kb")`：
  - `POST /upload` — 接受 `UploadFile`：
    - 校验文件扩展名 `{".md", ".pdf", ".docx", ".txt"}` 否则 400
    - 校验文件大小 ≤ 10MB（`len(file.read())`）否则 413
    - 路径穿越防护: `os.path.basename(filename) == filename` 否则 400
    - 保存到 `data/uploads/{filename}`
    - 调用 `asyncio.to_thread(kbrag.ingest_document, file_path)` 
    - 返回 UploadResponse
  - `GET /documents` — 列出 data/uploads/ 下文件元信息，返回 DocumentListResponse
  - `DELETE /documents/{filename}` — 路径穿越校验 → 删除文件 → 调用 VectorStore 删除对应 chunks → 204
- [ ] `tests/test_api_kb.py` 创建：
  - `test_upload_invalid_extension_returns_400` — .exe → 400
  - `test_upload_too_large_returns_413` — 超 10MB → 413
  - `test_upload_path_traversal_returns_400` — `../../etc/passwd` → 400
  - `test_upload_valid_file_returns_200` — 正常 .md → 200 + chunk_count
  - `test_list_documents_empty` — 无文件 → 空列表
  - `test_delete_document_success` — 存在 → 204
  - `test_delete_nonexistent_returns_404` — 不存在 → 404

**Verification:**
```bash
uv run pytest tests/test_api_kb.py -x -v
```

**Files likely touched:**
- `ecoagent/api/routes/kb.py` — 新建
- `tests/test_api_kb.py` — 新建

---

## Task 4.5: Settings API

**Description:** 运行时配置查看/更新 API。
**测试策略:** 2 个测试文件 — RuntimeSettings 单元测试 + API 端点测试。

**Acceptance criteria:**
- [ ] `ecoagent/infra/settings.py` 创建，实现 `RuntimeSettings` 类：
  - `_overrides: dict[str, str]` 覆盖层
  - `get(key)` → `overrides.get(key) or os.getenv(key, default)`
  - `set(key, value)` → 校验白名单 + 值范围 → 写入 overrides
  - `ALLOWLIST = {"llm_model", "llm_temperature", "top_k", "retrieval_mode"}`
  - `SENSITIVE_PATTERNS = ["KEY", "PASSWORD", "SECRET", "TOKEN", "URI"]`
  - `get_all()` → 返回所有可配置项（非敏感）
- [ ] `ecoagent/api/routes/settings.py` 创建，实现 `router = APIRouter(prefix="/settings")`：
  - `GET /` — `settings.get_all()` → 200 + SettingsResponse
  - `PUT /` — 接受 SettingsUpdateRequest:
    - 遍历更新字段，敏感字段跳过 → 返回 `updated_fields` + `rejected_fields`
- [ ] `tests/test_settings.py` 创建（单元测试）：
  - `test_get_returns_override_over_env` — 覆盖层优先于环境变量
  - `test_set_allowlisted_key` — 白名单字段可写入
  - `test_set_rejected_key_raises` — 敏感字段拒绝
  - `test_set_invalid_temperature_raises` — temperature > 1.0 拒绝
  - `test_get_all_omits_sensitive` — get_all() 不暴露敏感字段
- [ ] `tests/test_api_settings.py` 创建：
  - `test_get_settings_returns_200` — 正常读取
  - `test_update_settings_returns_200` — 正常更新
  - `test_update_sensitive_field_returns_400` — 敏感字段拒绝

**Verification:**
```bash
uv run pytest tests/test_settings.py -x -v
uv run pytest tests/test_api_settings.py -x -v
```

**Files likely touched:**
- `ecoagent/infra/settings.py` — 新建
- `ecoagent/api/routes/settings.py` — 新建
- `tests/test_settings.py` — 新建
- `tests/test_api_settings.py` — 新建

---

## Task 4.6: Memory → Agent 注入

**Description:** 将 ShortTermMemory/LongTermMemory 注入 Agent 执行流。
**测试策略:** 1 个测试文件，mock MemoryPlugin，测注入逻辑而非 Redis/ChromaDB I/O。

**Acceptance criteria:**
- [ ] `ecoagent/agent/memory_integration.py` 创建，实现 `AgentMemoryPlugin`：
  - `__init__(config: Config)` — 创建 ShortTermMemory（Redis/fakeredis 自动降级）和 LongTermMemory（可选）
  - `async inject_user_profile(user_id: int) → str | None` — 从 LongTermMemory 加载 user profile，格式化为 "用户信息：{name}，等级：{level}"；用户不存在返回 None
  - `async inject_facts(user_id: int, query: str) → list[str]` — 从 LongTermMemory 搜索用户相关事实
  - `async save_exchange(thread_id: str, user_msg: str, assistant_msg: str)` — 保存一次对话到 ShortTermMemory
  - `async get_history(thread_id: str, limit: int=10) → list[dict]` — 从 ShortTermMemory 读取最近对话
  - 所有方法异常保护：任何异常 → log warning + 返回 None/空列表（不阻塞主流程）
- [ ] `ecoagent/api/routes/chat.py` 集成 MemoryPlugin：
  - chat 前调用 `memory.inject_user_profile(user_id)`，如果返回非空，将用户画像信息作为 system 消息注入到 init_state 前面
  - chat 后调用 `memory.save_exchange(thread_id, user_input, response)` 保存到 ShortTermMemory
  - memory 不可用时（None）跳过
- [ ] `tests/test_memory_integration.py` 创建：
  - `test_inject_profile_existing_user` — 有 user profile → 返回格式化文本
  - `test_inject_profile_nonexistent_user` — 无 user → 返回 None
  - `test_save_and_get_history` — 保存后读取 → 正确返回
  - `test_all_methods_graceful_on_failure` — mock 异常 → 降级全通过

**Verification:**
```bash
uv run pytest tests/test_memory_integration.py -x -v
# 验证不影响现有测试
uv run pytest tests/test_api_chat.py -x -v
```

**Files likely touched:**
- `ecoagent/agent/memory_integration.py` — 新建
- `ecoagent/api/routes/chat.py` — 更新
- `tests/test_memory_integration.py` — 新建

---

### Checkpoint: After Tasks 4.1–4.6 (API 层完成)
- [ ] `uv run pytest tests/test_api_*.py tests/test_settings.py tests/test_memory_integration.py -x -v` 全部通过
- [ ] `uv run uvicorn ecoagent.api.main:app` 启动正常（不报错）
- [ ] `curl http://localhost:8000/health` 返回 `{"status": "ok"}`
- [ ] `curl -X POST http://localhost:8000/api/chat -H "Content-Type: application/json" -d '{"message":"你好"}'` 返回回复

---

## Task 4.7: Streamlit Chat UI

**Description:** 主对话页面 + Live Dissect Agent 推理展示。
**测试策略:** 手动测试 checklist（Streamlit 不适合自动化）；API Client 层 1 个紧凑测试文件。

**Acceptance criteria:**
- [ ] `ui/__init__.py` 创建（空包文件）
- [ ] `ui/pages/__init__.py` 创建（空包文件）
- [ ] `ui/api_client.py` 创建，httpx 客户端封装：
  - `class ApiClient(base_url: str)` — 封装所有 API 调用
  - `async chat(message, thread_id) → ChatResponse`
  - `async get_trace(thread_id) → dict`
  - `async get_metrics() → dict`
  - `async upload_document(file) → dict`
  - `async list_documents() → list`
  - `async delete_document(filename) → None`
  - `async get_settings() → dict`
  - `async update_settings(updates) → dict`
  - `health_check() → bool`
  - 调用失败时返回 None（UI 层处理空状态）
- [ ] `ui/Home.py` 创建，Streamlit 主页面：
  - **侧边栏**: "新建对话" 按钮 + 当前 session 的对话列表（thread_id → 首条消息摘要）
    - "新建对话" → 生成新 thread_id，重置消息列表
    - 点击历史对话 → 切换 thread_id，加载历史消息
  - **主消息区域**:
    - 消息气泡: 用户蓝色右对齐，AI 灰色左对齐
    - Markdown 渲染 AI 回复内容
    - 可复制的代码块
  - **消息输入**:
    - `st.chat_input("请输入您的问题...")` 底部固定
    - 发送时检查 `st.session_state.get("pending")` → 防止重复发送
    - 发送后 spinner "思考中..."
  - **Live Dissect**（每个 AI 回复下方）:
    - 展开器 "🔍 查看推理过程"
    - 展开后显示步骤列表，颜色标注:
      - 🔵 路由: supervisor_routing → decision
      - 🟢 Worker: execute_xxx → worker 步骤
      - 🟠 合成: synthesize → final response
    - 每步显示: node_name, type, input, output（truncate > 500 char）
    - 工具调用: 展开显示 name, arguments JSON, result
  - **状态管理** (`st.session_state`):
    - `messages: list[{"role", "content", "trace"}]` — 当前对话消息
    - `thread_id: str` — 当前对话 ID
    - `conversations: dict[str, list]` — 所有 thread_id → 消息列表
    - `api_client: ApiClient` — 缓存的 API 客户端
    - `pending: bool` — 请求中标记
  - **错误处理**:
    - Health check 失败 → 横幅 "⚠️ 后端服务未连接"
    - Chat 请求失败 → 保留消息 + toast 提示
    - 超时 → 提示 "请求超时，请重试"
- [ ] `tests/test_api_client.py` 创建（测试 API 客户端层）：
  - `test_chat_returns_response` — mock httpx → 返回解析结果
  - `test_chat_failure_returns_none` — mock httpx 异常 → 返回 None
  - `test_health_check` — mock httpx 200/异常 → True/False

**手动测试 checklist:**
```
[ ] 页面加载，侧边栏显示 "新建对话"
[ ] 输入 "你好"，5 秒内获得回复
[ ] 展开 Live Dissect，看到路由和合成步骤
[ ] 追问 "有什么手机推荐"，看到 Worker 步骤
[ ] 点击 "新建对话"，对话清空，thread_id 变化
[ ] 切换回上一个对话，消息保留
[ ] 关闭 API → 显示 "后端服务未连接"
[ ] 重启 API → 恢复通信
```

**Verification:**
```bash
uv run pytest tests/test_api_client.py -x -v  # API 客户端测试
uv run streamlit run ui/Home.py                # 手动验证
```

**Files likely touched:**
- `ui/__init__.py` — 新建
- `ui/pages/__init__.py` — 新建
- `ui/api_client.py` — 新建
- `ui/Home.py` — 新建
- `tests/test_api_client.py` — 新建

---

## Task 4.8: Streamlit Trace Dashboard

**Description:** Trace 可视化页面。
**测试策略:** 手动测试。

**Acceptance criteria:**
- [ ] `ui/pages/01_Trace_Dashboard.py` 创建：
  - **页面标题**: "📊 Trace Dashboard"
  - **会话选择器**: `st.selectbox` 下拉所有有 trace 的 thread_id（通过 GET /api/metrics 或遍历已知 ID）
  - **汇总统计卡片**（选择后显示）:
    - 总耗时（ms），总 tokens，步骤数，错误数
    - 耗时分布: `st.bar_chart(steps.map(latency_ms))`
  - **步骤表格**:
    - 列: 步骤名 | 类型 | 耗时(ms) | Token | 状态（✅/❌）
    - 点击行展开详情:
      - Input（等宽字体），Output（等宽字体）
      - 工具调用: 每个工具显示 name + ```json args``` + result
      - 错误详情（红色高亮）
  - **无数据**: 显示 "暂无 Trace 记录，请先进行一次对话。"
  - **刷新按钮**: `st.button` 重新请求

**手动测试 checklist:**
```
[ ] 页面加载，显示 "暂无 Trace 记录"
[ ] 完成一次对话后刷新页面，看到 trace 列表
[ ] 选择一个 thread_id，看到汇总统计
[ ] 点击某一步骤，展开看到 input/output
[ ] 看到工具调用详情
[ ] 有 Worker 错误时步骤标红
```

**Verification:**
```bash
uv run streamlit run ui/Home.py  # 导航到 Trace Dashboard
```

**Files likely touched:**
- `ui/pages/01_Trace_Dashboard.py` — 新建

---

## Task 4.9: Streamlit KB UI

**Description:** 知识库管理页面。
**测试策略:** 手动测试。

**Acceptance criteria:**
- [ ] `ui/pages/03_Knowledge_Base.py` 创建：
  - **文档上传区**:
    - `st.file_uploader("上传知识库文档", type=["md","pdf","docx","txt"])`
    - 前端文件大小校验：`if file.size > 10 * 1024 * 1024: st.error("文件过大")`
    - 上传中 spinner "正在处理文档..."
    - 成功后显示 `✅ 已入库: {chunk_count} chunks, {entity_count} 实体`
    - 失败后显示 `❌ {error_message}`
  - **文档列表**:
    - `st.dataframe` 显示: 文件名 | 大小 | 上传时间 | Chunks | 操作(删除按钮)
    - 删除前确认弹窗 `@st.dialog("确认删除")`
  - **搜索测试区**:
    - 输入框 "测试检索" + 按钮 "搜索"
    - 显示检索结果列表（每个 chunk 展示 score + content 片段）
  - **空状态**: "📂 知识库为空，请上传文档"
  - **API 不可用**: "知识库服务不可用"

**手动测试 checklist:**
```
[ ] 页面加载，显示 "知识库为空"
[ ] 上传一个 .md 文件，看到成功提示和 chunk 数
[ ] 列表中显示该文件
[ ] 上传同名文件，成功覆盖
[ ] 上传 .exe 文件，报错 "不支持的文件格式"
[ ] 点击删除，确认后文件消失
[ ] 搜索关键词，看到检索结果
[ ] 关闭 API，显示 "知识库服务不可用"
```

**Verification:**
```bash
uv run streamlit run ui/Home.py  # 导航到 Knowledge Base
```

**Files likely touched:**
- `ui/pages/03_Knowledge_Base.py` — 新建

---

## Task 4.10: Streamlit Settings UI

**Description:** 配置编辑页面。
**测试策略:** 手动测试。

**Acceptance criteria:**
- [ ] `ui/pages/04_Settings.py` 创建：
  - **配置表单**:
    - LLM 模型: `st.text_input`（默认值从 GET /api/settings 加载）
    - 温度: `st.slider(0.0, 1.0, 0.7)` 
    - Top-K: `st.number_input(1, 20, 5)`
    - 检索模式: `st.selectbox(["hybrid", "vector"])`
    - 保存按钮: PUT /api/settings → 成功 toast / 失败 error
  - **系统状态面板**:
    - 数据库: ✅/❌
    - Redis: ✅/❌
    - Neo4j: ✅/❌
    - ChromaDB: ✅/❌
    - LLM API: ✅/❌
    - 状态只读（仅展示）
  - **关于信息**:
    - 项目版本: 0.1.0
    - 上次重启时间: 从 lifespan 记录

**手动测试 checklist:**
```
[ ] 页面加载，看到当前配置值
[ ] 修改温度到 0.5，保存，看到成功提示
[ ] 修改 LLM 模型名，保存，成功
[ ] 刷新页面，配置值保持（RuntimeSettings 内存覆盖）
[ ] 系统状态面板显示各组件状态
```

**Verification:**
```bash
uv run streamlit run ui/Home.py  # 导航到 Settings
```

**Files likely touched:**
- `ui/pages/04_Settings.py` — 新建

---

## Task 4.11: 全量回归 + 文档

**Description:** 回归测试、代码格式化、spec/todo 更新、README。
**测试策略:** 自动化验证。

**Acceptance criteria:**
- [ ] `uv run pytest tests/ -x -v` 全部通过（现有 568 + 新增 ~25 = ~593）
- [ ] `uv run ruff check .` 0 errors
- [ ] `uv run ruff format . --check` 通过
- [ ] `docs/specs/spec-00-master.md` 更新：
  - FastAPI 后端 ✅
  - Streamlit Chat UI ✅
  - Trace Dashboard ✅
  - KB Management UI ✅
  - Settings UI ✅
  - Memory 注入 ✅
  - 目录结构图更新（api/ + ui/ 目录）
- [ ] `tasks/todo.md` 所有 Plan-04 task 标记 ✅
- [ ] `README.md` 撰写：
  - 项目简介（一句话 + 用途）
  - 技术栈表格
  - 快速开始（uv sync → seed → uvicorn → streamlit）
  - 架构 ASCII 图
  - 页面截图占位
- [ ] 端到端验证（手动）：
  - [ ] 启动后端 `uv run uvicorn ecoagent.api.main:app`
  - [ ] 数据种子 `uv run python -m ecoagent.seed`
  - [ ] 启动 UI `uv run streamlit run ui/Home.py`
  - [ ] 对话测试：输入 "你好" → 获得回复
  - [ ] 对话测试：输入 "给我推荐手机" → 看到商品搜索结果 + Live Dissect Worker 步骤
  - [ ] Trace Dashboard：看到对话 trace，展开步骤详情
  - [ ] KB 上传：上传一个 .md 文件，成功入库
  - [ ] Settings：修改温度，保存成功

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

---

## 测试策略总结

| 测试文件 | 类型 | 方法 | 预估行数 |
|---------|------|------|---------|
| test_api_main.py | 单元 | httpx.AsyncClient + ASGI transport | ~30 |
| test_api_chat.py | 单元 | mock graph + mock LLM | ~80 |
| test_api_trace.py | 单元 | mock trace_store | ~30 |
| test_api_metrics.py | 单元 | mock trace_store + parametrize | ~40 |
| test_api_kb.py | 单元 | mock KBRAG + tmp_path | ~70 |
| test_api_settings.py | 单元 | mock RuntimeSettings | ~30 |
| test_settings.py | 单元 | RuntimeSettings 直接构造 | ~40 |
| test_memory_integration.py | 单元 | mock MemoryPlugin | ~40 |
| test_api_client.py | 单元 | mock httpx | ~30 |
| **合计** | | | **~390** |

- UI 渲染不写自动化测试（Streamlit 框架限制）
- 每个测试文件 1 个 fixture 复用
- 边界测试优先用 `@pytest.mark.parametrize`（如空 message、各种非法文件类型）
- 代码行数是大致范围，目标是每个 case 都覆盖

---

## 新建文件清单

```
ecoagent/api/main.py
ecoagent/api/deps.py
ecoagent/api/schemas.py
ecoagent/api/routes/__init__.py
ecoagent/api/routes/chat.py
ecoagent/api/routes/trace.py
ecoagent/api/routes/metrics.py
ecoagent/api/routes/kb.py
ecoagent/api/routes/settings.py
ecoagent/infra/settings.py
ecoagent/agent/memory_integration.py
ui/__init__.py
ui/pages/__init__.py
ui/api_client.py
ui/Home.py
ui/pages/01_Trace_Dashboard.py
ui/pages/03_Knowledge_Base.py
ui/pages/04_Settings.py
README.md
```

## 更新文件清单

```
ecoagent/api/__init__.py           # docstring 更新
ecoagent/api/routes/chat.py       # MemoryPlugin 集成
docs/specs/spec-00-master.md      # Plan-04 状态 ✅
tasks/todo.md                     # Task 完成后打勾
```
