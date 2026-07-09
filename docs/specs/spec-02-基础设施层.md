# Spec-02: 基础设施层

> Feature: 基础设施
> 对应 S01
> 前置: Spec-01（项目骨架已完成）
> Tool: 无需 Tool Registry，只依赖 LLM API

---

## 1. 功能概述

实现 Agent 系统的基础设施模块，包括：

- **LLM 抽象层** — 统一 LLM 调用接口（继承自 flexirag）
- **AgentTrace** — Step-by-step 全链路追踪数据结构
- **Memory Manager** — 短期会话记忆 + 长期用户偏好 + 长期事实记忆
- **Prompt Manager** — 统一 Prompt 加载

---

## 2. LLM 抽象层

### 接口

```python
"""ecoagent/infra/llm.py"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class LLMConfig:
    api_key: str
    base_url: str
    model: str
    max_tokens: int = 4096
    temperature: float = 0.0


class BaseLLM(ABC):
    @abstractmethod
    def chat(self, system: str, user: str) -> str: ...

    @abstractmethod
    def chat_with_messages(self, messages: list[dict]) -> str: ...

    @abstractmethod
    def chat_with_tools(
        self,
        system: str,
        user: str,
        tools: list[dict],  # OpenAI function calling schema
    ) -> tuple[str, list[dict] | None]:  # (content, tool_calls)
        """LLM 返回 text + 可能的 tool_calls 列表"""


class OpenAILLM(BaseLLM):
    def __init__(self, config: LLMConfig):
        self._config = config
        self._client = OpenAI(api_key=config.api_key, base_url=config.base_url)

    def chat(self, system: str, user: str) -> str: ...
    def chat_with_messages(self, messages: list[dict]) -> str: ...
    def chat_with_tools(self, system: str, user: str, tools: list[dict]) -> tuple[str, list[dict] | None]: ...


def create_llm(config: LLMConfig) -> BaseLLM:
    """工厂函数"""

# 为 LLM-as-Judge 单独创建实例：
def create_judge_llm(config: LLMConfig) -> BaseLLM:
    """使用 JUDGE_MODEL 配置"""
```

### 与 flexirag 的区别

| 项 | flexirag | ecoagent |
|---|---|---|
| ABC 基础 | 同 | 同 |
| 增加 | — | `chat_with_tools()` — 支持 tool calling |

---

## 3. Trace 系统

### 数据结构

```python
"""ecoagent/infra/trace.py"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


@dataclass
class ToolCallRecord:
    name: str
    args: dict
    result: str
    latency_ms: int


@dataclass
class RAGResultRecord:
    query: str
    chunks: list[dict]  # [{content, score, source}]
    latency_ms: int


@dataclass
class TraceStep:
    node_name: str              # Router / TaskPlanning / ProductAgent / Response / ...
    node_type: str              # router / planner / agent / tool / response
    input: str
    output: str
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    rag_results: list[RAGResultRecord] = field(default_factory=list)
    latency_ms: int = 0
    token_count: int = 0
    model: str = ""
    error: str | None = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class AgentTrace:
    trace_id: str
    user_query: str
    final_response: str
    steps: list[TraceStep] = field(default_factory=list)
    total_latency_ms: int = 0
    total_tokens: int = 0
    agent_type: Literal["single", "multi"] = "multi"
    eval_score: dict | None = None
```

### Trace Collector

```python
class TraceCollector:
    """每个 Agent session 一个 collector，收集所有步骤"""

    def __init__(self, trace_id: str, user_query: str, agent_type: str = "multi"):
        self._trace = AgentTrace(trace_id=trace_id, user_query=user_query, agent_type=agent_type)

    def add_step(self, step: TraceStep) -> None: ...
    def finalize(self, response: str) -> AgentTrace: ...
    def to_dict(self) -> dict: ...
```

Trace ID 生成：`uuid4().hex[:12]`（足够 demo 用）

使用方式：在每个 Node 的入口 `collector.add_step(...)`，在 Node 结束时更新 output/latency。

### 序列化

AgentTrace → JSON → 存回 Streamlit session_state 或 API 返回给前端。

---

## 4. Memory Manager

### 接口

```python
"""ecoagent/infra/memory.py"""


class ShortTermMemory:
    """短期会话记忆 — 基于 Redis/fakeredis"""

    def __init__(self, redis_url: str | None = None):
        # redis_url 为空时自动降级到 fakeredis

    async def append(self, session_id: str, role: str, content: str) -> None:
        """追加一条消息到会话"""

    async def get_history(self, session_id: str, limit: int = 10) -> list[dict]:
        """获取最近 N 条消息 [{role, content}]"""

    async def clear(self, session_id: str) -> None: ...


class LongTermMemory:
    """长期记忆 — SQLite（画像）+ ChromaDB（事实）"""

    def __init__(self, db_session_factory, chroma_client):
        ...

    # 用户画像
    async def get_user_profile(self, user_id: int) -> dict | None: ...
    async def update_user_profile(self, user_id: int, updates: dict) -> None: ...

    # 事实记忆（向量）
    async def add_fact(self, user_id: int, fact: str, metadata: dict | None = None) -> None: ...
    async def search_facts(self, user_id: int, query: str, top_k: int = 5) -> list[str]: ...
```

### 使用策略（Agent 注入方式）

```
Agent 启动时：
1. 从 request 获取 user_id / session_id
2. ShortTermMemory.get_history(session_id) → 注入 prompt
3. LongTermMemory.get_user_profile(user_id) → 注入 prompt

Agent 结束时：
1. ShortTermMemory.append(session_id, role="user", content=query)
2. ShortTermMemory.append(session_id, role="assistant", content=response)
3. 如果 Agent 发现了新事实：LongTermMemory.add_fact(...)
```

### Demo 降级

- Redis 不可用 → fakeredis 自动兜底
- 新会话 → session_id 用会话生成 UUID
- 无用户 → user_id=1（默认 Mock 用户）

---

## 5. Prompt Manager

### 接口

```python
"""ecoagent/infra/prompt_manager.py"""


class PromptManager:
    """统一 Prompt 加载"""

    def __init__(self, prompts_dir: str | None = None):
        # 默认路径：ecoagent/infra/prompts/

    def load(self, name: str) -> str:
        """加载某个 prompt markdown 文件

        name: router / product / order / policy / evaluator
        """

    def all_prompts(self) -> dict[str, str]:
        """加载所有 prompt，返回 {name: content}"""
```

### Prompt 文件目录

```
ecoagent/infra/prompts/
├── router.md       ← Router Node：判断用户意图
├── product.md      ← Product Agent：系统指令
├── order.md        ← Order Agent：系统指令
├── policy.md       ← Policy Agent：系统指令
└── evaluator.md    ← LLM-as-Judge：评分 prompt
```

### Prompt 文件格式

每个文件是纯 Markdown，第一行是标题（用于 `load()` 校验），后面是 prompt 文本。prompt 模板用 `{placeholder}` 格式。

```markdown
# Router

你是 EcoAgent 的路由系统。用户的输入是电商客服场景的咨询。

请判断用户意图属于以下哪个类别：
- product: 商品咨询（搜索、比较、推荐）
- order: 订单售后（查询、退换货、物流）
- policy: 政策咨询（退换货政策、会员权益）
- mixed: 综合问题（涉及多个类别）

历史对话上下文：
{chat_history}

用户输入：{user_input}

请只返回类别名称，不要有其他内容。
```

---

## 6. 测试

| 测试 | 内容 |
|---|---|
| test_llm.py | mock API → chat / chat_with_messages / chat_with_tools |
| test_trace.py | TraceStep 收集 + AgentTrace 序列化 |
| test_memory.py | 短期记忆 append + get_history；长期记忆画像 crud |
| test_prompt_manager.py | load 各 prompt 非空 + 不存在的 name 抛异常 |

---

## 7. 验收标准

- [ ] LLM 三种方法 mock 测试通过
- [ ] TraceCollector 收集步骤并生成完整 AgentTrace
- [ ] ShortTermMemory 在 fakeredis 下写入 + 读取成功
- [ ] LongTermMemory 用户画像 CRUD 通过
- [ ] PromptManager.load(router) 返回非空字符串
- [ ] 所有测试通过 + ruff clean
- [ ] **审核门禁：本 spec 完成后须由人审核确认，确认后询问是否要 git commit，再进入下一个 spec**
