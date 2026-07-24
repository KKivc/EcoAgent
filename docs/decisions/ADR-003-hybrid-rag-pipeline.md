# ADR-003: Hybrid Retrieval-Augmented Generation Pipeline

## Status

Accepted

## Date

2026-07-24

## Context

EcoAgent 的客服 Agent 需要从**政策文档**（退货政策、会员权益、售后规则等）中检索信息来回答用户问题。这些文档的特点是：

- 多格式：PDF（扫描件/电子版）、DOCX、Markdown、纯文本、图片
- 结构性强：有标题层级、表格、列表
- 需要精确引用：客服回答需要引用原文，不能编造
- 图片内容：部分文档包含流程图、表格截图

此外，项目还有一个远期目标：**知识图谱增强**——建立实体之间的语义关系（例如"退货政策"↔"7天无理由"↔"运费"），让检索能够沿着关系链扩展。

## Decision

采用五段式混合检索 RAG 管线，每段可独立替换或跳过：

### 阶段 1: 文档解析 — MarkItDown 统一转换器

- **使用 Microsoft MarkItDown** 统一处理 PDF / DOCX / MD / HTML / PPTX 等多格式输入
- 替换了项目早期自行实现的三套独立 Parser（PyMuPDF + python-docx + markdown），统一为单一转换入口
- 输出统一的按标题分段的 markdown 文本
- 图片通过 **Qwen-VL** API 生成描述文本，注入到对应位置的 markdown 中（VLM API key 缺失时 graceful skip）

### 阶段 2: 标题感知 Chunker

- 基于 markdown 标题层级（`#` / `##` / `###`）做段落分割
- 每个 Chunk 保留 `heading_path`（如 "退货政策 > 时效要求 > 7天无理由"），用于检索后精确溯源
- 图片描述文本被注入到所属标题下的 Chunk 中
- VLM 注入的标注帮助向量检索找到图片相关的问答对

### 阶段 3: 混合检索 — 向量 + BM25 + RRF + Reranker

四个子阶段依次推进：

```
Query → Vector Search (ChromaDB) ┐
       → BM25 Keyword (jieba)   ─┤→ RRF Fusion → Cross-Encoder Reranker → Top-K
```

- **向量检索**：使用 OpenAI 兼容的 Embedding API，存储在 ChromaDB
- **BM25 关键字检索**：基于 jieba 分词的中文 BM25Okapi，补充精确关键词匹配（如"7天无理由"）
- **RRF 融合**：Reciprocal Rank Fusion（k=60），合并向量和 BM25 的排名
- **Cross-Encoder Reranker**：使用 bge-reranker-v2-m3 对融合结果做精细重排（API key 缺失时跳过）

每个子阶段都有 graceful skip：Embedding API 不可用时跳过向量检索，Reranker 缺失时只用 RRF 结果。

### 阶段 4: 知识图谱增强 — Neo4j

- 使用 LLM （`EntityExtractor`）从文档中提取实体和关系
- 实体（如"7天无理由退货"、"运费险"）存储为 Neo4j Node
- 关系（如"属于" → Policy → Category）存储为 Neo4j Edge
- 检索时先做向量/BM25 找到候选文档，再在 Neo4j 中沿关系扩展相关内容
- Neo4j 不可用时完全跳过，不影响基础 RAG 流程

### 阶段 5: KB Search Tool

- 对外暴露为 `KBSearchTool`，注册到 ToolRegistry
- ProductAgent / OrderAgent / PolicyAgent 均可通过 `kb_search` 工具检索知识库
- PolicyAgent 的**唯一工具**就是 kb_search（不调用任何 Order/Product 工具）
- 结果自动注入到 Agent 的 Prompt 上下文中

## Alternatives Considered

### 自定义三套独立 Parser（Replaced）
- 初期实现用 PyMuPDF（PDF）、python-docx（DOCX）、markdown 库三套独立代码
- 代码重复度高，每个 Parser 的输出格式不统一
- **决策**：统一到 MarkItDown，输出一致的数据结构 `ParseResult`

### 仅向量检索（Rejected as insufficient）
- BM25 在精确短语匹配（"7天无理由"、"运费险"）上优于向量检索
- 实测纯向量检索在中文政策文档的准确率低于混合检索约 15%
- **决策**：向量 + BM25 + RRF 三者结合

### 跳过 Reranker（Rejected at design time）
- 初期设计没有 reranker，Top-K 直接来自 RRF
- 但 RRF 只是机械化融合，无法做语义级别的精细排序
- **决策**：加入 Cross-Encoder Reranker，作为可跳过环节（API key 驱动）

### 纯 LLM 提取知识图谱（Rejected）
- 最初考虑完全用 LLM 构建知识图谱，但延迟和 token 成本太高
- **决策**：只在文档入库时做一次 Entity Extraction，检索时复用

## Consequences

### Positive

- MarkItDown 统一解析大幅减少了解析代码量（从 3 个 Parser → 1 个 Converter）
- 混合检索（向量 + BM25）在政策文档检索场景中鲁棒性优于单一方法
- VLM 图片描述注入让带截图的文档也能被检索到
- 每个子阶段可独立降级，生产环境从 ChromaDB-only 到完整管线平滑切换
- Neo4j 知识图谱为后续冷启动推荐、FAQ 自动路由等场景留了扩展空间

### Negative

- 完整的 5 段管线延迟较高（embedding + BM25 + RRF + reranker + graph）
- 文档入库时做 VLM 描述 + 实体提取，入库时间比纯向量索引长 3-5 倍
- Neo4j 需要 Docker 部署，增加了项目启动门槛
- MarkItDown 对某些格式特殊的中文 PDF 支持不稳定（需额外 fallback）

### Mitigations

- 异步 ingest 机制：文档上传后后台排队处理，不阻塞用户
- VLM / Neo4j / Reranker 均设 graceful skip，缺失时自动降级
- MarkItDown 后保留原始 PDF 文本作为 fallback 解析结果
- Neo4j 通过 `from_config()` 工厂模式控制：无配置时跳过

## References

- [KBRAG 管线实现](ecoagent/rag/kb_rag.py)
- [DocumentConverter（MarkItDown）](ecoagent/rag/parser/converter.py)
- [Chunker 实现](ecoagent/rag/chunker.py)
- [Hybrid Retriever](ecoagent/rag/hybrid.py)
- [GraphStore（Neo4j）](ecoagent/rag/graph_store.py)
- [EntityExtractor](ecoagent/rag/extractor.py)
- [VectorStore](ecoagent/rag/vector_store.py)
- [EmbeddingService](ecoagent/rag/embedding.py)
- [VLMDescriber](ecoagent/rag/vlm_describer.py)
- [KBSearchTool](ecoagent/tools/kb_search.py)
