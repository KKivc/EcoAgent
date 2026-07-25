# EcoAgent — Multi-Agent Customer Service Engine

面向电商场景的智能客服引擎，基于 LangGraph Supervisor-Worker 架构，集成三层记忆与混合检索 RAG。

## 核心能力

| 能力 | 说明 |
|---|---|
| **Supervisor-Worker 编排** | LLM 路由引擎按意图分派 Product / Order / Policy 三个 Worker，各 Worker 独立 ReAct、限定 Tool 权限、隔离 Prompt 上下文 |
| **三层记忆 (L1/L2/L3)** | Redis 会话快存 → State 工作区 → ChromaDB + BM25 跨会话蒸馏，覆盖从即时上下文到用户画像 |
| **混合检索 RAG** | MarkItDown 解析 → 标题 Chunker（VLM 图片描述注入）→ 向量 + BM25 + RRF + Reranker 检索 → Neo4j **知识图谱**增强 |
| **全链路可观测** | TraceStore 记录每跳推理轨迹；Live Dissect 面板实时展开路由 / 工具调用 / 节点耗时 |
| **多轮上下文管理** | 整合长期记忆、近期历史与任务规则构建多轮对话上下文，超 token 预算时自动压缩早期内容为结构化 JSON |
| **组件可拔插** | LLM / Embedding / Reranker / Redis / VLM 均可独立切换，缺失时自动降级 |
| **入库可视化** | 上传进度逐阶段展示（解析→切分→嵌入→提取），多文件并发后台入库 |
| **内容去重** | SHA-256 内容 hash 比对 + ChromaDB 幂等写入，相同文件重复上传自动跳过 |

## 技术栈

| 层级 | 技术 |
|---|---|
| 语言 | Python ≥ 3.10, uv |
| Agent 编排 | LangGraph ≥ 0.4 (Supervisor-Worker) |
| Web 后端 | FastAPI ≥ 0.115 |
| Web 前端 | Streamlit ≥ 1.40 |
| 向量存储 | ChromaDB ≥ 0.6 |
| 图数据库 | Neo4j 5.x |
| 会话缓存 | Redis / fakeredis |
| LLM 接口 | OpenAI 兼容 (可切换供应商) |
| 检索 | BM25 (jieba) + bge-reranker-v2-m3 |
| 文档解析 | MarkItDown (PDF/DOCX/MD) |
| VLM | Qwen-VL (图片描述, 自动降级) |
| 测试 | pytest + pytest-cov + pytest-asyncio, 53 文件 |
| 代码质量 | ruff (line-length=100) |

## 快速开始

### 前置条件

- Python ≥ 3.10, [uv](https://docs.astral.sh/uv/), Docker（可选）

```bash
# 1. 安装依赖
cd EcoAgent && uv sync

# 2. 创建 .env（至少需 LLM API Key）
#    cp .env.example .env

# 3. 生成 Mock 数据
uv run python -m ecoagent.seed

# 4. 启动基础设施（可选，Redis/Neo4j 缺失时自动降级）
docker compose up -d

# 5. 启动后端
uv run uvicorn ecoagent.api.main:app --reload

# 6. 启动前端
uv run streamlit run ui/Home.py

# 7. 运行测试
uv run pytest
```

## 架构总览

```
┌─────────────────────────────────────────────────────┐
│                    API LAYER                         │
│  FastAPI: POST /api/chat → Supervisor → reply       │
│           GET  /api/chat/history                     │
│           POST /api/kb/upload  GET /api/kb/search    │
│           GET  /api/trace       GET /api/metrics     │
│           依赖注入: LLM / Embedding / Reranker / VLM  │
└──────────────┬──────────────────────────────────────┘
               │ invoke
┌──────────────▼──────────────────────────────────────┐
│                   AGENT LAYER                        │
│  ┌─────────┐  ┌─────────┐  ┌─────────┐  ┌──────┐  │
│  │ Entity  │→ │Supervisor│→ │ Worker  │→ │Synth │  │
│  │Extract  │  │ Router   │  │Product  │  │esis  │  │
│  │(L3 inj.)│  │{decision,│  │Order    │  │      │  │
│  │         │  │ conf,    │  │Policy   │  │      │  │
│  │         │  │ plan}    │  │(ReAct)  │  │      │  │
│  └─────────┘  └─────────┘  └─────────┘  └──────┘  │
│  · TraceStore / MemorySaver / Token Budget          │
└──────┬────────────────────────────────────────────┘
       │ LLM distillation
┌──────▼────────────────────────────────────────────┐
│       MEMORY LAYER                                 │
│  L1 (Redis/fakeredis · 会话快存 FIFO 20)           │
│  L2 (LangGraph State · 意图/实体/执行/推理轨迹)    │
│  L3 (ChromaDB + BM25 · RRF 融合, 跨会话画像)      │
└──────┬────────────────────────────────────────────┘
       │ retrieve
┌──────▼────────────────────────────────────────────┐
│       RAG LAYER                                    │
│  Document → MarkItDown → Chunker (+VLM)            │
│  → ChromaDB + BM25 → RRF → Reranker → Neo4j       │
│  → Context → Worker                                 │
└──────┬────────────────────────────────────────────┘
       │
┌──────▼────────────────────────────────────────────┐
│       DATA LAYER   SQLite · ChromaDB · Neo4j       │
└────────────────────────────────────────────────────┘
```

## 路由决策

| 路由 | 行为 |
|---|---|
| confidence < 0.4 | → 合成（低置信度不派发） |
| general | → 合成（闲聊直通） |
| product / order / policy | → 派发对应 Worker |
| mixed | → 队列调度，多意图依次执行 |

### Worker 隔离

| Worker | 可用工具 | 安全约束 |
|---|---|---|
| ProductAgent | product_search / detail / membership / kb_search | 不修改数据 |
| OrderAgent | order_query / return / logistics_track / kb_search | 必须验证订单归属 |
| PolicyAgent | kb_search（仅 RAG） | 不编造策略 |

### Guardrails

Supervisor 最大 10 路由循环；Worker 15 轮 ReAct、8000 token 上限；工具 10–30s 超时；同一 thread_id 串行化。

## API 端点

| 方法 | 路径 | 功能 |
|---|---|---|
| POST | `/api/chat` | 对话 |
| GET | `/api/chat/history/{thread_id}` | 历史恢复 |
| POST | `/api/kb/upload` | 文档上传 + 异步 Ingest（多文件并发） |
| GET | `/api/kb/documents` | 文档列表（仅显示已索引） |
| GET | `/api/kb/search` | 知识库检索 |
| DELETE | `/api/kb/documents/{filename}` | 删除文档（含向量 + BM25 缓存） |
| GET | `/api/kb/documents/{filename}/status` | 文档入库进度状态 |
| GET | `/api/kb/diagnose` | KB 组件诊断（embedding/向量/图谱等） |
| GET | `/api/trace/{thread_id}` | 推理轨迹 |
| GET | `/api/metrics` | 统计指标 |

## 项目结构

```
EcoAgent/
├── ecoagent/                   # 核心包
│   ├── agent/                  # LangGraph 编排 (Supervisor + 3 Workers)
│   ├── api/                    # FastAPI 后端 (chat / kb / trace / metrics)
│   ├── tools/                  # 工具注册系统 (8 工具)
│   ├── rag/                    # RAG 管线 (Chunker / Embedding / Vector / Graph / Retriever)
│   ├── memory/                 # 三层记忆 (Distiller / BM25 / HybridRetriever)
│   ├── infra/                  # 基础设施 (LLM / Trace / PromptManager)
│   └── data/                   # 数据层 (SQLAlchemy / Repository / Seed)
├── ui/                         # Streamlit 前端
├── tests/                      # 53 个测试文件
├── docs/specs/                 # 技术规格书
└── data/                       # 运行时数据 (chromadb / uploads)
```

## 测试策略

- **框架**: pytest + pytest-cov + pytest-asyncio
- **覆盖**: 53 个测试文件，核心模块 ≥ 80%
- **Mock**: LLM → MonkeyPatch, ChromaDB → tmp_path, Redis → fakeredis, FastAPI → TestClient

## CI/CD & 部署

### GitHub Actions 流水线

每次 push / PR 到 `main` 分支自动触发：

| 阶段 | 操作 | 触发条件 |
|------|------|----------|
| **Lint** | `ruff check .` | push / PR |
| **Test** | `pytest --cov` — 720+ 测试用例 | push / PR |
| **Docker** | 构建 → 推送到 ghcr.io | push 到 main (lint+test 通过后) |

### Docker 镜像

镜像发布在 **GitHub Container Registry**：

```bash
# 拉取最新镜像
docker pull ghcr.io/kkivc/ecoagent:latest

# 启动 API 服务（需传入 LLM API Key）
docker run -d -p 8000:8000 \
  -e OPENCODE_API_KEY=your_api_key \
  ghcr.io/kkivc/ecoagent:latest

# 同时启动基础设施（Redis / Neo4j）
docker compose up -d
```

镜像标签：

| 标签 | 说明 |
|------|------|
| `latest` | 最新 main 分支构建 |
| `main` | 同 latest |
| `sha-<short>` | 每次提交的不可变标签 |

> **注意**：镜像不含运行时 API Key，启动时必须通过 `-e` 注入 `OPENCODE_API_KEY`。
> 其他组件（Neo4j / Embedding / Redis）未设置时自动降级，不影响核心对话功能。

### 自定义部署

```bash
# 构建自定义镜像
docker build -t ecoagent:custom .

# 或源码直接运行
uv sync
uv run uvicorn ecoagent.api.main:app --host 0.0.0.0 --port 8000
```

## 屏幕截图

<p align="center">
  <img src="docs/screenshots/chat.png" alt="Chat 对话页 + Live Dissect" width="100%">
</p>
<p align="center"><em>Chat 对话页 + Live Dissect — 实时展开路由/工具调用/推理步骤</em></p>

<p align="center">
  <img src="docs/screenshots/kb.png" alt="知识库管理页" width="100%">
</p>
<p align="center"><em>知识库管理页 — 文档上传/列表/删除/搜索</em></p>

