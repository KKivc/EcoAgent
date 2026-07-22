"""Tests for Settings API — GET /api/settings, PUT /api/settings。

测试策略：用 TestClient + dependency override 注入可控 RuntimeSettings。
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ecoagent.api.deps import get_settings
from ecoagent.api.main import app
from ecoagent.infra.settings import RuntimeSettings


def _make_app(with_settings: RuntimeSettings | None) -> FastAPI:
    """返回一个已 override 依赖的 app 实例。"""
    app.dependency_overrides[get_settings] = lambda: with_settings
    return app


class TestGetSettings:
    """GET /api/settings"""

    def test_get_settings_returns_200(self):
        """正常读取 → 200 + 所有配置项。"""
        s = RuntimeSettings()
        s.set("llm_model", "test-model")
        s.set("llm_temperature", "0.5")
        _make_app(s)

        with TestClient(app) as client:
            resp = client.get("/api/settings")
        assert resp.status_code == 200
        body = resp.json()
        assert body["llm_model"] == "test-model"
        assert body["llm_temperature"] == "0.5"

        app.dependency_overrides.clear()

    def test_get_settings_uses_env_fallback(self, monkeypatch):
        """环境变量值出现在结果中。"""
        monkeypatch.setenv("retrieval_mode", "hybrid")
        s = RuntimeSettings()
        _make_app(s)

        with TestClient(app) as client:
            resp = client.get("/api/settings")
        assert resp.status_code == 200
        body = resp.json()
        assert body["retrieval_mode"] == "hybrid"

        app.dependency_overrides.clear()

    def test_get_settings_full_structure(self):
        """返回完整的 ALLOWLIST 结构。"""
        s = RuntimeSettings()
        _make_app(s)

        with TestClient(app) as client:
            resp = client.get("/api/settings")
        assert resp.status_code == 200
        body = resp.json()
        # 应包含所有白名单字段
        for key in sorted(s.ALLOWLIST):
            assert key in body

        app.dependency_overrides.clear()

    def test_get_settings_none_returns_503(self):
        """settings 未初始化 → 503。"""
        _make_app(None)

        with TestClient(app) as client:
            resp = client.get("/api/settings")
        assert resp.status_code == 503

        app.dependency_overrides.clear()


class TestUpdateSettings:
    """PUT /api/settings"""

    def test_update_valid_field_returns_200(self):
        """正常更新单个字段 → 200 + updated_fields。"""
        s = RuntimeSettings()
        _make_app(s)

        with TestClient(app) as client:
            resp = client.put("/api/settings", json={"llm_temperature": 0.5})
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert "llm_temperature" in body["updated_fields"]
        assert s.get("llm_temperature") == "0.5"

        app.dependency_overrides.clear()

    def test_update_multiple_fields(self):
        """更新多个字段 → 全部成功。"""
        s = RuntimeSettings()
        _make_app(s)

        with TestClient(app) as client:
            resp = client.put(
                "/api/settings",
                json={"llm_model": "gpt-4", "top_k": 10, "retrieval_mode": "vector"},
            )
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["updated_fields"]) == 3
        assert s.get("llm_model") == "gpt-4"
        assert s.get("top_k") == "10"
        assert s.get("retrieval_mode") == "vector"

        app.dependency_overrides.clear()

    def test_update_sensitive_field_returns_400(self):
        """敏感字段（含 KEY）→ 400。"""
        s = RuntimeSettings()
        _make_app(s)

        with TestClient(app) as client:
            resp = client.put("/api/settings", json={"api_key": "sk-test"})
        assert resp.status_code == 400

        app.dependency_overrides.clear()

    def test_update_invalid_temperature_returns_400(self):
        """temperature > 1.0 → 400。"""
        s = RuntimeSettings()
        _make_app(s)

        with TestClient(app) as client:
            resp = client.put("/api/settings", json={"llm_temperature": 1.5})
        assert resp.status_code == 400

        app.dependency_overrides.clear()

    def test_update_invalid_top_k_returns_400(self):
        """top_k > 20 → 400。"""
        s = RuntimeSettings()
        _make_app(s)

        with TestClient(app) as client:
            resp = client.put("/api/settings", json={"top_k": 100})
        assert resp.status_code == 400

        app.dependency_overrides.clear()

    def test_update_invalid_retrieval_mode_returns_400(self):
        """retrieval_mode 不在允许列表 → 400。"""
        s = RuntimeSettings()
        _make_app(s)

        with TestClient(app) as client:
            resp = client.put("/api/settings", json={"retrieval_mode": "semantic"})
        assert resp.status_code == 400

        app.dependency_overrides.clear()

    def test_update_settings_none_returns_503(self):
        """settings 未初始化 → 503。"""
        _make_app(None)

        with TestClient(app) as client:
            resp = client.put("/api/settings", json={"llm_temperature": 0.5})
        assert resp.status_code == 503

        app.dependency_overrides.clear()
