# Spec-08: 项目文档

> Feature: 文档 + 展示准备
> 对应 S14
> 前置: 所有其他 spec 完成

---

## 1. 功能概述

让面试官在 GitHub 上看到一个**结构清晰、可读性高、能快速上手**的项目。

---

## 2. ADR（架构决策记录）

**存放位置:** `docs/adr/`

### ADR-001: 为什么用 Multi-Agent 而非 Single-Agent

```
标题: Multi-Agent vs Single-Agent 架构选择
状态: 已定
日期: 2026-07-09

背景:
  电商客服场景下，用户请求可能涉及商品、订单、政策等多个领域。
  需要决定用单一 Agent 处理全部，还是按领域拆分。

决策:
  使用 Multi-Agent 架构（Router → Task Planning → Dynamic Dispatch）。

理由:
  1. 每个 Agent 的 prompt 更短（只需专注一个领域）→ Token 更省
  2. Tool 上下文不混淆 → Tool 调用准确率更高
  3. 每个 Agent 可独立扩展
  4. (简历展示角度) 架构设计更复杂，更有展示价值

权衡:
  - 多了 Router + Task Planning 的延迟开销
  - 需要更多 LLM 调用
  - Simple 场景下 Multi-Agent 无优势

后果:
  - 在 Spec-07 中实现架构对比功能，验证 Multi-Agent 在 Complex 场景的优
```

### ADR-002: Tool Registry 接口设计

```
标题: Tool Registry 接口设计
状态: 已定

决策:
  BaseTool(ABC) + ToolSpec dataclass + ToolRegistry 注册表

理由:
  1. 和 LLM 抽象层的风格一致（ABC + 工厂）
  2. Tool 的 schema 自描述 → 自动转 OpenAI function calling 格式
  3. 注册表模式 → 添加新 Tool 只需实现 BaseTool + 一行 registry.register()

替代方案:
  - 直接写 dict 列表 → 不易维护，不统一
  - 装饰器模式 → 好看但调试困难
```

### ADR-003: Memory 分层设计

```
标题: Memory 分层设计
状态: 已定

决策:
  短期记忆（Redis/FakeRedis）+ 长期画像（SQLite）+ 长期事实（ChromaDB）

理由:
  1. 三种数据存取模式不同：会话是缓存、画像是结构 KV、事实是向量检索
  2. 各层独立，替换成本低
  3. 展示对存储系统的理解

权衡:
  - 引入 Redis（fakeredis 兜底），增加配置复杂度
  - 小数据量下 SQLite 三合一也能做，但展示价值低
```

### ADR-004: LangGraph 使用策略

```
标题: LangGraph 使用策略
状态: 已定

决策:
  LangGraph 管流程控制（StateGraph + Node 路由），
  业务逻辑在自己实现的模块中（Tool Registry / Agent / Evaluator）

理由:
  1. LangGraph 擅长状态流转和条件路由
  2. 业务逻辑如果混入 LangGraph，可测试性差
  3. 替换 LangGraph 为另一个框架时，业务逻辑层不需要动

后果:
  - Agent Node 中的代码是纯 Python，不依赖 LangGraph API
  - LangGraph 版本升级时 Node 内部不需改
```

---

## 3. README

### 标题和 logo

```markdown
# EcoAgent 🛒

**电商客服 Multi-Agent 系统 — 简历 Demo 项目**

Agent 是核心，RAG 是 Agent 的一个工具能力。
```

### 架构图（用 mermaid 或图片）

```
![Architecture](docs/architecture.png)
```

### 快速开始

```markdown
## 快速开始

```bash
# 安装
uv sync

# 生成 Mock 数据
uv run python -m ecoagent.seed

# 启动后端
uv run uvicorn ecoagent.api.main:app

# 启动前端（另一个终端）
uv run streamlit run ui/Home.py
```

> 第一次使用，打开 http://localhost:8501 → 聊天页面
> 后端 API 文档：http://localhost:8000/docs
```

### 项目结构

```markdown
## 项目结构

ecoagent/          ← 核心包（Agent / Tool / RAG / API）
ui/                ← Streamlit 前端
docs/              ← 文档（Specs / ADR / 架构图）
tests/             ← 测试
tasks/             ← 实施计划
```

### 功能演示（GIF）

```markdown
## 演示

![Demo](docs/demo.gif)

1. 👉 问一个复杂问题
2. 🤖 Agent 多步推理 → 查商品 / 查订单 / 查政策
3. 📊 打开 Trace Dashboard 看每一步
4. 📈 切换到 Evaluation 看评分
```

### 技术栈

```markdown
## 技术栈

- Agent 编排: LangGraph
- 后端: FastAPI
- 前端: Streamlit
- 向量存储: ChromaDB
- 数据: SQLAlchemy + SQLite
- 缓存: Redis / fakeredis
- LLM: OpenAI 兼容 API
```

### ADR 引用

```markdown
## 架构决策

- [ADR-001: Multi-Agent 架构选择](docs/adr/ADR-001-multi-agent.md)
- [ADR-002: Tool Registry 设计](docs/adr/ADR-002-tool-registry.md)
- [ADR-003: Memory 分层设计](docs/adr/ADR-003-memory.md)
- [ADR-004: LangGraph 使用策略](docs/adr/ADR-004-langgraph-strategy.md)
```

---

## 4. Demo GIF 制作

### 录屏内容（30-60 秒）

```
00-05s: 打开页面 → 看到 Chat + Live Dissect 架构图
05-20s: 输入复杂问题（"刚买的手机降价了，能退差价吗？"）
        → Agent 多步执行 → 架构图节点依次高亮
        → 最终回答
20-30s: 展开 Trace 看每一步详情
30-40s: 切到 Evaluation → 看评分和架构对比
40-50s: 切到 Knowledge Base → 展示已上传的政策文档
50-60s: 返回 Chat，换一个简单问题演示
```

### 制作工具

- ScreenToGif（Windows）或类似工具
- 分辨率：1920x1080 → 缩放至合适大小
- 控制在 5MB 以内（GitHub 限制）

---

## 5. 验收标准

- [ ] 4 个 ADR 文件写完整，含背景/决策/理由/权衡
- [ ] README 结构完整：标题 + 架构图 + 快速开始 + 演示 + 技术栈 + ADR 引用
- [ ] Demo GIF 录制完成，时长 ≤ 60s，大小 ≤ 5MB
- [ ] GitHub README 预览排版正常
- [ ] 所有测试通过 + ruff clean
- [ ] git init → git add → git commit → 推送到 GitHub 可用

- [ ] **审核门禁：本 spec 完成后须由人审核确认，确认后询问是否要 git commit，再进入下一个 spec**
