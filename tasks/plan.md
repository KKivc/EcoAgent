# Implementation Plan: Plan-07 打磨 (Polish)

## Overview

本 plan 是 EcoAgent 项目最后的打磨阶段。Plan-01 到 Plan-06 所有功能已实现并测试通过，当前工作区有 39 个文件的未提交改动（KB 异步 ingest/UI 优化/修复）。Plan-07 的目标是：清理当前改动 → 补全文档 → 修复 lint → 完成示意截图，使项目达到演示/展示状态。

## 上下文 (Context)

**已完成功能**：RAG 管线 → 图谱增强检索 → Supervisor-Worker 多 Agent 架构 → 三层记忆 (L1/L2/L3) → FastAPI 后端 → Streamlit UI (Chat + KB 管理)。720 个测试用例全部通过。

**当前工作区状态**：39 个文件已修改（已测试通过，含 KB API async ingest 重构、UI 打字动画/复制按钮、KBRAG progress callback、tasks/plan.md/todo.md 回退为全局路线图等）。这些改动需要先审查、修复 lint、然后提交。

**待补全**：
- ADR 文档（4 个关键决策）
- ruff 清理（5 个错误 + 3 个格式问题）
- README 的截图引用缺少实际截图文件

## 架构决策

- **ADR 暂缓写入**：先完成所有代码改动和测试，确保项目稳定后再记录决策。
- **ruff fix + format**：使用 `--fix` 和 `--unsafe-fixes` 解决 5 个 lint 错误，再执行 `ruff format` 解决 3 个格式问题。
- **截图用 `uv run streamlit` 手动截图**：前端 UI 需在浏览器中加载后截图保存，无法自动生成。
- **改动组织**：所有改动已在工作区就绪，不需要额外开发——只需修复、验证、提交。

## Task List

### Phase 1: 代码清理

- [ ] Task 1: ruff lint 修复
  - **Description**: 修复 5 个 ruff 错误（F401 多余 import → 删除；F821 `Callable` 未 import → 添加 `from collections.abc import Callable`；F841 未使用变量 `status` → 用 `_` 替换；E401 多 import 在一行 → 拆分；E402 import 不在文件顶 → 检查是否可移动）。
  - **Acceptance**: `uv run ruff check . --no-cache` 返回 0 errors 0 warnings
  - **Verification**: `uv run ruff check . --no-cache`
  - **Files likely touched**: `ecoagent/api/routes/chat.py`, `ecoagent/api/routes/kb.py`, `ecoagent/rag/kb_rag.py`, `ecoagent/rag/graph_store.py`, `ui/pages/03_Knowledge_Base.py`
  - **Estimated scope**: XS

- [ ] Task 2: ruff format 修复
  - **Description**: 用 `ruff format .` 解决 3 个格式问题（`kb.py`, `schemas.py`, `Home.py`）。
  - **Acceptance**: `uv run ruff format . --check` 返回 "already formatted"
  - **Verification**: `uv run ruff format . --check`
  - **Files likely touched**: `ecoagent/api/routes/kb.py`, `ecoagent/api/schemas.py`, `ui/Home.py`
  - **Estimated scope**: XS

- [ ] Task 3: 修复测试 + 全量测试验证
  - **Description**: 先修复因 worker base.py 消息文本变更导致的测试失败（`test_max_react_rounds_exceeded` 匹配旧文本 `"处理轮次上限"` 但新文本改为 `"处理上限"`）。然后运行全量测试，确认所有 720 个用例全部通过。
  - **Acceptance**:
    - 测试断言更新为匹配新消息文本
    - `uv run pytest -x` 全部通过
  - **Verification**: `uv run pytest -x -v`
  - **Files likely touched**: `tests/test_agents_base.py`
  - **Estimated scope**: XS

### Phase 2: 文档补全

- [ ] Task 4: ADR-01 — MarkItDown 统一解析器
  - **Description**: 写第一篇 ADR，记录替换三套旧 Parser 为 MarkItDown 的决策背景、方案对比（MarkItDown 1 file vs 旧 3 file 分散）、影响（PDF 图片提取改为 content hash 去重存储）。
  - **Acceptance**: `docs/adr/adr-01-markitdown-parser.md` 存在，包含 Context / Decision / Consequences
  - **Verification**: 手动阅读文件，内容合理
  - **Files**: `docs/adr/adr-01-markitdown-parser.md` (新)
  - **Estimated scope**: S

- [ ] Task 5: ADR-02 — Supervisor-Worker 多 Agent 架构
  - **Description**: 记录从单 Agent 升级到 Supervisor-Worker 的决策：为什么要用 LLM 路由而不是固定的 if-else，Worker 隔离设计（tool 范围限定 + prompt 隔离），比 LangGraph 的 AgentExecutor 优势在哪。
  - **Acceptance**: `docs/adr/adr-02-supervisor-worker.md` 存在
  - **Verification**: 手动阅读
  - **Files**: `docs/adr/adr-02-supervisor-worker.md` (新)
  - **Estimated scope**: S

- [ ] Task 6: ADR-03 — 三层记忆架构 (L1/L2/L3)
  - **Description**: 记录记忆架构演进：从单层 ChatMemory → L1 Redis + L2 State + L3 ChromaDB/BM25。重点说明为什么不用 LangGraph 内置 persistence 解决全部（L1 需要 TTL/msg_id 索引/L3 需要向量+BM25 混合检索）。
  - **Acceptance**: `docs/adr/adr-03-three-layer-memory.md` 存在
  - **Verification**: 手动阅读
  - **Files**: `docs/adr/adr-03-three-layer-memory.md` (新)
  - **Estimated scope**: S

- [ ] Task 7: ADR-04 — 混合检索策略 (BM25 + 向量 + RRF + Reranker)
  - **Description**: 记录 RAG 检索策略选型：bge 系列 embedding 为何选 bge-large-zh-v1.5（中文优化），RRF 参数 k=60 的依据，Reranker 何时启用/跳过。
  - **Acceptance**: `docs/adr/adr-04-hybrid-retrieval.md` 存在
  - **Verification**: 手动阅读
  - **Files**: `docs/adr/adr-04-hybrid-retrieval.md` (新)
  - **Estimated scope**: S

- [ ] Task 8: 创建 README 截图
  - **Description**: 需要 `docs/screenshots/` 目录和两张截图。提供具体操作指导：启动 FastAPI 后端 → 启动 Streamlit → 浏览器打开后手动截取 Chat 页和 KB 页的截图。这是唯一需要手动执行的任务。
  - **Acceptance**: `docs/screenshots/chat.png` 和 `docs/screenshots/kb.png` 存在
  - **Verification**: 手动运行 Streamlit 并截图
  - **Files**: `docs/screenshots/chat.png` (新), `docs/screenshots/kb.png` (新)
  - **Estimated scope**: S (手动操作)

### Checkpoint: 文档完成
- [ ] `ruff check .` 干净
- [ ] `ruff format . --check` 干净
- [ ] 4 个 ADR 文件存在且内容正确
- [ ] 截图文件存在

### Phase 3: 提交与收尾

- [ ] Task 9: 规范提交当前改动
  - **Description**: 将当前 39 个修改文件组织为合理的提交：目前改动涵盖多个独立关注点（KB async ingest、UI 优化、修复、plan 清理）。按语义拆分为 2-3 个提交：① KB 异步 ingest + progress callback ② UI 打字动画/复制按钮 ③ 文档同步（plan/todo/spec）。
  - **Acceptance**: `git log` 显示有意义的提交信息，`git status` 干净（除了 data 目录等 gitignored 内容）
  - **Verification**: `git status`
  - **Estimated scope**: M

- [ ] Task 10: 最终验证
  - **Description**: 在提交后做最终检查：全量测试 + ruff 干净 + 文档完整。
  - **Acceptance**:
    - `uv run pytest` 全部通过
    - `uv run ruff check .` 0 errors
    - `uv run ruff format . --check` clean
    - `docs/adr/` 下有 4 个文件
    - `docs/screenshots/` 下有截图
  - **Verification**: 逐一运行上述命令
  - **Estimated scope**: XS

### Checkpoint: 完成
- [ ] 所有 10 个任务完成
- [ ] git status 干净（除了运行时数据）
- [ ] 项目可演示

## 依赖关系

```
Task 1 (ruff lint) ──→ Task 3 (测试) ──┐
Task 2 (ruff format) ──→ Task 3 (测试) ──┤
                                        │
Task 4-7 (ADR 文档) ──→ Task 8 (截图) ──┼──→ Task 9 (提交) ──→ Task 10 (最终验证)
                                        │
Task 8 (截图) ──────────────────────────┘
```

## 注意事项

- Task 8 截图需要手动操作（Streamlit + FastAPI 需浏览器环境），可以先完成所有代码改动和 ADR，最后一次性截图。
- 4 个 ADR 可以并行完成（互相独立）。
- 提交拆分时注意不要让 `data/` 下的运行时文件（chromadb/、uploads/）被意外 git add。

## Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| ruff `--unsafe-fixes` 可能导致意外改动 | Low | 在 `--unsafe-fixes` 后运行测试，验证无回归 |
| 截图依赖手动操作 | Low | 先完成所有自动化任务，最后统一截图；如果缺少浏览器环境则跳过截图 |
| 提交拆分复杂（39 文件互相依赖） | Medium | 如果改动纠缠严重，考虑一个提交 + 详细 commit message |
