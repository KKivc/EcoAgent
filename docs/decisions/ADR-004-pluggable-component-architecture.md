# ADR-004: Pluggable Component Architecture

## Status

Accepted

## Date

2026-07-24

## Context

EcoAgent 依赖多个外部 AI 服务：LLM（大语言模型）、Embedding（文本嵌入）、Reranker（重排模型）、VLM（视觉语言模型）。项目定位为"简历 Demo"，要求：

1. **可切换供应商** — 不应绑定 OpenAI，应支持任意 OpenAI 兼容接口（base_url + api_key + model）
2. **自动降级** — 缺少某个 API key 时不应崩溃，应 graceful skip
3. **独立开发/测试** — 不依赖外部服务就能运行测试
4. **简历展示价值** — 体现接口抽象和依赖注入的设计能力

此外，这些组件被项目的多层代码依赖：API 层（FastAPI 依赖注入）、Agent 层（LLM 客户端注入）、RAG 层（Embedding 注入）。

## Decision

采用 **抽象基类 + Factory 类方法 + 自动降级** 的可拔插架构：

### Layer 1: 抽象基类（ABC）

每个外部服务对应一个抽象基类，定义核心接口：

| 组件 | 基类 | 核心方法 |
|---|---|---|
| LLM | `LLMClient` (ABCMeta) | `chat()`, `chat_stream()`, `chat_with_tools()` |
| Embedding | `EmbeddingService` | `embed_texts()` |
| Reranker | （通过 Retriever 组合调用） | `rerank()` |
| VLM | `VLMDescriber` | `describe_image()` |

基类使用 Python `ABCMeta` + `@abstractmethod` 确保所有实现必须提供核心方法。`LLMClient` 按功能拆分为三个抽象方法，而非一个大而全的 `execute()`，让调用方按需使用流式/非流式/工具调用。

### Layer 2: from_config() 工厂模式

每个组件实现一个 `from_config()` 类方法，从环境配置自动创建实例：

```python
@classmethod
def from_config(cls) -> KBRAG:
    return cls(
        converter=DocumentConverter(),
        chunker=Chunker(),
        vector_store=VectorStore.from_config(),
        graph_store=GraphStore.from_config(),     # → None if no Neo4j
        extractor=EntityExtractor.from_config(),   # → None if no LLM
        retriever=Retriever.from_config(),         # → skip reranker if no key
    )
```

关键设计点：所有可选组件在工厂方法内自行判断是否可用，返回 `None` 或空操作实例。调用方只需检查 `is None`，无需关心具体的降级逻辑。

### Layer 3: 依赖注入（FastAPI）

FastAPI 应用启动时通过 `from_config()` 创建所有组件实例，通过函数参数或 `app.state` 注入：

```python
@app.on_event("startup")
async def startup():
    kb = KBRAG.from_config()
    app.state.kb = kb
```

测试时只需替换 `from_config()` 为 Mock 实例，无需修改业务代码。

### 自动降级策略

| 组件 | 降级条件 | 降级行为 |
|---|---|---|
| LLM | `api_key` 为空 | 启动时检测，缺失则打印 WARNING |
| Embedding | `api_key` 为空 | VectorStore 变为空操作 |
| Reranker | `api_key` 为空 | 跳过 rerank 步骤，仅用 RRF 结果 |
| VLM | `api_key` 为空 | 跳过图片描述，仅处理文本 |
| Neo4j | `uri` 为空或连接失败 | GraphStore 返回 None，跳过图谱增强 |
| Redis | 连接失败 | 自动降级到 fakeredis |

## Alternatives Considered

### 依赖注入框架（如 dependency-injector）（Rejected）
- 引入额外框架依赖，对简历 Demo 项目过于重
- 大多数组件只需要单例创建，不需要复杂的生命周期管理
- **决策**：FastAPI 的 `app.state` + 手动注入已经够用

### Duck Typing 不定义抽象基类（Rejected）
- Python 的 duck typing 可以省略 ABC，所有组件只是"恰好有同名方法"
- 但这样 IDE 的自动补全和类型检查失效
- `ABCMeta` 的静态约束帮助开发者在写新实现时不会遗漏核心方法
- **决策**：使用 ABCMeta 但不过度设计——每个基类只有 2-4 个方法

### 配置驱动注册中心（将组件声明在 YAML 中）（Rejected）
- 允许用户在 YAML 中声明 `llm: type: openai, model: gpt-4`
- 过于灵活 vs 实际不需要（Demo 项目通常只用一个 LLM 供应商）
- 增加了启动时的反射/动态加载复杂度
- **决策**：用环境变量（.env）而非 YAML 注册表

## Consequences

### Positive

- 测试零配置：LLM / Embedding 等在测试中全部 monkey-patched 或 mock，不依赖外部服务
- 切换 LLM 供应商只需改 `.env` 中的 `base_url` + `api_key` + `model`
- 新组件（如添加 Gemini Embedding）只需实现 ABC + `from_config()`，注入即可
- `from_config()` 模式让组件创建逻辑内聚在组件类中，调用方无需知道具体实现

### Negative

- `from_config()` 内部做了两件事：加载配置 + 创建实例，违反了单一职责的严格解释
- 多组件间的依赖关系（如 Retriever 依赖 VectorStore 和 EmbeddingService）在 `from_config()` 中手动装配
- 全局单例模式在多线程/多进程环境下需注意线程安全

### Mitigations

- `from_config()` 仅用于"便捷创建"，不禁止直接构造组件的其他方式
- 组件间的依赖通过构造函数参数显式声明，不隐藏
- 测试时总是使用直接构造或 Mock，不依赖 `from_config()`

## References

- [LLMClient 抽象基类](ecoagent/infra/llm.py)
- [EmbeddingService 实现](ecoagent/rag/embedding.py)
- [VLMDescriber 实现](ecoagent/rag/vlm_describer.py)
- [KBRAG.from_config() 工厂](ecoagent/rag/kb_rag.py)
- [Retriever.from_config() 工厂](ecoagent/rag/hybrid.py)
- [Config 加载](ecoagent/config.py)
