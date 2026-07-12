# EcoAgent — 实施任务列表

> 按 Phase 分列，内部按 S 编号顺序执行（除非标注"并行"）。

---

## Phase 1：基础设施 + Agent 核心

### S00 — 项目初始化

- [x] Task: 初始化 pyproject.toml
  - 依赖声明（langgraph / streamlit / chromadb / redis / openai / pymupdf / python-docx / fakeredis / sqlalchemy / aiosqlite / fastapi / uvicorn / httpx 等）
  - ruff 配置（line-length=100, target-version=py310）
  - pytest 配置（testpaths=tests, addopts=-x -v）
  - 项目元数据（name="ecoagent", version="0.1.0"）
  - 验证：`uv sync` 安装成功

- [x] Task: 创建 .gitignore + .env.example
  - 验证：文件存在、key 无实际值

- [x] Task: 创建包骨架（ecoagent/__init__.py + config.py + 空模块）
  - `__version__ = "0.1.0"`
  - `load_config()` 从环境变量读取 Config dataclass
  - 创建 all subpackage __init__.py
  - 验证：`uv run python -c "import ecoagent; print(ecoagent.__version__)"` 打印 0.1.0

- [x] Task: 创建骨架测试（tests/conftest.py + test_config.py）
  - test_config_loads_env
  - test_config_missing_key_uses_default
  - 验证：`uv run pytest -x -v` 至少 2 个测试通过

- [x] Task: ruff 格式化 + lint 检查
  - 验证：`uv run ruff check .` 0 errors

### S01 — Infra 层（LLM / Trace / Memory / Prompt）— 前提: S00

- [x] Task: 实现 LLM 抽象层（从 flexirag 迁入简化）
  - BaseLLM + OpenAILLM + ModelConfig + create_llm 工厂
  - 支持 base_url / api_key / model 配置
  - 验证：单元测试 mock API 可调用

- [x] Task: 实现 AgentTrace（Trace 数据结构 + Collector）
  - TraceStep / AgentTrace dataclass
  - TraceCollector（收集步骤 + 序列化）
  - 验证：单元测试验证 step 收集和序列化正确

- [x] Task: 实现 Memory Manager
  - ShortTermMemory（Redis/fakeredis，存对话上下文）
  - LongTermMemory（SQLite 存用户画像 + ChromaDB 存事实记忆）
  - 验证：短期记忆可追加读取，长期记忆可存储检索

- [x] Task: 实现 Prompt Manager
  - load_prompt(name) → str
  - prompts/ 目录下各 .md 文件（router / product / order / policy / evaluator）
  - 基础 prompt 内容（后续可优化）
  - 验证：load_prompt("router") 返回非空字符串

### S02 — Tool Registry — 前提: S01

- [ ] Task: 实现 BaseTool 接口 + ToolSpec + ToolRegistry
  - name / description / args_schema / execute()
  - register() + list_tools() + execute_tool()
  - 验证：注册一个 toy tool，execute 返回预期结果

- [ ] Task: 实现 5 个 Tool
  - ProductTool（商品搜索/详情，调用 SQLite）
  - OrderTool（订单查询/退换货状态，调用 SQLite）
  - LogisticsTool（物流跟踪，调用 SQLite）
  - PolicyTool（政策 RAG 检索，调用 rag/policy_rag）
  - MembershipTool（会员权益查询，调用 SQLite）
  - 验证：每个 tool.execute() 回非空结果

### S03 — LangGraph Agent 图 — 前提: S01 + S02

- [ ] Task: 定义 Agent State
  - messages / current_step / tool_calls / trace / user_profile
  - 验证：dataclass 定义正确

- [ ] Task: 实现 Router Node
  - 调用 LLM 判断意图领域（product / order / policy / 综合）
  - 多轮对话中支持上下文消歧（结合 Memory）
  - 验证：单元测试 mock LLM 返回各意图

- [ ] Task: 实现 Task Planning Node
  - 将问题分解为任务步骤列表
  - 判断需要调用哪些 Agent
  - 验证：mock LLM 返回结构化 task plan

- [ ] Task: 实现 Dynamic Dispatch Node
  - 根据 Task Plan 分发到 Product/Order/Policy Agent
  - Agent 内执行 tool calls + RAG
  - 验证：mock agent 返回可用的结果

- [ ] Task: 实现 Response Node
  - 汇总各 Agent 结果 → 生成最终回答
  - 验证：mock 输入返回合法回答

- [ ] Task: 组装 StateGraph
  - 连接所有 Node
  - 条件路由（router→plan→dispatch→response）
  - 验证：端到端 agent 可跑通一个完整流程

### S03b — FastAPI 后端 — 前提: S03

- [ ] Task: 实现 FastAPI app 入口 + schemas
  - main.py（app 初始化 + CORS + 路由注册）
  - schemas.py（ChatRequest / ChatResponse / TraceResponse 等 Pydantic 模型）
  - 验证：`uv run uvicorn ecoagent.api.main:app` 启动无报错，/docs 可访问

- [ ] Task: 实现 Agent 对话 API（POST /api/agent/chat）
  - 接收用户问题 → 调用 LangGraph Agent → 返回回答 + Trace ID
  - 验证：curl 请求返回回答

- [ ] Task: 实现 Trace API（GET /api/trace/{id}）
  - 返回 Trace 全步骤数据
  - 验证：对话后通过 trace_id 获取 trace 数据

- [ ] Task: 实现 Eval API（POST /api/eval/run + GET /api/eval/metrics）
  - 接收预设场景 → 触发评估 → 返回指标
  - 验证：种子数据可用

- [ ] Task: 实现 KB API（POST /api/kb/upload + GET /api/kb/documents）
  - 文档上传 + 解析 + 检索 + 列表
  - 验证：上传后可检索

- [ ] Task: 实现 Settings API（GET /api/settings）
  - 返回当前配置信息
  - 验证：返回有效配置

### S04 — 数据层 — 前提: S00（可与 S01/S02/S05 并行）

- [x] Task: 定义 SQLite 数据模型
  - Product / Order / User / Logistics / Category
  - 验证：建表 SQL 正确

- [x] Task: 实现 database.py + repository.py
  - 数据库连接、CRUD 操作
  - 验证：增删改查测试通过

- [x] Task: seed.py + mock 数据
  - 用 LLM 生成 30-50 商品、10-20 订单、用户、物流、分类数据（当前为 fallback 硬编码）
  - `uv run python -m ecoagent.seed` 一键初始化
  - 验证：seed 后 SQLite 中有数据

---

## Phase 2：RAG + Agent 完善

### S05 — RAG 子系统 — 前提: S00（可与 S01/S04 并行）

- [ ] Task: 实现 Parser 层（BaseParser + Markdown/PDF/Docx）
  - base.py（抽象基类）
  - markdown.py（基于标准库解析 md）
  - pdf.py（PyMuPDF 解析文本+表格+图表）
  - docx.py（python-docx 解析文本+表格）
  - 验证：每种格式解析返回结构化内容

- [ ] Task: 实现 Chunker
  - format-aware 自适应切分（按段落/标题/表格边界）
  - 验证：长文档切分成合理大小的 chunks

- [ ] Task: 实现 Embedding + VectorStore（ChromaDB）
  - 兼容 OpenAI 格式的 embedding 调用
  - ChromaDB 封装：add/delete/query
  - 验证：文档存入后可检索

- [ ] Task: 实现 Retriever + Policy RAG Pipeline
  - 多路召回（向量 + keyword fusion）
  - policy_rag.py 完整 pipeline：query→embed→retrieve→rerank→format
  - 验证：政策问题返回 top-K 相关片段

### S06 — Policy Agent + RAG 集成 — 前提: S03 + S05

- [ ] Task: Policy Agent 集成 RAG 检索
  - 调用 PolicyTool（RAG）查询退换货政策/配送说明/FAQ
  - 验证：问"退换货政策是什么"返回正确结果

### S07 — Product / Order Agent 完整工具链 — 前提: S03 + S06

- [ ] Task: Product Agent 完善（多轮商品筛选/推荐）
  - 支持多条件查询（预算/品牌/品类）
  - 支持自然语言排序（"性价比最高"、"最新"）
  - 验证：多轮对话可连续缩小范围

- [ ] Task: Order Agent 完善（订单查询/退换货流程）
  - 查订单详情、退换货状态、物流进度
  - 验证：问"我的订单现在什么状态"返回正确

### S08 — Memory Manager 完整 — 前提: S01 + S04

- [ ] Task: 集成 Memory Manager 进 Agent
  - Agent 启动时加载用户画像
  - 对话中注入短期记忆上下文
  - 验证：长期偏好生效（如"我是铂金会员"对话间的记忆）

---

## Phase 3：UI + 评估 + 打磨

### S09 — Chat UI + Live Dissect — 前提: S03 + S07

- [ ] Task: Streamlit Chat 页面（Home.py）
  - 对话输入/输出（st.chat_input / st.chat_message）
  - Agent 流式调用
  - 验证：页面可交互

- [ ] Task: Live Dissect 组件
  - 架构图（st.graphviz_chart 或 mermaid）
  - Agent 运行过程中高亮当前节点 + 显示耗时
  - 验证：跑一个查询，架构图节点依次高亮

- [ ] Task: 对话历史展示
  - Trace 可展开查看每一步详情
  - 验证：展开后显示 step 输入/输出

### S10 — Trace Dashboard — 前提: S01 + S03

- [ ] Task: Trace Dashboard 页面
  - Flamegraph 视图（各步骤耗时占比）
  - Token 消耗瀑布图
  - Step 卡片可展开
  - 验证：跑多次查询后 Dashboard 渲染正确

### S11 — 架构对比集成进 Evaluation — 前提: S03 + S07

- [ ] Task: 单一 Agent（可选，全部给一个 Agent 处理）
  - 验证：能跟 Multi-Agent 对比

- [ ] Task: Evaluation 页面的"架构决策验证"折叠区
  - Simple / Medium / Complex 三种预设场景
  - 左侧单 Agent 结果 / 右侧 Multi-Agent 结果
  - 对比指标（耗时 / Token / 准确率）
  - 验证：点击跑场景，两侧数据展示

### S12 — Agent Evaluator + Eval Panel — 前提: S07 + S08

- [ ] Task: 实现 Agent Evaluator（LLM-as-Judge）
  - 输入：query + agent_response + trace + expected_answer
  - 评分维度：task_completion / tool_accuracy / faithfulness
  - 使用 JUDGE_MODEL（更强独立模型）
  - 验证：mock 预期答案评分差异明显

- [ ] Task: Evaluation 页面主面板
  - 指标总览（完成率 / 平均步数 / 平均 token / 工具准确率）
  - 历史评估记录
  - 验证：页面数据来自真实 eval 结果

### S13 — Knowledge Base UI — 前提: S05 + S06

- [ ] Task: 知识库管理页面
  - 文档上传（支持 PDF/Word/Markdown）
  - 文档列表 + 删除
  - 验证：上传 PDF 后 Policy Agent 可用新内容检索

### S14 — 文档 + 打磨 — 前提: 全部完成

- [ ] Task: 编写 ADR（架构决策记录）
  - ADR-001: Multi-Agent vs Single-Agent 架构选择
  - ADR-002: Tool Registry 接口设计
  - ADR-003: Memory 分层设计
  - ADR-004: LangGraph 使用策略

- [ ] Task: 架构图输出（docs/architecture.md）
  - 验证：图能在 README 中展示

- [ ] Task: README + Demo GIF
  - README 项目简介 + 架构图 + 快速开始 + 项目结构
  - 录屏 -> GIF（展示对话 + Live Dissect + Trace）
  - 验证：README 可读

- [ ] Task: 全项目自测 + 最终打磨
  - 全部测试通过
  - ruff clean
  - 手动跑一遍所有 demo 流程
