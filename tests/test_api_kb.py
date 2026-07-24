"""Tests for KB API — POST /api/kb/upload, GET /api/kb/documents, DELETE /api/kb/documents/{filename}。

测试策略：mock KBRAG，用 tmp_path 模拟文件操作。
"""

from __future__ import annotations

import os
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException

from ecoagent.api.deps import get_kbrag
from ecoagent.api.main import app

# ── Helpers ──────────────────────────────────────────────────


def _mock_kbrag(chunk_count: int = 3, indexed_docs: list[str] | None = None) -> MagicMock:
    """创建一个 mock KBRAG，ingest_document 返回固定 chunk_count。"""
    kb = MagicMock()
    kb.ingest_document = AsyncMock(
        return_value={
            "filename": "test.md",
            "chunk_count": chunk_count,
            "entity_count": 0,
            "relation_count": 0,
        }
    )
    kb.vector_store = MagicMock()
    kb.vector_store.list_documents.return_value = indexed_docs or []
    return kb


# ── Validation ──────────────────────────────────────────────


class TestFilenameValidation:
    """_validate_filename / _validate_extension 单元测试。"""

    def test_validate_filename_normal(self):
        """正常文件名通过校验。"""
        from ecoagent.api.routes.kb import _validate_filename

        assert _validate_filename("test.md") == "test.md"

    def test_validate_filename_traversal_raises(self):
        """路径穿越文件名 → 400。"""
        from ecoagent.api.routes.kb import _validate_filename

        with pytest.raises(HTTPException) as exc:
            _validate_filename("../../etc/passwd")
        assert exc.value.status_code == 400

    def test_validate_extension_allowed(self):
        """允许的扩展名不报错。"""
        from ecoagent.api.routes.kb import _validate_extension

        _validate_extension("readme.md")  # should not raise
        _validate_extension("doc.pdf")
        _validate_extension("text.docx")
        _validate_extension("notes.txt")

    def test_validate_extension_denied_raises(self):
        """不允许的扩展名 → 400。"""
        from ecoagent.api.routes.kb import _validate_extension

        with pytest.raises(HTTPException) as exc:
            _validate_extension("script.exe")
        assert exc.value.status_code == 400


# ── Upload ───────────────────────────────────────────────────


class TestUploadDocument:
    """POST /api/kb/upload"""

    def test_upload_invalid_extension_returns_400(self, tmp_path, monkeypatch):
        """.exe → 400"""
        import ecoagent.api.routes.kb as kb_routes

        monkeypatch.setattr(kb_routes, "UPLOAD_DIR", str(tmp_path))

        with TestClient(app) as client:
            resp = client.post("/api/kb/upload", files={"file": ("malware.exe", b"bad")})
        assert resp.status_code == 400

    def test_upload_too_large_returns_413(self, tmp_path, monkeypatch):
        """超 10MB → 413"""
        import ecoagent.api.routes.kb as kb_routes

        monkeypatch.setattr(kb_routes, "UPLOAD_DIR", str(tmp_path))
        monkeypatch.setattr(kb_routes, "MAX_UPLOAD_SIZE", 10)

        oversized = b"x" * 11
        with TestClient(app) as client:
            resp = client.post("/api/kb/upload", files={"file": ("large.md", oversized)})
        assert resp.status_code == 413

    def test_upload_path_traversal_returns_400(self, tmp_path, monkeypatch):
        """路径穿越 → 400"""
        import ecoagent.api.routes.kb as kb_routes

        monkeypatch.setattr(kb_routes, "UPLOAD_DIR", str(tmp_path))

        with TestClient(app) as client:
            resp = client.post(
                "/api/kb/upload",
                files={"file": ("../../etc/passwd", b"evil")},
            )
        assert resp.status_code == 400

    def test_upload_valid_file_returns_200(self, tmp_path, monkeypatch):
        """正常 .md → 200 + chunk_count"""
        import ecoagent.api.routes.kb as kb_routes

        monkeypatch.setattr(kb_routes, "UPLOAD_DIR", str(tmp_path))
        app.dependency_overrides[get_kbrag] = lambda: _mock_kbrag(chunk_count=5)

        with TestClient(app) as client:
            resp = client.post(
                "/api/kb/upload",
                files={"file": ("test.md", b"# Hello\nWorld")},
            )
        assert resp.status_code == 200
        body = resp.json()
        assert body["filename"] == "test.md"
        # 异步 ingest：upload 立即返回，chunk_count 暂为 0
        assert body["chunk_count"] == 0
        assert "后台" in body["message"]

        # 文件应实际写入 uploads 目录
        assert os.path.isfile(os.path.join(tmp_path, "test.md"))

        app.dependency_overrides.clear()

    def test_upload_when_kbrag_is_none_returns_503(self, tmp_path, monkeypatch):
        """KBRAG 未初始化 → 503"""
        import ecoagent.api.routes.kb as kb_routes

        monkeypatch.setattr(kb_routes, "UPLOAD_DIR", str(tmp_path))
        app.dependency_overrides[get_kbrag] = lambda: None

        with TestClient(app) as client:
            resp = client.post(
                "/api/kb/upload",
                files={"file": ("test.md", b"data")},
            )
        assert resp.status_code == 503

        app.dependency_overrides.clear()


# ── List ─────────────────────────────────────────────────────


class TestListDocuments:
    """GET /api/kb/documents"""

    def test_list_documents_empty(self, tmp_path, monkeypatch):
        """无文件 → 空列表"""
        import ecoagent.api.routes.kb as kb_routes

        monkeypatch.setattr(kb_routes, "UPLOAD_DIR", str(tmp_path))
        app.dependency_overrides[get_kbrag] = lambda: _mock_kbrag()

        with TestClient(app) as client:
            resp = client.get("/api/kb/documents")
        assert resp.status_code == 200
        body = resp.json()
        assert body["documents"] == []
        assert body["total"] == 0

        app.dependency_overrides.clear()

    def test_list_documents_with_files(self, tmp_path, monkeypatch):
        """有文件 → 返回文件元信息"""
        import ecoagent.api.routes.kb as kb_routes

        monkeypatch.setattr(kb_routes, "UPLOAD_DIR", str(tmp_path))
        app.dependency_overrides[get_kbrag] = lambda: _mock_kbrag(indexed_docs=["a.md", "b.pdf"])

        (tmp_path / "a.md").write_text("# A", encoding="utf-8")
        (tmp_path / "b.pdf").write_text("B", encoding="utf-8")

        with TestClient(app) as client:
            resp = client.get("/api/kb/documents")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 2
        filenames = [d["filename"] for d in body["documents"]]
        assert filenames == ["a.md", "b.pdf"]
        for d in body["documents"]:
            assert "size_bytes" in d
            assert "last_modified" in d

        app.dependency_overrides.clear()


# ── Delete ───────────────────────────────────────────────────


class TestDeleteDocument:
    """DELETE /api/kb/documents/{filename}"""

    def test_delete_document_success(self, tmp_path, monkeypatch):
        """存在 → 204"""
        import ecoagent.api.routes.kb as kb_routes

        monkeypatch.setattr(kb_routes, "UPLOAD_DIR", str(tmp_path))
        (tmp_path / "delete_me.md").write_text("bye", encoding="utf-8")

        kb = MagicMock()
        app.dependency_overrides[get_kbrag] = lambda: kb

        with TestClient(app) as client:
            resp = client.delete("/api/kb/documents/delete_me.md")
        assert resp.status_code == 204

        # 文件已被删除
        assert not os.path.isfile(tmp_path / "delete_me.md")

        # VectorStore.delete_document 被调用
        kb.vector_store.delete_document.assert_called_once_with("delete_me.md")

        app.dependency_overrides.clear()

    def test_delete_nonexistent_returns_404(self, tmp_path, monkeypatch):
        """不存在 → 404"""
        import ecoagent.api.routes.kb as kb_routes

        monkeypatch.setattr(kb_routes, "UPLOAD_DIR", str(tmp_path))
        app.dependency_overrides[get_kbrag] = lambda: MagicMock()

        with TestClient(app) as client:
            resp = client.delete("/api/kb/documents/nope.md")
        assert resp.status_code == 404

        app.dependency_overrides.clear()

    def test_delete_path_traversal_returns_400(self):
        """路径穿越文件名 → 405（由 FastAPI 路由归一化，test 验证 _validate_filename）"""
        from ecoagent.api.routes.kb import _validate_filename

        with pytest.raises(HTTPException) as exc:
            _validate_filename("../../etc/passwd")
        assert exc.value.status_code == 400

    def test_delete_when_kbrag_is_none_returns_503(self, tmp_path, monkeypatch):
        """KBRAG 未初始化 → 503"""
        import ecoagent.api.routes.kb as kb_routes

        monkeypatch.setattr(kb_routes, "UPLOAD_DIR", str(tmp_path))
        (tmp_path / "orphan.md").write_text("data", encoding="utf-8")

        app.dependency_overrides[get_kbrag] = lambda: None

        with TestClient(app) as client:
            resp = client.delete("/api/kb/documents/orphan.md")
        assert resp.status_code == 503

        app.dependency_overrides.clear()
