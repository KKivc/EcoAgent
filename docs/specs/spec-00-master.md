# Spec-00: EcoAgent Master Spec

> 总设计文档。定义 EcoAgent 的整体架构、技术选型、目录结构和开发路线图。
> 后续所有 sub-spec 以此为基础，不再重复。

---

## 1. 项目目标

### 一句话定位

一个**电商客服 Multi-Agent 系统**（简历 Demo 项目）——Agent 是核心，RAG 是 Agent 的一个工具能力。

### 用户画像

- **直接用户：** 简历面试官
  - 通过 GitHub 链接访问项目，先看 README + 架构图
  - 然后尝试 Web Demo，看 Agent 能不能跑
  - 认真的人会读代码结构 + ADR 文档
- **间接用户：** 自己（边学边做，展示能力）

### 面试官在 5 分钟内看到的——

1. **Live Dissect** → 架构图动态高亮，第一眼就知道你用了 Multi-Agent
2. **Agent 对话** → 问一个复杂问题看它多步推理/调工具/查 RAG
3. **Trace Dashboard** → 每一步的输入/输出/耗时/Token 可以展开
4. **Evaluation 面板**（含架构对比折叠区）→ Task completion / Tool accuracy / Token cost 有数据，翻开关联的架构对比验证

### 数据来源

- Mock seed 数据（SQLite），不接真实电商 API

---

## 2. Tech Stack

| 层级 | 选型 | 版本要求 |
|---|---|---|
| 语言 | Python | ≥ 3.10 |
| 包管理 | uv | latest |
| Agent 框架 | LangGraph（StateGraph + Checkpoint/Persistence） | latest |
| 向量存储 | ChromaDB | stable |
| 文件解析 | PyMuPDF / python-docx | latest |
| 图表处理 | Qwen-VL（API） | — |
| LLM 接口 | OpenAI 兼容格式（base_url + api_key + model） | — |
| 短期缓存 | Redis | stable（用 fakeredis 做 demo 回退） |
| 代码质量 | ruff | latest |
| 测试 | pytest + pytest-cov | latest |
| 评估 | LLM-as-Judge（自定义） | — |
| Web UI | Streamlit + FastAPI（后端） | latest |
| API 服务 | FastAPI + uvicorn | latest |
| 数据 ORM | SQLAlchemy + aiosqlite | latest |
| 异步调度 | anyio | latest |

---

## 3. Commands

```bash
cd E:\EcoAgent

uv sync                              # 安装所有依赖
uv run pytest                        # 跑所有测试
uv run pytest -x -v                  # 遇到第一个失败停止 + 详细
uv run pytest --cov=ecoagent         # 带覆盖率
uv run ruff check .                  # lint 检查
uv run ruff format .                 # 自动格式化
uv run ruff format --check .         # CI 格式检查
uv run streamlit run ui/Home.py      # 启动 Web UI（纯前端模式，依赖后端）
uv run uvicorn ecoagent.api.main:app  # 启动 FastAPI 后端（dev 模式）
uv run python -m ecoagent.seed       # 生成 Mock 数据
# 常用组合：
uv run uvicorn ecoagent.api.main:app & uv run streamlit run ui/Home.py  # 同时启动（或用启动脚本）
uv build                             # 构建 sdist + wheel（备用）
```

### 环境变量（.env.example）

```bash
# LLM
LLM_API_KEY=
LLM_BASE_URL=https://api.siliconflow.cn/v1
LLM_MODEL=Qwen/Qwen3-8B

# LLM-as-Judge（使用更强模型）
JUDGE_API_KEY=
JUDGE_BASE_URL=https://api.siliconflow.cn/v1
JUDGE_MODEL=Qwen/Qwen3-30B

# Embedding
EMBEDDING_API_KEY=
EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1
EMBEDDING_MODEL=BAAI/bge-large-zh-v1.5

# Reranker（可选）
RERANKER_API_KEY=
RERANKER_BASE_URL=https://api.siliconflow.cn/v1
RERANKER_MODEL=BAAI/bge-reranker-v2-m3

# Qwen-VL（图表处理）
QWEN_VL_API_KEY=
QWEN_VL_BASE_URL=
QWEN_VL_MODEL=qwen-vl-max

# Redis
REDIS_URL=redis://localhost:6379/0

# Vector Store
CHROMA_PATH=data/chromadb

# Database
DATABASE_URL=sqlite+aiosqlite:///data/ecoagent.db
```

---

## 4. 系统架构

```
┌─────────────────────────────────────────────────────────────────┐
│  Streamlit UI Layer                                              │
│  (消费 FastAPI，不同进程)                                         │
│                                                                  │
│  ┌──────────┐  ┌────────────────┐  ┌──────────────────┐         │
│  │ Chat      │  │ Trace          │  │ Evaluation       │         │
│  │ (主页)    │  │ Dashboard      │  │├─ 评估指标       │         │
│  └─────┬────┘  └────────────────┘  │├─ 架构对比(折叠) │         │
│        │                           │└─ Trace 详情     │         │
│  ┌──────────┐  ┌────────────────┐  └──────────────────┘         │
│  │ Knowledge│  │ Settings       │                                │
│  │ Base     │  │                │                                │
│  └──────────┘  └────────────────┘                                │
└──────────────────────┬───────────────────────────────────────────┘
                       │  HTTP (REST API)
┌──────────────────────▼───────────────────────────────────────────┐
│  FastAPI Backend Layer                                            │
│                                                                  │
│  POST /api/agent/chat    ← Agent 对话                            │
│  GET  /api/trace/{id}    ← Trace 详情                            │
│  POST /api/eval/run      ← 运行评估                              │
│  GET  /api/eval/metrics  ← 评估指标                              │
│  POST /api/kb/upload     ← 知识库文档上传                        │
│  GET  /api/kb/documents   ← 文档列表                             │
│  GET  /api/settings      ← 配置信息                              │
│                                                                  │
│  GET  /docs              ← Swagger 文档                          │
└──────────────────────┬───────────────────────────────────────────┘
                       │
┌──────────────────────────▼──────────────────────────────────────┐
│  LangGraph Agent Layer                                          │
│                                                                  │
│  ┌──────┐    ┌───────────────┐    ┌──────────────────┐          │
│  │Router│───→│Task Planning  │───→│Dynamic Dispatch   │          │
│  └──────┘    └───────────────┘    └────────┬─────────┘          │
│                                            │                    │
│         ┌──────────────┐  ┌──────────────┐ │                    │
│         │ Product Agt  │  │ Order Agt    │ │                    │
│         │ (商品咨询)   │  │ (订单售后)   │ │                    │
│         └──────┬───────┘  └──────┬───────┘ │                    │
│         ┌──────▼───────┐  ┌──────▼───────┐ │                    │
│         │ Policy Agt   │  │ (预留扩展)   │ │                    │
│         │ (政策/RAG)   │  │              │ │                    │
│         └──────────────┘  └──────────────┘ │                    │
│                                            │                    │
│         ┌──────────┐  ←────────────────────┘                    │
│         │ Response │                                            │
│         │ (汇总)   │                                            │
│         └──────────┘                                            │
└──────────────────────────┬──────────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────────┐
│  Self-Implemented Layer                                         │
│                                                                  │
│  ┌──────────────┐  ┌───────────────┐  ┌──────────────────┐      │
│  │Tool Registry │  │ Agent Trace   │  │ Memory Manager   │      │
│  │├─ Product    │  │Step 1: Router │  │├─ Redis (短期)   │      │
│  │├─ Order      │  │Step 2: Task   │  │├─ SQLite (画像)  │      │
│  │├─ Logistics  │  │Step 3: Agent  │  │└─ ChromaDB (事实) │      │
│  │├─ KB Search  │  │Step 4: Tool   │  │                  │      │
│  │└─ Membership │  │Step 5: Resp.  │  │                  │      │
│  └──────────────┘  └───────────────┘  └──────────────────┘      │
│                                                                  │
│  ┌──────────────┐  ┌───────────────┐  ┌──────────────────┐      │
│  │Prompt Manager│  │Agent Evaluator│  │ Policy RAG       │      │
│  │├─ router.md  │  │├─ Task Cmpltn │  │├─ Parser         │      │
│  │├─ product.md │  │├─ Tool Accurcy│  │├─ Chunker        │      │
│  │├─ order.md   │  │├─ Avg Steps  │  │├─ Retriever      │      │
│  │├─ policy.md  │  │└─ Token Cost │  │└─ Embedding      │      │
│  │└─ eval.md    │  └───────────────┘  └──────────────────┘      │
│  └──────────────┘                                               │
└──────────────────────────┬──────────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────────┐
│  Data Layer                                                      │
│                                                                  │
│  ┌──────────────┐  ┌───────────────┐  ┌──────────────────┐      │
│  │ SQLite       │  │ ChromaDB      │  │ Redis            │      │
│  │├─ products   │  │├─ policies    │  │├─ session cache  │      │
│  │├─ orders     │  │├─ user_memory │  │└─ chat history   │      │
│  │├─ users      │  │└─ faq         │  │                  │      │
│  │├─ logistics  │  └───────────────┘  └──────────────────┘      │
│  │└─ categories │                                               │
│  └──────────────┘                                               │
└─────────────────────────────────────────────────────────────────┘
```

---

## 5. Agent 架构

### 执行流程

```
User Input
    │
    ▼
┌──────────┐
│ Router   │──→ 判断意图领域（product / order / policy / 综合）
└────┬─────┘
     │
     ▼
┌──────────────┐
│ Task Planning│──→ 拆解任务步骤（需要查什么、调什么工具）
└────┬─────────┘     │
     │               ▼
     │         ┌──────────────┐ ← Task Plan（一个或一组 Agent）
     └────────→│ Dynamic      │
               │ Dispatch     │
               └──────┬───────┘
                      │
             ┌────────┴────────┐
             ▼                 ▼
      ┌──────────────┐  ┌──────────────┐
      │ Product Agent│  │ Order Agent  │  ← 并行或串行，取决于依赖
      │              │  │              │
      │ Tool Call    │  │ Tool Call    │
      │ Policy RAG   │  │ Policy RAG   │
      │ ...          │  │ ...          │
      └──────┬───────┘  └──────┬───────┘
             │                 │
             └────────┬────────┘
                      ▼
             ┌──────────────┐
             │ Response     │──→ 汇总各 Agent 结果 → 生成回答
             └──────────────┘
```

### 架构对比（Evaluation 面板内折叠区）

按场景复杂度对比单 Agent vs Multi-Agent，作为评估面板的一个折叠区（标题："架构决策验证——单 Agent vs Multi-Agent"），不在页面导航中单独出现：

| 场景 | 例子 | 预期 |
|---|---|---|
| Simple | "查一下我的订单 JD2024001 到哪了" | 持平 |
| Medium | "这个商品铂金会员能便宜多少？" | Multi-Agent 略优 |
| Complex | "刚买的手机降价了，能退差价吗？需要什么材料？" | Multi-Agent 显著优 |

### Trace 数据结构

每步记录：

```python
@dataclass
class TraceStep:
    node_name: str          # Router / TaskPlanning / ProductAgent / ...
    input: str              # 该步的输入
    output: str             # 该步的输出
    tool_calls: list[ToolCall]  # 工具调用记录
    rag_results: list[RAGResult]  # RAG 检索结果（如有）
    latency_ms: int         # 耗时
    token_count: int        # Token 消耗
    model: str              # 使用的模型
    error: str | None       # 错误信息
    timestamp: str          # ISO 时间戳

@dataclass
class AgentTrace:
    trace_id: str
    user_query: str
    final_response: str
    steps: list[TraceStep]
    total_latency_ms: int
    total_tokens: int
    agent_type: Literal["single", "multi"]
    eval_score: dict | None  # LLM-as-Judge 评估结果
```

---

## 6. 目录结构

```
E:\EcoAgent\
├── pyproject.toml
├── README.md
├── .gitignore
├── .env.example
│
├── docs/
│   ├── intent/              ← 意图确认文档
│   ├── specs/               ← Spec 文档（本文件及 sub-specs）
│   ├── adr/                 ← 架构决策记录
│   └── architecture.md      ← 架构图（汇总）
│
├── ecoagent/                ← 核心包
│   ├── __init__.py
│   ├── config.py            ← 配置加载（load_config）
│   │
│   ├── agent/               ← Agent 层（LangGraph + API 调用）
│   │   ├── __init__.py
│   │   ├── graph.py         ← StateGraph 定义
│   │   ├── state.py         ← Agent State 定义
│   │   ├── router.py        ← Router Node
│   │   ├── planning.py      ← Task Planning Node
│   │   ├── dispatch.py      ← Dynamic Dispatch Node
│   │   ├── response.py      ← Response Node（汇总）
│   │   ├── agents/          ← 各领域 Agent
│   │   │   ├── __init__.py
│   │   │   ├── base.py      ← BaseAgent 接口
│   │   │   ├── product.py
│   │   │   ├── order.py
│   │   │   └── policy.py
│   │
│   ├── api/                 ← FastAPI 后端
│   │   ├── __init__.py
│   │   ├── main.py          ← FastAPI app 入口
│   │   ├── schemas.py       ← Pydantic 请求/响应模型
│   │   ├── agent_routes.py  ← /api/agent/* 路由
│   │   ├── trace_routes.py  ← /api/trace/* 路由
│   │   ├── eval_routes.py   ← /api/eval/* 路由
│   │   ├── kb_routes.py     ← /api/kb/* 路由
│   │   └── settings_routes.py ← /api/settings/* 路由
│   │
│   ├── tools/               ← Tool Registry
│   │   ├── __init__.py
│   │   ├── base.py          ← BaseTool 接口
│   │   ├── registry.py      ← 工具注册表
│   │   ├── product.py       ← 商品搜索/详情
│   │   ├── order.py         ← 订单查询/退换货
│   │   ├── logistics.py     ← 物流跟踪
│   │   ├── kb_search.py    ← 知识库检索（调用 rag/kb_rag）
│   │   └── membership.py    ← 会员权益查询
│   │
│   ├── rag/                 ← RAG 子系统（flexirag 迁入 + 简化）
│   │   ├── __init__.py
│   │   ├── parser/          ← 文件解析
│   │   │   ├── __init__.py
│   │   │   ├── base.py
│   │   │   ├── markdown.py
│   │   │   ├── pdf.py
│   │   │   └── docx.py
│   │   ├── chunker.py       ← 切分
│   │   ├── embedding.py     ← 嵌入
│   │   ├── vector_store.py  ← ChromaDB 封装
│   │   ├── retriever.py     ← 检索
│   │   └── kb_rag.py        ← 知识库 RAG Pipeline（通用）
│   │
│   ├── infra/               ← 基础设施
│   │   ├── __init__.py
│   │   ├── prompt_manager.py
│   │   ├── prompts/
│   │   │   ├── router.md
│   │   │   ├── product.md
│   │   │   ├── order.md
│   │   │   ├── policy.md
│   │   │   └── evaluator.md
│   │   ├── trace.py         ← AgentTrace
│   │   ├── memory.py        ← Memory Manager
│   │   ├── evaluator.py     ← Agent Evaluator
│   │   └── llm.py           ← LLM 抽象层（来自 flexirag）
│   │
│   ├── data/                ← 数据层
│   │   ├── __init__.py
│   │   ├── database.py      ← SQLite 数据库
│   │   ├── models.py        ← SQLAlchemy 数据模型
│   │   ├── seed.py          ← Mock 数据生成（CLI 入口）
│   │   └── repository.py    ← 数据仓库层
│   │
│   └── seed_data/           ← Mock 数据目录
│       ├── products.csv     ← 30-50 商品
│       ├── orders.csv       ← 10-20 订单
│       ├── users.csv
│       ├── logistics.csv
│       └── categories.csv
│
├── ui/                      ← Streamlit
│   ├── Home.py              ← 主页（Chat + Live Dissect）
│   └── pages/
│       ├── 01_Trace_Dashboard.py
│       ├── 02_Evaluation.py
│       ├── 03_Knowledge_Base.py
│       └── 04_Settings.py
│
├── tests/
│   ├── conftest.py
│   ├── test_config.py
│   ├── test_api/            ← FastAPI 路由测试（httpx）
│   ├── test_trace.py
│   ├── test_tools/
│   ├── test_agent/
│   ├── test_infra/
│   └── test_rag/
│
└── data/
    ├── chromadb/
    ├── uploads/
    └── eval_results/
```

---

## 7. Code Style

沿用 flexirag 规范：

```python
"""ecoagent/tools/base.py — Tool 抽象基类"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ToolSpec:
    """工具的定义规范"""
    name: str
    description: str
    args_schema: dict  # JSON Schema


class BaseTool(ABC):
    """所有工具的基类"""

    @property
    @abstractmethod
    def spec(self) -> ToolSpec: ...

    @abstractmethod
    def execute(self, **kwargs) -> str: ...


@dataclass
class ToolCall:
    name: str
    args: dict
    result: str
    latency_ms: int
```

- 文件名/函数名/变量名 → `snake_case`
- 类名 → `PascalCase`
- 常量 → `UPPER_SNAKE_CASE`
- 私有成员 → `_leading_underscore`
- 所有公开函数写类型注解
- ABC 接口 + 具体实现 + 工厂/注册模式
- 配置用 `@dataclass`
- 模块级 + 公共方法写 docstring

---

## 8. 模块定义规范

每个 Agent / Tool / Node 在 spec 或代码中必须显式定义以下四项：

### Responsibilities（职责）
- 该模块负责什么
- **该模块不负责什么**（边界声明，防止越权）

### Input（输入）
- 接收什么参数 / state 字段
- 数据来源（上游模块 / 用户 / 数据库）

### Output（输出）
- 返回什么（返回值 / state 变更 / 副作用）
- 输出格式要求

### Workflow（执行流程）
- 步骤拆解：Step 1 → Step 2 → Step 3
- 每个步骤：做什么 → 调什么 → 返回什么

### 示例（以 Router Node 为例）

```
## Router Node

### Responsibilities
- 根据用户输入判断意图领域（product / order / policy / mixed）
- 返回结构化路由决策
- ❌ 不负责：回答用户问题、调用业务 Tool、修改数据

### Input
- user_input: str（用户问题文本）
- chat_history: list[dict]（最近 20 轮对话，用于上下文消歧）
- user_profile: dict | None（用户画像，用于个性化路由）

### Output
- RouteDecision: {"intent": str, "confidence": float, "reasoning": str}
- state 变更：state["intent"] = RouteDecision

### Workflow
1. 从 PromptManager 加载 Router prompt，注入 chat_history + user_profile
2. 调用 LLM.chat(system=prompt, user=user_input)
3. 解析 LLM 返回 → RouteDecision
4. 如果 confidence < 0.6 → 降级到 Fallback
5. 记录 TraceStep（输入、输出、耗时、token）
6. 返回 RouteDecision
```

### 适用范围

本规范适用于：
- 所有 Agent（Router / Product / Order / Policy）
- 所有 Node（Router Node / Planning Node / Dispatch Node / Response Node）
- 所有 Tool（ProductSearchTool / OrderQueryTool / KBSearchTool 等）
- 所有基础设施模块（LLM / Trace / Memory / Prompt Manager / Evaluator）

---

## 9. Testing Strategy

| 维度 | 规则 |
|---|---|
| 框架 | pytest + pytest-cov |
| 位置 | `tests/` 目录，镜像 `ecoagent/` 结构 |
| 覆盖率 | 核心逻辑 ≥ 80%；RAG agent ≥ 60% |
| 等级 | 单元测试为主（mock API），集成测试为辅 |

**Mock 策略：**
- LLM API → `unittest.mock` 或 `MonkeyPatch`
- ChromaDB → `tmp_path` fixture，每个测试独立目录
- LangGraph → 可以直接构造 state 测试 node 函数
- Redis → `fakeredis`（demo 级不需要真实 Redis）
- FastAPI → `httpx.AsyncClient` + `TestClient`（mock Agent core）

**不测试：**
- ChromaDB 自身行为（第三方可靠性）
- OpenAI API 响应格式变化（mock 即可）
- Streamlit UI（手动验证）
- Mock 数据的真实感（手动审）

---

## 10. Boundaries

### Always do
- 公开函数写类型注解
- 新增 tool 按 `BaseTool` 接口实现并注册
- 新增 Agent 按 `BaseAgent` 接口实现
- API key 用 `.env.example` 留空占位
- 提交前跑 `ruff format .` + `ruff check .`
- Trace 数据结构保持统一（TraceStep）
- 每个 spec 完成后更新 spec 文件中对应的 `- [ ]` → `- [x]`，不等人提醒
- 每个 spec 实现完成后验证通过再进下一个
- **审核门禁：每个 spec 实现完成后，必须由人审核确认才能进入下一个 spec。审核通过后询问是否需要 `git commit`，用户确认后再继续**

### Ask first
- 增加新依赖（`pyproject.toml` 变更）
- 更换向量数据库（当前固定 ChromaDB）
- 引入大依赖（> 500KB 安装体积）
- 修改目录结构
- 添加 CI / pre-commit 配置
- 决定发布到 PyPI

### Never do
- 代码中硬编码 API key
- 提交 ChromaDB 二进制数据到 Git
- 提交 `.env`（含真实 key）到 Git
- 删除失败测试不加替代

---

## 11. 全局 Guardrails

### Router Guardrails
- Router 只负责路由，不允许直接回答用户
- Router 禁止调用业务 Tool
- Router 必须返回结构化 `RouteDecision`（`{"intent": "product"|"order"|"policy"|"mixed", "confidence": 0.0-1.0}`）
- Router 置信度低于 0.6 进入 Fallback（"抱歉，我不确定您的问题属于哪个领域，请详细描述"）

### Agent Guardrails

**Product Agent**
- 只能调用 Product 相关 Tool（ProductSearch / ProductDetail）
- 不允许直接查询数据库
- 不允许访问知识库 RAG
- 必须通过 Tool Registry 调用工具

**Order Agent**
- 只能调用 Order / Logistics 相关 Tool（OrderQuery / OrderReturn / LogisticsTrack）
- 不允许直接查询数据库
- 不允许访问知识库 RAG（仅物流政策和订单数据不走 RAG）
- **必须验证订单归属**：当前 user_id 和订单 user_id 一致才能返回订单详情
- 必须通过 Tool Registry 调用工具

**Policy Agent**
- 必须基于 RAG 检索结果回答
- 禁止编造退货规则或会员权益条款
- 当检索结果为空时明确告知"知识库中没有相关信息"
- 可以调用 MembershipQueryTool 辅助回答

### Response Guardrails
- 回答必须基于 Agent 执行结果，不允许 LLM 凭空编造答案
- 引用 RAG 检索结果时注明来源（如"根据退货政策第 X 条"）
- 禁止泄露用户隐私（地址、手机号不直接展示，订单号仅显示尾号 4 位）
- 不确定的信息必须声明"建议咨询人工客服以获取准确信息"

### Tool 执行 Guardrails
- 每个 Tool 执行有超时（默认 10 秒）
- Tool 返回内容超过 2000 tokens 时截断
- Tool 执行失败时不抛异常，统一返回结构化错误描述字符串
- 重试次数：最多 1 次

### LLM Guardrails
- 每次 LLM 调用超时 30 秒
- JSON 结构化输出（tool call、意图判断等）解析失败时重试最多 2 次
- 仍失败则返回 fallback 响应（"系统暂时无法处理，请稍后再试"）
- 单次 LLM 调用 max_tokens ≤ 2048

### Memory Guardrails

**短期记忆（ShortTermMemory）**
- 保存最近 20 轮对话（不超过 20 条）
- 超出部分自动裁剪（LRU 淘汰最早的消息）

**长期记忆（LongTermMemory）**
- 仅保存结构化偏好（用户画像 `preferences` 字段）
- 事实记忆仅存储关键事实（如"用户是铂金会员"）
- 禁止存储完整历史聊天记录

### Trace Guardrails

Trace 中必须记录以下字段：
- **Router Decision** — 意图分类结果 + 置信度
- **Agent Selection** — 选择了哪些 Agent
- **Tool Call** — 工具名 + 参数 + 结果摘要（不超 500 tokens）
- **RAG Retrieval** — query + 召回片段摘要（不超 500 tokens）
- **Final Response** — 最终回答（完整）

Trace 禁止记录：
- API key
- 用户完整手机号 / 地址
- 超过 2000 tokens 的单步原始输出

---

## 12. 开发阶段（Roadmap）

### Phase 1：基础设施 + Agent 核心（Week 1-2）

| 步骤 | 内容 | 验证 |
|---|---|---|
| S00 | 项目初始化（pyproject.toml / .env / ruff / git） | `uv sync` + `ruff check` + `pytest` 通过 |
| S01 | Infra 层：LLM / Trace / Memory / Prompt Manager | 各模块单元测试通过 |
| S02 | Tool Registry 接口 + 5 个 Tool 实现 | 每个 tool execute() 可用 |
| S03 | LangGraph Agent 图（Router + Task Planning + Dynamic Dispatch + Response） | 端到端 Agent 可跑通一次 |
| S04 | 数据层：SQLite 模型 + Mock 数据 + seed 脚本 | `uv run python -m ecoagent.seed` 生成种子数据 |

### Phase 2：RAG + Agent 完善（Week 2-3）

| 步骤 | 内容 | 验证 |
|---|---|---|
| S05 | RAG 子系统（Parser / Chunker / Embedding / ChromaDB） | PDF/Word/Markdown 三种格式解析+检索 |
| S06 | Policy Agent 集成 RAG | "退换货政策是什么？"可召回正确结果 |
| S07 | Product / Order Agent 完整工具链 | 多轮对话可走通 |
| S08 | Memory Manager（Redis + SQLite + ChromaDB） | 短期记忆和长期用户偏好生效 |

### Phase 3：UI + 评估 + 打磨（Week 3-4+）

| 步骤 | 内容 | 验证 |
|---|---|---|
| S09 | Streamlit Chat UI + Live Dissect | 对话可操作，架构图高亮正确 |
| S10 | Trace Dashboard（Flamegraph + Step 卡片） | 每一步可展开，数据正确 |
| S11 | 架构对比集成进 Evaluation（折叠区 + 预设场景） | Contrast 数据可展示 |
| S12 | Agent Evaluator + Eval Panel | LLM-as-Judge 出指标 |
| S13 | Knowledge Base 管理 + Settings | 政策文档上传/检索可用 |
| S14 | ADR 文档 + README + Demo GIF + 最终打磨 | 项目可展示 |

---

## 13. Open Questions

1. LLM-as-Judge 用的评分模型需要跟 Agent 模型不同吗？→ ✅ 已确认：用更强模型（JUDGE_MODEL 独立配置）
2. Contrast Demo 场景预设问题选哪些？Simple/Medium/Complex 各 3 个是否够？→ 暂定各 3 个，具体问题内容在实现前定
3. FastAPI 是否需要上 WebSocket 流式响应（Server-Sent Events）？→ Streamlit SSE 支持有限，第一期先做同步请求，后续再升级流式
