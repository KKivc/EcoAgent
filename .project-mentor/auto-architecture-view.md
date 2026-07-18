# EcoAgent 项目架构快照

> 自动生成时间: 2026-07-17
> 来源: 项目目录扫描 + 代码分析

## 项目定位

电商客服 Multi-Agent 系统（简历 Demo 项目）

## 总体架构

```
User  →  Streamlit UI  →  FastAPI Backend  →  Agent Layer  →  Tools / RAG  →  Data Layer
                                              (LangGraph)
```

## 模块依赖关系（自底向上）

### Data Layer ✅
- `ecoagent/data/database.py` — async SQLite engine + session factory
- `ecoagent/data/models.py` — Product / Order / User / Logistic / Category
- `ecoagent/data/repository.py` — CRUD repositories
- 依赖: SQLAlchemy + aiosqlite

### Infra Layer ✅
- `ecoagent/infra/llm.py` — LLMClient 抽象基类 → OpenAIClient (OpenAI 兼容)
- `ecoagent/infra/trace.py` — TraceStep / AgentTrace / TraceCollector
- `ecoagent/infra/memory.py` — ShortTermMemory (Redis) + LongTermMemory (ChromaDB)
- `ecoagent/infra/prompt_manager.py` — load(name) 加载 prompts/*.md
- 依赖: openai / redis/fakeredis / chromadb

### Tools Layer ✅
- `ecoagent/tools/base.py` — BaseTool / ToolSpec
- `ecoagent/tools/registry.py` — ToolRegistry (注册/获取/执行)
- `ecoagent/tools/product.py` / order.py / logistics.py / kb_search.py / membership.py
- 依赖: sqlalchemy (session)

### Agent Layer ✅
- `ecoagent/agent/__init__.py` — 单 Agent ReAct (LangGraph)
- CustomerServiceAgent: chat → call_llm → execute_tools → loop
- 依赖: infra/llm + tools/registry + infra/prompt_manager + infra/trace

### RAG Layer 🔶 进行中
- `ecoagent/rag/parser/base.py` — BaseParser / ParseResult ✅
- `ecoagent/rag/parser/_table_utils.py` — 表格提取 ✅
- `ecoagent/rag/parser/converter.py` — DocumentConverter (MarkItDown) ✅ 新
- `ecoagent/rag/parser/__init__.py` — create_parser 工厂 ✅ (已更新)
- `ecoagent/rag/chunker.py` — ⬜
- `ecoagent/rag/embedding.py` — ⬜
- `ecoagent/rag/vector_store.py` — ⬜
- `ecoagent/rag/kb_rag.py` — ⬜
- 依赖: markitdown / pymupdf

### API Layer ⬜
- FastAPI 后端规划中

### UI Layer ⬜
- Streamlit 页面规划中

## 当前学习单元

**Parser 替换 (Tasks 1.1-1.3)** — 用 MarkItDown 统一文档解析器替换三套旧 Parser

文件范围:
- `ecoagent/rag/parser/converter.py` (新)
- `ecoagent/rag/parser/__init__.py` (改 — 工厂指向 DocumentConverter)
- `ecoagent/rag/parser/base.py` (不变 — 接口保留)
- `ecoagent/rag/parser/_table_utils.py` (不变 — 复用)
- `ecoagent/rag/parser/markdown_parser.py` (删除)
- `ecoagent/rag/parser/pdf_parser.py` (删除)
- `ecoagent/rag/parser/docx_parser.py` (删除)
- `pyproject.toml` (改 — 添加 markitdown 依赖)
