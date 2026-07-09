# EcoAgent — 实施计划

> 基于 Spec-00-Master，Phase 2（Plan）产物

---

## 依赖图

```
Phase 1（基础设施 + Agent 核心 + API）
┌─────────────────────────────────────────────────────┐
│                                                     │
│  S00 ──────────────────────────────────────────────┐│
│  项目初始化                                         ││
│  无前置依赖                                         ││
│  ↓              ↓              ↓                    ││
│  S01            S04            S05                  ││
│  Infra层        数据层          RAG子系统            ││
│  (LLM/Trace/    (SQLite模型/    (Parser/Chunker/    ││
│   Memory/       Mock数据/       Embedding/          ││
│   Prompt)       seed脚本)       VectorStore)        ││
│  ↓              ↓              ↓                    ││
│  S02 ───────────┤              │                    ││
│  Tool Registry  │              │                    ││
│  ↓              │              │                    ││
│  S03 ←──────────┘              │                    ││
│  Agent 图                      │                    ││
│  (Router/TaskP/                │                    ││
│   Dispatch/Resp)               │                    ││
│  ↓                             │                    ││
│  S03b                          │                    ││
│  FastAPI API                   │                    ││
│  (REST 层，暴露 Agent)          │                    ││
│  ←─────────────────────────────┘                    ││
└─────────────────────────────────────────────────────┘

Phase 2（RAG + Agent 完善）
┌─────────────────────────────────────────────────────┐
│                                                     │
│  S03b ───────────────────────┐ S05 ──────────┐     │
│                              ▼               ▼     │
│  S06 ◄────────────────────────────────────────┘    │
│  Policy Agent + RAG 集成                            │
│                                                     │
│  S03b ───▶ S07（Product/Order Agent 完整工具链）    │
│  S06 ───▶ S07  (依赖政策能力就绪)                    │
│                                                     │
│  S01 ───▶ S08（Memory Manager）                     │
│  S04 ───▶ S08 (依赖用户数据结构就绪)                  │
│                                                     │
│  依赖关系：                                          │
│  S06 需要 S03b(API) + S05(RAG)                      │
│  S07 需要 S03b(API) + S06(Policy Agent)             │
│  S08 需要 S01(Trace/Memory 接口) + S04(用户数据)     │
└─────────────────────────────────────────────────────┘

Phase 3（UI + 评估 + 打磨）
┌─────────────────────────────────────────────────────┐
│                                                     │
│  S03b ──▶ S09（Chat UI + Live Dissect）             │
│  S07 ───▶ S09                                       │
│                                                     │
│  S03b ──▶ S10（Trace Dashboard）                    │
│                                                     │
│  S07 ───▶ S11（架构对比集成进 Evaluation）            │
│  S03b ──── S11                                       │
│                                                     │
│  S07 ───▶ S12（Agent Evaluator + Eval Panel）        │
│  S08 ───▶ S12                                       │
│                                                     │
│  S03b ──▶ S13（Knowledge Base UI）                  │
│  S06 ───▶ S13                                       │
│                                                     │
│  S01-S13 ▶ S14（ADR + README + Demo GIF + 打磨）     │
└─────────────────────────────────────────────────────┘
```

---

## 并行可能性

| 阶段 | 可并行 | 说明 |
|---|---|---|
| Phase 1 | S01 ↔ S04 ↔ S05 可并行 | 三个方向独立，在 S03/S06 汇合 |
| Phase 1 | S01 → S02 → S03 → S03b 串行 | Agent 核心链 + API，必须顺序 |
| Phase 2 | S06、S07、S08 三者独立可并行 | 汇合点在 Phase 3 |
| Phase 3 | S09、S10、S11、S12、S13 全部独立可并行 | 各自依赖就绪后独立开发 |
| Phase 3 | S14 靠最后 | 所有模块到位后才能写 README 和 GIF |

---

## 风险和缓解

| 风险 | 概率 | 影响 | 缓解 |
|---|---|---|---|
| LangGraph 动态分发逻辑复杂 | 中 | 高 | 先做固定路由（router → 固定 agent），再升级为动态 |
| FastAPI 跨域问题/Streamlit SSE 限制 | 低 | 中 | Streamlit 用 requests 调用 FastAPI，同域部署 |
| LLM-as-Judge 打分没区分度 | 中 | 中 | 先小样本测试，调整 eval prompt |
| Redis 在 Windows 上不好装 | 中 | 低 | fakeredis 兜底，用户无感 |
| uv 某些 windows 依赖编译失败 | 低 | 低 | 退回 pip 或找 wheel 版本 |

---

## 验证检查点

| 检查点 | 时机 | 验证内容 |
|---|---|---|
| CP1 | S00 完成 | `uv sync && uv run pytest -x -v && uv run ruff check .` |
| CP2 | S03 完成 | Agent 端到端可跑（至少 router → dispatch → response 走通） |
| CP2b | S03b 完成 | `curl /api/agent/chat` 返回 Agent 回答 |
| CP3 | S05 完成 | pdf/word/markdown 三格式解析 + 检索可用 |
| CP4 | S07 完成 | 三种 Agent 完整工具链走通 |
| CP5 | S08 完成 | 短期记忆 + 长期记忆均生效 |
| CP6 | S10 完成 | Trace Dashboard 可见 |
| CP7 | S12 完成 | Evaluator 出指标 |
| CP8 | S14 完成 | 全项目可展示 |
