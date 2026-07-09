# Spec-07: 可观测性与评估

> Feature: 可观测性 + 评估
> 对应 S10 + S11 + S12
> 前置: Spec-05（Agent API，Trace 数据来源）+ Spec-06（对话流程已有 Trace 数据）

---

## 1. 功能概述

让面试官看到 Agent 的"内部运作"和"效果量化"：

- **Trace Dashboard** — 可视化每轮对话的 agent 执行链路
- **Agent Evaluator (LLM-as-Judge)** — 自动评估回答质量
- **架构对比（折叠区）** — 验证 Multi-Agent 决策的有效性

---

## 2. Trace Dashboard 页面

**页面位置:** `ui/pages/01_Trace_Dashboard.py`

### 布局

```
┌─────────────────────────────────────────────────────┐
│  Trace Dashboard                                     │
│                                                     │
│  [历史 Trace 列表]           [选中 Trace 详情]        │
│  ┌────────────────────┐     ┌─────────────────────┐  │
│  │ Trace ID | 时间     │     │ Query: ...           │  │
│  │ a1b2... | 10:32    │     │ Response: ...         │  │
│  │ c3d4... | 10:28    │     │ Total: 2340ms / 682t │  │
│  │ e5f6... | 10:15    │     │                      │  │
│  │ ...                │     │ [Flamegraph]          │  │
│  └────────────────────┘     │ ┌──────────────────┐  │  │
│                              │ │Router 120ms ████│  │  │
│                              │ │Plan    80ms  ██ │  │  │
│                              │ │Product 450ms █████│  │  │
│                              │ │Policy  320ms ███ │  │  │
│                              │ │Resp    200ms ███ │  │  │
│                              │ └──────────────────┘  │  │
│                              │                      │  │
│                              │ [Step 卡片列表]       │  │
│                              │ ❶ Router (120ms)     │  │
│                              │   Input: ...         │  │
│                              │   Output: mixed      │  │
│                              │   ▼ 展开 Tool Calls  │  │
│                              │ ❷ Planner (80ms)     │  │
│                              │ ❸ Product Agent     │  │
│                              │    ...               │  │
│                              └─────────────────────┘  │
└─────────────────────────────────────────────────────┘
```

### Flamegraph 实现

```python
def render_flamegraph(steps: list[TraceStep], total_ms: int):
    """用 Streamlit 原生组件模拟 flamegraph"""
    for step in steps:
        ratio = step.latency_ms / max(total_ms, 1)
        color = _color_by_type(step.node_type)
        st.markdown(
            f'<div style="background:{color}; width:{ratio * 100}%;">'
            f"{step.node_name} ({step.latency_ms}ms)</div>",
            unsafe_allow_html=True,
        )
```

### Token 瀑布实现

```python
def render_token_waterfall(steps: list[TraceStep]):
    """每个步骤的 token 消耗柱状图"""
    st.bar_chart({s.node_name: s.token_count for s in steps})
```

### 数据来源

每次对话结束后，Trace 数据存储在 `st.session_state` 中的 `traces: list[AgentTrace]`。页面展示历史记录。

---

## 3. Agent Evaluator

### 评估维度

| 维度 | 说明 | 评分范围 |
|---|---|---|
| **task_completion** | 是否完整回答了用户问题 | 0.0 - 1.0 |
| **tool_accuracy** | 工具调用是否正确（工具选择 + 参数） | 0.0 - 1.0 |
| **faithfulness** | 回答是否基于检索结果，有无幻觉 | 0.0 - 1.0 |

### Evaluator 接口

```python
"""ecoagent/infra/evaluator.py"""


@dataclass
class EvalResult:
    trace_id: str
    query: str
    expected_answer: str | None = None       # 期望答案（可选）
    task_completion: float = 0.0
    tool_accuracy: float = 0.0
    faithfulness: float = 0.0
    overall_score: float = 0.0
    reasoning: str = ""                      # Judge 的推理过程
    model: str = ""                          # 使用的 Judge 模型


class AgentEvaluator:
    def __init__(self, judge_llm: BaseLLM):
        self._judge = judge_llm

    async def evaluate(
        self,
        trace: AgentTrace,
        expected_answer: str | None = None,
    ) -> EvalResult:
        """构造 eval prompt → 调 judge_llm → 解析评分"""
        prompt = self._build_eval_prompt(trace, expected_answer)
        response = self._judge.chat(system=prompt, user="请评分")
        return self._parse_response(response)

    def _build_eval_prompt(self, trace: AgentTrace, expected: str | None) -> str:
        """从 PromptManager 加载 evaluator prompt + 注入 trace 数据"""

    def _parse_response(self, response: str) -> EvalResult:
        """从 LLM 输出中解析评分"""
```

### Evaluator Prompt（来自 Prompts/evaluator.md）

```markdown
# Evaluator

你是一个 Agent 评估专家。请根据以下对话 Trace 评估 Agent 的表现。

用户问题: {query}
Agent 回答: {response}
{expected_section}

执行步骤:
{steps}

请从三个维度评分（0.0-1.0）：
1. task_completion：Agent 是否完整回答了用户问题？
2. tool_accuracy：Agent 选择的工具和参数是否正确？
3. faithfulness：回答是否基于工具/检索结果？有无编造？

输出格式（JSON）：
{"task_completion": 0.9, "tool_accuracy": 0.8, "faithfulness": 1.0, "reasoning": "..."}
```

### 使用方式

- **自动评估**：每次对话后计算（如果 Judge 模型配置了）
- **批量评估**：在 Evaluation 页面点"运行评估"→ 对历史 Trace 全部打分
- **对比评估**：在架构对比中，分别对单 Agent / Multi-Agent 的 Trace 打分

---

## 4. 架构对比折叠区

**位置:** Evaluation 页面内的 `st.expander("架构决策验证 — 单 Agent vs Multi-Agent")`

### 页面布局

```
▸ 架构决策验证 — 单 Agent vs Multi-Agent

┌─────────────────────────────────────────────────────┐
│  预设场景选择: [Simple ▼]  (查订单 / 查会员价 / 退差价) │
│                                                     │
│  ┌──────────────┐           ┌──────────────┐        │
│  │ 单 Agent      │           │ Multi-Agent  │        │
│  │ 耗时: 1840ms  │           │ 耗时: 2340ms │        │
│  │ Token: 621   │           │ Token: 682   │        │
│  │ 评分: 0.85   │           │ 评分: 0.92   │        │
│  │ Trace: ...   │           │ Trace: ...   │        │
│  │              │           │              │        │
│  │ [回答文本]    │           │ [回答文本]    │        │
│  └──────────────┘           └──────────────┘        │
│                                                     │
│  [结论] Complex 场景下 Multi-Agent 评分 +0.12，      │
│  工具准确率 +0.18，但耗时多 27%、Token 多 10%。      │
│  → Multi-Agent 在准确率上优势明显，但成本更高。       │
└─────────────────────────────────────────────────────┘
```

### 预设场景

| 场景 | 复杂度 | 问题 | 预期 |
|---|---|---|---|
| Simple | 单意图 | "查一下我的订单 JD2024001 到哪了" | 持平 |
| Medium | 跨领域 | "这个商品铂金会员能便宜多少？" | Multi-Agent 略优 |
| Complex | 多步+多领域 | "刚买的手机降价了，能退差价吗？需要什么材料？" | Multi-Agent 显著优 |

### 实现方式

每次选场景，前端向后端发两次请求：
1. `POST /api/agent/chat` (Multi-Agent，正常走当前系统)
2. `POST /api/eval/run-single` (单 Agent，同一个 graph 但 router 直接路由到 single agent)

```python
@router.post("/api/eval/run-single")
async def run_single_agent(request: EvalRequest) -> EvalResponse:
    """单 Agent 模式：所有工具绑定到一个 Agent，不分发"""
    # 构造一个 Agent 包含全部 tool
    # 不走 dispatch，Router → Single Agent → Response
```

或者更简单的方法——配置一个 flag `agent_mode=single`，让 graph 跳过 dispatch 节点，把所有 tools 绑定给一个 agent。

---

## 5. Evaluation 页面

**页面位置:** `ui/pages/02_Evaluation.py`

### 布局

```
Evaluation

┌─────────────────────────────────────────────┐
│  指标总览                                     │
│  ┌──────┐ ┌──────┐ ┌──────┐ ┌────────┐     │
│  │完成率 │ │工具准 │ │平均步│ │平均    │     │
│  │ 0.87  │ │ 0.82  │ │ 3.2  │ │ Token │     │
│  │       │ │       │ │      │ │ 580   │     │
│  └──────┘ └──────┘ └──────┘ └────────┘     │
│                                             │
│  [运行评估] [批量评测]                        │
│                                             │
│  ▸ 架构决策验证 — 单 Agent vs Multi-Agent    │
│    (折叠区，见上一节)                        │
│                                             │
│  历史评估记录                                │
│  ┌──────┬──────┬──────┬──────┬──────┐       │
│  │ Query│ 完成率│ 工具准│ 步数 │ Token│       │
│  ├──────┼──────┼──────┼──────┼──────┤       │
│  │ ...  │ 0.9  │ 0.8  │ 2    │ 420  │       │
│  └──────┴──────┴──────┴──────┴──────┘       │
└─────────────────────────────────────────────┘
```

### Evaluator API 路由

```python
@router.post("/api/eval/run")
async def run_evaluation(request: EvalRequest) -> EvalResponse:
    """对指定 trace 运行评估"""
    # 参数：trace_id
    # 返回：EvalResult

@router.post("/api/eval/run-batch")
async def run_batch_evaluation() -> list[EvalResponse]:
    """对所有历史 trace 运行评估"""
    # 返回所有 EvalResult 列表

@router.get("/api/eval/metrics")
async def get_metrics() -> dict:
    """聚合指标"""
    # 返回：
    # {"avg_completion": 0.87, "avg_accuracy": 0.82, "avg_steps": 3.2, "avg_tokens": 580}

@router.post("/api/eval/run-single")
async def run_single_agent(request: EvalRequest) -> EvalResponse:
    """单 Agent 模式评估（用于架构对比）"""
```

---

## 6. 测试

| 测试 | 内容 |
|---|---|
| test_evaluator.py | mock judge → 评分维度解析 |
| test_evaluator_prompt.py | evaluator prompt 注入 trace 数据格式正确 |
| test_api_eval.py | /api/eval/run 返回合法评分 |
| test_single_agent.py | 单 Agent 模式下执行可用 |

---

## 7. 验收标准

- [ ] Trace Dashboard 展示历史 Trace 列表 + 选中详情的 Flamegraph
- [ ] Token 瀑布图渲染正确
- [ ] Agent Evaluator 返回三个维度评分
- [ ] Evaluation 指标总览展示聚合数据
- [ ] 架构对比折叠区展示三种场景，单 Agent vs Multi-Agent
- [ ] 对比有数据支撑（耗时/Token/评分差异）
- [ ] 所有测试通过 + ruff clean

- [ ] **审核门禁：本 spec 完成后须由人审核确认，确认后询问是否要 git commit，再进入下一个 spec**
