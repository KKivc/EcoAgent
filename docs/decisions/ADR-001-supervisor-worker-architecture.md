# ADR-001: Supervisor-Worker Multi-Agent Architecture

## Status

Accepted

## Date

2026-07-24

## Context

EcoAgent 需要处理电商客服场景的多类用户意图：**商品咨询**（搜索、对比、推荐）、**订单查询**（状态、退换货、物流）和**政策答疑**（规则 RAG、会员权益）。此外，用户可能一次提问涉及多个意图（"帮我查一下订单，顺便问问退货政策"）。

设计要求：

1. **意图必须正确路由** — 商品工具不应接触订单数据，反之亦然
2. **Worker 必须逻辑隔离** — 每个 Worker 只能看到自己领域内的工具和 Prompt
3. **支持多意图混排** — 一条消息可触发多个领域的连续执行
4. **低置信度不派发** — LLM 路由置信度低时不应强行落到错误领域

候选方案：

| 方案 | 优点 | 缺点 |
|---|---|---|
| **单 Agent + 全量工具** | 实现最快 | 工具选择面太大，LLM 容易误选工具；无隔离；展示太简单 |
| **AutoGen / CrewAI** | 内置多 Agent 模式 | 抽象层太厚，面试展示时"黑盒"多；依赖不易控制 |
| **LangGraph Supervisor-Worker** | 图结构天然可展示；隔离清晰；LangGraph ≥ 0.4 稳定；Python 生态一致 | 需要自己实现路由逻辑和状态管理 |
| **手写编排** | 完全可控 | 工作量过大，缺少成熟的图执行引擎 |

## Decision

采用 **LangGraph Supervisor-Worker 多 Agent 架构**。

架构由三个核心组件组成：

### Supervisor（路由引擎）

一个 LLM 驱动的路由节点，基于用户输入的意图和历史对话，输出 JSON 格式的决策：

```json
{"decision": "order", "confidence": 0.92}
```

路由结果分为五类：

- `product` / `order` / `policy` — 单意图，直接派发对应 Worker
- `mixed` — 多意图，输出 `plan` 字段描述执行顺序
- `general` — 闲聊/问候，跳过 Worker，直通 Synthesize 节点

**置信度阈值**：低于 0.4 的业务意图不派发 Worker，降级为 Synthesize 自然回复。这防止了 LLM 路由不确定时强行进入错误领域。

### Worker（领域 Agent）

三个独立的 ReAct Agent，每个 Worker 拥有：

- **独立 Prompt 上下文**（product / order / policy 各自一套 system prompt）
- **限定的 Tool 集合**（各 Worker 只能看到自己领域内的工具）
- **独立的执行约束**（最大 15 轮 ReAct、8000 token 上限）
- **共享的 Memory Tool**（save_message / recall / get_user_profile，只读共享）

Worker 之间的工具是完全隔离的——OrderAgent 无法调用 product_search，即使 LLM 产生了错误的工具调用。

### Synthesize（合成节点）

Worker 执行完毕后，将所有结果合并为最终回复。对于 `mixed` 多意图场景，它会综合多个 Worker 的输出做自然语言融合。

### 图执行流程

```
用户输入 → EntityExtract → SupervisorRouter → ProductAgent
                                              → OrderAgent
                                              → PolicyAgent
                                              → Synthesize → 回复
```

LangGraph 的 `StateGraph` 管理所有节点间的条件路由和状态传递。Supervisor 最大 10 次路由循环作为安全熔断。

## Alternatives Considered

### 单 Agent + 全量工具（Rejected）
- 所有工具注册在一个 Agent 中，依赖 LLM 从几十个工具中自行选择
- Prompts 文件之间没有隔离边界
- **风险**：意图模糊时容易跨域调用工具（例如在商品咨询中误查订单）
- **面试展示**：架构过于简单，无法体现多 Agent 编排能力

### AutoGen / CrewAI（Rejected）
- 提供了多 Agent 对话模式，但抽象层级高，Agent 间通信机制不透明
- PyPI 依赖链深，与已有 LangGraph 版本可能冲突
- **面试展示**：评审者需要了解额外框架知识才能理解架构

### 手写编排（Rejected）
- 需要自己实现图执行、状态管理、条件路由
- 工作量大且易出错，属于"不必要地重新发明轮子"

## Consequences

### Positive

- 每个 Worker 的 Prompt 和工具都可独立演进，不影响其他领域
- 多意图场景（mixed）可以串行调度多个 Worker，结果统一合成
- 图结构天然适合在 UI 中做 Live Dissect 展示——每个 Node 的执行过程、耗时、工具调用都可追踪
- LangGraph 的检查点（Checkpoint）支持后续扩展人肉审批、断点恢复

### Negative

- 需要维护路由 LLM 的 prompt 质量和置信度阈值，阈值太低→错误派发，太高→过度降级
- 三个 Worker 共享同一个 LangGraph 图，Worker 间状态隔离需要靠 State 规范约定
- 比起单 Agent，多了一次 LLM 路由调用（增加 ~200ms 延迟）

### Mitigations

- 置信度阈值从 0.6 下修到 0.4（见 535e858），降低过度降级
- 不同 Worker 通过不同的 `worker_name` 前缀区分 node，图构建时动态生成
- 路由 LLM 的响应通过 JSON 模式约束 + fallback 关键字匹配双重保障

## References

- [Spec Master: Agent Layer](docs/specs/spec-00-master.md)
- [Graph 构建实现](ecoagent/agent/graph.py)
- [Supervisor 路由实现](ecoagent/agent/supervisor.py)
- [Worker 实例代码](ecoagent/agent/customer_service.py)
