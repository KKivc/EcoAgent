"""KB 路由 — POST /upload, GET /documents, GET /search, DELETE /documents/{filename}。"""

from __future__ import annotations

import logging
import os
import time

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile

from ecoagent.api.deps import get_kbrag
from ecoagent.api.schemas import (
    DocumentItem,
    DocumentListResponse,
    IngestStatusResponse,
    SearchResponse,
    SearchResultItem,
    UploadResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/kb")

ALLOWED_EXTENSIONS = {".md", ".pdf", ".docx", ".txt"}
MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10 MB
UPLOAD_DIR = "data/uploads"


def _get_status_store(app) -> dict[str, dict]:
    """获取应用级的内存状态字典。"""
    if not hasattr(app.state, "_ingest_status"):
        app.state._ingest_status = {}
    return app.state._ingest_status


def _get_hash_store(app) -> dict[str, str]:
    """获取文件内容 hash → filename 映射（用于去重检测）。"""
    if not hasattr(app.state, "_file_hashes"):
        app.state._file_hashes = {}
    return app.state._file_hashes


async def _background_ingest(
    app,
    filename: str,
    file_path: str,
    file_hash: str = "",
) -> None:
    """后台执行 ingest_document（asyncio.create_task 调用）。

    Args:
        app: FastAPI app.
        filename: 文件名。
        file_path: 完整路径。
        file_hash: SHA-256 十六进制串，用于去重检测。
    """
    store = _get_status_store(app)
    hash_store = _get_hash_store(app)

    # 内容 hash 去重检测
    if file_hash and file_hash in hash_store:
        existing = hash_store[file_hash]
        store[filename] = {
            "status": "complete",
            "chunk_count": 0,
            "error": "",
        }
        logger.info("Skipped duplicate: %s (already ingested as %s)", filename, existing)
        return

    kbrag = getattr(app.state, "kbrag", None)
    if kbrag is None:
        store[filename] = {"status": "failed", "chunk_count": 0, "error": "KBRAG not available"}
        return

    store[filename] = {"status": "pending", "chunk_count": 0, "error": ""}

    def _progress(stage: str, data: dict) -> None:
        store[filename] = {"status": stage, **data}

    try:
        result = await kbrag.ingest_document(file_path, progress_callback=_progress)
        store[filename] = {
            "status": "complete",
            "chunk_count": result.get("chunk_count", 0),
            "error": "",
        }
        # 入库成功后注册 hash
        if file_hash:
            hash_store[file_hash] = filename
        logger.info("Ingest complete: %s (%d chunks)", filename, result.get("chunk_count", 0))
    except Exception:
        logger.warning("Ingest failed for %s", file_path, exc_info=True)
        store[filename] = {"status": "failed", "chunk_count": 0, "error": "See server logs"}


def _validate_filename(filename: str) -> str:
    """校验文件名：路径穿越防护。

    Returns:
        校验通过的文件名（已被 basename）。

    Raises:
        HTTPException 400: 文件名包含路径遍历。
    """
    safe = os.path.basename(filename)
    if safe != filename:
        raise HTTPException(status_code=400, detail="Filename must not contain path separators")
    return safe


def _validate_extension(filename: str) -> None:
    """校验文件扩展名。

    Raises:
        HTTPException 400: 扩展名不在允许列表中。
    """
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension: {ext}. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )


@router.post("/upload", response_model=UploadResponse)
async def upload_document(
    file: UploadFile,
    request: Request,
    kbrag=Depends(get_kbrag),
) -> UploadResponse:
    """上传一个文档。

    校验（含内容 hash 去重）→ 保存 → 后台入库 → 立即返回。
    """
    import asyncio
    import hashlib

    # ── 校验 ──
    filename = _validate_filename(file.filename or "unknown")
    _validate_extension(filename)

    raw = await file.read()
    if len(raw) > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=413, detail="File too large (max 10 MB)")

    if kbrag is None:
        raise HTTPException(status_code=503, detail="Knowledge base is not initialized")

    # 计算内容 hash（用于去重）
    file_hash = hashlib.sha256(raw).hexdigest()
    hash_store = _get_hash_store(request.app)

    # 内容级别去重：相同 hash 跳过入库
    if file_hash in hash_store:
        existing = hash_store[file_hash]
        logger.info(
            "Duplicate detected: %s (same content as %s), skipping ingest", filename, existing
        )
        return UploadResponse(
            filename=filename,
            chunk_count=0,
            message=f"文件内容与「{existing}」相同，跳过重复入库",
        )

    # ── 保存 ──
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    file_path = os.path.join(UPLOAD_DIR, filename)
    with open(file_path, "wb") as f:
        f.write(raw)

    # ── 启动后台入库（asyncio.create_task）──
    asyncio.create_task(_background_ingest(request.app, filename, file_path, file_hash))
    logger.info("Started background ingest for %s (sha256=%s...)", filename, file_hash[:12])

    return UploadResponse(
        filename=filename,
        chunk_count=0,
        message="上传成功，文件正在后台入库",
    )


@router.get("/documents", response_model=DocumentListResponse)
async def list_documents(
    kbrag=Depends(get_kbrag),
) -> DocumentListResponse:
    """列出已入库的文档元信息（从向量索引获取，而非文件系统）。"""
    # 查询向量存储中的实际索引状态
    indexed_filenames: list[str] = []
    if kbrag is not None:
        try:
            indexed_filenames = kbrag.vector_store.list_documents()
        except Exception:
            logger.warning("Failed to query vector store for document list", exc_info=True)

    if not indexed_filenames:
        return DocumentListResponse(documents=[], total=0)

    # 交叉关联文件系统以获取元信息
    items: list[DocumentItem] = []
    for name in sorted(indexed_filenames):
        full = os.path.join(UPLOAD_DIR, name)
        if os.path.isfile(full):
            stat = os.stat(full)
            items.append(
                DocumentItem(
                    filename=name,
                    size_bytes=stat.st_size,
                    last_modified=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stat.st_mtime)),
                )
            )
        else:
            items.append(DocumentItem(filename=name, size_bytes=0, last_modified=""))

    return DocumentListResponse(documents=items, total=len(items))


@router.get("/search", response_model=SearchResponse)
async def search_documents(
    query: str = "",
    top_k: int = 5,
    kbrag=Depends(get_kbrag),
) -> SearchResponse:
    """检索知识库（搜索测试区）。"""
    if not query.strip():
        return SearchResponse(query=query, results=[], total=0)

    if kbrag is None:
        return SearchResponse(query=query, results=[], total=0)

    try:
        raw = kbrag.retrieve_raw(query, top_k=min(top_k, 20))
    except Exception:
        logger.warning("KB search failed for query=%s", query, exc_info=True)
        return SearchResponse(query=query, results=[], total=0)

    results = [
        SearchResultItem(
            content=r.get("content", ""),
            score=r.get("score", 0.0),
            source=r.get("source", ""),
            chunk_index=r.get("chunk_index", 0),
        )
        for r in raw
    ]
    return SearchResponse(query=query, results=results, total=len(results))


@router.delete("/documents/{filename}", status_code=204)
async def delete_document(
    filename: str,
    kbrag=Depends(get_kbrag),
) -> None:
    """删除已上传的文档及其向量索引。"""
    safe = _validate_filename(filename)

    if kbrag is None:
        raise HTTPException(status_code=503, detail="Knowledge base is not initialized")

    file_path = os.path.join(UPLOAD_DIR, safe)
    if not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail=f"Document not found: {filename}")

    # 删除文件
    os.remove(file_path)

    # 删除向量索引
    try:
        kbrag.vector_store.delete_document(safe)
    except Exception:
        logger.warning("Failed to delete vector index for %s", safe, exc_info=True)

    # BM25 缓存失效
    if kbrag.retriever is not None:
        try:
            kbrag.retriever.invalidate_cache()
        except Exception:
            logger.warning("Failed to invalidate retriever BM25 cache", exc_info=True)

    logger.info("Deleted document: %s", safe)


@router.get("/documents/{filename}/status", response_model=IngestStatusResponse)
async def get_document_status(
    filename: str,
    request: Request,
) -> IngestStatusResponse:
    """查询指定文档的入库进度状态（从内存读取）。"""
    safe = _validate_filename(filename)
    store = _get_status_store(request.app)
    data = store.get(safe, {"status": "unknown", "chunk_count": 0, "error": ""})
    return IngestStatusResponse(filename=safe, **data)


@router.get("/diagnose")
async def diagnose_kb(request: Request) -> dict:
    """诊断 KB 各组件状态。"""
    import os as _os

    kbrag = getattr(request.app.state, "kbrag", None)

    # KBRAG 各组件状态
    vect_enabled = False
    embed_enabled = False
    retriever_ok = False
    extractor_enabled = False
    graph_store_enabled = False
    if kbrag is not None:
        vs = getattr(kbrag, "vector_store", None)
        if vs is not None:
            vect_enabled = True
            emb = getattr(vs, "_embedding_service", None)
            if emb is not None:
                embed_enabled = getattr(emb, "_enabled", False)
        retriever_ok = getattr(kbrag, "retriever", None) is not None
        ex = getattr(kbrag, "extractor", None)
        if ex is not None:
            extractor_enabled = getattr(ex, "_enabled", False)
        gs = getattr(kbrag, "graph_store", None)
        if gs is not None:
            graph_store_enabled = getattr(gs, "_enabled", False)

    # 后台任务数量
    pending_tasks = sum(
        1
        for s in _get_status_store(request.app).values()
        if s.get("status") not in ("complete", "failed", "unknown")
    )

    # 文件系统和向量存储中的文档数
    upload_files = []
    if _os.path.isdir("data/uploads"):
        upload_files = [
            f
            for f in _os.listdir("data/uploads")
            if _os.path.isfile(_os.path.join("data/uploads", f))
        ]

    vs_docs: list[str] = []
    if vect_enabled:
        try:
            vs_docs = kbrag.vector_store.list_documents()  # type: ignore[union-attr]
        except Exception:
            vs_docs = []

    return {
        "krag_initialized": kbrag is not None,
        "vector_store_ready": vect_enabled,
        "embedding_enabled": embed_enabled,
        "entity_extractor_enabled": extractor_enabled,
        "graph_store_enabled": graph_store_enabled,
        "retriever_available": retriever_ok,
        "pending_tasks": pending_tasks,
        "upload_dir_files": len(upload_files),
        "upload_dir_filenames": upload_files,
        "vector_store_docs": len(vs_docs),
        "vector_store_filenames": vs_docs,
    }
