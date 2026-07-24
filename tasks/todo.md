# Todo: Plan-07 打磨 (Polish)

---

## Phase 1: 代码清理

### Task 1: ruff lint 修复
- [ ] `uv run ruff check . --no-cache` 返回 0 errors
  - Files: `ecoagent/api/routes/chat.py`, `ecoagent/api/routes/kb.py`, `ecoagent/rag/kb_rag.py`, `ecoagent/rag/graph_store.py`, `ui/pages/03_Knowledge_Base.py`
  - Verify: `uv run ruff check . --no-cache`
  - Scope: XS

### Task 2: ruff format 修复
- [ ] `uv run ruff format . --check` 返回 "already formatted"
  - Files: `ecoagent/api/routes/kb.py`, `ecoagent/api/schemas.py`, `ui/Home.py`
  - Verify: `uv run ruff format . --check`

### Task 3: 修复测试 + 全量测试验证
- [ ] `tests/test_agents_base.py` 中 test_max_react_rounds_exceeded 断言更新
- [ ] `uv run pytest -x -v` 全部通过
  - Fix: base.py 消息从 "处理轮次上限" 改为 "处理上限"，测试 needs to match
  - Verify: `uv run pytest -x -v`

---

## Phase 2: 文档补全

### Task 4: ADR-01 MarkItDown 统一解析器
- [ ] `docs/adr/adr-01-markitdown-parser.md` 创建完成
  - Context: 替换三套旧 Parser 为 MarkItDown 的决策
  - Verify: 手动阅读

### Task 5: ADR-02 Supervisor-Worker 多 Agent 架构
- [ ] `docs/adr/adr-02-supervisor-worker.md` 创建完成
  - Context: 从单 Agent → LLM 路由 + Worker 隔离
  - Verify: 手动阅读

### Task 6: ADR-03 三层记忆架构 (L1/L2/L3)
- [ ] `docs/adr/adr-03-three-layer-memory.md` 创建完成
  - Context: Redis → State → ChromaDB/BM25 记忆演进
  - Verify: 手动阅读

### Task 7: ADR-04 混合检索策略
- [ ] `docs/adr/adr-04-hybrid-retrieval.md` 创建完成
  - Context: BM25 + 向量 + RRF + Reranker 选型
  - Verify: 手动阅读

### Task 8: README 截图
- [ ] `docs/screenshots/chat.png` 存在（Chat 页面截图）
- [ ] `docs/screenshots/kb.png` 存在（KB 管理页面截图）
  - Steps:
    1. `docker compose up -d`（启动 Redis/Neo4j）
    2. `uv run python -m ecoagent.seed`（如果需要 Mock 数据）
    3. `uv run uvicorn ecoagent.api.main:app --reload`
    4. `uv run streamlit run ui/Home.py`
    5. 浏览器打开 http://localhost:8501
    6. 手动截图 Chat 页和 KB 页
  - Verify: `ls docs/screenshots/` 有文件

---

## Phase 3: 提交与收尾

### Task 9: 规范提交当前改动
- [ ] 按语义拆分为合理提交
  - 建议拆分:
    - `feat: async KB ingest with progress callback`（KBRAG + API + KB UI 改动）
    - `feat: UI polish - typing indicator, copy button, CSS`（Home.py + utils + style）
    - `docs: sync spec/todo/plan to master roadmap`（tasks/ + spec 改动）
- [ ] `git status` 干净（运行时数据除外）

### Task 10: 最终验证
- [ ] `uv run pytest -x -v` 全部通过
- [ ] `uv run ruff check .` 0 errors
- [ ] `uv run ruff format . --check` clean
- [ ] `docs/adr/` 有 4 个文件
- [ ] `docs/screenshots/` 有截图
