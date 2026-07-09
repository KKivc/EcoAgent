# Spec-06: 对话与记忆

> Feature: 对话界面 + Agent 完善 + 记忆集成
> 对应 S07 + S08 + S09
> 前置: Spec-01（数据层）+ Spec-02（Memory）+ Spec-05（Agent 引擎 API）

---

## 1. 功能概述

将分散的模块组装成完整可用的对话体验：
- Product/Order Agent 完善为可多轮交互的完整工具链
- Memory Manager 集成进对话流程
- Chat UI + Live Dissect 页面

---

## 2. 对话流程（集成 Memory）

```
请求进入 POST /api/agent/chat:

1. ShortTermMemory.get_history(session_id) → 最近 10 条
2. LongTermMemory.get_user_profile(user_id) → 用户画像
3. 构造 AgentState：messages = history + user_input, user_profile = profile
4. 运行 LangGraph 图
5. 结束后：
   - ShortTermMemory.append(session_id, "user", query)
   - ShortTermMemory.append(session_id, "assistant", response)
   - 如果 AI 发现新偏好：LongTermMemory.update_profile(...)
6. 返回 response + trace_id
```

### Agent 注入用户画像

在 Router Node 的 prompt 中注入：

```
用户信息：
- 昵称：张三
- 等级：铂金会员
- 偏好：京东自营，偏好品牌华为、小米
```

Agent 根据用户画像个性化回答（如"作为铂金会员，这个商品您可以享受 9 折优惠"）。

---

## 3. Product Agent 完善

### 多轮筛选能力

Product Agent 需要支持连续对话中的状态维持：

```
用户: "帮我找一台笔记本"
  → product_search(category="笔记本") → 返回列表

用户: "5000元以下的"
  → product_search(category="笔记本", max_price=5000) → 缩小范围

用户: "华为的"
  → product_search(category="笔记本", max_price=5000, brand="华为") → 最终结果
```

实现方式：每次 product_search 时，将历史筛选条件注入 Tool 的 description（而不是维护全局状态）。

### 支持的自然语言指令

- "最便宜的" → sort_by="price_asc"
- "评分最高的" → sort_by="rating"
- "性价比高的" → rating ≥ 4.0 AND price_asc
- "和 XX 比哪个好" → 两个 product_detail 对比

---

## 4. Order Agent 完善

### 退换货流程工具

Order Agent 不仅要查订单，还要能回答：

```
用户: "我的订单 JD2024001 申请退货"
  → order_query("JD2024001") → 确认订单状态
  → order_return("JD2024001") → 返回退换货流程说明
  → 如果涉及政策 → policy_retrieval("退货政策")
```

### 物流跟踪

```
用户: "我的货到哪了"
  → logistics_track(order_no="JD2024001")
  → 返回物流轨迹（时间线）
```

---

## 5. Memory Manager 集成

### ShortTermMemory 具体实现

```python
class ShortTermMemory:
    def __init__(self, redis_url: str | None = None):
        self._redis = redis.from_url(redis_url) if redis_url else FakeRedis()

    async def append(self, session_id: str, role: str, content: str) -> None:
        key = f"session:{session_id}:history"
        await self._redis.rpush(key, json.dumps({"role": role, "content": content}))
        await self._redis.ltrim(key, -20, -1)  # 最多 20 条
        await self._redis.expire(key, 3600)     # 1 小时过期

    async def get_history(self, session_id: str, limit: int = 10) -> list[dict]:
        key = f"session:{session_id}:history"
        raw = await self._redis.lrange(key, -limit, -1)
        return [json.loads(r) for r in raw]
```

### LongTermMemory 具体实现

```python
class LongTermMemory:
    def __init__(self, db_session_factory, chroma_client, embedding_service):
        self._db = db_session_factory
        self._chroma = chroma_client.get_or_create_collection("user_memory")
        self._embedding = embedding_service

    # 画像存在 SQLite users.preferences 字段
    async def get_user_profile(self, user_id: int) -> dict | None: ...
    async def update_user_profile(self, user_id: int, updates: dict) -> None: ...

    # 事实存 ChromaDB，每条 = {id, text, user_id, timestamp}
    async def add_fact(self, user_id: int, fact: str, metadata: dict | None = None) -> None:
        embedding = self._embedding.embed(fact)
        self._chroma.add(
            documents=[fact],
            embeddings=[embedding],
            metadatas=[{"user_id": user_id, **(metadata or {})}],
            ids=[f"fact_{uuid4().hex[:12]}"],
        )

    async def search_facts(self, user_id: int, query: str, top_k: int = 3) -> list[str]:
        embedding = self._embedding.embed(query)
        results = self._chroma.query(
            query_embeddings=[embedding],
            n_results=top_k,
            where={"user_id": user_id},
        )
        return results["documents"][0] if results["documents"] else []
```

---

## 6. Chat UI 页面（Home.py）

### 页面布局

```
┌─────────────────────────────────────────────┐
│  Live Dissect (侧边)         Chat (主区域)   │
│  ┌──────────────┐          ┌──────────────┐ │
│  │ 架构图        │          │ 对话历史      │ │
│  │              │          │              │ │
│  │ Router ◉     │          │ user: ...    │ │
│  │  ↓           │          │ AI: ...      │ │
│  │ Planner ◉   │          │              │ │
│  │  ↓           │          │    Trace 展开 │ │
│  │ Product ◉   │          │    ↓          │ │
│  │  ↓           │          │              │ │
│  │ Response ◉  │          │ user: ...    │ │
│  └──────────────┘          │ AI: ...      │ │
│                            └──────────────┘ │
│                             [输入框]         │
└─────────────────────────────────────────────┘
```

### Live Dissect 实现

```python
# st.graphviz_chart 或 mermaid 绘制有向图
# 当前节点通过 st.markdown 高亮（加背景色或标记）
# 每个节点下方显示累计耗时

def render_live_dissect(trace: AgentTrace, current_node: str | None = None):
    """渲染架构图 + 高亮当前节点"""
    nodes = ["Router", "Planner", "Dispatcher", "Responder"]

    graph = "digraph {"
    for i, node in enumerate(nodes):
        color = "lightgreen" if node == current_node else "lightgray"
        graph += f'"{node}" [style=filled, fillcolor="{color}"];'
        if i < len(nodes) - 1:
            graph += f'"{node}" -> "{nodes[i+1]}";'
    graph += "}"

    st.graphviz_chart(graph)

    # 下方时间线
    if trace and trace.steps:
        for step in trace.steps:
            with st.expander(f"{step.node_name} — {step.latency_ms}ms"):
                st.text(step.output[:200])
```

### 更新策略

```
1. 用户输入 → POST /api/agent/chat (同步请求)
2. 请求期间：每隔两秒 GET /api/trace/{trace_id} → 更新 Live Dissect
3. 请求完成：显示完整回答 + Trace 可展开
```

注意：Streamlit 是同步框架，不能真正实时推送。方案：
- 简单版：请求完成后一次性渲染全部步骤
- 进阶版：用 st.rerun + time.sleep(0.5) 轮询（不优雅但 demo 可用）

---

## 7. 设置页面（Settings）

```
LLM 配置
├── API Key:
├── Base URL: https://api.siliconflow.cn/v1
├── Model: Qwen/Qwen3-8B

Embedding 配置
├── API Key:
├── Model: BAAI/bge-large-zh-v1.5

Judge 配置
├── API Key:
├── Model: Qwen/Qwen3-30B

Redis 配置
├── URL: redis://localhost:6379/0
└── [保存]
```

通过 `POST /api/settings` 保存到 session_state（不持久化到 .env）。

---

## 8. 测试

| 测试 | 内容 |
|---|---|
| test_product_agent.py | 多轮筛选 + 排序 mock |
| test_order_agent.py | 订单查询 + 退换货 + 物流链路 |
| test_memory_integration.py | ShortTerm + LongTerm + Agent 注入 |
| test_chat_flow.py | 端到端对话流（mock agent） |

---

## 9. 验收标准

- [ ] Product Agent 可多轮筛选商品（价格 → 品牌 → 推荐）
- [ ] Order Agent 可查订单 + 退换货 + 物流
- [ ] ShortTermMemory 在 fakeredis 下正常工作
- [ ] LongTermMemory 用户画像 + 事实记忆读写
- [ ] Chat UI 可输入问题、展示回答
- [ ] Live Dissect 渲染架构图并高亮节点
- [ ] Trace 可在对话中展开查看
- [ ] Settings 页面可填配置
- [ ] 所有测试通过 + ruff clean

- [ ] **审核门禁：本 spec 完成后须由人审核确认，确认后询问是否要 git commit，再进入下一个 spec**
