# Todo: Plan-02 详细任务

Plan-02 目标：在向量检索基础上增加实体知识图谱和混合检索，提升 KBRAG 检索质量和可解释性。

**范围边界**：
- 不做 Agent 集成（Plan-03）
- EntityExtractor schema 固定 5 实体 4 关系，不扩展
- Neo4j 不可用时全部 graceful skip，不阻碍核心流程

每个任务要求：改动不超过 5 个文件，有明确验收标准，能独立验证。

---

## 依赖关系

```
2.1 ──→ 2.2 ──┐
                ├──→ 2.4 ──→ 2.5
2.3 ───────────┘
```

---

## Task 2.1: Neo4j GraphStore + Docker + 配置

**Description:** 添加 Neo4j 依赖，创建 docker-compose.yml，实现 GraphStore 封装类，支持实体的增删查和关系查询。

**Acceptance criteria:**
- [x] `docker compose up -d` 启动 Neo4j（端口 7687 Bolt + 7474 HTTP）
- [x] `GraphStore(uri, user, password)` 成功连接 Neo4j
- [x] `upsert_entity(entity_type, name, properties)` 创建或更新节点，返回节点 ID
- [x] `upsert_relation(subj_type, subj_name, rel_type, obj_type, obj_name, properties)` 创建关系
- [x] `query_entities(entity_type=None, name=None)` 查询匹配实体列表
- [x] `query_related(entity_type, name, rel_types=None, depth=1)` 查询关联实体和关系
- [x] `close()` 释放连接
- [x] `neo4j_uri` 为空时 `_enabled = False`，记录 warning
- [x] 连接失败时 `_enabled = False`，所有方法返回 `[]`，不抛异常
- [x] 遵循 VLMDescriber 的 graceful degradation 模式

**Verification:**
- [x] `uv run pytest tests/test_graph_store.py -x -v` 通过
- [x] 手动验证：`docker compose up -d` → Neo4j Browser localhost:7474 可访问

**Dependencies:** None

**Files likely touched:**
- `pyproject.toml` — `+ "neo4j>=5.0"`
- `docker-compose.yml` — 新建，含 Neo4j 和 Redis 服务
- `ecoagent/config.py` — `+ neo4j_uri`, `neo4j_user`, `neo4j_password` 字段
- `.env.example` — `+ NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`
- `ecoagent/rag/graph_store.py` — 新建
- `tests/test_graph_store.py` — 新建

**Estimated scope:** Medium (4 文件 + 1 docker-compose + 1 test)

---

## Task 2.2: EntityExtractor — LLM 实体关系提取

**Description:** 基于 LLMClient 从文档 Chunks 中提取预定义的 5 类实体和 4 类关系。

**Acceptance criteria:**
- [x] `EntityExtractor(llm_client)` 接收 `LLMClient` 实例
- [x] `async extract(chunks)` → `tuple[list[dict], list[dict]]`
  - entities: `[{"type": "Product", "name": "iPhone 15", "properties": {}}, ...]`
  - relations: `[{"subject_type": "Product", "subject_name": "iPhone 15", "type": "BELONGS_TO", "object_type": "Category", "object_name": "手机"}, ...]`
- [x] 仅提取 5 个预定义实体类型（Product, Category, Policy, Brand, Action）
- [x] 仅提取 4 个预定义关系类型（BELONGS_TO, HAS_POLICY, RELATED_TO, REQUIRES）
- [x] 提取使用 `config.llm_*` 的 LLM（与 Agent 共享）
- [x] LLM API key 未配置时 graceful skip，返回 `([], [])`
- [x] LLM 返回 JSON 解析失败时返回 `([], [])`，不抛异常
- [x] 多个 Chunks 聚合提取，避免单 chunk 信息不足
- [x] 去重：同一文件重复出现的相同实体只保留一个

**Verification:**
- [x] `uv run pytest tests/test_extractor.py -x -v` 通过

**Dependencies:** Task 2.1（需理解 entity schema，但可独立测试）

**Files likely touched:**
- `ecoagent/rag/extractor.py` — 新建
- `ecoagent/rag/__init__.py` — `+ EntityExtractor` 导出
- `tests/test_extractor.py` — 新建

**Estimated scope:** Medium (2 文件 + 1 test)

---

## Task 2.3: Retriever — BM25(jieba) + 向量 + RRF + Reranker

**Description:** 实现混合检索器，组合向量检索和 BM25 稀疏检索，RRF 融合 + Reranker 重排。

**Acceptance criteria:**
- [x] `Retriever(vector_store, embedding_service, reranker_cfg=None)` 初始化
- [x] `add_chunks(chunks)` 传入 Chunk 列表，更新 BM25 索引（jieba 分词）
- [x] `retrieve(query, top_k=5)` 返回 `list[dict]`（同 VectorStore.query 格式）
  - 内部管道：`VectorStore.query(query, top_k=10)` 作为召回池 → BM25 15 → RRF 25→15 → Rerank 15→5
  - 纯向量模式（无 Retriever）时 `KBRAG.retrieve()` 直接调 `VectorStore.query(top_k=5)`，行为不变
1. 向量检索：`vector_store.query(query, top_k=10)`
2. BM25 检索：jieba 分词 + `BM25Plus` 懒构建索引，返回 top 15
3. RRF 融合：`score = 1 / (60 + rank_vec) + 1 / (60 + rank_bm25)`，去重
4. RRF 后取 top 15（删除最低分 10 条噪声）
5. Reranker：httpx POST 到 `{reranker_base_url}/rerank`，`model=reranker_model`，精排 15→5
6. 输出 top 5

- [x] BM25 索引首次查询时懒构建
- [x] `add_chunks` 后 BM25 索引自动失效，下次查询重建
- [x] Embedding API key 缺失时跳过向量检索（纯 BM25 → Rerank）
- [x] Reranker API key 缺失时跳过重排（RRF top 5 直接输出）
- [x] 所有组件 disabled 时返回 `[]`
- [x] BM25 中文使用 jieba 分词

**Verification:**
- [x] `uv run pytest tests/test_retriever.py -x -v` 通过

**Dependencies:** None（可以独立于 Neo4j 开发测试）

**Files touched:**
- `pyproject.toml` — `+ "rank-bm25>=0.2", "jieba>=0.42"`
- `ecoagent/rag/hybrid.py` — 新建
- `ecoagent/rag/__init__.py` — `+ Retriever` 导出
- `tests/test_hybrid.py` — 新建

**Estimated scope:** Medium (2 文件 + 1 test)

---

### Checkpoint: After Tasks 2.1–2.3
- [x] `uv run pytest tests/test_graph_store.py -x -v` 通过
- [x] `uv run pytest tests/test_extractor.py -x -v` 通过
- [x] `uv run pytest tests/test_retriever.py -x -v` 通过
- [x] `uv run ruff check .` 0 errors

---

## Task 2.4: KBRAG 升级 + 图谱混合检索集成

**Description:** 将 GraphStore、EntityExtractor、Retriever 集成到 KBRAG 管线，使检索同时返回文本段和实体关系。

**Acceptance criteria:**
- [x] `KBRAG.__init__` 接收可选 `graph_store`, `extractor`, `retriever` 参数
- [x] `KBRAG.from_config()` 根据 `config.neo4j_uri` 自动创建/跳过组件
- [x] `ingest_document` 在向量存储后：
  - 调用 `extractor.extract(chunks)` 提取实体关系
  - 调用 `graph_store.upsert_entity/upsert_relation` 写入图谱
  - 调用 `retriever.add_chunks(chunks)` 更新 BM25 索引
  - 返回 `{"filename": ..., "chunk_count": N, "entity_count": M, "relation_count": K}`
- [x] `retrieve(query, top_k=5)` 返回格式包含文本段和实体关联
  ```
  检索到 N 条相关结果：
  [1] source.md — 标签 (score)
      content...
  
  关联实体：
  - 商品「X」→ 归属 → 品类「Y」
  ```
- [x] 所有组件都缺失时行为与 Plan-01 完全一致（向后兼容）
- [x] Neo4j 不可用时 `ingest_document` 仍然完成向量存储（不整体失败）
- [x] 结果包含来源标签：向量检索 / BM25 检索 / 混合检索

**Verification:**
- [x] `uv run pytest tests/test_kb_rag.py -x -v` 新增测试通过
- [x] `uv run pytest tests/test_kb_rag.py::TestGracefulDegradation -x -v` 通过

**Dependencies:** Task 2.2 + Task 2.3

**Files likely touched:**
- `ecoagent/rag/kb_rag.py` — 修改：构造参数、ingest_document、retrieve
- `ecoagent/rag/__init__.py` — 更新导出
- `tests/test_kb_rag.py` — 新增集成测试类

**Estimated scope:** Medium (3 files)

---

## Task 2.5: 全量回归 + Spec 更新

**Description:** 全量回归测试，更新 spec/todo 状态，代码格式化。

**Acceptance criteria:**
- [ ] `uv run pytest tests/ -x -v` 全部通过（含新增 Plan-02 测试）
- [ ] `uv run ruff check .` 0 errors
- [ ] `uv run ruff format . --check` 通过
- [ ] `docs/specs/spec-00-master.md` 更新：
  - GraphStore / EntityExtractor / Retriever 标记为 ✅
  - KBRAG 标记为 Plan-02 ✅
  - ChromaDB 旁边标注 KBRAG 已集成
- [ ] `tasks/todo.md` 全部标记完成

**Verification:**
- [ ] 全量 pytest 通过
- [ ] ruff clean

**Dependencies:** Task 2.4

**Files likely touched:**
- `docs/specs/spec-00-master.md`
- `tasks/todo.md`
- `tasks/plan.md`

**Estimated scope:** Small (3 files)

---

## 当前状态

- Task 2.1 ✅ (GraphStore + Docker + 配置已完成)
- Task 2.2 ✅ (EntityExtractor 已实现)
- Task 2.3 ✅ (Retriever 已实现 — BM25 + 向量 + RRF + Reranker)
- Task 2.4 ✅ (KBRAG 集成 — 构造、ingest、retrieve、graceful degradation)
- Task 2.5 (全量回归 + Spec 更新) 待实现
