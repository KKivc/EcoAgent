"""Tests for API infrastructure (Task 4.1).

Tests FastAPI app creation, CORS headers, and health endpoint.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ecoagent.api.main import app


class TestApiMain:
    """Task 4.1 — API infrastructure."""

    def test_app_creates_successfully(self):
        """验证 FastAPI app 创建正常。"""
        assert isinstance(app, FastAPI)
        # TestClient 触发 lifespan，确保完整初始化不报错
        with TestClient(app) as client:
            assert client is not None

    def test_cors_headers_present(self):
        """验证 OPTIONS 预检请求返回正确的 CORS header。"""
        with TestClient(app) as client:
            response = client.options(
                "/api/health",
                headers={
                    "origin": "http://localhost:8501",
                    "access-control-request-method": "GET",
                },
            )
            assert response.headers.get("access-control-allow-origin") == "http://localhost:8501"
            assert "GET" in response.headers.get("access-control-allow-methods", "")

    def test_health_endpoint_returns_200(self):
        """验证 GET /api/health 返回 200 + {"status": "ok"}。"""
        with TestClient(app) as client:
            response = client.get("/api/health")
            assert response.status_code == 200
            assert response.json() == {"status": "ok"}
