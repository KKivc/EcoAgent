# EcoAgent Master Spec

> 整合版。涵盖全部 9 份 sub-spec (S00-S08)，标记已有代码实现状态。
> 最后更新: 2026-07-24

---

## 1. 项目概述

**一句话定位:** 一个**电商客服 Multi-Agent 系统**（简历 Demo 项目）——Agent 是核心，RAG 是 Agent 的一个工具能力。

**面试官 5 分钟内看到的:**
1. **Live Dissect** — 架构图动态高亮 + 多步推理
2. **Agent 对话** — 复杂问题多步推理/调工具/查 RAG
3. **Inline Trace（Live Dissect）** — 每条回复下方展开推理步骤
4. **Metrics Dashboard** — 基础统计指标（调用次数 / 平均耗时 / Tokens）

**数据来源:** Mock seed 数据（SQLite），不接真实电商 API

---

## 2. Tech Stack

| 层级 | 选型 | 版本 | 说明 |
|---|---|---|---|
| 语言 | Python | ≥ 3.10 | |
| 包管理 | uv | latest | |
| Agent 框架 | LangGraph (ReAct Agent) | ≥ 0.4 | 当前为单 Agent 模式，后期升级 Supervisor |
| 向量存储 | ChromaDB | ≥ 0.6 | |
| 文档解析 | **MarkItDown** (Microsoft) + PyMuPDF | latest | **替换** 原三套独立 Parser |
| 图表处理 | Qwen-VL (API) | — | 后续可选 |
| 知识图谱 | **Neo4j** 5.x | — | **新增** 实体关系存储 |
| BM25 稀疏检索 | rank-bm25 | latest | **新增** |
| LLM 接口 | OpenAI 兼容 (base_url + api_key + model) | — | |
| 缓存 | Redis / fakeredis | stable | fakeredis demo 级兜底 |
| 代码质量 | ruff | latest | line-length=100 |
| 测试 | pytest + pytest-cov | latest | |
| 评估 | LLM-as-Judge | — | ➡️ 【已迁移至 AgentEval 项目】 |
| Web UI | Streamlit + FastAPI (后端) | latest | |
| 异步 | anyio | — | |
| 数据 ORM | SQLAlchemy + aiosqlite | latest | |
| 图数据库 | Neo4j (Docker) | 5.x | **新增** |

---

## 3. Commands

```bash
cd E:\EcoAgent

uv sync                              # 安装所有依赖
uv run pytest                        # 跑测试
uv run pytest -x -v                  # 第一个失败停止 + 详细
uv run pytest --cov=ecoagent         # 带覆盖率
uv run ruff check .                  # lint
uv run ruff format .                 # 格式化
uv run python -m ecoagent.seed       # 生成 Mock 数据
uv run uvicorn ecoagent.api.main:app # 启动 FastAPI 后端
uv run streamlit run ui/Home.py      # 启动前端（需后端）

docker compose up -d                 # 启动 Neo4j + Redis（新增）
```

---

## 4. 代码实现状态总览

### ✅ 已完成模块

| 模块 | 文件 | 说明 |
|---|---|---|
| **项目骨架** | pyproject.toml / .gitignore / .env.example | |
| **配置加载** | ecoagent/config.py | `load_config()` → Config dataclass |
| **数据模型** | ecoagent/data/models.py | Product / Order / User / Logistic / Category |
| **数据库** | ecoagent/data/database.py | async engine + session factory |
| **数据仓库** | ecoagent/data/repository.py | ProductRepository / OrderRepository / UserRepository / LogisticRepository |
| **种子数据** | ecoagent/data/seed.py + ecoagent/seed.py | CLI 入口 + fallback 数据 |
| **LLM 抽象层** | ecoagent/infra/llm.py | Async LLMClient + OpenAIClient + chat/chat_stream/chat_with_tools |
| **Trace 系统** | ecoagent/infra/trace.py | TraceStep / AgentTrace / TraceCollector |
| **MemoryManager** | ecoagent/infra/memory.py | ShortTermMemory (Redis/fakeredis) + LongTermMemory (ChromaDB) — L1+L3 底层存储 |
| **MemoryPlugin → MemoryTool** | ~~ecoagent/agent/memory_integration.py~~（4.6.5 已删除） → ecoagent/tools/memory.py | 中间件式已重构为 Agent 内嵌 MemoryTool + WorkingMemory State |
| **Prompt Manager** | ecoagent/infra/prompt_manager.py | load(name) 加载 prompts/*.md |
| **Agent 引擎** | ecoagent/agent/__init__.py | **Supervisor-Worker 多 Agent 架构** — Supervisor 路由 (product/order/policy/mixed/general) → ProductAgent/OrderAgent/PolicyAgent → Synthesize |
| **Tool 接口** | ecoagent/tools/base.py | BaseTool / ToolSpec |
| **Tool Registry** | ecoagent/tools/registry.py | 注册/获取/执行 |
| **Product Tool** | ecoagent/tools/product.py | ProductSearchTool / ProductDetailTool |
| **Order Tool** | ecoagent/tools/order.py | OrderQueryTool / OrderReturnTool |
| **Logistics Tool** | ecoagent/tools/logistics.py | LogisticsTrackTool |
| **KB Search Tool** | ecoagent/tools/kb_search.py | KBSearchTool |
| **Membership Tool** | ecoagent/tools/membership.py | MembershipQueryTool |
| **Memory Tool** | ecoagent/tools/memory.py | MemoryTool — save_message/recall/get_user_profile |
| **Tools 入口** | ecoagent/tools/__init__.py | 含 `create_registry` + functional tools + `TOOL_DEFINITIONS` |
| **Parser 接口** | ecoagent/rag/parser/base.py | BaseParser / ParseResult |
| **Parser 实现** | ecoagent/rag/parser/converter.py + base.py + _table_utils.py | **MarkItDown 统一转换器**（替换三套旧 Parser） |
| **Chunker** | ecoagent/rag/chunker.py | 标题结构感知的 Chunker（heading_path + VLM 描述注入） |
| **EmbeddingService** | ecoagent/rag/embedding.py | OpenAI 兼容的文本嵌入服务 |
| **VectorStore** | ecoagent/rag/vector_store.py | ChromaDB 向量存储（add/query/delete/list） |
| **KBRAG 管线** | ecoagent/rag/kb_rag.py | Plan-01 纯向量 ✅ / **Plan-02 图谱增强 ✅** |
| **VLMDescriber** | ecoagent/rag/vlm_describer.py | Qwen-VL 图片描述（API key 缺失时 graceful skip） |
| **GraphStore** | ecoagent/rag/graph_store.py | Neo4j 实体关系存储（Plan-02 ✅） |
| **EntityExtractor** | ecoagent/rag/extractor.py | LLM 实体/关系提取，5 实体 × 4 关系固定 schema（Plan-02 ✅） |
| **Retriever** | ecoagent/rag/retriever.py | BM25(jieba) + 向量 + RRF + Reranker 混合检索（Plan-02 ✅） |
| **Supervisor 升级** | ecoagent/agent/state.py + graph.py + supervisor.py + agents/ | **多 Agent 编排** — LLM 路由 + Worker Dispatch + 合成 (Task 3.1-3.4 ✅) |
| **Worker Agents** | ecoagent/agent/agents/{product,order,policy}.py | 三个领域 Agent, 独立 ReAct 循环 + 限定 tool 范围 (Task 3.3 ✅) |
| **Agent Checkpoint** | ecoagent/agent/checkpoint.py | LangGraph MemorySaver + thread_id 恢复 (Task 3.5 ✅) |
| **FastAPI 后端** | ecoagent/api/ | main.py + schemas.py + deps.py + routes/ (chat/trace/metrics/kb) |
| **L1 会话快存增强** | ecoagent/infra/memory.py | msg_id 索引 + tag 系统 (Task 4.6.1 ✅) |
| **L2 WorkingMemory** | ecoagent/agent/state.py + graph.py | WorkingMemory 嵌入 LangGraph State (Task 4.6.2 ✅) |
| **L3 蒸馏管道** | ecoagent/memory/distiller.py + bm25_index.py | LLM 提取 → ChromaDB + SQLite FTS5 (Task 4.6.3 ✅) |
| **L3 HybridRetriever** | ecoagent/memory/hybrid_retriever.py | Dense+BM25 RRF 融合 + 原文回跳 (Task 4.6.4 ✅) |
| **Agent 内嵌** | ecoagent/tools/memory.py + graph.py | MemoryTool 替代 AgentMemoryPlugin (Task 4.6.5 ✅) |
| **Chat UI** | ui/Home.py + Live Dissect | Streamlit 对话页面 — 消息气泡 + Live Dissect 推理展示 (Task 4.7 ✅) |
| **KB UI** | ui/pages/03_Knowledge_Base.py | Streamlit 知识库管理 — 上传/列表/删除/搜索 (Task 4.9 ✅) |
| **全部测试** | tests/*.py | 53 个测试文件全部通过 |

### ⬜ 未实现模块（按优先级）

| 模块 | 文件/说明 | 前置 | Task |
|---|---|---|---|
| **Trace Dashboard** | ~~ui/pages/01_Trace_Dashboard.py~~ | 已取消，inline Live Dissect 替代 | ❌ 4.8 |
| **全量回归** | 全部测试通过 | 全部前置 | 4.10 ✅ |

---

## 三层记忆架构（Plan-05）

### 概览

```
                          ┌─────────────────────────────────────┐
                          │          LangGraph Agent             │
                          │  ┌───────────────────────────────┐  │
                          │  │  L2 WorkingMemory (State)     │  │
                          │  │  ┌─────────┐ ┌────────────┐  │  │
                          │  │  │ intent  │ │ entities   │  │  │
                          │  │  ├─────────┤ ├────────────┤  │  │
                          │  │  │execution│ │reasoning   │  │  │
                          │  │  │         │ │_trail      │  │  │
                          │  │  └─────────┘ └────────────┘  │  │
                          │  └───────────────────────────────┘  │
                          │                                     │
                          │  Memory Tool (L1+L3 读取接口)      │
                          └──────────┬──────────────────────────┘
                                     │
              ┌──────────────────────┼──────────────────────┐
              │                      │                      │
              ▼                      ▼                      ▼
     ┌────────────────┐  ┌──────────────────┐  ┌──────────────────────┐
     │ L1 Redis       │  │ L3 ChromaDB      │  │ L3 SQLite FTS5      │
     │ 会话原文快存    │  │ 蒸馏知识向量     │  │ BM25 倒排索引       │
     │                │  │ (dense)          │  │                      │
     │ msg_id→content │  │ fact/summary/    │  │ doc_id→content      │
     │ msg_id→chunk   │  │ preference       │  │ source_msg_id       │
     │ FIFO 20 轮     │  │ (vector)         │  │ (token)             │
     └────────────────┘  └──────────────────┘  └──────────────────────┘
                              │                        │
                              └────── RRF 融合 ────────┘
                                          │
                                    MemoryHit
                                   (含 source_msg_id)
                                          │
                                    L1 get_message(msg_id)
                                          │
                                    ◀── 原文回跳 ──▶
```

### L1 — Redis 会话原文快存

| 角色 | 实现 | 数据 |
|---|---|---|
| 存储引擎 | Redis (list) | `session:{thread_id}:messages` |
| FIFO 上限 | 20 轮 | `ltrim` 保持最近 20 条 |
| 消息结构 | hash | `{msg_id, role, content, timestamp}` |
| 索引 | Redis hash | `msg_id → content` 正向查找 |
| 标签 | Redis hash | `session:{thread_id}:tags` → `msg_id → chunk_id` 反向索引 |
| 生命周期 | TTL 过期 | 几小时~几天（可配置） |

### L2 — LangGraph State 工作区

| 区块 | 数据结构 | 写入者 | 读取者 |
|---|---|---|---|
| `intent` | `{label, query, confidence, resolved_at}` | routing node | synthesize, 下轮 routing |
| `entities` | `dict[str, {value, category, source, confidence}]` | routing, entity_extractor | worker, tool |
| `execution` | `{phase, current_worker, errors, progress}` | 各 node | should_continue, synthesize |
| `reasoning_trail` | `list[{type, desc, input, output, latency}]` | 各 node | Trace API, Live Dissect |

生命周期：session 开始创建 → session 结束丢弃。不落盘，LangGraph Checkpoint 自动备份。

### L3 — 蒸馏长期记忆

| 组件 | 检索方式 | 数据源 | 写入者 |
|---|---|---|---|
| ChromaDB | 向量 (dense) | LLM 蒸馏摘要/事实/偏好（带 confidence 评分） | `SessionDistiller` |
| SQLite FTS5 | BM25 (稀疏) | 同上 | `BM25Index` |
| HybridRetriever | RRF 融合 | 双路 → 排序 | 只读 |

**蒸馏流程：**
```
L1 原始对话
  → 按 turn 切块
  → LLM 提取 {facts(带confidence), preferences(带confidence), summary, questions, profile}
  → Pydantic schema 校验类型 + 自动修正常见格式偏差
     - facts/preferences: `[{"text", "confidence"}]`，兼容旧版纯字符串
     - questions: 必须是字符串列表
     - 类型不匹配时降级为空，不崩溃
  → LLM 返回格式错误时自动重试 1 次（temperature=0.3→0.0）
  → JSON 代码块 fallback 提取
  → ChromaDB.add(documents=[], metadatas=[{type, confidence, source_msg_id, thread_id}])
  → BM25Index.add(documents=[])
```

**检索流程：**
```
用户 query
  → ChromaDB.query(query_texts=[query])  →  dense 结果集
  → BM25Index.search(query)              →  BM25 结果集
  → RRF(rank_dense, rank_bm25)           →  融合排序
  → 返回 MemoryHit[] → 携带 source_msg_id
  → L1.get_message(source_msg_id)       →  原文回跳
```

### 迁移路径

```
当前 (Plan-04, Task 4.6):
  API → Graph.invoke(Agent 内嵌 Memory Tool + WorkingMemory)

Step 1 (4.6.1 ✅):
  L1 增强 msg_id

Step 2 (4.6.2 ✅):
  L2 WorkingMemory 嵌入 State

Step 3 (4.6.3-4.6.4 ✅):
  L3 蒸馏管道 + Hybrid Retriever

最终 (4.6.5 ✅):
  AgentMemoryPlugin 删除, MemoryTool 内嵌
  API → Graph.invoke(Agent 内嵌 Memory Tool + WorkingMemory)
```

---

## 5. 架构总览

```
┌──────────────────────────────────────────────────────────────────┐
│  Streamlit UI Layer                                              │
│  ┌──────────┐ ┌─────────────┐ ┌───────────────┐                │
│  │ Chat     │ │ Trace       │ │ Metrics       │                │
│  │ +Live    │ │ Dashboard   │ │ Dashboard     │                │
│  │ Dissect  │ │             │ │ (统计指标)     │                │
│  └────┬─────┘ └─────────────┘ └───────────────┘                │
│  ┌─────────────┐                                                │
│  │ Knowledge   │                                                │
│  │ Base        │                                                │
│  └─────────────┘                                                │
└──────────────────┬──────────────────────────────────────────────┘
                   │ HTTP (REST)
┌──────────────────▼──────────────────────────────────────────────┐
│  FastAPI Backend                                                 │
│  POST /api/agent/chat  ← Agent 对话                              │
│  GET  /api/trace/{id}  ← Trace 详情                              │
│  GET  /api/metrics   ← 基础统计                                    │
│  POST /api/kb/upload   ← 文档上传                                │

└──────────────────┬──────────────────────────────────────────────┘
                   │
┌──────────────────▼──────────────────────────────────────────────┐
│  LangGraph Agent Layer                                           │
│                                                                  │
│  ┌─────────────────────────────────────────────┐                │
│  │          Supervisor Agent                    │  ✅ Plan-03 ✅  │
│  │  (循环: 理解→决策→分配 Worker→检查→继续)     │                │
│  │                                              │                │
│  │  call_product / call_order / call_policy /    │                │
│  │  call_kb / call_tool / update_memory /        │                │
│  │  task_done                                    │                │
│  └──────────────────┬──────────────────────────┘                │
│                     │                                           │
│  ┌──────────────────▼──────────────────────────┐                │
│  │  Worker Agents (通过 Agent Registry 调用)     │  ✅ Plan-03 ✅  │
│  │  ProductAgent / OrderAgent / PolicyAgent     │                │
│  └──────────────────┬──────────────────────────┘                │
│                     │                                           │
│  ┌──────────────────▼──────────────────────────┐                │
│  │  LangGraph Checkpoint (SQLite)               │  ✅ Task 3.5   │
│  │  → 每次 state 变更自动保存                   │                │
│  │  → thread_id 绑定多轮对话                     │                │
│  └─────────────────────────────────────────────┘                │
│                                                                  │
│  ┌──────────────────┐  ┌──────────────────┐  ╔══════════════╗  │
│  │ 当前: 单 Agent   │  │ 向 Supervisor    │  ║ 已有代码 ✅ ║  │
│  │ call_llm→tools  │  │ 模式演进          │  ║ 待迁移/增强 ║  │
│  └──────────────────┘  └──────────────────┘  ╚══════════════╝  │
└──────────────────┬──────────────────────────────────────────────┘
                   │
┌──────────────────▼──────────────────────────────────────────────┐
│  Self-Implemented Layer                                         │
│  ┌──────────────┐  ┌─────────────┐  ┌──────────────────┐       │
│  │Tool Registry │  │Agent Trace  │  │ Memory Manager   │       │
│  │✅ Product    │  │✅ Steps     │  │✅ ShortTerm      │       │
│  │✅ Order      │  │✅ Collector  │  │✅ LongTerm       │       │
│  │✅ Logistics  │  │             │  │ → ChromaDB 统一  │       │
│  │✅ KB Search  │  │             │  │   向量库         │       │
│  │✅ Membership │  │             │  └──────────────────┘       │
│  └──────────────┘  └─────────────┘                             │
│  ┌──────────────┐  ┌──────────────────────────────────────┐    │
│  │PromptManager │  │  RAG Pipeline (Plan-01 ✅)             │    │
│  │✅ router.md  │  │  ✅ MarkItDown │ ✅ Chunker            │    │
│  │✅ product.md │  │  ✅ Embedding  │ ✅ VectorStore        │    │
│  │✅ order.md   │  │  ✅ KBRAG      │ ✅ Retriever          │    │
│  │✅ policy.md  │  │  ✅ GraphStore                         │    │
│  │✅ eval.md    │  └──────────────────────────────────────┘    │
│  └──────────────┘                                              │
│                                                                  │
└──────────────────┬──────────────────────────────────────────────┘
                   │
┌──────────────────▼──────────────────────────────────────────────┐
│  Data Layer                                                      │
│  ┌──────────────┐  ┌──────────────────────┐  ┌──────────────┐  │
│  │ SQLite ✅    │  │ ChromaDB ✅          │  │ Neo4j ✅     │  │
│  │ products     │  │ user_profiles        │  │ Products     │  │
│  │ orders       │  │ user_facts           │  │ Categories   │  │
│  │ users        │  │ kb_documents         │  │ Policies     │  │
│  │ logistics    │  │ (KBRAG ✅ 已集成)  │  │ (需 Docker)  │  │
│  │ categories   │  └──────────────────────┘  └──────────────┘  │
│  └──────────────┘                                               │
└─────────────────────────────────────────────────────────────────┘
```

---

## 6. 当前 Agent 实现详情（已有代码）

当前 `ecoagent/agent/__init__.py` 是**单 Agent ReAct 模式**，使用 LangGraph：

```
AgentState:
  messages: list[BaseMessage]  # LangChain Human + AI + Tool 消息
  times: int                    # 循环次数

Graph:
  call_llm → should_continue?
    ↓ "continue" → execute_tools → call_llm
    ↓ "end" → END

CustomerServiceAgent:
  chat(user_input) → str       # 高层接口，维护消息历史
  call_llm(state) → dict       # 调 LLM + 解析 tool_calls
  execute_tools(state) → dict  # 执行函数工具
  should_continue(state)       # 条件路由
```

### 当前 Tool 函数（6 个，在 tools/__init__.py 中）

```python
search_products(session, keyword, price_min, price_max) → list[Product]
get_product_detail(session, product_id) → Product | None
get_order_status(session, order_no) → Order | None
get_user_orders(session, user_id) → list[Order]
cancel_order(session, order_no) → tuple[bool, str]
get_user_membership(session, user_id) → dict
```

### ✅ 已有测试（31 个测试文件，709 用例全部通过）

| 测试文件 | 覆盖内容 |
|---|---|
| test_config.py | 配置加载/默认值 |
| test_models.py | 数据模型字段 |
| test_repository.py | CRUD 操作 |
| test_seed.py | Mock 数据生成 |
| test_llm.py | LLM 三层抽象 |
| test_trace.py | TraceStep/AgentTrace |
| test_memory.py | ShortTerm + LongTerm (L1+L3) |
| test_prompt_manager.py | Prompt 加载 |
| test_agent.py | Agent 图 + 工具执行（50+ 用例） |
| test_registry.py | 工具注册/发现 |
| test_tools.py | 工具 OpenAI schema |
| test_tools_product.py | Product 工具 |
| test_tools_order.py | Order 工具 |
| test_tools_logistics.py | Logistics 工具 |
| test_tools_membership.py | Membership 工具 |
| test_tools_kb_search.py | KB 工具 |
| test_parser_markdown.py | MD Parser |
| test_parser_pdf.py | PDF Parser |
| test_parser_docx.py | DOCX Parser |
| test_base.py | BaseTool 测试 |
| test_repository.py | Repository CRUD |

---

## 7. Code Style

```python
"""ecoagent/tools/base.py — Tool 抽象基类"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ToolSpec:
    name: str
    description: str
    args_schema: dict


class BaseTool(ABC):
    @property
    @abstractmethod
    def spec(self) -> ToolSpec: ...

    @abstractmethod
    def execute(self, **kwargs) -> str: ...
```

**Conventions:**
- 文件/函数/变量 → `snake_case`
- 类 → `PascalCase`
- 常量 → `UPPER_SNAKE_CASE`
- 私有 → `_leading_underscore`
- 公开函数写类型注解
- ABC 接口 + 具体实现 + 工厂/注册模式
- 配置用 `@dataclass`
- 模块级 + 公共方法写 docstring
- Protocol 优于继承（不强制时）
- Dataclass 优于 dict

---

## 8. Testing Strategy

| 维度 | 规则 |
|---|---|
| 框架 | pytest + pytest-cov |
| 位置 | tests/ 镜像 ecoagent/ 结构 |
| 覆盖率 | 核心逻辑 ≥ 80%；RAG ≥ 60% |
| 等级 | 单元测试（mock）为主，集成测试为辅 |
| Mock | LLM API / ChromaDB(tmppath) / Neo4j / Redis(fakeredis) |

**Mock 策略:**
- LLM API → unittest.mock 或 MonkeyPatch
- ChromaDB → tmp_path, 每个测试独立目录
- Neo4j → docker compose 或 mock (不可达时 graceful skip)
- Redis → fakeredis
- FastAPI → httpx.AsyncClient + TestClient

---

## 9. 目录结构（最终）

```
E:\EcoAgent\
├── pyproject.toml
├── docker-compose.yml          # ✅ Neo4j + Redis（Plan-02）
├── README.md                    # ⬜ Task 4.10
├── .gitignore
├── .env.example
│
├── ecoagent/
│   ├── __init__.py              # ✅
│   ├── config.py                # ✅
│   ├── seed.py                  # ✅
│   │
│   ├── agent/
│   │   ├── __init__.py          # ✅ Supervisor + 旧版 Agent（向后兼容）
│   │   ├── graph.py             # ✅ Supervisor Graph 构建（含 Memory Tool 注入）
│   │   ├── state.py             # ✅ SupervisorState + WorkingMemory
│   │   ├── supervisor.py        # ✅ LLM 路由 Node
│   │   ├── legacy.py            # ✅ CustomerServiceAgent（向后兼容）
│   │   ├── checkpoint.py        # ✅ LangGraph MemorySaver
│   │   └── agents/
│   │       ├── __init__.py      # ✅ Agent Registry + WORKER_TOOLS
│   │       ├── base.py          # ✅ BaseWorkerAgent
│   │       ├── product.py       # ✅ ProductAgent
│   │       ├── order.py         # ✅ OrderAgent
│   │       └── policy.py        # ✅ PolicyAgent
│   │
│   ├── api/
│   │   ├── __init__.py          # ✅
│   │   ├── main.py              # ✅ FastAPI 入口
│   │   ├── deps.py              # ✅ 依赖注入
│   │   ├── schemas.py           # ✅ Pydantic 模型
│   │   └── routes/
│   │       ├── __init__.py      # ✅ 路由聚合
│   │       ├── chat.py          # ✅ 对话 API
│   │       ├── trace.py         # ✅ Trace API
│   │       ├── metrics.py       # ✅ 基础统计 API
│   │       └── kb.py            # ✅ 知识库 API
│   │
│   ├── memory/
│   │   ├── __init__.py          # ✅
│   │   ├── distiller.py         # ✅ SessionDistiller (Task 4.6.3)
│   │   ├── bm25_index.py        # ✅ BM25Index (Task 4.6.3)
│   │   └── hybrid_retriever.py  # ✅ HybridRetriever (Task 4.6.4)
│   │
│   ├── tools/                   # ✅ 全部完成
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── registry.py
│   │   ├── memory.py            # ✅ MemoryTool (Task 4.6.5)
│   │   ├── product.py
│   │   ├── order.py
│   │   ├── logistics.py
│   │   ├── kb_search.py
│   │   └── membership.py
│   │
│   ├── rag/
│   │   ├── __init__.py
│   │   ├── parser/
│   │   │   ├── __init__.py      # ✅ 工厂（统一返回 DocumentConverter）
│   │   │   ├── base.py          # ✅ BaseParser / ParseResult
│   │   │   ├── converter.py     # ✅ MarkItDown 统一转换器
│   │   │   └── _table_utils.py  # ✅ 表格提取工具（复用）
│   │   ├── chunker.py           # ✅ Plan-01
│   │   ├── embedding.py         # ✅ Plan-01
│   │   ├── vector_store.py      # ✅ Plan-01
│   │   ├── graph_store.py       # ✅ Neo4j（Plan-02）
│   │   ├── extractor.py         # ✅ 实体提取（Plan-02）
│   │   ├── retriever.py         # ✅ BM25+向量+RRF+Rerank（Plan-02）
│   │   └── kb_rag.py            # ✅ Plan-01/Plan-02 管线
│   │
│   ├── infra/                   # ✅ 全部完成
│   │   ├── __init__.py
│   │   ├── llm.py
│   │   ├── trace.py
│   │   ├── memory.py
│   │   ├── prompt_manager.py
│   │   └── prompts/*.md
│   │
│   └── data/                    # ✅ 全部完成
│       ├── __init__.py
│       ├── database.py
│       ├── models.py
│       ├── repository.py
│       └── seed.py
│
├── ui/                           # ✅ Task 4.7, 4.9
│   ├── __init__.py               # ✅
│   ├── Home.py                   # ✅ Streamlit Chat + Live Dissect
│   ├── api_client.py             # ✅ FastAPI 后端客户端封装
│   ├── utils.py                  # ✅ UI 工具函数（CSS/复制按钮/打字指示器）
│   ├── style.css                 # ✅ 自定义样式
│   └── pages/
│       └── 03_Knowledge_Base.py  # ✅ KB 管理（上传/列表/删除/搜索/状态可视化）
│
├── tests/                        # ✅ 31 个文件, 709 用例
├── docs/
│   ├── specs/                    # ✅ 原 spec 保留参考
│   └── adr/                      # ⬜
│
└── data/
    ├── chromadb/                 # 运行时生成
    └── uploads/                  # 运行时生成
```

---

## 10. 边界（Boundaries）

### Always do
- 公开函数写类型注解
- 新增 Tool 按 BaseTool 接口实现并注册
- API key 用 .env.example 留空
- 提交前 `ruff format .` + `ruff check .`
- Trace 数据结构统一（TraceStep）
- 每个任务完成后更新 spec checkbox

### Ask first
- 增加新依赖（pyproject.toml 变更）
- 更换向量数据库
- 修改目录结构
- 引入 >500KB 安装体积的依赖
- 添加 CI / pre-commit

### Never do
- 硬编码 API key
- 提交 ChromaDB 二进制数据到 Git
- 提交 .env（含真实 key）到 Git
- 删除失败测试不加替代

---

## 11. Guardrails 摘要

| 模块 | 规则 |
|---|---|
| Supervisor | 仅决策和调度，不直接调数据；最多 10 轮；JSON 结构化输出 |
| Product Agent | 仅调 Product 相关 Tool，不查 RAG |
| Order Agent | 仅调 Order/Logistics Tool；必须验证订单归属 |
| Policy Agent | 必须基于 RAG 结果，不编造 |
| Response | 回答基于执行结果，注明 RAG 来源，不泄露隐私 |
| Tool | 每条 10s 超时，返回 >2000 tokens 截断，失败时返回结构化错误 |
| LLM | 30s 超时，JSON 解析失败重试 2 次，单次 max_tokens ≤ 2048 |
| Memory | 短期 20 轮/30min TTL；长期用 ChromaDB(type 区分)；禁止存 API key |
| Trace | 必须记录决策/Worker/工具/RAG/回答/错误；禁止存 API key 和完整手机号 |
