# Implementation Plan: Plan-02 — 图谱增强检索

## Overview

在 Plan-01（纯向量 RAG）基础上增加三个能力：
1. **知识图谱（Neo4j）** — 存储商品/品类/政策/品牌/操作实体及其关系
2. **实体提取（LLM）** — 文档入库时自动提取实体和关系
3. **混合检索（BM25+向量+RRF+Rerank）** — 提升检索质量

使 `KBRAG.retrieve("华为手机")` 同时返回文本段和实体关联信息。

---

## Architecture Decisions

### 1. GraphStore 遵循现有 graceful degradation 模式
- 同 VLMDescriber：`neo4j_uri` 为空或在连接失败时设置 `_enabled=False`
- 所有方法在 disabled 状态下返回空结果（`[]`），记录警告
- 构造函数不做网络操作，Neo4j 连接延迟到第一次操作

### 2. EntityExtractor 使用 LLM `chat()` + JSON 提示
- 不使用 `chat_with_tools`（实体提取是纯生成任务，不需要工具调用）
- 固定 5 实体 × 4 关系 schema，在 system prompt 中定义
- 提取结果解析为 `(entities: list[dict], relations: list[dict])`
- async（LLMClient 是 async）

### 3. Retriever 采用组合模式
- 向量搜索委托给现有的 `VectorStore.query()`，**Retriever 内部**为混合检索调用 `top_k=10` 作为召回池
  - 纯向量模式（KBRAG 未配置 Retriever）时，`KBRAG.retrieve()` 直接调 `VectorStore.query(top_k=5)`，与 Plan-01 行为一致
- BM25 使用 `rank-bm25` 库 + **jieba 分词**，召回 **top 15**
- RRF：`score = 1 / (k + rank)`，k=60，去重合并 **25 条**
- RRF 后删除最低分 10 条，保留 **15 条**送 Reranker
- Reranker：httpx POST 到 siliconflow rerank API，精排 **15 → 5 条**
- 最终输出 top 5；任一组件不可用时 graceful skip

### 4. KBRAG 扩展保持完全向后兼容
- `graph_store`、`extractor`、`retriever` 都是可选参数，默认 None
- `from_config()` 在 `neo4j_uri` 为空时不创建这些组件
- 组件不存在时回退为纯向量行为（Plan-01 行为不变）

### 5. Entity/Relation Schema（固定，不扩展）

| 实体类型 | 说明 | 示例 |
|----------|------|------|
| `Product` | 商品 | iPhone 15, 华为 Mate 60 |
| `Category` | 品类 | 手机, 笔记本电脑 |
| `Policy` | 政策规则 | 7天无理由退货, 会员折扣 |
| `Brand` | 品牌 | Apple, 华为 |
| `Action` | 操作/流程 | 退货流程, 退款流程 |

| 关系类型 | 主语 | 宾语 | 示例 |
|----------|------|------|------|
| `BELONGS_TO` | Product | Category | iPhone 15 → 手机 |
| `HAS_POLICY` | Product/Category | Policy | 手机 → 7天无理由退货 |
| `RELATED_TO` | Product | Product | iPhone 15 → MagSafe 充电器 |
| `REQUIRES` | Action | Policy/Product | 退货流程 → 商品完好 |

---

## Task List

### Phase 1: Foundation

#### Task 2.1: Neo4j GraphStore + Docker + 配置

**Description:** 添加 Neo4j 依赖，创建 docker-compose.yml，实现 GraphStore 封装类。

**Acceptance criteria:**
- [ ] `docker compose up -d` 启动 Neo4j 容器
- [ ] `GraphStore(uri, user, password)` 成功连接到 Neo4j
- [ ] `upsert_entity("Product", "iPhone 15", {"price": 6999})` 创建/更新节点
- [ ] `upsert_relation("Product", "iPhone 15", "BELONGS_TO", "Category", "手机")` 创建关系
- [ ] `query_entities("Product", name="iPhone 15")` 返回匹配实体
- [ ] `query_related("Product", "iPhone 15")` 返回关联实体和关系
- [ ] `neo4j_uri` 为空时 graceful skip，记录 warning
- [ ] 连接失败时 graceful skip，记录 warning，不抛异常
- [ ] `close()` 释放连接

**Files likely touched:**
- `pyproject.toml`（+ `neo4j` 依赖）
- `docker-compose.yml`（新建）
- `ecoagent/config.py`（+ `neo4j_uri/user/password` 字段）
- `.env.example`（+ Neo4j 配置项）
- `ecoagent/rag/graph_store.py`（新建）
- `tests/test_graph_store.py`（新建）

**Estimated scope:** Medium (4 files + 1 new + 1 test file)

---

#### Task 2.2: EntityExtractor — LLM 实体关系提取

**Description:** 基于 LLMClient 从文档 Chunks 中提取预定义实体和关系。

**Acceptance criteria:**
- [ ] `EntityExtractor(llm_client)` 初始化
- [ ] `extract(chunks: list[Chunk])` → `(entities, relations)`
- [ ] 每个 entity 结构：`{"type": "Product", "name": "iPhone 15", "properties": {...}}`
- [ ] 每个 relation 结构：`{"subject_type": "Product", "subject_name": "iPhone 15", "type": "BELONGS_TO", "object_type": "Category", "object_name": "手机", "properties": {...}}`
- [ ] 只为匹配的实体类型/关系类型提取
- [ ] LLM API key 未配置时 graceful skip，返回 `([], [])`
- [ ] LLM 返回格式异常时优雅降级，不抛异常
- [ ] 使用 `config.llm_*` 配置（与 Agent 共用 LLM）

**Files likely touched:**
- `ecoagent/rag/extractor.py`（新建）
- `ecoagent/rag/__init__.py`（+ 导出）
- `tests/test_extractor.py`（新建）

**Estimated scope:** Medium (2 files + 1 test)

---

#### Task 2.3: Retriever — BM25 + 向量 + RRF + Reranker

**Description:** 实现混合检索器，组合向量检索和 BM25 稀疏检索。

**Acceptance criteria:**
- [ ] `Retriever(vector_store, embedding_service, reranker_cfg=None)` 初始化
- [ ] `add_chunks(chunks)` 更新 BM25（jieba 分词）索引
- [ ] `retrieve(query, top_k=5)` 返回 `[{content, score, source, chunk_index, metadata}, ...]`

**检索管线：**
1. 向量检索 → **top 10**
2. BM25 检索（jieba 分词 + BM25Okapi） → **top 15**
3. RRF 融合 25 条 → 保留 **top 15**（删最低分 10 条）
4. Reranker（siliconflow `POST /rerank`）精排 **15 → 5 条**
5. 输出 top 5

- [ ] BM25 索引首次查询时懒构建
- [ ] RRF：`score = 1 / (60 + rank)`，无加权偏置
- [ ] Embedding API key 缺失时跳过向量检索（纯 BM25 → Rerank）
- [ ] Reranker API key 缺失时跳过重排（RRF top 5 直接输出）
- [ ] 全部组件 disabled 时返回 `[]`
- [ ] 结果按最终得分降序排列

**Files likely touched:**
- `pyproject.toml`（+ `rank-bm25` 依赖）
- `ecoagent/rag/retriever.py`（新建）
- `ecoagent/rag/__init__.py`（+ 导出）
- `tests/test_retriever.py`（新建）

**Estimated scope:** Medium (2 files + 1 test)

---

### Checkpoint: After Tasks 2.1–2.3
- [ ] `uv run pytest tests/test_graph_store.py -x -v` 通过
- [ ] `uv run pytest tests/test_extractor.py -x -v` 通过
- [ ] `uv run pytest tests/test_retriever.py -x -v` 通过
- [ ] `uv run ruff check .` 0 errors

---

### Phase 2: Integration

#### Task 2.4: KBRAG 升级 + 图谱集成

**Description:** 将 GraphStore、EntityExtractor、Retriever 集成到 KBRAG 管线。

**Acceptance criteria:**
- [ ] `KBRAG.__init__` 接收可选 `graph_store`、`extractor`、`retriever` 参数
- [ ] `from_config()` 根据 `neo4j_uri` 配置自动创建/跳过组件
- [ ] `ingest_document` 在向量存储后提取实体并写入 Neo4j
- [ ] `retrieve(query, top_k=5)` 返回格式包含：文本段 + 实体关联
- [ ] Neo4j 不可用时 retrieve 回退为纯向量检索（不崩溃）
- [ ] 返回结果包含来源标注（向量 vs BM25 vs 图谱）
- [ ] 现有 Plan-01 测试全部通过（向后兼容）

**Integration details:**

KBRAG 升级后 `retrieve()` 返回格式示例：
```
检索到 3 条相关结果：

[1] return_policy.md — 向量检索 (0.92)
    自签收之日起7天内可申请无理由退货

[2] return_policy.md — 混合检索 (0.85)
    退货商品需保持包装完好

关联实体：
- 商品「iPhone 15」→ 归属 → 品类「手机」
- 品类「手机」→ 适用政策 → 政策「7天无理由退货」
```

**Files likely touched:**
- `ecoagent/rag/kb_rag.py`（修改）
- `ecoagent/rag/__init__.py`（更新导出）
- `tests/test_kb_rag.py`（新增测试类）

**Estimated scope:** Medium (3 files)

---

### Phase 3: Verification

#### Task 2.5: 全量回归 + Spec 更新

**Description:** 全量测试回归，更新 spec checkbox，代码格式化。

**Acceptance criteria:**
- [ ] `uv run pytest tests/ -x -v` 全部通过
- [ ] `uv run ruff check .` 0 errors
- [ ] `uv run ruff format .` 通过
- [ ] `docs/specs/spec-00-master.md` 更新 Plan-02 模块为 ✅
- [ ] `tasks/todo.md` 标记 Plan-02 完成
- [ ] `tasks/plan.md` 更新状态

**Files likely touched:**
- `docs/specs/spec-00-master.md`
- `tasks/todo.md`
- `tasks/plan.md`

**Estimated scope:** Small

---

## Dependency Graph

```
Task 2.1 (GraphStore) ──→ Task 2.2 (EntityExtractor) ──┐
                                                          ├──→ Task 2.4 (KBRAG 升级) ──→ Task 2.5 (回归)
Task 2.3 (Retriever) ──────────────────────────────────────┘
```

- Task 2.2 需要 2.1（EntityExtractor 的结果存入 GraphStore）
- Task 2.4 需要 2.2 + 2.3（KBRAG 集成提取和混合检索）
- Task 2.1 和 2.3 可以并行开发（前者是 Neo4j 基础设施，后者是 BM25/检索）

---

## Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Neo4j Docker 环境不可用 | 高 — 无法运行集成测试 | GraphStore 全部 graceful skip，测试用 unittest.mock |
| LLM 实体提取质量不稳定 | 中 — 实体噪声影响检索 | 固定 prompt + JSON schema + 仅提取明确命中的实体 |
| jieba 分词精度 | 低 — 电商专名（iPhone 15 / 7天无理由退货）可能被错误切分 | 向量搜索兜底；自定 jieba 用户词典可后续优化 |
| rank-bm25 依赖冲突 | 低 | 纯 Python 库，无 C 扩展 |
| siliconflow rerank API 不稳定 | 低 — 不影响核心流程 | Reranker 异常时不阻塞，回退到 RRF 结果 |

## Open Questions

无（架构决策已明确）

---

## Verification Plan

1. **每 Task 独立验证：** `pytest tests/test_<module>.py -x -v`
2. **Phase 2 checkpoint：** `pytest tests/test_kb_rag.py -x -v`
3. **全量回归：** `pytest tests/ -x -v && ruff check .`
