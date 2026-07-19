# Todo: Plan-01 详细任务

Plan-01 目标：搭建 RAG 基础设施，实现上传文档 → 解析 → 切分 → 向量化 → 检索的完整链路。

**范围边界**：
- BM25 / Reranker 推迟到 Plan-02
- Neo4j 知识图谱推迟到 Plan-02
- 不做 Agent 集成（Plan-03）

每个任务要求：改动不超过 5 个文件，有明确验收标准，能独立验证。

---

## 替换 Parser 为 MarkItDown

- [x] Task 1.1: 添加 markitdown 依赖
  - Acceptance: `uv sync` 安装成功；`import markitdown` 可导入
  - Verify: `uv run python -c "import markitdown; print(markitdown.__version__)"` 打印版本号
  - Files: `pyproject.toml`

- [x] Task 1.2: 实现 DocumentConverter
  - Acceptance: 
    - `DocumentConverter(BaseParser).parse(file_path)` 返回 `ParseResult`
    - `ParseResult.content` 输出 Markdown 格式文本（保留 `# - >` 标记）
    - `ParseResult.tables` 正确提取表格结构
    - PDF 图片提取为占位列表
    - 复用现有 `_extract_tables` / `_parse_table` / `_split_table_row`
  - Verify: `uv run python -c "from ecoagent.rag.parser import create_parser; p=create_parser('test.md'); print(p.parse('tests/fixtures/sample.md'))"` 返回非空 ParseResult
  - Files: `ecoagent/rag/parser/converter.py`（新）, `ecoagent/rag/parser/__init__.py`（改）

- [x] Task 1.3: 删除旧 Parser，更新工厂
  - Acceptance: 
    - `create_parser('.md')` / `create_parser('.pdf')` / `create_parser('.docx')` 全部返回 DocumentConverter
    - 旧文件（markdown_parser.py / pdf_parser.py / docx_parser.py）已删除
    - `create_parser('.txt')` 仍抛出 `ValueError`（不支持）
  - Verify: `uv run pytest tests/test_parser_markdown.py tests/test_parser_pdf.py tests/test_parser_docx.py -x -v` 全部通过
  - Files: 删除 `ecoagent/rag/parser/markdown_parser.py`, `pdf_parser.py`, `docx_parser.py`

- [x] Task 1.4: PDF 图片提取→本地缓存 + Chunker VLM 描述注入
  - 背景: 当前 `_extract_images` 仅记录图片数量/页号占位（`description: ""`），
    未经语义描述的图片在 embedding 阶段是噪声。此任务实现方案 B：
    Parser 阶段将图片像素存为本地缓存，Chunker 阶段调用 VLM 生成描述并注入 Chunk。
  - Acceptance:
    - `_extract_images` 迭代 PDF **所有页面**（修复旧版 `doc[0]` bug），记录 1-based 页号
    - Parser 阶段: 用 `pymupdf` 提取图片像素 → 保存到 `data/images/{sha256}.png`
      （content hash 去重，同名文件不重复写入）
    - Chunker 阶段: 对 ParseResult.images 中未描述的图片调用 Qwen-VL API
      生成文本描述；注入到对应 Chunk.content（替换 `[image]` 占位符）
    - Embedding 时图片区域携带语义，而非空串
    - Qwen-VL API key 未配置时 graceful skip，记录警告
  - Verify: `uv run pytest tests/test_parser_pdf.py -x -v` 通过 +
    手动检查 `data/images/` 下生成 `.png` 文件
  - Files: `ecoagent/rag/parser/converter.py`（改）, `ecoagent/rag/chunker.py`（新/改）

---

## Chunker

- [x] Task 2.1: 实现标题结构感知 Chunker
  - Acceptance:
    - `Chunker.chunk(parse_result, source)` → `list[Chunk]`
    - `Chunk` 含 content / source / chunk_index / heading_path / metadata
    - 按 `##` / `###` 标题切分，heading_path 记录层级路径
    - 代码块内的 `#` 不被误识别为标题
    - 表格整体保持在一个 Chunk 内
    - 无标题文档兜底：段落 → 句子
    - max_chunk_size=1000 tokens, overlap=200 tokens（仅大块兜底时）
    - **图片标记处理**：`[image_{sha256[:8]}]` 标记目前全部追加在
      content 末尾，不反映图片在原文位置。Chunker 需要：
      1. 检测 `[image_*]` 并将其保留在所在 Chunk 内
      2. 当前无法精确定位图片归属段落——先保持标记在 Chunk content
         末尾，VLM 注入描述时替换标记文本
      3. 若后续 MarkItDown 在 content 中保留 `[image]` 位置标记，
         则改为按位置注入
  - Verify: `uv run pytest tests/test_chunker.py -x -v` 通过
  - Files: `ecoagent/rag/chunker.py`（新）, `tests/test_chunker.py`（新）

---

## Embedding + VectorStore

- [x] Task 3.1: 实现 EmbeddingService
  - Acceptance:
    - `embed(text)` → `list[float]`
    - `embed_batch(texts)` → `list[list[float]]`
    - 独立 OpenAI 客户端（从 Config 读取 embedding_api_key/base_url/model）
    - 同步实现（不用 async）
  - Verify: `uv run pytest tests/test_embedding.py -x -v` 通过
  - Files: `ecoagent/rag/embedding.py`（新）, `tests/test_embedding.py`（新）

- [x] Task 3.2: 实现 ChromaDB VectorStore
  - Acceptance:
    - `add_documents(chunks)` → int（写入数）
    - `delete_document(source)` → None
    - `query(query, top_k=5)` → `[{content, score, source, chunk_index, metadata}]`
    - `list_documents()` → `list[str]`
    - 持久化路径从 Config.chroma_path 读取
  - Verify: `uv run pytest tests/test_vector_store.py -x -v` 通过
  - Files: `ecoagent/rag/vector_store.py`（新）, `tests/test_vector_store.py`（新）

---

## KBRAG 管线

- [ ] Task 4.1: 实现 KBRAG 端到端管线
  - Acceptance:
    - `ingest_document(file_path)` → dict（含 filename, chunk_count）
    - `retrieve(query, top_k=5)` → str（格式化的检索结果文本）
    - 流程：converter → chunker → embedding → vector_store
    - Embedding API key 未配置时 graceful skip，记录警告
  - Verify: `uv run pytest tests/test_kb_rag.py -x -v` 通过
  - Files: `ecoagent/rag/kb_rag.py`（新）, `tests/test_kb_rag.py`（新）

- [ ] Task 4.2: 更新 `ecoagent/rag/__init__.py` 导出 + 全量回归
  - Acceptance:
    - 导出 KBRAG / Chunker / EmbeddingService / VectorStore
    - `uv run pytest tests/ -x -v` 全部通过
    - `uv run ruff check .` 0 errors
  - Files: `ecoagent/rag/__init__.py`（改）

---

## 依赖顺序

```
1.1 → 1.2 → 1.3
           ↓
2.1
           ↓
3.1 → 3.2
           ↓
4.1 → 4.2
```

---

## 当前状态

Task 3.1 (EmbeddingService) 完成。等待 Task 3.2。
