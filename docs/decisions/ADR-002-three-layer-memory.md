# ADR-002: Three-Layer Memory System (L1/L2/L3)

## Status

Accepted

## Date

2026-07-24

## Context

EcoAgent 需要在多轮对话中管理记忆。电商客服场景有三个层次的记忆需求：

1. **即时上下文** — 当前对话中用户刚刚说了什么（过去几条消息）
2. **执行状态** — 当前请求的意图、实体（如订单号/商品名）、工具调用结果、推理轨迹
3. **长期画像** — 用户的历史偏好、跨会话的记忆（例如"用户上次说喜欢华为手机"）

设计要求：

- **L1（短期会话）**：读写快，适合频繁 append/trim，按 thread_id 隔离
- **L2（State 工作区）**：每次请求的生命周期，结构化存储意图/实体/执行记录
- **L3（长期记忆）**：跨会话持久化，支持语义检索（"查一下用户对什么品牌感兴趣"）
- 三层需要协调配合，但又各自独立，互不阻塞

## Decision

采用三层记忆架构，每层独立存储、不同的查询模式：

### L1: Short-Term Memory — Redis / fakeredis

- 基于 Redis List 结构的 FIFO 会话存储
- 每条消息存储为 JSON blob（msg_id / role / content / timestamp）
- **FIFO 裁剪**：保留最近 20 条消息，超出即 trim
- **自动降级**：Redis 不可用时无缝切换到 fakeredis（内存模拟），开发/测试零配置
- 查询模式：按 thread_id 获取最近 N 条消息（get_history）

### L2: Working Memory — LangGraph State

- 存储在 LangGraph 的 `SupervisorState` 中
- 结构包含：`intent`（意图+置信度）、`entities`（实体列表）、`plan`（多意图执行计划）、`times`（循环计数）、`working_memory`（MemoryTool 写入的当前轮次上下文）
- **生命周期**：仅限单次请求，请求结束后 L2 数据被序列化到 L3 或丢弃
- 不依赖任何外部存储，全部在内存中传递

### L3: Long-Term Memory — ChromaDB + BM25 混合检索

- **存储**：LLM 从对话中蒸馏出的结构化记忆（extracted_fact / preference / constraint 等类型）
- **检索**：同时走向量检索（ChromaDB embedding）和 BM25 关键字检索，通过 RRF（Reciprocal Rank Fusion）融合排序
- **写入时机**：每一轮对话结束后，由 `SessionDistiller` 调用 LLM 提取关键信息，写入 L3
- **跨会话**：同一用户的多个 thread 共享 L3，实现跨会话画像

### SessionDistiller（会话蒸馏）

这是连接 L2 → L3 的桥梁。每一轮对话完成后：

1. 将本轮 user_msg + assistant_msg 交给 LLM
2. LLM 提取出结构化的记忆片段（按 DISTILL_PROMPT 的格式约束）
3. 提取结果同时写入 ChromaDB（向量索引）和 BM25 索引（关键字索引）

## Alternatives Considered

### 单层全部 Redis（Rejected）
- 所有记忆混在一起，没有结构区分
- 语义检索需要 Redisearch 模块，不是所有 Redis 实例都支持
- 时序数据与语义数据用同一套 API，接口不清晰

### 仅 ChromaDB 做所有记忆（Rejected）
- 当前的对话上下文放在 ChromaDB 中查询延迟太高
- FIFO 裁剪（保留最近 20 条）用 ChromaDB 做过于笨重
- 执行状态（intent / entities）不适合向量化存储

### 用关系数据库做长期记忆（Rejected）
- 用户偏好是非结构化文本，用 SQL 查询模糊意图太困难
- 语义搜索需要额外的全文索引
- 与 RAG 的 ChromaDB 向量检索能力重复

## Consequences

### Positive

- 三层分工清晰：L1 负责快速读写（Redis FIFO）、L2 负责请求内状态（内存）、L3 负责跨会话知识（向量+稀疏检索）
- 每层可独立降级：Redis → fakeredis、ChromaDB → 空操作、BM25 → 跳过
- SessionDistiller 的 LLM 提取机制产生了**结构化记忆**，比原始对话历史更易被下游使用
- L3 与 RAG 共享同一套 ChromaDB 基础设施

### Negative

- 三层记忆的查询需要协调：构建 Prompt 时需要从 L1 + L3 分别获取数据再合并
- SessionDistiller 增加了每一轮对话后的 LLM 调用成本
- ChromaDB 的持久化路径需要管理（`data/chromadb/`），多进程访问需注意

### Mitigations

- PromptManager 统一拼接三层记忆，超 token 预算时自动压缩早期 L1 内容为 JSON 概要
- SessionDistiller 的 LLM 调用是异步 fire-and-forget，不阻塞主流程
- ChromaDB 的 `Collection` 按 thread_id 分区，避免不同用户的数据串扰

## References

- [ShortTermMemory 实现](ecoagent/infra/memory.py)
- [SupervisorState 定义](ecoagent/agent/state.py)
- [SessionDistiller 实现](ecoagent/memory/distiller.py)
- [HybridRetriever（L3 检索）](ecoagent/memory/hybrid_retriever.py)
- [BM25 索引](ecoagent/memory/bm25_index.py)
- [MemoryTool](ecoagent/tools/memory.py)
