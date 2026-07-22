"""API 路由聚合 — 所有 route module 在此注册。"""
from __future__ import annotations

import logging

from fastapi import APIRouter

logger = logging.getLogger(__name__)

router = APIRouter()

# ── 子路由 ──
from ecoagent.api.routes.chat import router as chat_router
from ecoagent.api.routes.kb import router as kb_router
from ecoagent.api.routes.settings import router as settings_router
from ecoagent.api.routes.trace import router as trace_router
from ecoagent.api.routes.metrics import router as metrics_router

router.include_router(chat_router)
router.include_router(kb_router)
router.include_router(settings_router)
router.include_router(trace_router)
router.include_router(metrics_router)


@router.get("/health")
async def health() -> dict[str, str]:
    """健康检查端点。

    可通过 ``GET /api/health`` 访问（见 ``main.py`` 中 ``include_router(prefix="/api")``）。
    """
    return {"status": "ok"}
