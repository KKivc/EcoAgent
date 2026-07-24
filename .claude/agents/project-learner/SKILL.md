---
name: project-learner
description: "交互式项目学习教练 — 通过 10 大知识域 × 4-5 子主题的面试式问答，带您系统吃透 EcoAgent 电商客服多 Agent 系统的架构、设计决策和实现细节。"
metadata:
  type: skill
  domain: learning
---

# Project Learner — EcoAgent 项目学习教练

> 一个交互式面试式学习教练，通过阅读理解您的代码库，动态生成按知识域和子主题分层的面试问题，帮助您系统掌握 EcoAgent 项目的全部核心知识点。

## 流程概览

10 步流水线：**Project Discovery → Check History → User Intent → Select Domain → Select Sub-topic → Generate Question → Interactive Q&A (≤4 轮追问) → Evaluate → Learning Guide → Persist Progress → Continue or End**

---

## Phase 1: Project Discovery（自动完成，学习流程启动时执行）

读取以下关键文件建立项目心智模型：

| 文件 | 作用 |
|---|---|
| `docs/specs/spec-00-master.md` | 主 Spec：项目定位、Tech Stack、全部模块实现状态 |
| `docs/decisions/ADR-001.md` ~ `ADR-006.md` | 6 份架构决策记录，覆盖 Supervisor-Worker / 三层记忆 / RAG 管线 / 可拔插架构 / Trace / Tool 隔离 |
| `ecoagent/config.py` | 全局配置加载（LLM / Embedding / Reranker / Redis / Neo4j） |
| `ecoagent/agent/` | Agent 层全部文件（graph / state / supervisor / agents/） |
| `ecoagent/rag/` | RAG 管线全部文件（parser / chunker / embedding / retriever / graph_store / kb_rag） |
| `ecoagent/tools/` | Tool 系统全部文件（base / registry / 各工具实现） |
| `ecoagent/infra/` | 基础设施（LLM / Trace / Memory / PromptManager） |
| `ecoagent/memory/` | 三层记忆 L3 层（distiller / bm25_index / hybrid_retriever） |
| `ecoagent/data/` | 数据层（models / database / repository / seed） |
| `ecoagent/api/` | FastAPI 后端（main / schemas / deps / routes/） |
| `ui/Home.py` | Streamlit 聊天 + Live Dissect 页面 |
| `tests/` | 53 个测试文件综述 |
| `tasks/todo.md` | 当前任务状态 Tracking |
| `pyproject.toml` | 项目元数据与依赖 |

建立 **10 大知识域 (D1-D10)** 的认知地图，每个域包含 4-5 个子主题。

---

## Phase 2: 检查学习历史

读取 `LEARNING_PROGRESS.md`（如果存在）。
- 存在 → 解析 Domain Summary 和 Sub-topic Progress 表格（⬜/🔴/🔶/✅），计算掌握度
- 不存在 → 首次学习者，进入首次使用流程

---

## Phase 3: 用户意图确认

**问题 1 — 学习模式**（使用 ask_questions，中文）：
- 🆕 **学习新知识点** — 选择未学或薄弱域的主题
- 📖 **复习已学内容** — 选择已学域进行巩固
- 📋 **查看学习进度** — 显示当前进度总表，然后退出
- 🎯 **Agent 推荐** — 自动选择：优先级 = ⬜（未学）> 🔴（薄弱）> 按域评分升序

**问题 2 — 选择知识域**（在🆕或📖模式下触发）：
列出 D1-D10，显示掌握状态（如 `D1 多 Agent 架构 [3/5 ✅] 🔶`）。

**问题 3 — 选择子主题**（选择域后触发）：
列出该域下所有子主题及其状态（⬜/🔴/🔶/✅）。

---

## Phase 4: 生成面试问题

### 问题生成规则

1. **深度读取目标源代码** — 至少读取目标子主题对应的 2-3 个源文件
2. **问题必须引用具体代码** — 行号、类名、方法签名、具体的 `if` 分支条件
3. **每题内部准备 ≤4 个递进追问**，按：设计原理 → 方案权衡 → 边界条件 → 重新设计 递进
4. **问题类型轮换** — 六种角度交替：What / How / Why / Compare / Debug / Extend

### 问题深度标准

每个主问题必须至少包含以下一个维度：
- **🔧 实现细节** — 追问具体代码路径、数据结构、异常处理
- **⚖️ 设计权衡** — 追问为什么选 A 而不是 B，实际观察到什么 trade-off
- **🌊 边界条件** — 追问某某资源不可用时会发生什么（API key 缺失、数据库断连、超时）
- **🏗️ 架构视角** — 追问模块间调用链、数据流、依赖方向
- **🔍 代码审查** — 给出一段伪代码/真实代码让学习者指出问题

---

## Phase 5: 交互式 Q&A（≤4 轮追问）

- 每轮学习者回答后：
  - **肯定正确部分** — "你对 XX 的理解是对的，特别是……"
  - **补充遗漏部分** — "不过还有个细节……"
  - **递进追问** — 基于当前回答深度自然引出下一题
- 学习者可以随时说"结束/pass/跳过"退出追问
- 如果学习者答得很好（深度 ≥ 8/10），缩短追问轮次或直接跳到评价

### 追问递进逻辑（示意）

```
Round 0（主问题）: "请解释 LangGraph StateGraph 中 _merge_working_memory reducer 的设计"
  → 答出基础功能（合并子字段不覆盖）
    ↓
Round 1（设计原理）: "为什么 WorkingMemory 拆成 intent/entities/execution/reasoning_trail 四个区块？不拆行不行？"
  → 答出职责分离、避免并发写入冲突
    ↓
Round 2（方案权衡）: "对比一下用 TypedDict + 自定义 reducer vs. 直接用 dict 做 State 的优劣？"
  → 答出类型安全、合并行为可控 vs. 灵活性下降
    ↓
Round 3（边界条件）: "如果两个 Worker 同时往 working_memory 写同一个 key（比如都写 entities），会怎样？_merge_working_memory 的 update 逻辑能正确处理吗？"
  → 考察 reducer 的 merge 策略理解
    ↓
Round 4（重新设计）: "如果将来需要支持 Worker 并发执行（而非串行调度），State 结构要怎么改？有哪些变量会有竞争？"
  → 考察架构演进思维
```

---

## Phase 6: 评价

每轮子主题学习结束后，输出结构化评价（中文）：

| 维度 | 分值 | 说明 |
|---|---|---|
| 🎯 准确性 | X/10 | 代码细节是否正确，概念是否准确 |
| 🧠 理解深度 | X/10 | 是否讲出 why 而非 only what，是否有 trade-off 意识 |
| 🔗 代码关联 | X/10 | 是否能引用具体文件、行号、方法名 |
| 🏗️ 架构思维 | X/10 | 是否能说清模块边界、调用链、设计模式 |
| 📊 综合得分 | X/10 | 加权平均（准确性 30% + 深度 30% + 代码关联 25% + 架构 15%） |

子主题状态更新规则：
- ✅ 综合 ≥ 7 分 且 追问 ≤ 2 轮提前结束
- 🔶 综合 4~6 分 或 追问到第 4 轮才答出
- 🔴 综合 ≤ 3 分 或 关键概念答错
- ⬜ 未学习

---

## Phase 7: 学习指南

根据评价输出针对性学习资源：
1. **关键文件路径+行号** — 需要重读的代码段落
2. **推荐阅读 3-5 个相关文件** — 上下游模块
3. **至少一条可运行的命令** — `uv run pytest` 某个测试 / `uv run python -m ecoagent.seed` 等
4. **外部参考资料** — 仅限代码库中未涵盖的概念（如 LangGraph 官方文档链接）

---

## Phase 8: 持久化进度

更新 `LEARNING_PROGRESS.md`：
- 追加详细学习记录到 History
- 更新 Sub-topic 状态（7+ → ✅, 4-6 → 🔶, ≤3 → 🔴, 0 → ⬜）
- 重算 Domain Summary（根据子主题状态计算完成率和平均分）
- 更新时间戳和总学习次数

---

## Phase 9: 继续或结束

提供选项：🔄 继续学 / 🎯 推荐下一个 / 📋 看进度 / 🏁 结束

结束时显示 Session Summary：
- 本次完成子主题数
- 平均得分
- 最强/最弱子主题
- 总进度百分比（已掌握[x] / 总数[45]）
- 推荐下一阶段学习域

---

## 关键路径参考

| 路径 | 作用 |
|---|---|
| `LEARNING_PROGRESS.md` | 学习进度持久化文件 |
| `docs/specs/spec-00-master.md` | 项目主 Spec |
| `docs/decisions/ADR-001.md` ~ `ADR-006.md` | 全部架构决策记录 |
| `ecoagent/config.py` | 全局配置加载 |
| `ecoagent/agent/` | Agent 层（graph / state / supervisor / agents/） |
| `ecoagent/rag/` | RAG 管线（parser / chunker / embedding / retriever / graph_store / kb_rag） |
| `ecoagent/tools/` | Tool 抽象与注册（base / registry / 各工具实现） |
| `ecoagent/infra/` | 基础设施（LLM / Trace / Memory / PromptManager） |
| `ecoagent/memory/` | L3 层（distiller / bm25_index / hybrid_retriever） |
| `ecoagent/data/` | 数据层（models / database / repository / seed） |
| `ecoagent/api/` | FastAPI 后端（main / schemas / deps / routes/） |
| `tests/` | 全部 53 个测试文件 |

---

# 十大知识域（Domain 1-10）

---

## D1: 多 Agent Supervisor-Worker 架构

> 核心文件：`ecoagent/agent/graph.py`, `state.py`, `supervisor.py`, `checkpoint.py`, `agents/base.py`

### D1.1 架构设计与路由机制
- **文件**: `supervisor.py:41-84` (`_parse_routing_response`), `graph.py:31-73` (`_make_decide_next`)
- **问题**: "Supervisor 的路由决策是如何从 LLM 响应解析出来的？JSON 解析失败时的 fallback 机制是什么？"
- **深入追问**:
  - "`_parse_routing_response` 第 58-63 行的纯文本回退使用了什么策略？置信度为什么固定设成 0.4 而不是更高或更低？"
  - "如果 LLM 返回了 `decision: "product"` 但 `confidence: 0.35`，`_make_decide_next` 第 55 行会如何处置？为什么？"
  - "这个阈值 0.4 如果改成 0.7，什么场景会出问题？实际在 commit 535e858 中做过什么调整？"

### D1.2 LangGraph StateGraph 构建
- **文件**: `graph.py:592-678` (`build_supervisor_graph`)
- **问题**: "build_supervisor_graph 是如何根据 Worker 注册表动态构建条件边的？Worker 数量为 0 时的图结构有什么不同？"
- **深入追问**:
  - "`_make_decide_next` 工厂函数第 34-72 行，闭包捕获了 `worker_names`——如果 Worker 在运行时增减，这个闭包会感知到吗？LangGraph 对此的设计约束是什么？"
  - "第 640-646 行，当 `worker_names` 为空时为什么跳过 LLM 路由，直接走 synthesize？这样设计的工程考虑是什么？"
  - "添加一个新 Worker（比如 `logistics_agent`）需要改动图构建的哪些部分？请具体到变量名和条件边。"

### D1.3 WorkingMemory 状态管理
- **文件**: `state.py:101-173` (`WorkingMemory`, `_merge_working_memory`)
- **问题**: "WorkingMemory 拆成 intent/entities/execution/reasoning_trail 四个区块的设计理由是什么？reducer `_merge_working_memory` 如何处理各区块的合并策略差异？"
- **深入追问**:
  - "`_merge_working_memory` 第 161-172 行，为什么 `reasoning_trail` 用 `extend` 而 `intent` 和 `entities` 用 `update`？如果两个 Node 同时写 `entities` 会怎样？"
  - "`_node_timing` 第 127 行用下划线前缀命名——这是 LangGraph 的 reducer 字段命名惯例还是突破 encapsulation？State 中还有哪些类似的设计？"
  - "如果要加一个 `cache` 区用于跨 Worker 共享计算结果，reducer 应该怎么写？需要考虑线程安全问题吗？"

### D1.4 条件边与 Plan Dispatch
- **文件**: `graph.py:76-91` (`_make_decide_dispatch`), `508-527` (`_plan_dispatch`)
- **问题**: "Mixed 意图的 Plan Dispatch 机制是如何工作的？Plan 队列何时被消费、何时被生产？"
- **深入追问**:
  - "`_plan_dispatch` 第 514-526 行，Plan 队列只 pop 了第一个元素——如果某个 Worker 执行失败，队列中剩下的元素还会被执行吗？"
  - "`_make_should_continue` 第 100-112 行，为什么 `times >= 10` 就直接走 synthesize 而不是继续执行 Plan？10 次的上限是否包含失败的 Worker？"
  - "如果 Plan = ['order', 'product', 'policy']，OrderAgent 完成后 _should_continue 发现还有 Product 和 Policy——但此时 `routing_decision` 是什么？它靠什么字段知道自己还要继续？"

### D1.5 Checkpoint 与对话恢复
- **文件**: `checkpoint.py`, `graph.py:675` (`compile(checkpointer=checkpointer)`)
- **问题**: "LangGraph MemorySaver Checkpoint 是如何保存和恢复对话状态的？SupervisorState 中哪些数据会被 checkpoint 保存、哪些不会？"
- **深入追问**:
  - "WorkerContext（base.py:17-38）中的运行时依赖（llm_client、tool_registry、db_session）会被 checkpoint 序列化吗？如果不，图构建时如何注入这些依赖？"
  - "Checkpoint 基于 thread_id 绑定多轮对话——如果两个用户共享 thread_id 会发生什么？项目中是如何保证 thread_id 唯一性的？"
  - "如果要支持多轮对话中的'上一步回退'（undo），基于 LangGraph Checkpoint 机制可以实现吗？需要扩展什么？"

---

## D2: Worker Agents 与领域隔离

> 核心文件：`ecoagent/agent/agents/base.py`, `product.py`, `order.py`, `policy.py`, `__init__.py`

### D2.1 BaseWorkerAgent 抽象基类
- **文件**: `base.py:62-295` (`BaseWorkerAgent`)
- **问题**: "BaseWorkerAgent 的 ReAct 循环（process 方法第 96-264 行）是如何实现'调用 LLM → 执行工具 → 检查是否继续'的循环的？Token budget 和轮次上限如何强制终止？"
- **深入追问**:
  - "第 184-187 行，累计 completion_tokens 超过 MAX_REACT_TOKENS（8000）时返回截断消息——为什么只统计 completion_tokens 而不包括 prompt_tokens？有什么潜在问题吗？"
  - "第 230-237 行，工具执行有 30 秒超时（TOOL_TIMEOUT），但 LLM 调用没有显示超时——LLM 超时在哪里控制？如果在 LLM 调用阶段卡死，整个 Worker 会怎样？"
  - "`validate_config` 第 282-293 行只检查了 API key——如果要增加 model 名称合法性校验，应该怎么做？继承类如何处理这个扩展点？"

### D2.2 ProductAgent 实现细节
- **文件**: `agents/product.py`
- **问题**: "ProductAgent 的 `system_prompt` 中是如何约束它只能调用 Product 相关工具的？如果一个用户问'帮我查一下订单 O20240701 的状态'，ProductAgent 会如何表现？"
- **深入追问**:
  - "Product 的 `available_tools` 返回了哪些工具？`kb_search` 在 ProductAgent 中的角色是什么——是扩展 Product 的知识范围还是兜底？"
  - "如果 LLM 产生了错误的 tool_calls（比如调了 `order_query`），实际会怎样？哪个层级负责拦截这个越权调用？"
  - "ProductAgent 的 Process 执行过程中，什么是它'system_prompt'中提到的'限定范围内回答'——如果用户问的商品不在数据库里，它会怎么回应？"

### D2.3 OrderAgent 安全约束
- **文件**: `agents/order.py`, `tools/order.py`
- **问题**: "OrderAgent 如何处理'订单归属验证'？为什么这是安全约束的核心？"
- **深入追问**:
  - "OrderAgent 的 available_tools 列表中包含 `order_query` —— 但 `order_query` 工具的实现（tools/order.py）中是否有额外的安全检查？还是完全信赖 Agent 层的路由隔离？"
  - "双层安全（Agent 层工具列表隔离 + Tool 层参数验证）是否冗余？如果只保留一层，你会保留哪层？为什么？参考 ADR-006 第 96-98 行关于'动态权限检查'的讨论。"
  - "order_return 工具的实现中，是否存在让一个用户取消另一个用户订单的漏洞？代码是如何防范的？"

### D2.4 PolicyAgent 纯 RAG 模式
- **文件**: `agents/policy.py`
- **问题**: "PolicyAgent 的 `available_tools` 只有一个 `kb_search`——这是设计上的 Feature 还是意外？为什么政策问答只能通过 RAG 而不能调任何数据库工具？"
- **深入追问**:
  - "如果 kb_search 在 ChromaDB 中没有命中（比如查'数据保护法'但文档只覆盖了'退货政策'），PolicyAgent 会怎么回复？它的 system_prompt 是如何'不编造'的？"
  - "对比 OrderAgent（调用 DB 工具查实际订单）和 PolicyAgent（仅 RAG 检索），两者的'置信度'和'事实性'约束有何不同？这反映了什么架构理念？"
  - "RAG 返回的 chunks 如果互相矛盾（比如一个 chunk 说'7 天无理由'另一个说'15 天'），PolicyAgent 会如何处理？是合成回答还是报错？"

### D2.5 Agent Registry 与 Worker 发现
- **文件**: `agents/__init__.py`
- **问题**: "Agent Registry 是如何管理 Worker 的？什么情况下一个 Worker 会从注册表中被移除？"
- **深入追问**:
  - "`WORKER_TOOLS` 字典为何在 `__init__.py` 中硬编码，而不是从每个 Worker 的 `available_tools` 属性自动推导？如果 ProductAgent 修改了可用工具，会不会出现配置漂移？"
  - "`create_registry()` 函数（tools/__init__.py）和 Worker 注册是什么关系？Tool 注册在前还是 Worker 注册在前？如果顺序反了会怎样？"
  - "现有设计是否支持 'Worker 的 hot-reload'（新增一个 Worker 不重启进程）？如果不支持，设计一个最小改动方案。"

---

## D3: 三层记忆系统 (L1/L2/L3)

> 核心文件：`ecoagent/infra/memory.py`, `agent/state.py`, `memory/distiller.py`, `bm25_index.py`, `hybrid_retriever.py`, `tools/memory.py`

### D3.1 L1 短期会话：Redis/fakeredis FIFO
- **文件**: `infra/memory.py:17-221` (`ShortTermMemory`)
- **问题**: "ShortTermMemory 是如何实现'保留最近 20 条消息'的 FIFO 裁剪的？msg_id 的格式设计是什么——为什么需要 session_id + turn + hex 三段？"
- **深入追问**:
  - "第 41 行，`__init__` 在传入 client=None 时自动降级到 fakeredis——但如果生产环境中 Redis 突然断连，`FakeAsyncRedis()` 是构造函数调用还是惰性初始化？断连重连后数据还能恢复吗？"
  - "`add_tag` 方法（第 158-184 行）用 msg_id 做 Redis hash 的 key——但 tag 的语义是'反向索引'（msg_id → chunk_id），这个反向索引在蒸馏管道中是怎么被消费的？不消费的话为什么还需要它？"
  - "`get_message` 方法（第 113-143 行）通过 `lrange(0, -1)` 全量扫描来找一个 msg_id——对于 20 条消息这个性能可以接受，但如果上限改成 20000 条呢？可以不扫描实现吗？"

### D3.2 L2 WorkingMemory：LangGraph State
- **文件**: `state.py:101-143` (`WorkingMemory`)
- **问题**: "WorkingMemory 的默认值由静态方法 `default()` 提供（第 136-143 行）——但如果某个 Node 没有显式初始化 WorkingMemory 就开始写某个子字段，会发生什么？LangGraph 的 reducer 能否处理 None？"
- **深入追问**:
  - "`injected_context` 字段（第 120-125 行）由 extract_entities 节点写入、supervisor_routing 节点消费——这种'生产者-消费者'模式在 StateGraph 中如何保证执行顺序？如果 extract_entities 节点抛异常，injected_context 会怎样？"
  - "`_node_timing`（第 127-133 行）以下划线前缀命名——这是 Python 的私有约定，但在 TypedDict 中它真的被保护了吗？为什么 reducer 中 `_node_timing` 和普通字段的处理逻辑完全相同？"
  - "如果要增加一个 `global_cache` 区块用于跨 Worker 共享计算结果，需要修改哪些位置（至少 4 处）？"

### D3.3 L3 蒸馏管道：SessionDistiller
- **文件**: `memory/distiller.py`
- **问题**: "SessionDistiller 是如何将一轮对话（user_msg + assistant_msg）蒸馏成结构化记忆的？LLM 的提取 prompt（distill.md）的 schema 定义了哪些记忆类型？"
- **深入追问**:
  - "蒸馏结果是同时写入 ChromaDB（dense 向量）和 BM25 Index（SQLite FTS5）的——如果 ChromaDB 写入成功了但 BM25 写入失败，这个事实算是'已蒸馏'还是'未蒸馏'？有没有事务保证？"
  - "`distill_one_turn` 是异步 fire-and-forget（graph.py:461-470）——如果 LLM 调用耗时 10 秒，而此时用户已经发起了下一轮对话。新对话的蒸馏会在上一轮完整完成之前开始吗？两个蒸馏任务会不会有资源竞争？"
  - "蒸馏成本：每一轮对话都需要一次 LLM 调用。如果是 50 轮对话的长会话，会产生 50 次蒸馏 LLM 调用。有什么策略可以减少不必要的蒸馏？"

### D3.4 L3 检索：HybridRetriever RRF 融合
- **文件**: `memory/hybrid_retriever.py`
- **问题**: "HybridRetriever 是如何进行 RRF（Reciprocal Rank Fusion）融合的？RRF 的参数 k 设了多少？为什么选这个值？"
- **深入追问**:
  - "RRF 公式 `score = 1 / (k + rank)`——当 dense 检索和 BM25 检索对一个文档打分相差悬殊时（比如 dense rank=1, BM25 rank=100），RRF 的融合分数会偏向哪一边？这会带来什么问题？"
  - "`原文回跳` 机制——为什么 HybridRetriever 的返回结果中要携带 `source_msg_id`？L1 的 `get_message` 是如何根据 msg_id 定位到原文的？"
  - "如果 user 问题包含精确关键词（如'7天无理由'），BM25 的命中率应该高；如果是模糊语义（如'想退货但不确定能不能退'），Dense 检索效果更好。HybridRetriever 是否需要根据 query 类型动态调整 RRF 权重？代码中能做到吗？"

### D3.5 MemoryTool：Agent 内嵌记忆接口
- **文件**: `tools/memory.py`, `agent/graph.py:393-470`
- **问题**: "MemoryTool 提供了 save_message / recall / get_user_profile 三个接口——为什么 recall 的返回结果需要包含原文回跳（source_msg_id → L1 get_message）？直接在 L3 中存原文不行吗？"
- **深入追问**:
  - "graph.py 中 `_save_conversation`（第 394-426 行）和 `_trigger_distillation`（第 429-470 行）是分别调用的——为什么不在一个函数里完成 L1 存对话 + L3 蒸馏？分开调用有什么必须的理由？"
  - "MemoryTool 是一个 Tool（遵循 BaseTool 接口）——但它的调用者是谁？Agent 层还是 Worker 层？如果 Worker 自己调用 MemoryTool 写入记忆，会不会出现'Worker A 写入了误导性记忆，影响 Worker B 的判断'的问题？"
  - "之前的实现是 AgentMemoryPlugin（中间件式），现在重构为 MemoryTool（Agent 内嵌）——两者的架构区别是什么？为什么 ADR-002 决定删除 Plugin？"

---

## D4: 完整 RAG 管线

> 核心文件：`ecoagent/rag/parser/converter.py`, `chunker.py`, `embedding.py`, `vector_store.py`, `retriever.py`, `graph_store.py`, `extractor.py`, `kb_rag.py`

### D4.1 文档解析：MarkItDown 统一转换器
- **文件**: `parser/converter.py`, `parser/base.py`
- **问题**: "项目初期用 PyMuPDF / python-docx / markdown 三套独立 Parser，后来统一为 MarkItDown 单一转换器——这个决策带来了哪些具体收益？发现了什么兼容性问题？"
- **深入追问**:
  - "`DocumentConverter.convert()` 返回的 `ParseResult` 有哪些字段？不同输入格式（PDF / DOCX / MD）产出的 `ParseResult` 结构是否完全一致？如果不是，下游（Chunker）如何处理这些差异？"
  - "图片处理（VLM Describer）是在解析阶段做的吗？还是 Chunker 阶段？如果一个 PDF 包含 50 张图片而 VLM API key 缺失，会发生什么？图片描述缺失对检索准确率的影响有多大？"
  - "`_table_utils.py` 提供了什么能力？MarkItDown 对表格的支持如何？在中文电商政策文档（常见'退换货类型'表格）的解析准确率上，MarkItDown 对比旧 Parser 是否有改善？"

### D4.2 标题感知 Chunker
- **文件**: `chunker.py`
- **问题**: "标题感知 Chunker 是如何基于 markdown 标题层级做段落分割的？`heading_path` 是什么结构？为什么每个 Chunk 都要保留 heading_path？"
- **深入追问**:
  - "如果一个标题下有 5000 字的正文，Chunker 是一次性成一个 chunk 还是继续分割？分割策略是纯按标题还是结合了其他策略（如 token 上限、段落语义）？"
  - "VLM 图片描述文本在什么时机被注入到 Chunk 中的？如果一张图片在标题 A 下但描述文本提到了属于标题 B 的内容，这个描述会被错误归入标题 A 吗？"
  - "Chunker 的输出对下游检索的影响——一个太粗的 Chunk（覆盖多个子主题）和一个太细的 Chunk（只覆盖一个段落）在 RAG 准确率上有什么区别？Chunker 如何权衡？"

### D4.3 混合检索：向量 + BM25 + RRF + Reranker
- **文件**: `retriever.py`, `hybrid.py`
- **问题**: "Retriever 的四段流水线（向量检索 → BM25 → RRF 融合 → Cross-Encoder Reranker）中，每个阶段的输入输出是什么？哪些阶段缺失时可以 Graceful Skip？"
- **深入追问**:
  - "RRF 融合公式中的 k=60 是经验值还是实验出的最优值？如果 k=0 或 k=100，对融合结果有什么不同影响？可参考 `retriever.py` 中的具体实现。"
  - "Reranker 使用 `bge-reranker-v2-m3`——如果 reranker API key 缺失，跳过 reranker 后只用 RRF 结果会损失多少准确率？代码中如何判断是否跳过 reranker？"
  - "jieba 分词对中文政策文档的 BM25 准确度影响很大——"七天无理由" 分词成 ["七天", "无理由"] 和 ["七", "天", "无理由"] 对检索结果有什么不同影响？代码中有做自定义分词词典吗？"

### D4.4 知识图谱增强：Neo4j GraphStore
- **文件**: `graph_store.py`, `extractor.py`
- **问题**: "EntityExtractor 是如何从文档中提取实体和关系的？5 种实体 × 4 种关系的固定 schema 是什么？为什么选择固定 schema 而非自由提取？"
- **深入追问**:
  - "`EntityExtractor` 调用 LLM 做实体提取是在文档入库时（ingest 阶段）还是每次检索时（query 阶段）做的？这个决策对延迟和成本有何影响？"
  - "Neo4j 不可用时（URI 为空，`graph_store.py` `from_config()` → None），RAG 管线是否能正常工作？'图谱增强'具体增强的是什么？是召回率还是准确率？"
  - "向量+图谱混合检索时，是先做向量检索找到候选文档、再在 Neo4j 中沿关系扩展？还是两步并行再做融合？代码中是怎么串起来的？"

### D4.5 KBRAG 管线装配
- **文件**: `kb_rag.py`
- **问题**: "KBRAG 的 `from_config()` 工厂方法是如何装配五个阶段（converter + chunker + vector_store + graph_store + extractor）的？为什么各阶段的创建逻辑内聚在各自的 `from_config()` 中？"
- **深入追问**:
  - "`KBRAG.ingest()` 方法是同步还是异步？文档入库时整个管线（解析→分块→嵌入→图谱提取）是串行还是可以并行的？如果文档有 1000 页，ingest 会不会超时？"
  - "什么是 Plan-01 和 Plan-02 的差异？`kb_rag.py` 中如何通过配置切换纯向量模式和图谱增强模式？"
  - "`KBRAG` 对外暴露 `KBSearchTool`——这个 Tool 的 execute 方法内部做了什么？是把用户问题直接 query ChromaDB 还是走了完整的混合检索管线？"

---

## D5: 可拔插组件架构

> 核心文件：`ecoagent/infra/llm.py`, `rag/embedding.py`, `config.py`, `api/deps.py`

### D5.1 ABC 抽象基类设计模式
- **文件**: `infra/llm.py`, `tools/base.py`
- **问题**: "LLMClient 使用 ABCMeta 而非 Protocol 做抽象基类的理由是什么？chat / chat_stream / chat_with_tools 三个抽象方法的设计粒度是否合理？"
- **深入追问**:
  - "LLMClient 的 `chat()` 和 `chat_with_tools()` 两个方法如果参数签名不一致（一个不接受 tools 参数），当前是如何在接口层统一处理的？缺失 tools 参数时是直接忽略还是返回错误？"
  - "对比 `LLMClient`（ABCMeta）和 `BaseWorkerAgent`（ABC）——两者都用了抽象基类，但 LLMClient 的方法不带 @abstractmethod 装饰器的地方（如果有）？这会不会导致子类遗漏实现？"
  - "如果后续增加一个 Google Gemini LLMClient，它的 `chat()` 方法签名与 OpenAI 不同（比如 streaming 参数由 event_stream=True 控制），当前的 ABC 接口是否能灵活适配？接口需要改吗？"

### D5.2 from_config() 工厂模式
- **文件**: `rag/kb_rag.py`, `rag/retriever.py`, `rag/vector_store.py`
- **问题**: "每个组件的 `from_config()` 工厂方法内部具体在做什么——它如何判断环境变量是否缺失并决定是否返回 None？"
- **深入追问**:
  - "`VectorStore.from_config()`（vector_store.py）如果 ChromaDB 路径不可写会怎样？是抛出异常还是返回一个空操作实例？"
  - "`Retriever.from_config()` 中装配了 EmbeddingService + VectorStore + CrossEncoder——如果 Embedding api_key 缺失，Retriever 会降级为'仅 BM25'模式，那 RRF 融合在只有一个检索源时怎么工作？"
  - "`from_config()` 违反单一职责原则（ADR-004 第 113 行承认），但这种设计在测试中如何绕过？测试是如何构造组件的？请给出具体的测试代码模式。"

### D5.3 自动降级与 Graceful Skip
- **文件**: `rag/vlm_describer.py`, `infra/memory.py`, `rag/graph_store.py`
- **问题**: "列出 EcoAgent 中至少 5 种 Graceful Skip 场景。每个场景中，缺失的组件被替换成什么（None？空操作实例？Mock 实现？）？"
- **深入追问**:
  - "VLMDescriber 在 API key 缺失时返回什么？下游 Chunker 接收到'无描述'结果后，如何继续而不报错？请跟踪具体代码路径。"
  - "Redis 断连时 ShortTermMemory 自动降级到 fakeredis——但 fakeredis 是纯内存实现，进程重启后数据就丢了。用户正在进行的会话会感知到'记忆丢失'吗？有什么预防措施吗？"
  - "多个组件同时不可用（比如 Redis 不可用 + Neo4j 不可用 + Reranker 不可用），系统还能正常运行吗？降级后的功能集是怎样的？"

### D5.4 Config 加载与环境变量管理
- **文件**: `config.py`
- **问题**: "`load_config()` 函数为什么读取 7 个不同的环境变量前缀（OPENCODE_API_KEY / SILICONFLOW_API_KEY / DASHSCOPE_API_KEY / REDIS_URL / NEO4J_URI / 等）？这种多 key 设计带来了什么管理复杂度？"
- **深入追问**:
  - "SILICONFLOW_API_KEY 同时用于 Embedding 和 Reranker——如果两个服务分属不同供应商但使用同一个环境变量名，如何切换？"
  - "为什么用 `os.getenv(...)` 加默认值的方式而不是 pydantic-settings 或 dynaconf？这种'轻量'选择在项目的上下文中是合理的吗？"
  - "`.env.example` 文件如果包含了默认的 base_url 和 model 但留空了 api_key，这对首次运行项目的开发者意味着什么？在`ecoagent/seed.py` 或 `api/main.py` 的启动过程中，是否有启动时检测不可用组件的机制？"

### D5.5 FastAPI 依赖注入
- **文件**: `api/deps.py`, `api/main.py`
- **问题**: "FastAPI 应用是如何通过 `app.state` 注入 KBRAG、LLMClient、TraceStore 等组件的？测试时如何替换这些依赖？"
- **深入追问**:
  - "deps.py 中的依赖函数（如 `get_kb()`）是如何与 `app.state` 交互的？如果在请求处理过程中 KBRAG 状态发生改变（比如被人为重新配置），是否会影响并发请求？"
  - "对比 FastAPI `Depends()` 注入 vs 直接在路由函数中从 `app.state` 读取——EcoAgent 选择前者的理由是什么？前者对测试替身的插入有何帮助？"
  - "`conftest.py` 中是否使用了 `httpx.AsyncClient` 和 `TestClient` 做 API 测试？API 测试中的 LLMClient 是用 unittest.mock 替换的吗？请具体到 `test_api_chat.py` 中的某个测试函数。"

---

## D6: Tool 抽象与 Registry

> 核心文件：`ecoagent/tools/base.py`, `registry.py`, `__init__.py`, `product.py`, `order.py`, `logistics.py`, `kb_search.py`, `membership.py`, `memory.py`

### D6.1 BaseTool/ToolSpec 设计
- **文件**: `tools/base.py:7-39`
- **问题**: "为什么要把 Tool 的定义（ToolSpec）和执行（BaseTool.execute）分开？`to_openai_tool()` 方法做了什么事？"
- **深入追问**:
  - "ToolSpec 的 `args_schema` 是 JSON Schema 格式——但 OpenAI function calling 的 parameters 字段要求 JSON Schema。如果某个 tool 的参数格式不完全兼容 JSON Schema（比如包含 oneOf），`to_openai_tool()` 会如何处理？"
  - "`execute` 方法签名是 `async def execute(self, **kwargs) -> str`——为什么返回 str 而不是 dict 或其他结构化类型？如果工具需要返回复杂结构（如订单列表），用 str 序列化丢失了类型信息，这对 LLM 解析有什么影响？"
  - "如果一个工具的参数非常多（>10 个），`**kwargs` 的松散约束是否增加了未定义参数被传入的风险？BaseTool 的子类如何验证参数完整性？"

### D6.2 ToolRegistry 注册与发现
- **文件**: `tools/registry.py`
- **问题**: "ToolRegistry 是一个单例还是每次新建？重复注册同名工具时会发生什么？"
- **深入追问**:
  - "`execute()` 方法（registry.py）内部捕获了所有异常返回错误文本——但如果工具执行过程中抛出了 `KeyboardInterrupt` 或 `asyncio.CancelledError`，这些异常是否应该被捕获？当前代码有区分处理吗？"
  - "`list_openai_tools()` 返回的 dict 列表直接注入 LLM——但如果一个工具的描述（description）包含换行符或特殊字符，会影响 LLM 的理解吗？需要做转义处理吗？"
  - "ToolRegistry 支持按名称查询工具——但如果一个工具不存在，`execute()` 返回什么？是返回错误字符串还是抛出 KeyError？"

### D6.3 Per-Worker 工具隔离
- **文件**: `tools/__init__.py`, `agents/__init__.py`
- **问题**: "`WORKER_TOOLS` 字典是如何定义每个 Worker 可用工具的？静态列表隔离 vs 运行时权限检查的区别是什么？"
- **深入追问**:
  - "`kb_search` 被三个 Worker 共享——虽然都是调同一个 Tool，但实际在每个 Worker 的上下文中，`kb_search` 的查询行为是否相同？PolicyAgent 的 system_prompt 会如何影响 kb_search 的结果解读？"
  - "如果一个工具需要被所有 Worker 使用（比如 `memory_tool`），是每个 Worker 的列表中都加一遍，还是有一个'全局工具'机制？代码中是如何处理的？"
  - "如果要增加一个 'Admin 工具'（比如 force_cancel_order），只允许管理员 Worker 使用——当前的静态列表方案能否实现这个权限控制？需要改什么？"

### D6.4 各工具实现细节
- **文件**: `tools/product.py`, `order.py`, `logistics.py`, `kb_search.py`, `membership.py`, `memory.py`
- **问题**: "选择一个你熟悉的工具（比如 `logistics_track`），描述它的 ToolSpec 定义是什么？execute 方法内部调用了哪个 repository 的哪个方法？"
- **深入追问**:
  - "`order_return` 工具在执行时是否检查了订单状态（比如已发货才能申请退货？如果订单状态是'已取消'，是否能退货）？代码中有这个检查吗？"
  - "`kb_search` 的 execute 方法是如何调用 KBRAG 的？搜索结果的 Top-K 是多少？搜索结果太长（>2000 tokens）会被截断吗？"
  - "`memory_tool` 的 `get_user_profile` 调用了 LongTermMemory 中的哪个方法？如果用户 ID 不存在（比如传了 user_id=999），返回值是什么？调用方如何处理这个情况？"

---

## D7: Trace 系统与 Live Dissect

> 核心文件：`ecoagent/infra/trace.py`, `agent/graph.py`, `api/routes/trace.py`, `api/routes/metrics.py`, `ui/Home.py`

### D7.1 TraceStep/AgentTrace 数据结构
- **文件**: `infra/trace.py:13-111`
- **问题**: "TraceStep 包含哪些字段？node_type 有几种取值？每种类型代表什么？"
- **深入追问**:
  - "`ToolCallRecord` 包含 name / args / result / latency_ms——但 args 是 dict，result 是 str。如果 arg 中包含敏感信息（如用户手机号），Trace 是否会记录这些信息？Guardrails（spec-00-master.md 第 592 行）要求不存手机号，但 Trace 代码中有主动过滤机制吗？"
  - "`AgentTrace.finalize()` 方法是怎么汇总 total_latency_ms 和 total_tokens 的？它是简单地 sum 还是考虑了并行执行的步骤？"
  - "`TraceCollector` 是一个实例级收集器——多个请求同时进行时，如何确保 trace 数据不串扰？trace_id 是如何确保唯一的？"

### D7.2 推理轨迹构建
- **文件**: `graph.py:313-391` (`_build_reasoning_trail`)
- **问题**: "`_build_reasoning_trail` 如何从 SupervisorState 中提取每个节点的执行信息并构建可视化的推理轨迹？轨迹中包含哪几种步骤类型？"
- **深入追问**:
  - "第 332-342 行，routing 步骤的 input_summary 是 `original_query`——但如果 routing 发生在第 2 轮对话（有历史），`original_query` 是这一轮的输入还是整个对话的输入？会不会丢失上下文？"
  - "第 363-374 行，Worker 内部的 tool_execution 步骤是从 `trace_steps` 中提取的——但 trace_steps 是 Worker 自己记录的 dict 列表，格式和 TraceStep 不同。`_build_reasoning_trail` 是如何适配这个差异的？如果 Worker 修改了 trace_steps 的数据结构，会不会导致推理轨迹渲染出错？"
  - "推理轨迹中的 `latency_ms` 通过 `_node_timing` 字典收集——但 `_node_timing` 中的值是在 Node 返回的 working_memory 中携带的。如果 Node 运行过程中抛异常退出了，`latency_ms` 还能被正确记录吗？"

### D7.3 TraceStore 与 Metrics 聚合
- **文件**: `infra/trace.py` (TraceStore 部分), `api/routes/metrics.py`
- **问题**: "TraceStore 使用 `dict[str, AgentTrace]` 做内存存储——为什么不持久化到数据库？进程重启后丢失 Trace 的影响是什么？"
- **深入追问**:
  - "`get_metrics()` 聚合了哪些统计指标？是按什么维度统计（按路由类型？按时间段？按模型？）？代码中具体是怎么计算的？"
  - "Trace 数据最终是通过 `POST /api/agent/chat` 接口的响应返回给前端的吗？还是前端需要额外调用 `GET /api/trace/{trace_id}` 来获取？"
  - "如果多个用户同时请求 Trace（并发场景），dict 读写是否需要加锁？当前实现是线程安全的吗？"

### D7.4 Live Dissect Streamlit UI
- **文件**: `ui/Home.py`
- **问题**: "Live Dissect 面板是如何在聊天界面中实时展示推理步骤的？它采用了轮询还是 WebSocket 来获取最新的 Trace 数据？"
- **深入追问**:
  - "Live Dissect 的展开/折叠交互是如何实现的？点击一个 TraceStep 后，Streamlit 的哪个组件负责展开详情？"
  - "步骤的耗时标识和节点类型着色是用什么 Streamlit API 实现的？不同颜色（router / agent / tool / response）对应的 CSS 样式在哪里定义？"
  - "如果 Trace 数据中的某个步骤耗时特别高（比如工具调用超过 30s 超时），Live Dissect 面板会如何展示？有无超时高亮或者错误标记？"

### D7.5 Token Budget 监控
- **文件**: `agent/agents/base.py:168-186`
- **问题**: "Token Budget 监控是如何防止 Worker ReAct 循环无限制消耗 token 的？MAX_REACT_TOKENS=8000 是怎么确定的？"
- **深入追问**:
  - "累计 token 只统计 completion_tokens 而不包括 prompt_tokens（第 168-170 行）。但 prompt_tokens 每轮 ReAct 循环都在增长（因为 all_messages 越来越长），这会导致实际消耗远超 8000。这个设计是否合理？应该怎么统计才准确？"
  - "第 184-186 行，超过预算时返回截断消息——但此时 Worker 可能正在处理一个跨多轮工具的复杂请求（比如先查订单、再查物流、再查政策），被截断后之前的工作（前几轮的工具调用结果）是否浪费了？"
  - "Supervisor 有单独的 10 次循环上限（graph.py `_make_should_continue` 第 104-105 行）——Worker 内部还有 15 轮 ReAct 上限（base.py MAX_REACT_ROUNDS=15）。双层限制是冗余设计还是各有作用？如果 Supervisor 循环到第 10 次而 Worker 第 1 次还在执行中，会冲突吗？"

---

## D8: Supervisor 路由引擎

> 核心文件：`ecoagent/agent/supervisor.py`, `graph.py`, `infra/prompts/router.md`

### D8.1 LLM 意图分类
- **文件**: `supervisor.py:87-134` (`route_intent`)
- **问题**: "`route_intent` 是如何构造 LLM 路由 prompt 的？用户上下文（画像 + 记忆）是如何注入到路由 prompt 中的？"
- **深入追问**:
  - "第 110-112 行，`ROUTING_SYSTEM_PROMPT` 模板中使用 `{chat_history}` 和 `{user_input}` 占位符——但如果对话历史太长（比如超过 50 轮），`chat_history` 会被截断吗？谁负责截断？"
  - "第 115-125 行，用户上下文注入到 prompt 的哪个位置？如果 profile 和 memories 都是空字符串，prompt 中会留下空 section 吗？这会干扰 LLM 吗？"
  - "`route_intent` 是调用 LLM 进行路由——但 LLM 本身可能不可用（API key 缺失）。这种情况下返回什么？调用方（supervisor_routing_node）如何处理路由失败？"

### D8.2 JSON 解析与 Fallback
- **文件**: `supervisor.py:44-84` (`_parse_routing_response`)
- **问题**: "`_parse_routing_response` 是如何从 LLM 的 raw response 中提取 JSON 路由决策的？Regex 解析失败后，Fallback 到纯文本关键字匹配的具体策略是什么？"
- **深入追问**:
  - "第 56 行，`r"\{.*?\}"` 使用非贪婪匹配——如果 LLM 输出的 JSON 跨多行且包含嵌套花括号（如 `{"decision": "mixed", "plan": ["order", "product"]}`），这个正则还能正确匹配吗？DOTALL 参数的作用是什么？"
  - "第 60-63 行的纯文本回退：为什么把 confidence 固定为 0.4？如果 LLM 输出 'I think this is a product query'，关键字匹配会命中 'product' 并返回 0.4——这个置信度足够安全吗？"
  - "第 82 行 `confidence = max(0.0, min(1.0, confidence))`——为什么需要钳制到 [0.0, 1.0]？如果 LLM 返回了负数或 3.14 这样的值，钳制前后对路由决策有什么影响？"

### D8.3 置信度阈值与降级
- **文件**: `graph.py:54-55`
- **问题**: "0.4 的置信度阈值是怎么确定的？低于 0.4 的业务意图降级为 synthesize 而不是派发 Worker——这个降级是保险还是过于保守？"
- **深入追问**:
  - "参考 ADR-001 第 51 行，置信度阈值从 0.6 下调到 0.4——这个修改的 commit hash 是 535e858（第 113 行提到）。下调的原因是观察到了什么？过度降级（false negative 路由）和错误派发（false positive）哪个代价更高？"
  - "如果用户说 '你好'——`route_intent` 应该返回 `general`。但如果 LLM 错误地将它识别为 'product' 且 confidence=0.3，`_make_decide_next` 会走哪个分支？最终用户会收到什么回复？"
  - "如果用户说 '我的手机好像有问题'——可能涉及 product（查手机信息）和 order（查订单记录）两个意图。但 route_intent 只能返回一个 label（或 mixed）。这个模糊查询场景用 0.4 的阈值够吗？"

### D8.4 Mixed 意图 Plan 调度
- **文件**: `supervisor.py`, `graph.py:508-527` (`_plan_dispatch`)
- **问题**: "Mixed 意图的执行计划是如何被生成和执行的？如果一个 mixed 意图的 plan 是 ['order', 'policy']，执行顺序一定是先 order 后 policy 吗？谁来保证这个顺序？"
- **深入追问**:
  - "`plan_dispatch` 节点（graph.py 第 508 行）只是从 plan 队列中 pop 下一个 Worker——但 plan 队列本身是在什么时候生成的？在 `route_intent` 中？还是在 `supervisor_routing_node` 中？"
  - "如果 plan = ['order', 'product']，OrderAgent 执行后返回了结果，product 计划也被执行——但 Synthesize 节点在合成回答时，如何知道哪个 Worker 的结果对应 Plan 中的哪一步？Synthesize 能看到完整的 plan 吗？"
  - "如果 plan 中的两个 Worker 有依赖关系（比如先查订单状态、再根据状态查退货政策），当前的串行调度能正确处理吗？plan 中表达依赖的方式是什么？"

### D8.5 路由 Prompt 工程
- **文件**: `infra/prompts/router.md`
- **问题**: "路由 Prompt（router.md）是如何引导 LLM 输出五个分类（product/order/policy/mixed/general）之一的？示例少样本（few-shot）是怎么设计的？"
- **深入追问**:
  - "Prompt 中是否明确要求了输出格式为 JSON？（decision + confidence）。如果 LLM 输出的 JSON 缺少 `decision` 字段，`_parse_routing_response` 会怎么处理？"
  - "prompt 中是否提供了路由的'负向示例'？（比如'这个不是 order 场景，不要路由到 order'）。如果没有，会不会出现 LLM 过度路由到具体业务的情况？"
  - "如果用户输入是英文（例如 'I want to return my order'），prompt 是中文的情况下 LLM 路由准确率如何？有没有 i18n 相关的设计考虑？"

---

## D9: 数据层与 Repository

> 核心文件：`ecoagent/data/models.py`, `database.py`, `repository.py`, `seed.py`

### D9.1 SQLAlchemy ORM 模型
- **文件**: `data/models.py`
- **问题**: "EcoAgent 定义了哪些业务数据模型？它们之间的外键关系是什么？"
- **深入追问**:
  - "Product 模型中有哪些字段？是否包含 `image_url` 和 `specs`（JSON 字段）？JSON 字段在 SQLite 中是怎么存储和查询的？"
  - "Order 模型中的状态机是什么（有哪些状态，状态转移规则是什么）？代码中的状态定义在哪里？如果用户尝试'取消一个已取消的订单'，ORM 层是否会抛出约束错误？"
  - "`data/models.py` 中使用了 SQLAlchemy 的 `DeclarativeBase` 还是 `Base`？关系（relationship）定义了哪些？延迟加载（lazy='select'）在 async 会话中有什么坑？"

### D9.2 async engine + session 管理
- **文件**: `data/database.py`
- **问题**: "异步数据库引擎和会话是如何配置的？为什么使用 `aiosqlite` 而不是 `pysqlite`？WAL 模式是什么意思？"
- **深入追问**:
  - "`database.py` 中的 `async_sessionmaker` 是在应用启动时创建一次还是每次请求时创建？session 的生命周期是怎么管理的（请求级？全局级？）？"
  - "`database_url = "sqlite+aiosqlite:///data/ecoagent.db?mode=wal"` — 这个 URL 中的 `?mode=wal` 是 SQLite 的 URI 参数吗？WAL 模式在读写并发场景下有什么优势？"
  - "在测试中（conftest.py），数据库是如何被 Mock 或替换的？是使用 `create_async_engine` 的 `:memory:` 模式吗？"

### D9.3 Repository 模式
- **文件**: `data/repository.py`
- **问题**: "Repository 层封装了哪些 CRUD 操作？`ProductRepository.search()` 支持哪些过滤条件（keyword/price range/category）？"
- **深入追问**:
  - "`OrderRepository.get_user_orders(user_id)` 是否返回已取消的订单？如果业务上需要'只显示近 30 天的订单'，是 Repository 层过滤还是业务层过滤？"
  - "`UserRepository` 提供了哪些方法？如果它没有 `update` 方法，但项目需要通过 `LongTermMemory.update_user_profile()` 更新用户画像——这里是不是存在'绕过 Repository 直接修改'的数据访问不一致问题？"
  - "Repository 的 CRUD 方法有没有统一的异常包装（比如在 `execute()` 中捕获 SQL 错误转成应用错误）？还是每个调用方自己 try/except？"

### D9.4 Seed 数据生成
- **文件**: `data/seed.py`, `seed.py`（CLI 入口）
- **问题**: "Seed 数据是如何模拟电商场景的？Mock 数据包含多少个商品、订单和用户？数据是否参考了真实电商（美团）的数据分布？"
- **深入追问**:
  - "商品数据（Product）的 category 分布是怎样的？是否有足够的多样性（不同品类、价格带、品牌）来测试搜索的场景？"
  - "订单数据中包含了各种状态（pending/shipped/delivered/cancelled/returned）多少比例？有无特定场景的'边界订单'（如金额为 0、不存在的商品 ID）？"
  - "`python -m ecoagent.seed` 是幂等的吗（多次运行不会创建重复数据）？如果不是，用什么机制保证 seed 数据的一致性？"

---

## D10: 测试策略与工程化

> 核心文件：`tests/` 全部文件, `conftest.py`, `pyproject.toml`, `tasks/todo.md`

### D10.1 测试分层架构
- **文件**: `tests/conftest.py`, `pyproject.toml`
- **问题**: "EcoAgent 的测试是如何分层的（单元测试 vs 集成测试 vs E2E）？每种类型有什么特征？"
- **深入追问**:
  - "项目有多少个测试文件？多少个测试用例？跑一次完整测试需要多长时间？"
  - "`conftest.py` 中定义了哪些 fixture？其中 `chroma_tmp_path` 或 `mock_llm` 是如何确保测试隔离（互不污染数据）的？"
  - "`pyproject.toml` 中 pytest 的配置是什么？有没有配置标记（markers）或超时限制？"

### D10.2 Mock 策略
- **文件**: `tests/conftest.py`, `tests/test_llm.py`, `tests/test_vector_store.py`
- **问题**: "项目是如何 Mock 外部依赖（LLM API / ChromaDB / Neo4j / Redis）的？每种依赖的 Mock 策略是什么？"
- **深入追问**:
  - "LLM API 在测试中是如何 Mock 的？是 MonkeyPatch `httpx.AsyncClient.post` 还是 Mock 了 `OpenAIClient.chat()`？Mock 返回的 mock 数据如何确保覆盖各种 LLM 行为（tool_calls / no tool_calls / 超时 / 异常）？"
  - "ChromaDB 的测试使用 `tmp_path` 创建独立目录（每个测试一个）——但 ChromaDB 的 `PersistentClient` 在并发测试中是否会出现文件锁问题？pytest-xdist 并行运行测试时会不会有冲突？"
  - "Neo4j 不可达时（docker 未启动），GraphStore 测试应该怎么处理？是 skip 还是 mock？"

### D10.3 测试覆盖率与 pytest 配置
- **文件**: `pyproject.toml`
- **问题**: "项目的测试覆盖率目标是多少？目前实际覆盖率是多少（如 `pytest --cov=ecoagent` 的输出）？"
- **深入追问**:
  - "覆盖率最低的模块是什么？（RAG 管线要求 ≥60%，核心逻辑 ≥80%）。为什么某些模块的覆盖率偏低——是因为测试难写（依赖外部服务）还是因为逻辑不重要？"
  - "有没有测试数据（fixtures）是跨测试共享的？是如何保证 fixture 数据不可变、不会导致测试间依赖的？"
  - "`ruff` 的 lint 和 format 配置在 `pyproject.toml` 中是怎么配置的？`line-length=100` 是否强制全局？有没有某些模块被排除了 lint 检查？"

### D10.4 Supervisor 图测试
- **文件**: `tests/test_supervisor_graph.py`, `tests/test_supervisor_routing.py`, `tests/test_supervisor_state.py`
- **问题**: "Supervisor 图测试是如何构造模拟的 Link 调用来测试路由正确性的？给定一个输入，如何断言正确的 Worker 被调度？"
- **深入追问**:
  - "测试中如何模拟 LLM 的路由返回？是 mock `route_intent` 函数还是 mock 底层的 `llm_client.chat()`？哪种方式更接近集成测试的验证目标？"
  - "如果一个测试用例需要验证 'confidence < 0.4 时降级到 synthesize'——测试代码是如何设置 confidence=0.35 并断言 synthesize 节点被调用的？是检查 state 中的 `current_phase` 还是 `_final_response`？"
  - "Mixed 意图的 Plan 调度测试是如何构造的？有没有测试 'plan = ['order', 'product'] 时先执行 order 再执行 product'？"

### D10.5 Tool/Agent/API 测试体系建设
- **文件**: `tests/test_tools.py`, `tests/test_agents_product.py`, `tests/test_api_chat.py`
- **问题**: "Tool 测试是如何验证工具执行正确性的？以 `test_tools_product.py` 中 `test_search_products` 为例，它 mock 了什么？断言了什么？"
- **深入追问**:
  - "API 测试是如何模拟完整请求链（HTTP → FastAPI → Agent → Tool → LLM）的？`httpx.AsyncClient` 发送请求后，如何断言响应中的 `response` 字段和 trace 字段正确？"
  - "`test_agent_memory_tool.py` 测试了 MemoryTool 的 Agent 内嵌场景——这个测试与其他测试相比有什么特殊的 fixture 需求？（可能需要同时 Mock LLM、ChromaDB、Redis、DB？）"
  - "如果新增了一个 Tool 但忘记加测试，CI 会怎么表现？有没有覆盖率门禁（低于某个阈值就失败）？"

---

## 附录：项目边界说明

### Always do（源自 spec-00-master.md 第 557-563 行）
- 公开函数写类型注解
- 新增 Tool 按 BaseTool 接口实现并注册
- API key 用 .env.example 留空
- 提交前 `ruff format .` + `ruff check .`
- Trace 数据结构统一（TraceStep）
- 每个任务完成后更新 spec checkbox

### Ask first（第 565-569 行）
- 增加新依赖（pyproject.toml 变更）
- 更换向量数据库
- 修改目录结构
- 引入 >500KB 安装体积的依赖
- 添加 CI / pre-commit

### Never do（第 572-575 行）
- 硬编码 API key
- 提交 ChromaDB 二进制数据到 Git
- 提交 .env（含真实 key）到 Git
- 删除失败测试不加替代
