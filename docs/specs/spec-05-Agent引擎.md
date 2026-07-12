# Spec-05: Agent 引擎

> Feature: Agent 引擎（LangGraph 图 + FastAPI）
> 对应 S03 + S03b
> 前置: Spec-02（LLM/Trace/Memory）+ Spec-03（Tool Registry）+ Spec-01（数据模型）
> 进度: ✅ `CustomerServiceAgent` — LangGraph 单 Agent 工具调用图 (`call_llm` ↔ `execute_tools`)，28 个测试通过

---

## 1. 功能概述

Agent 的执行核心。LangGraph StateGraph 定义完整的执行流程，FastAPI 暴露 REST 接口。

---

## 2. Agent State

```python
"""ecoagent/agent/state.py"""

import operator
from typing import Annotated, TypedDict


class AgentState(TypedDict):
    # 对话上下文
    messages: Annotated[list[dict], operator.add]  # [{"role": "user"|"assistant", "content": "..."}]

    # 当前输入
    user_input: str
    user_id: int

    # 路由结果
    intent: str | None                    # product / order / policy / mixed

    # 任务规划
    task_plan: list[dict] | None           # [{"agent": "product", "task": "..."}, ...]

    # Agent 执行结果
    agent_results: dict                    # {"product": "...", "order": "...", "policy": "..."}

    # 最终回答
    final_response: str | None

    # Trace
    trace_id: str
    collector: object                      # TraceCollector 实例
```

---

## 3. Graph 节点

### Router Node

```python
def router_node(state: AgentState) -> dict:
    """判断用户意图 → 更新 state['intent']"""
    # 1. 从 PromptManager 加载 router prompt
    # 2. 注入 chat_history
    # 3. 调用 LLM.chat(system=prompt, user=user_input)
    # 4. 解析 LLM 返回 → product / order / policy / mixed
    # 5. 记录 TraceStep
    pass
```

### Task Planning Node

```python
def planning_node(state: AgentState) -> dict:
    """根据意图拆解任务 → 更新 state['task_plan']"""
    # 1. 如果 intent == "product" → 一个 task：[{agent:"product", task:...}]
    # 2. 如果 intent == "mixed" → 多个 task：[{agent:..., task:...}, ...]
    # 3. 如果 intent == "policy" → 一个 task：[{agent:"policy", task:...}]
    # 4. 记录 TraceStep
    pass

    # Task Plan 格式：
    # [{"agent": "product", "task": "查找2000元以下的机械键盘"},
    #  {"agent": "policy", "task": "查询该键盘是否在保价范围内"}]
```

### Dynamic Dispatch Node

```python
def dispatch_node(state: AgentState) -> dict:
    """动态分发到各 Agent → 收集结果 → 更新 agent_results"""
    results = {}
    for task in state["task_plan"]:
        agent_name = task["agent"]
        agent = agents[agent_name]      # 从 Agent registry 获取
        result = agent.run(task, state["user_id"])
        results[agent_name] = result
    return {"agent_results": results}
```

各 Agent 内部执行：

```
agent.run(task, user_id):
    1. 根据 task 构造 tool calls（可能会跨多个 tool）
    2. 对 policy agent：也可能直接调 KBRAG.retrieve()
    3. 对 product/order agent：调对应 Tool
    4. 每次 tool call 记录 TraceStep
    5. 返回最终文本结果
```

### Response Node

```python
def response_node(state: AgentState) -> dict:
    """汇总各 Agent 结果 → 生成最终回答"""
    # 1. 根据 agent_results 构造汇总 prompt
    # 2. 调用 LLM 生成面向用户的自然语言回答
    # 3. 记录最终 TraceStep
    # 4. collector.finalize(response)
    pass
```

---

## 4. Graph 路由逻辑

```python
def build_graph() -> StateGraph:
    builder = StateGraph(AgentState)

    # 节点
    builder.add_node("router", router_node)
    builder.add_node("planner", planning_node)
    builder.add_node("dispatcher", dispatch_node)
    builder.add_node("responder", response_node)

    # 入口
    builder.set_entry_point("router")

    # 条件路由
    builder.add_conditional_edges(
        "router",
        lambda state: "planner" if state["intent"] else "router",
    )
    builder.add_edge("planner", "dispatcher")
    builder.add_edge("dispatcher", "responder")
    builder.set_finish_point("responder")

    # 编译
    graph = builder.compile()
    return graph
```

### 多轮对话支持

```
graph 每次只跑一轮。多轮对话由 Streamlit 维护消息列表：
第二轮调用时：state["messages"] 包含历史对话
Router Node 的 LLM 调用注入 chat_history → 支持上下文消歧
```

---

## 5. Agent Registry

```python
"""ecoagent/agent/agents/__init__.py"""

from ecoagent.agent.agents.base import BaseAgent
from ecoagent.agent.agents.product import ProductAgent
from ecoagent.agent.agents.order import OrderAgent
from ecoagent.agent.agents.policy import PolicyAgent

agents: dict[str, BaseAgent] = {
    "product": ProductAgent(),
    "order": OrderAgent(),
    "policy": PolicyAgent(),
}
```

### BaseAgent

```python
class BaseAgent(ABC):
    @abstractmethod
    def run(self, task: dict, user_id: int, collector: TraceCollector) -> str: ...
```

### ProductAgent 逻辑

```
1. 根据 task["query"] → product_search tool → 获取匹配商品
2. 如果有后续筛选（价格/品牌/评分）→ 继续 product_search
3. 如果需要详情 → product_detail tool
4. 返回商品推荐文本
```

### OrderAgent 逻辑

```
1. user_id → order_query → 获取该用户订单
2. 如果有退换货需求 → order_return → 获取政策
3. 需要物流 → logistics_track
4. 返回订单/退换货信息
```

### PolicyAgent 逻辑

```
1. 用户问题 → KBRAG.retrieve(query) → 从知识库获取相关信息
2. 如果有会员问题 → membership_query
3. 返回政策原文摘要
```

---

## 6. FastAPI 对话路由

### POST /api/agent/chat

```python
@router.post("/api/agent/chat")
async def chat(request: ChatRequest) -> ChatResponse:
    """
    Request body:
    {
        "query": "我的iPhone15降价了能退差价吗？",
        "session_id": "abc123",
        "user_id": 1
    }

    Response:
    {
        "response": "您好，根据我们的价格保护政策...",
        "trace_id": "a1b2c3d4e5f6",
        "steps": [...],    // 简略版
        "total_latency_ms": 2340,
        "total_tokens": 682
    }
    """

# schemas
class ChatRequest(BaseModel):
    query: str
    session_id: str | None = None
    user_id: int = 1

class ChatResponse(BaseModel):
    response: str
    trace_id: str
    total_latency_ms: int
    total_tokens: int
```

### GET /api/trace/{trace_id}

```python
@router.get("/api/trace/{trace_id}")
async def get_trace(trace_id: str) -> dict:
    """返回完整 Trace 数据（所有步骤详情）"""
```

---

## 7. 执行流程（完整链路）

```
User: "我的iPhone15降价了能退差价吗？"

1. Router Node
   → LLM: 判断意图 → "mixed" (product + policy)

2. Task Planning Node
   → LLM: 拆任务 →
     [{"agent": "product", "task": "查询iPhone15当前价格"},
      {"agent": "policy", "task": "查询价格保护政策"}]

3. Dynamic Dispatch Node
   → Product Agent.run → product_search("iPhone15") → 返回价格
   → Policy Agent.run → policy_retrieval("价格保护") → 返回政策
   → 等待全部完成（并行或串行取决于 LLM）

4. Response Node
   → 汇总Agent结果 → LLM 生成回答
   → "您好，根据价格保护政策..."
```

---

## 8. 测试

| 测试 | 内容 |
|---|---|
| test_router.py | mock LLM → 各意图分类正确 |
| test_planning.py | mock LLM → task plan 格式正确 |
| test_dispatch.py | 各 Agent 在 mock tool 下返回预期结果 |
| test_response.py | mock agent_results → 汇总回答 |
| test_graph.py | 完整 graph 端到端 mock 测试 |
| test_api_chat.py | FastAPI TestClient → /api/agent/chat 返回 200 |
| test_api_trace.py | 对话后 /api/trace/{id} 返回完整 trace |

---

## 9. 验收标准

- [ ] LangGraph 图编译成功，四个节点完整
- [ ] Router 返回正确意图（product / order / policy / mixed）
- [ ] Task Planning 返回合法 task plan
- [ ] Dispatch 并行执行各 Agent
- [ ] Response 生成最终回答
- [ ] POST /api/agent/chat 返回 200 + trace_id
- [ ] GET /api/trace/{id} 返回完整步骤
- [ ] 端到端：用户问降价退差价 → Agent 多步执行 → 回答
- [ ] 所有测试通过 + ruff clean

- [ ] **审核门禁：本 spec 完成后须由人审核确认，确认后询问是否要 git commit，再进入下一个 spec**
