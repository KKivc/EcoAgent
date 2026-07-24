# ADR-005: Full-Chain Trace System & Live Dissect

## Status

Accepted

## Date

2026-07-24

## Context

EcoAgent 是一个多 Agent 协作系统——用户的一次提问可能触发路由、多个 Worker 的 ReAct 循环、工具调用、RAG 检索。这对**可观测性**提出了挑战：

1. **面试官需要在 5 分钟内理解 Agent 的内部执行过程** — 这是简历 Demo 的硬性需求
2. **调试时需要在"黑盒"执行中定位问题** — 哪个 Worker 耗时过长？哪个工具调用失败？
3. **Mertics 需要可量化** — 平均响应时间、token 消耗、路由分布

设计要求：

- 每步推理都可回溯——路由决策、Worker 执行、工具调用的输入/输出/耗时
- Live Dissect——聊天页面中实时展开推理步骤，不需要切换到单独的面板
- Trace 数据独立于模型存储——LLM 的流式响应不影响 Trace 收集
- 轻量级——不要引入 OpenTelemetry 这样重的可观测性框架

## Decision

采用 **TraceStore + TraceStep 数据结构 + Live Dissect UI** 的轻量级可观测方案，不依赖任何外部可观测基础设施。

### TraceStep 数据结构

每个 Agent 节点的执行记录为一个 `TraceStep`：

```
TraceStep
├── node_name      # Router / ProductAgent / Synthesize
├── node_type      # router / agent / tool / response
├── input          # LLM 的输入（截断至 1500 字）
├── output         # LLM 的输出（截断至 1500 字）
├── tool_calls[]   # 本轮调用的工具列表（name / args / result / latency_ms）
├── rag_results[]  # RAG 检索记录（query / chunks[] / latency_ms）
├── latency_ms     # 本步耗时
├── token_count    # 本步消耗的 token 数
├── model          # 使用的模型名
├── error          # 异常信息（如有）
└── timestamp      # 时间戳
```

整个请求的所有 `TraceStep` 聚合成一个 `AgentTrace`：

```
AgentTrace
├── trace_id         # 唯一追踪 ID
├── user_query       # 用户原始输入
├── final_response   # 最终回复
├── steps[]          # 所有 TraceStep
├── total_latency_ms # 总耗时
├── total_tokens     # 总 token 消耗
├── agent_type       # single / multi
└── eval_score       # LLM-as-Judge 可选的评估得分
```

### TraceStore（内存存储）

- 使用 `dict[str, AgentTrace]` 做内存存储，trace_id 为 key
- 提供 `save()` / `get()` / `list_recent()` / `get_metrics()` 接口
- `get_metrics()` 聚合出统计数据：总调用次数、平均耗时、按路由的 token 分布
- **无持久化**：Trace 数据仅保存在内存中，进程重启后丢失（Demo 场景可接受）
- 通过 FastAPI 端点暴露：`GET /api/trace/{trace_id}`、`GET /api/metrics`

### Live Dissect（Streamlit UI）

聊天主页右侧的实时追踪面板，功能：

1. **步骤展开** —— 每个 TraceStep 可点击展开，显示输入/输出/工具调用详情
2. **耗时标识** —— 每个步骤右侧显示毫秒级耗时
3. **节点类型着色** —— router / agent / tool / response 不同颜色区分
4. **状态指示** —— 当前执行中的步骤高亮，完成后转为绿色
5. **错误标记** —— 出错步骤红色标记

数据的获取方式：聊天请求时，前端轮询 `GET /api/trace/{thread_id}` 获取最新 Trace。

### Token Budget 跟踪

Worker ReAct 循环中内置 Token Budget 监控：

- 每个 Worker 上限 8000 token
- Supervisor 上限 10 次循环
- Token 计数记录在 TraceStep 中，可在 Live Dissect 中看到

## Alternatives Considered

### OpenTelemetry（Rejected）
- 功能强大但过于重型，Demo 项目不需要分布式追踪（单进程）
- 需要 Collector + Exporter 配置，增加运维复杂度
- **决策**：自定义轻量级 TraceStep 数据结构，完全满足单进程可观测需求

### 使用 LangChain Callbacks（Rejected）
- LangGraph 的运行可以通过 Callback 收集，但 API 不稳定且在流式场景有兼容问题
- 自定义 TraceStep 让数据模型完全由项目控制，不依赖 LangChain 的版本变动
- **决策**：在 Agent 节点中手动埋点，将创建/追加 TraceStep 作为节点逻辑的一部分

### 数据库持久化 Trace（Rejected）
- 持久化需要 schema 设计和写入优化，面试 Demo 不需要
- 内存存储 + FastAPI 端点已经满足演示和调试需求
- **决策**：`dict` 内存存储，进程重启即丢失

## Consequences

### Positive

- Trace 数据模型完全契合 Agent 架构——每个 Node 执行对应一个 TraceStep
- Live Dissect 是面试 Demo 的亮点功能——评审者可以在聊天页直接看到"Agent 是怎么思考的"
- 轻量级实现：整个 Trace 系统只有 1 个文件（trace.py）+ 1 个端点（trace route）
- Metrics 聚合与 Trace 共享同一份数据源，不需要额外的指标采集

### Negative

- 内存存储：Trace 数据重启丢失，长期会话的追溯无法做到
- 手动埋点：在每个 Agent 节点中需要显式调用 trace 记录，容易遗漏（如果新增节点忘记埋点）
- 每次请求结束后才写入 trace，执行中日志仅在 Streamlit 轮询时可见

### Mitigations

- 新增节点如果无 Trace 输出，会在 Live Dissect 显示为"未追踪步骤"——通过代码审查捕获
- `_node_timing` 装饰器自动记录节点耗时和开始/结束时间，减少手动埋点遗漏
- 内置 `/api/metrics` 端点提供概要数据，即使 Trace 丢失也能看到聚合指标

## References

- [TraceStep / AgentTrace 数据结构](ecoagent/infra/trace.py)
- [Agent 节点埋点逻辑](ecoagent/agent/graph.py)
- [Trace API 端点](ecoagent/api/main.py)
- [Live Dissect Streamlit UI](ui/)
