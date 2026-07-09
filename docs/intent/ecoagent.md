# EcoAgent — Intent Document

> Confirmed: 2026-07-09
> Source: `/interview-me` session → `/idea-refine` session

## 一句话定位

一个电商客服 Multi-Agent 简历 Demo 项目——Agent 是核心，RAG 是 Agent 的一个工具能力。

---

## 核心信息

| 维度 | 内容 |
|---|---|
| **Outcome** | 展示架构设计能力（Tool 抽象层 / Multi-Agent 编排 / 可拔插组件） + 工程落地能力（全链路 Trace / 自动评估 / Memory 管理 / Prompt 管理） + 多格式文档解析与检索 |
| **User** | 简历面试官——通过 GitHub 链接了解项目，能在 Web Demo 中看到架构设计和技术深度，5 分钟内理解 Multi-Agent 的设计思想 |
| **Why now** | 需要一份独立的仓库来展示 Agent 架构设计能力 |
| **Success** | 4 周内代码能跑通、Agent 多步推理 + 动态分发可见、Trace Dashboard 可回放每一步、Contrast Demo 有对比数据、GitHub repo 结构清晰、README 有架构图 |
| **Constraint** | Mock 数据（不接真实 API）；Streamlit UI；工具以 Demo 可用为度，不做工业级 |

## 架构概览

```
Streamlit UI Layer
├── Chat Page (主页)          ← Agent 对话 + Live Dissect 侧边
├── Trace Dashboard           ← Flamegraph / Token 瀑布 / Step 卡片
├── Contrast Demo             ← 场景对比 (Simple vs Medium vs Complex)
├── Evaluation Panel          ← LLM-as-Judge 指标
└── Knowledge Management      ← 政策文档上传 / 浏览

LangGraph Layer
└── Router → Task Planning → Dynamic Dispatch
      ├── Product Agent (商品搜索/对比/推荐)
      ├── Order Agent (订单查询/退换货/物流)
      └── Policy Agent (政策 RAG / 会员权益)
    → Response

Self-Implemented Layer
├── Tool Registry          (Product / Order / Logistics / Policy / Membership)
├── Agent Trace            (Step-by-step 全链路追踪，类似 LangSmith)
├── Memory Manager         (Redis 短期会话 + SQLite 用户画像 + ChromaDB 长期事实记忆)
├── Prompt Manager         (router / product / order / policy / evaluator)
├── Agent Evaluator        (LLM-as-Judge)
└── Policy RAG             (解析文档 → 切分 → 向量检索)

Data Layer
├── SQLite       (商品 / 订单 / 用户 / 物流 mock 数据)
├── ChromaDB     (政策文档 + 长期事实记忆向量库)
└── Redis        (会话上下文缓存)
```

## Out of Scope

Reflection Node；ReAct Prompt Builder（已过时）；真实电商接口对接；生产级高可用；用户认证系统；PyPI 发布；Docker/K8s 部署；i18n 多语言支持；WebSocket 流式对话；完整多 Tool 错误重试。
