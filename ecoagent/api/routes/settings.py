"""Settings 路由 — GET /settings, PUT /settings。

运行时配置查看与更新。
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException

from ecoagent.api.deps import get_settings as get_runtime_settings
from ecoagent.api.schemas import SettingsResponse, SettingsUpdateRequest, SettingsUpdateResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/settings")


@router.get("/", response_model=SettingsResponse)
async def get_settings(
    settings=Depends(get_runtime_settings),
) -> SettingsResponse:
    """读取所有可配置项（非敏感）。"""
    if settings is None:
        raise HTTPException(status_code=503, detail="Settings service is not initialized")
    return SettingsResponse(**settings.get_all())


@router.put("/", response_model=SettingsUpdateResponse)
async def update_settings(
    updates: SettingsUpdateRequest,
    settings=Depends(get_runtime_settings),
) -> SettingsUpdateResponse:
    """更新运行时配置。

    遍历请求体中的非 None 字段，逐个尝试写入。
    全部成功 → 200 + updated_fields；任一失败 → 400 + rejected_fields。
    """
    if settings is None:
        raise HTTPException(status_code=503, detail="Settings service is not initialized")

    updated: list[str] = []
    rejected: list[str] = []

    for key, value in updates.model_dump(exclude_none=True).items():
        try:
            settings.set(key, str(value))
            updated.append(key)
        except ValueError as e:
            logger.warning("Settings update rejected: %s = %r → %s", key, value, e)
            rejected.append(key)

    if rejected:
        raise HTTPException(
            status_code=400,
            detail=f"Rejected fields: {', '.join(rejected)}",
        )

    return SettingsUpdateResponse(
        status="ok",
        updated_fields=updated,
        rejected_fields=rejected,
    )
