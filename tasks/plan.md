# Plan: EcoAgent 实现路线图

本文件按垂直切片拆分实现计划。每个 Plan 都能独立跑通一个用户可见的闭环。当前聚焦 Plan-01。

---

## Plan-01：文档可入可查（核心 RAG）

**目标**：搭建 RAG 基础设施，实现上传文档 → 解析 → 切分 → 向量化 → 检索的完整链路。

**交付物**：
- MarkItDown 统一文档解析器（替换三套旧 Parser）
- 标题结构感知的 Chunker
- EmbeddingService + ChromaDB VectorStore
- KBRAG 管线：ingest_document + retrieve
- 三种格式的解析测试回归通过

**验收标准**：
- `KBRAG.ingest("policy.md")` → 成功写入 ChromaDB
- `KBRAG.retrieve("退货政策")` → 返回相关 Chunks
- `uv run pytest tests/test_parser_*.py -x -v` 全部通过
- ruff clean

**范围边界**：
- BM25 / Reranker 推迟到 Plan-02
- Neo4j 知识图谱推迟到 Plan-02
- 不做 Agent 集成（Plan-03）

---

## Plan-02：图谱增强检索

**目标**：在向量检索基础上增加实体知识图谱和 BM25 混合检索。

**交付物**：
- Neo4j GraphStore（Docker Compose）
- EntityExtractor（LLM 实体关系提取）
- Retriever（向量 + BM25 + RRF + 可选 Reranker）
- KBRAG 升级（集成图谱和混合检索）

**验收标准**：
- `KBRAG.retrieve("华为手机")` 同时返回文本段 + 实体关联
- Neo4j 关闭时检索不崩溃
- 混合检索结果与纯向量结果不同（排序更优）

**范围边界**：
- 不做 Agent 集成（Plan-03）
- EntityExtractor schema 固定 5 实体 4 关系，不扩展

---

## Plan-03：Agent 用 RAG 回答

**目标**：当前单 Agent 能基于知识库内容回答政策/权益类问题。

**交付物**：
- KBSearchTool 对接真实 KBRAG
- Agent 集成 RAG 工具走通
- 回归测试覆盖 RAG 场景

**验收标准**：
- Agent 回答"退货政策是什么"引用 RAG 结果
- `uv run pytest tests/test_agent.py -x -v` 回归通过

**范围边界**：
- 不升级 Supervisor 模式（Plan-04）
- 直接用当前单 Agent ReAct

---

## Plan-04：多步推理（Supervisor 升级）

**目标**：从单 Agent 升级为 Supervisor 模式，支持多步推理 + Checkpoint 中断恢复。

**交付物**：
- AgentState 扩展
- 三个 Worker Agent（Product / Order / Policy）
- Supervisor Node（LLM 循环决策）
- LangGraph Checkpoint（SQLite 持久化）
- Graph 组装 + 兼容层

**验收标准**：
- "iPhone15 降价了能退差价吗" 4 轮多步推理走通
- 同 session_id 第二次对话恢复历史
- 超过 10 轮强制结束
- 已有 Agent 测试回归通过

**范围边界**：
- 保留 CustomerServiceAgent 接口兼容
- 不实现 API（Plan-05）

---

## Plan-05：API 化

**目标**：所有功能通过 HTTP API 暴露。

**交付物**：
- FastAPI 骨架（main.py + schemas + CORS）
- POST /api/agent/chat + GET /api/trace/{id}
- POST /api/eval/run + GET /api/eval/metrics
- POST /api/kb/upload + GET /api/kb/documents
- GET /api/settings

**验收标准**：
- `curl POST /api/agent/chat -d '{"query":"你好"}'` 返回 200
- `curl POST /api/kb/upload -F "file=@policy.md"` 返回 chunk_count > 0

---

## Plan-06：可视化（Streamlit UI）

**目标**：完整 Web Demo 可操作。

**交付物**：
- Chat UI + Live Dissect（架构图动态高亮）
- Trace Dashboard（Flamegraph + 步骤详情）
- Metrics Dashboard（基础统计指标面板）
- Knowledge Base 页面（上传/列表/检索）
- Settings 页面

**验收标准**：
- 手动走通：上传文档 → 对话问 RAG 问题 → 看 Trace → 看指标面板

---

## Plan-07：打磨

**目标**：项目可展示。

**交付物**：
- 4 个 ADR 文档
- README（架构图 + 快速开始）
- Demo GIF 录制
- 全量测试 + ruff clean

**验收标准**：
- `uv run pytest && uv run ruff check .` 干净
- GitHub README 预览正常

---

## 依赖关系

```
Plan-01 ──→ Plan-02 ──┐
  │                     ├──→ Plan-05 ──→ Plan-06 ──→ Plan-07
  └─────→ Plan-03 ──→ Plan-04 ──┘
```

- Plan-02 依赖 Plan-01（KBRAG 基础管线）
- Plan-03 依赖 Plan-01 即可启动（不需要 Plan-02 的图检索）
- Plan-04 依赖 Plan-03：Supervisor 调度 PolicyAgent 需要 RAG
- Plan-05 依赖 Plan-04 + Plan-02：API 需要 Supervisor 和完整 RAG
- Plan-06 依赖 Plan-05：UI 消费 API

---

## 当前聚焦

正在执行 **Plan-01**。详细任务见 `tasks/todo.md`。
