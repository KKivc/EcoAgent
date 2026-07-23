"""KB 路由 — POST /upload, GET /documents, GET /search, DELETE /documents/{filename}。"""

from __future__ import annotations

import logging
import os
import time

from fastapi import APIRouter, Depends, HTTPException, UploadFile

from ecoagent.api.deps import get_kbrag
from ecoagent.api.schemas import (
    DocumentItem,
    DocumentListResponse,
    SearchResponse,
    SearchResultItem,
    UploadResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/kb")

ALLOWED_EXTENSIONS = {".md", ".pdf", ".docx", ".txt"}
MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10 MB
UPLOAD_DIR = "data/uploads"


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
    kbrag=Depends(get_kbrag),
) -> UploadResponse:
    """上传并入库一个文档。

    校验 → 保存 → 调用 KBRAG 解析入库 → 返回 chunk 数量。
    """
    # ── 校验 ──
    filename = _validate_filename(file.filename or "unknown")
    _validate_extension(filename)

    raw = await file.read()
    if len(raw) > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=413, detail="File too large (max 10 MB)")

    if kbrag is None:
        raise HTTPException(status_code=503, detail="Knowledge base is not initialized")

    # ── 保存 ──
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    file_path = os.path.join(UPLOAD_DIR, filename)
    with open(file_path, "wb") as f:
        f.write(raw)

    # ── 入库 ──
    result = await kbrag.ingest_document(file_path)

    return UploadResponse(
        filename=result.get("filename", filename),
        chunk_count=result.get("chunk_count", 0),
        message=f"Successfully ingested {result.get('chunk_count', 0)} chunks",
    )


@router.get("/documents", response_model=DocumentListResponse)
async def list_documents() -> DocumentListResponse:
    """列出已上传的文档元信息。"""
    if not os.path.isdir(UPLOAD_DIR):
        return DocumentListResponse(documents=[], total=0)

    items: list[DocumentItem] = []
    for name in sorted(os.listdir(UPLOAD_DIR)):
        full = os.path.join(UPLOAD_DIR, name)
        if not os.path.isfile(full):
            continue
        stat = os.stat(full)
        items.append(
            DocumentItem(
                filename=name,
                size_bytes=stat.st_size,
                last_modified=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stat.st_mtime)),
            )
        )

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

    logger.info("Deleted document: %s", safe)
