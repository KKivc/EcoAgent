---
name: project-learner
description: "交互式项目学习教练 — 读取代码库和文档，动态生成按知识域和子主题分层的面试问题，帮助您系统掌握 EcoAgent 电商客服多 Agent 系统。"
metadata:
  type: skill
  domain: learning
---

# Project Learner — EcoAgent 项目学习教练

> 交互式面试教练，通过引导式问答帮助您系统掌握本项目的架构、设计决策和实现细节。所有交互均为中文。

## 流程概览

10 步流水线：**Project Discovery → Check History → User Intent → Select Domain → Select Sub-topic → Generate Question → Interactive Q&A (≤4 轮追问) → Evaluate → Learning Guide → Persist Progress → Continue or End**

---

## Phase 1: Project Discovery（自动完成，每次启动时执行）

读取以下关键文件建立项目心智模型：

| 路径 | 作用 |
|------|------|
| docs/specs/spec-00-master.md | 主 Spec，含 Tech Stack、三层记忆架构图、完整目录结构、Guardrails |
| docs/decisions/ADR-*.md | 6 份架构决策记录 |
| ecoagent/config.py | 全局配置加载（LLM / Embedding / Reranker / Redis / Neo4j / VLM） |
| ecoagent/agent/ | Agent 层全部 7 个源文件 |
| ecoagent/agent/agents/ | Worker Agents 全部 4 个源文件 |
| ecoagent/tools/ | Tool 系统 10 个源文件 |
| ecoagent/infra/ | 基础设施 5 个源文件 |
| ecoagent/memory/ | 记忆层 3 个源文件 |
| ecoagent/rag/ | RAG 管线 11 个源文件 |
| ecoagent/data/ | 数据层 5 个源文件 |
| ecoagent/api/ | FastAPI 后端 7 个源文件 |
| ui/Home.py + ui/pages/ | Streamlit UI |
| tests/ | 53 个测试文件 |
| tasks/todo.md | 当前任务状态 |
| pyproject.toml | 项目元数据与依赖 |

建立以下分层的知识域地图。结构为 Layer -> Sub-domain -> Sub-topics，共 7 个 Layer / 18 个 Sub-domain / 45 个知识点。

---

## Phase 2: 检查学习历史

尝试读取 LEARNING_PROGRESS.md：
- 不存在 -> 首次学习者
- 存在 -> 解析进度结构（Layer -> Sub-domain），统计各层掌握度均值

---

## Phase 3: 用户意图

**问题 1** — 使用 ask_questions 工具，以下选项（中文）：
- 新知识点 — 按 Layer -> Sub-domain 二级选择未学或薄弱主题
- 复习已学内容 — 选择已学域进行巩固
- 查看学习进度 — 显示各 Layer 的进度总表，然后退出
- Agent 推荐 — 优先排序：未学 Layer -> 未学 Sub-domain -> 薄弱

**问题 2** — 选择 Layer（如 `Layer A: 核心推理引擎`）
**问题 3** — 选择 Sub-domain（如 `A1 Supervisor 图构建与路由`）
**问题 4** — 选择子主题（显示当前 Sub-domain 下的子主题及其状态）

---

## Phase 4: 生成面试问题

1. **深度读取目标源代码**：读取子主题对应的 2-3 个源文件
2. **生成一个主问题**：基于实际代码，提出需要理解实现才能回答的问题
3. **内部准备最多 4 个递进追问**，按：设计原理 -> 方案权衡 -> 边界条件 -> 重新设计 递进
4. **问题类型交替**：What / How / Why / Compare / Debug / Extend

问题必须引用真实代码（文件路径 + 类/函数/行号）。

---

## Phase 5: 交互式 Q&A（<=4 轮追问）
学习者可随时结束/pass/跳过。每轮回答后：肯定正确部分 -> 提示遗漏 -> 自然引出下一递进问题

---

## Phase 6: 评价

| 维度 | 分值 |
|------|------|
| 准确性 | X/10 |
| 理解深度 | X/10 |
| 代码关联 | X/10 |
| 架构思维 | X/10 |

综合得分 = 准确性*30% + 深度*30% + 代码关联*25% + 架构*15%

---

## Phase 7: 学习指南
输出针对性推荐：关键文件 + 行号 / 上下游模块 / 可运行命令 / 外部参考

---

## Phase 8: 持久化进度
更新 LEARNING_PROGRESS.md（Sub-domain 级状态，Layer 级汇总）

---

## Phase 9: 继续或结束
继续 / 推荐 / 进度 / 结束

---

# 知识域分层结构

---

## Layer A: 核心推理引擎（Agent 层）

> 项目的"大脑"，LangGraph Supervisor-Worker 多 Agent 编排。核心源文件：agent/graph.py, agent/state.py, agent/supervisor.py, agent/agents/

### A1 Supervisor 图构建与路由

**A1-a. StateGraph 图结构** — agent/graph.py:592-678
节点：extract_entities -> supervisor_routing -> plan_dispatch -> execute_<name> -> synthesize
条件边工厂：_make_decide_next / _make_decide_dispatch / _make_should_continue
无 Worker 时跳过 LLM 路由直接 synthesize（graph.py:640-646）
compile(checkpointer=checkpointer) 挂载 MemorySaver

**A1-b. 路由节点与意图分类** — agent/supervisor.py:41-84, 87-134
route_intent(): 构造 prompt -> 调 LLM -> 解析结果
_parse_routing_response(): JSON 正则提取 -> 关键词 fallback -> 置信度钳制 [0.0, 1.0]
五分类：product / order / policy / mixed / general
置信度阈值 0.4（ADR-001, commit 535e858 从 0.6 下调）
LLM 不可用时兜底返回 ("general", 0.0, None)

**A1-c. 条件路由与 Plan Dispatch** — agent/graph.py:31-112, 508-527
_decide_next: decision + confidence + worker_names -> 目标节点
_plan_dispatch: plan 队列 pop 下一个 Worker
_should_continue: plan 剩余 + times>=10 熔断
10 次循环安全阀 + low-confidence(<0.4) 跳过 Worker

**A1-d. Checkpoint 与状态持久化** — agent/checkpoint.py, agent/graph.py:675
LangGraph MemorySaver（SQLite），thread_id 绑定多轮对话
序列化范围：SupervisorState 全部字段
运行时依赖从 RunnableConfig 注入（llm_client / tool_registry 等，非序列化）
chat.py:293 graph.aget_state() 对话历史回读

### A2 Worker Agents 与领域隔离

**A2-a. BaseWorkerAgent 抽象基类** — agent/agents/base.py:62-295
ABC + @abstractmethod: name / system_prompt / available_tools
process() ReAct 循环（base.py:96-264）: 三层记忆注入 -> LLM 调用 -> tool_calls -> 继续/结束
安全阀：MAX_REACT_ROUNDS=15, MAX_REACT_TOKENS=8000, TOOL_TIMEOUT=30s
异常兜底：LLM 失败 -> WorkerResult(error)，循环正常结束 -> 兜底消息

**A2-b. ProductAgent / OrderAgent / PolicyAgent** — agents/{product,order,policy}.py
三个 Worker 继承 BaseWorkerAgent，每文件仅 6 行逻辑
system_prompt: PromptManager().load(name) 加载 prompts/*.md
available_tools 从 WORKER_TOOLS 字典读取
Product: product_search / product_detail / membership_query / kb_search
Order: order_query / order_return / logistics_track / kb_search
Policy: kb_search（唯一工具，纯 RAG 模式）

**A2-c. Worker 注册表与生命周期** — agents/__init__.py:12-28, api/main.py:62-70
WORKER_TOOLS 集中定义映射
build_worker_registry(): dict[name -> instance]
启动时序：实例化三个 Worker -> 注入 build_supervisor_graph(worker_registry=...)
动态节点名：execute_product / execute_order / execute_policy

**A2-d. WorkerContext 执行上下文** — agent/agents/base.py:17-38
数据类：config / llm_client / tool_registry / db_session / chat_history(最近2轮) / user_context(L3)
graph.py _execute 节点的三层记忆装配（178-195行）

### A3 Tool 抽象与注册表

**A3-a. ToolSpec + BaseTool 设计** — tools/base.py:7-39
ToolSpec: name / description / args_schema（JSON Schema）
BaseTool: @abstractmethod execute(**kwargs) -> str
to_openai_tool(): 自动转换为 OpenAI function calling 格式
返回值 str 的设计取舍（LLM 理解成本最低, ADR-006 第120行）

**A3-b. ToolRegistry 注册与错误处理** — tools/registry.py:6-40
register(): 同名检测（重复注册抛 ValueError）
execute(): 统一异常捕获返回错误文本（registry.py:37-39）
请求级创建：create_registry() 在 chat_handler 中每次请求新建

**A3-c. 工具全集与 Worker 隔离** — tools/__init__.py:49-60, agents/__init__.py:12-28
8 个工具：ProductSearch / ProductDetail / OrderQuery / OrderReturn / LogisticsTrack / KBSearch / MembershipQuery / Memory
静态工具列表隔离（ADR-006 第96-98行，拒绝运行时权限检查）
kb_search + memory_tool 所有 Worker 共享

**A3-d. 各工具实现**
tools/product.py: ProductSearchTool / ProductDetailTool
tools/order.py: OrderQueryTool / OrderReturnTool（原子 UPDATE + status 校验）
tools/logistics.py: LogisticsTrackTool（order_no/tracking_no 双入口）
tools/kb_search.py: KBSearchTool，直接调 KBRAG.retrieve_raw
tools/membership.py: MembershipQueryTool(user_id)
tools/memory.py: MemoryTool（save_message / recall / get_user_profile 三个接口）

---

## Layer B: 三层记忆系统（Memory Layer）

> 项目的"记忆"，L1 Redis 短期 / L2 State 工作区 / L3 ChromaDB+BM25。源文件：infra/memory.py, agent/state.py, memory/

### B1 L1/L2 短期与工作记忆

**B1-a. L1 ShortTermMemory** — infra/memory.py:17-221
Redis/fakeredis FIFO 存储 session:{thread_id}:messages
msg_id 三段格式：{session_id}_{turn}_{hex[:6]}
20 轮上限 + ltrim 裁剪
get_message(msg_id) 原文回跳 + add_tag/get_tag 标签系统
Redis 不可用时自动降级 fakeredis（infra/memory.py:41-44）

**B1-b. L2 WorkingMemory State** — agent/state.py:101-173
四区块：intent / entities / execution / reasoning_trail / injected_context / _node_timing
_merge_working_memory reducer: reasoning_trail extend / 其余 update / _node_timing 累加
生命周期：session 创建 -> 结束丢弃（LangGraph Checkpoint 自动备份）

**B1-c. L1 Token 预算与历史压缩** — api/routes/chat.py:29-114
Token 预算分配：system 1500 / tools 500 / summary 1000 / recent 3000 / output 2000
_compress_history(): 超 BUDGET_HISTORY=4000 时 LLM 压缩早期消息为 JSON 对话状态
asyncio.Lock 同 thread_id 串行化（_LOCK_ACQUIRE_TIMEOUT=60s, _CHAT_TIMEOUT=120s）

### B2 L3 蒸馏与长期检索

**B2-a. SessionDistiller 蒸馏管道** — memory/distiller.py:31-281
distill_one_turn(): user_msg+assistant_msg -> LLM 提取 -> ChromaDB+BM25 双写
提取类型：facts / preferences / questions / summary / profile
fire-and-forget 异步（graph.py:461-470）+ 画像合并 SQLite User 表（distiller.py:193-231）

**B2-b. BM25 倒排索引（SQLite FTS5）** — memory/bm25_index.py:39-199
memory_fts 虚拟表：doc_id / content / source_msg_id / thread_id / type / timestamp / user_id
检索：FTS5 MATCH 优先 -> LIKE 子串降级（中文 CJK）
user_id 过滤 + WAL 模式

**B2-c. HybridRetriever Dense+BM25 融合** — memory/hybrid_retriever.py:43-231
双路检索 + RRF 融合：score = 1/(k+rank_dense)*w_dense + 1/(k+rank_bm25)*w_bm25
默认 k=60, w_dense=0.5, w_bm25=0.5
MemoryHit TypedDict + 原文回跳 source_msg_id -> L1 get_message()

**B2-d. MemoryTool Agent 内嵌** — tools/memory.py, agent/graph.py:393-470
三个接口：save_message / recall / get_user_profile
_save_conversation(): await 等待写入 L1
_trigger_distillation(): fire-and-forget 蒸馏到 L3
架构历史：AgentMemoryPlugin -> MemoryTool 内嵌（Task 4.6.5）

---

## Layer C: RAG 知识管线（RAG Pipeline）

> 项目的"知识"，五段式混合检索 RAG。源文件：rag/kb_rag.py, parser/, chunker.py, retriever.py

### C1 文档解析与分块

**C1-a. MarkItDown 统一转换器** — rag/parser/converter.py, rag/parser/base.py
Microsoft MarkItDown 统一处理 PDF/DOCX/MD/HTML/PPTX
替换三套独立 Parser（PyMuPDF + python-docx + markdown）
输出 ParseResult(content / images / metadata)

**C1-b. 标题感知 Chunker** — rag/chunker.py:48-315
heading_path 追踪 [退换货政策, 时效要求, 7天无理由]
代码块 fence tracking 防误判 + VLM 描述注入
无标题文档兜底段落分割 + max_chunk_size=1000, overlap=200 按句分割

**C1-c. VLMDescriber** — rag/vlm_describer.py
Qwen-VL API 图片描述，API key 缺失时 graceful skip（保留原生标记）
同一 sha256 图片去重缓存

### C2 混合检索

**C2-a. EmbeddingService** — rag/embedding.py
OpenAI 兼容 Embedding API（默认 BAAI/bge-large-zh-v1.5）
API key 缺失时返回空列表（禁用向量检索）

**C2-b. VectorStore ChromaDB** — rag/vector_store.py:24-231
PersistentClient + documents Collection
add_documents(): 幂等（先删旧 chunks），threading.Lock 并发保护
query(): L2 distance -> score = 1/(1+distance)
EmbeddingService 禁用时返回 0/[]（vector_store.py:82-87）

**C2-c. Retriever 四段流水线** — rag/retriever.py:21-322
向量(top_k*2) -> BM25(jieba, top_k*3) -> RRF 融合(k=60) -> Reranker(bge-reranker-v2-m3)
BM25 lazy 重建（add_chunks 标记脏）
Reranker: POST {base_url}/rerank, 30s 超时
各阶段 graceful skip

**C2-d. KBRAG 管线装配** — rag/kb_rag.py:27-321
from_config(): converter/chunker/vector_store/graph_store/extractor/retriever
ingest_document(): parsing -> chunking -> embedding+extract(并行) -> graph -> cache
retrieve_raw(结构化) / retrieve(格式化+关联实体)
降级链：hybrid -> vector -> empty

### C3 知识图谱增强

**C3-a. EntityExtractor** — rag/extractor.py:67-232
5 实体固定 schema: Product/Category/Policy/Brand/Action
4 关系固定 schema: BELONGS_TO/HAS_POLICY/RELATED_TO/REQUIRES
分批(_BATCH_SIZE=5) + 类型校验 + 全局去重
from_config(): API key 缺失时返回 disabled 实例

**C3-b. GraphStore Neo4j** — rag/graph_store.py
upsert_entity / upsert_relation / query_entities / query_related
from_config(): URI 为空时返回 None（KBRAG 跳过图谱）
检索时沿关系扩展（kb_rag.py:286-319）

---

## Layer D: 基础设施（Infrastructure Layer）

> 项目的"骨架"。源文件：infra/llm.py, infra/prompt_manager.py, infra/trace.py, config.py, api/deps.py

### D1 LLM 抽象层

**D1-a. LLMClient ABC + OpenAIClient** — infra/llm.py:58-233
ABCMeta: chat / chat_stream / chat_with_tools
Message(frozen) / ToolCall / LLMResponse 数据类
OpenAIClient: 兼容任意 OpenAI 协议服务

**D1-b. Provider 注册表** — infra/llm.py:238-263
_CLIENT_REGISTRY + register_client + create_llm_client(config)
当前仅注册 openai=OpenAIClient

**D1-c. PromptManager** — infra/prompt_manager.py:8-62
load(name) 加载 prompts/{name}.md
目录: router/product/order/policy/distill/evaluator/extract_system/summarize/synthesize/vlm/general

### D2 可观测性系统

**D2-a. TraceStep/AgentTrace** — infra/trace.py:13-111
TraceStep: node_name/node_type/input/output/tool_calls/rag_results/latency_ms/token_count/error/timestamp
AgentTrace: total_latency_ms / total_tokens / agent_type

**D2-b. TraceCollector + 推理轨迹** — infra/trace.py:116-154, agent/graph.py:313-391
_build_reasoning_trail(): 从 SupervisorState 提取 routing/execution/tool_call/synthesis 四类步骤
耗时来源：_node_timing（各 Node 自主写入 working_memory）
TraceStore 内存 dict（重启丢失）

**D2-c. Metrics/Trace API/Live Dissect** — api/routes/{trace,metrics}.py, ui/Home.py
Trace: GET /api/trace/{trace_id}
Metrics: GET /api/metrics（调用次数/平均耗时/Tokens）
Live Dissect: 展开/着色/耗时标识/错误标记

### D3 配置与依赖注入

**D3-a. Config 数据类** — config.py:13-89
7 组外部服务配置，全部字段带默认值
load_config(): os.getenv() 读取

**D3-b. FastAPI Depends** — api/deps.py:20-87
get_db()(AsyncSession) / get_llm_client / get_graph / get_kbrag / get_memory_tool / get_distiller

---

## Layer E: 数据与业务（Data & Business Layer）

> 项目的"血肉"。源文件：data/models.py, database.py, repository.py, seed.py

### E1 数据模型与 ORM

**E1-a. SQLAlchemy 5 模型** — data/models.py:9-75
Product(15字段, brand/rating/stock) / Order(order_no 唯一, status 状态机) / User(level/phone/preferences JSON) / Logistic(events JSON) / Category
DeclarativeBase + Mapped 类型注解

**E1-b. async session** — data/database.py
create_async_engine("sqlite+aiosqlite:///data/ecoagent.db?mode=wal")
WAL 模式支持读写并发

### E2 Repository 模式

**E2-a. ProductRepository** — data/repository.py:13-79
search(): keyword/category/price/brand/sort_by/limit
keyword 去空格处理 func.replace（应对"华为Mate" vs "华为 Mate"）

**E2-b. 其余 Repository** — data/repository.py:82-169
OrderRepository: get_by_order_no/get_by_user_id/get_with_logistics(联合查询)
UserRepository: update_preferences(JSON)/get_by_level/get_by_phone
LogisticRepository: get_by_order_id/get_tracking

### E3 Seed 数据 — data/seed.py:19-78
5 分类 / 15 商品 / 5 用户 / 10 订单 / 9 物流
订单状态全覆盖: delivered/shipped/pending/returned/refunding
用户等级: platinum->regular
python -m ecoagent.seed CLI 入口，幂等（truncate+rewrite+CSV导出）

---

## Layer F: API 与展示（API & UI Layer）

> 项目的"面孔"。源文件：api/main.py, routes/chat.py, routes/kb.py, ui/

### F1 FastAPI 后端

**F1-a. 应用生命周期** — api/main.py:27-203
lifespan 启动: init_db -> LLMClient -> Graph -> KBRAG -> MemoryTool -> SessionDistiller
各阶段异常保护不阻塞整体

**F1-b. Chat 路由** — api/routes/chat.py:117-248
POST /api/chat: L1 历史 -> 压缩 -> init_state -> graph.ainvoke(120s) -> trace
asyncio.Lock 同 thread_id 串行化
GET /api/chat/history/{thread_id}: checkpoint 优先 -> trace_store 回退

**F1-c. KB 路由** — api/routes/kb.py:23-357
POST /api/kb/upload: SHA-256 内容去重 + 后台 async ingest
GET /api/kb/documents: 向量索引+文件系统交叉关联
GET /api/kb/search: 搜索测试区
DELETE /api/kb/documents/{filename}: 删文件+删向量+清 BM25 缓存
GET /api/kb/diagnose: 全组件诊断(embedding/extractor/graph_store/retriever)
安全：路径穿越防护 + 扩展名白名单(.md/.pdf/.docx/.txt) + 10MB 上限

### F2 Streamlit UI — ui/Home.py, ui/pages/03_Knowledge_Base.py, ui/api_client.py
Chat + Live Dissect: 消息气泡 + 推理面板展开/着色/耗时/错误标记
KB 管理: 上传/列表/删除/搜索/入库状态可视化

---

## Layer G: 工程化（Engineering Layer）

> 项目的"质量保证"。源文件：tests/（53个）, pyproject.toml, conftest.py

### G1 测试策略

**G1-a. 测试分层（53 文件 / 709 用例）**
单元: test_llm/memory/trace/chunker/embedding
集成: test_repository/vector_store/kb_rag
API: test_api_chat/kb/metrics
图: test_supervisor_graph/routing/state

**G1-b. Mock 策略** — tests/conftest.py
LLM: unittest.mock/MonkeyPatch 预设 LLMResponse
ChromaDB: tmp_path 独立目录 per test
Redis: fakeredis 自动降级
Neo4j: 跳过(uri="")
FastAPI: httpx.AsyncClient + TestClient

### G2 代码质量 — pyproject.toml
Ruff line-length=100
覆盖率：核心>=80%, RAG>=60%
uv run ruff check / ruff format

---

## 关键路径

| 路径 | 作用 |
|------|------|
| LEARNING_PROGRESS.md | 学习进度持久化 |
| docs/specs/spec-00-master.md | 主 Spec |
| docs/decisions/ADR-*.md | 6 份架构决策记录 |
| ecoagent/config.py | 全局配置加载 |
| ecoagent/agent/ | Agent 层 7 文件 |
| ecoagent/agent/agents/ | Worker 4 文件 |
| ecoagent/tools/ | Tool 系统 10 文件 |
| ecoagent/infra/ | 基础设施 5 文件 |
| ecoagent/memory/ | 记忆层 3 文件 |
| ecoagent/rag/ | RAG 管线 11 文件 |
| ecoagent/data/ | 数据层 5 文件 |
| ecoagent/api/ | API 7 文件 |
| ui/ | Streamlit UI |
| tests/ | 53 测试文件 |
