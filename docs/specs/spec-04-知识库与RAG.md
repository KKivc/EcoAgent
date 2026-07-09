# Spec-04: 知识库与 RAG

> Feature: 知识库 + RAG 检索系统
> 对应 S05 + S06 + S13
> 前置: Spec-01（数据层）+ Spec-02（LLM 层）+ Spec-03（Tool Registry 中的 KBSearchTool 依赖此模块）
> 注意: 从 flexirag 规划迁入并简化，去掉 HTML parser。该知识库是**通用 RAG 引擎**，不仅限政策文档——可存储政策、FAQ、商品说明、活动规则等。

---

## 1. 功能概述

通用 RAG 知识库引擎：上传任意文档 → 解析 → 切分 → 向量化 → 检索。

知识库可以被任意 Agent 调用（Product / Order / Policy Agent 均可检索相关知识）。
同时提供知识库管理 UI：上传文档、查看文档列表、删除文档。

---

## 2. 解析层（Parser）

### 接口

```python
"""ecoagent/rag/parser/base.py"""


class ParseResult:
    content: str                  # 纯文本内容
    tables: list[dict]           # [{headers: [...], rows: [[...], ...]}]
    images: list[dict]           # [{description: str, page: int}]（Qwen-VL 描述）
    metadata: dict               # {source, page_count, ...}


class BaseParser(ABC):
    @abstractmethod
    def parse(self, file_path: str) -> ParseResult: ...


def create_parser(filename: str) -> BaseParser:
    """根据文件扩展名创建对应 parser

    .md → MarkdownParser
    .pdf → PDFParser
    .docx → DocxParser
    .doc → DocxParser
    """
```

### MarkdownParser

- Python stdlib `markdown` 解析 → 提取文本
- 表格用 `tabulate` 提取
- 无图表处理

### PDFParser

- **PyMuPDF (fitz)** 解析
- 文本提取：`page.get_text()`
- 表格提取：`page.find_tables()` → `.extract()` → Markdown table
- 图表提取：每页截图 → Qwen-VL API 描述 → 纳入内容
- 每页一个 chunk 边界

### DocxParser

- **python-docx** 解析
- 段落：`para.text`
- 表格：`table._cells` → Markdown table
- 图表：不支持（docx 图表难以自动提取，如有需要 fallback 到手动处理）

---

## 3. 切分层（Chunker）

### 策略

| 格式 | 切分策略 |
|---|---|
| Markdown | 按标题层级（## 或 ###）切分 |
| PDF | 按页面切分 + 段落合并（短页面合并到相邻页） |
| Docx | 按连续的段落块切分 |

### 接口

```python
@dataclass
class Chunk:
    content: str
    source: str             # 文件名
    chunk_index: int
    metadata: dict          # {page_num, heading, ...}


class Chunker:
    def chunk(self, parse_result: ParseResult, source: str) -> list[Chunk]: ...
```

### 参数

- `max_chunk_size`: 1000 tokens（约 2000 中文字符）
- `overlap`: 100 tokens（约 200 字符）

---

## 4. 嵌入层（Embedding）

```python
"""ecoagent/rag/embedding.py"""


class EmbeddingService:
    def __init__(self, config: LLMConfig):
        # 与 LLM 共用 OpenAI 兼容客户端，但 embedding 模型独立

    def embed(self, text: str) -> list[float]: ...
    def embed_batch(self, texts: list[str]) -> list[list[float]]: ...

    @property
    def dimension(self) -> int:
        """返回 embedding 维度（用于初始化 ChromaDB）"""
```

和 LLM 共用一个 `OpenAI` 客户端，用不同的 `model` 参数。

---

## 5. 向量存储（VectorStore）

```python
"""ecoagent/rag/vector_store.py"""


class VectorStore:
    def __init__(self, chroma_path: str, embedding_service: EmbeddingService):
        self._client = chromadb.PersistentClient(path=chroma_path)
        self._embedding = embedding_service
        # 初始化 collection: "policies"

    def add_documents(self, chunks: list[Chunk]) -> int:
        """将 chunks 写入 ChromaDB，返回写入数"""

    def delete_document(self, source: str) -> None:
        """删除指定文档的所有 chunks"""

    def query(self, query: str, top_k: int = 5) -> list[dict]:
        """向量检索，返回 [{content, score, source, chunk_index, metadata}]"""

    def list_documents(self) -> list[str]:
        """获取已上传的文档源文件名列表"""

    def get_document_count(self) -> int:
        """获取文档总数"""
```

---

## 6. 检索层（Retriever）

```python
"""ecoagent/rag/retriever.py"""


class Retriever:
    def __init__(self, vector_store: VectorStore, embedding_service: EmbeddingService):
        ...

    def retrieve(self, query: str, top_k: int = 5) -> list[dict]:
        """
        多路召回:
        1. 向量检索 (ChromaDB query)
        2. 如果有 reranker → 重排序
        3. 格式化返回 [{content, score, source}]
        """

    def retrieve_with_rerank(self, query: str, top_k: int = 5) -> list[dict]:
        """向量检索 → reranker 重排序 → 返回 top_k"""
```

### Reranker 集成（可选）

```python
class RerankerService:
    def __init__(self, config: LLMConfig):
        # 使用 BGE Reranker（OpenAI 兼容 API）

    def rerank(self, query: str, candidates: list[str], top_k: int = 3) -> list[tuple[str, float]]:
        """返回 [(text, score), ...] 按分数降序"""
```

如果 RERANKER_API_KEY 未配置 → 跳过 rerank，直接用 ChromaDB 的 `_distance` 排序。

---

## 7. 知识库 RAG Pipeline（KBRAG）

```python
"""ecoagent/rag/kb_rag.py"""


class KBRAG:
    """端到端知识库检索管线"""

    def __init__(
        self,
        llm_config: LLMConfig,
        embedding_config: LLMConfig,
        chroma_path: str,
        reranker_config: LLMConfig | None = None,
    ):
        self.embedding = EmbeddingService(embedding_config)
        self.vector_store = VectorStore(chroma_path, self.embedding)
        self.retriever = Retriever(self.vector_store, self.embedding)

        if reranker_config and reranker_config.api_key:
            self.reranker = RerankerService(reranker_config)
        else:
            self.reranker = None

    def retrieve(self, query: str, top_k: int = 5) -> str:
        """检索知识库 → 格式化返回"""
        results = self.retriever.retrieve(query, top_k)
        # 如果有 reranker 且候选数 > top_k × 2
        if self.reranker and len(results) > top_k * 2:
            candidates = [r["content"] for r in results]
            reranked = self.reranker.rerank(query, candidates, top_k)
            results = reranked
        return self._format(results)

    def _format(self, results: list[dict]) -> str:
        """格式化为 LLM 友好文本"""

    def ingest_document(self, file_path: str) -> int:
        """上传 → 解析 → 切分 → 嵌入 → 存储"""

    def delete_document(self, source: str) -> None:
        """从向量库删除文档"""

    def list_documents(self) -> list[str]: ...
```

---

## 8. API 路由

### POST /api/kb/upload

上传文档（multipart/form-data）→ 解析 → 存入 ChromaDB。

```python
@router.post("/api/kb/upload")
async def upload_document(file: UploadFile) -> dict:
    """
    返回:
    {"status": "ok", "source": "退货政策.pdf", "chunks": 15}
    """
```

### GET /api/kb/documents

获取已上传文档列表。

```python
@router.get("/api/kb/documents")
async def list_documents() -> list[dict]:
    """
    返回:
    [{"source": "退货政策.pdf", "chunks": 15, "uploaded_at": "..."}]
    """
```

### DELETE /api/kb/documents/{source}

删除文档及对应向量。

```python
@router.delete("/api/kb/documents/{source}")
async def delete_document(source: str) -> dict:
    """
    返回: {"status": "ok"}
    """
```

---

## 9. Streamlit 知识库管理页面

**页面位置:** `ui/pages/04_Knowledge_Base.py`

**布局:**

```
知识库管理

[上传文档] 按钮 → 文件选择器（PDF / Word / Markdown）
    ↓ 上传后状态提示：解析中... → 完成（X 个 chunks）

已上传文档列表:
┌──────────────┬───────┬──────────────┬──────────┐
│ 文件名        │ Chunks │ 上传时间     │ 操作     │
├──────────────┼───────┼──────────────┼──────────┤
│ 退货政策.pdf  │ 12    │ 2026-07-09   │ [删除]   │
│ 会员权益.md   │ 5     │ 2026-07-09   │ [删除]   │
└──────────────┴───────┴──────────────┴──────────┘

检索测试（折叠区）:
Query: [输入框] → [检索]
结果：
- chunk 1 (score: 0.89) ...
- chunk 2 (score: 0.76) ...
```

---

## 10. 测试

| 测试 | 内容 |
|---|---|
| test_parser_markdown.py | 简单 md 解析 + 表格提取 |
| test_parser_pdf.py | pdf 文本 + 表格 + mock Qwen-VL |
| test_parser_docx.py | docx 段落 + 表格 |
| test_chunker.py | 三种格式切分数量和大小 |
| test_embedding.py | mock embedding API |
| test_vector_store.py | ChromaDB add/query/delete test |
| test_retriever.py | 检索返回 top K |
| test_policy_rag.py | 端到端 ingest → retrieve |

---

## 11. 验收标准

- [ ] PDF/Word/Markdown 三种格式解析成功
- [ ] Chunker 生成合理大小的 chunks（≤ 1000 tokens）
- [ ] ChromaDB 写入 + 检索可用
- [ ] Reranker 在配置时生效，未配置时自动跳过
- [ ] KBRAG.retrieve("退货政策") 返回相关片段
- [ ] API 上传/列表/删除 三个端点工作
- [ ] 知识库管理页面可上传 + 展示 + 删除文档
- [ ] 所有测试通过 + ruff clean
- [ ] **审核门禁：本 spec 完成后须由人审核确认，确认后询问是否要 git commit，再进入下一个 spec**
