# Todo: Plan-07 打磨 (Polish)

---

## Phase 1: 代码清理 ✅

### Task 1: ruff lint 修复 ✅
- [x] `uv run ruff check . --no-cache` 返回 0 errors
  - Files: `ecoagent/api/routes/chat.py`, `ecoagent/api/routes/kb.py`, `ecoagent/rag/kb_rag.py`, `ecoagent/rag/graph_store.py`, `ui/pages/03_Knowledge_Base.py`
  - Verify: `uv run ruff check . --no-cache`
  - Scope: XS

### Task 2: ruff format 修复 ✅
- [x] `uv run ruff format . --check` 返回 "already formatted"
  - Files: `ecoagent/api/routes/kb.py`, `ecoagent/api/schemas.py`, `ui/Home.py`
  - Verify: `uv run ruff format . --check`

### Task 3: 修复测试 + 全量测试验证 ✅
- [x] `tests/test_agents_base.py` 中 test_max_react_rounds_exceeded 断言更新
- [x] `uv run pytest -x -v` 全部通过（720 passed）
  - Fix: base.py 消息从 "处理轮次上限" 改为 "处理上限"，测试 needs to match
  - Verify: `uv run pytest -x -v`

---

## Phase 2: 文档 ☑️

### Task 4-7: ADR 文档 🚫（跳过——用户指示不做）

### Task 8: README 截图 ✅
- [x] `docs/screenshots/chat.png` 存在（Chat 页面截图）
- [x] `docs/screenshots/kb.png` 存在（KB 管理页面截图）
- [x] README 已更新为居中放大 75% 宽度

---

## Phase 3: 提交与收尾 ✅

### Task 9: 规范提交当前改动 ✅
- [x] 提交 `feat(plan-07): KB async ingest, UI polish, lint fix, screenshots, plan/todo sync`（48 files）
- [x] `git status` 干净（运行时数据除外）

### Task 10: 最终验证 ✅
- [x] `uv run pytest -x -v` 全部通过（720 passed）
- [x] `uv run ruff check .` 0 errors
- [x] `uv run ruff format . --check` clean
- [x] `docs/screenshots/` 有截图
