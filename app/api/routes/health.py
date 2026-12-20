from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import Settings, get_settings

router = APIRouter(tags=["health"])


class ProviderStatus(BaseModel):
    sarvam_configured: bool
    llm_configured: bool


class HealthResponse(BaseModel):
    status: Literal["ok"]
    app: str
    version: str
    environment: str
    llm_provider: str
    providers: ProviderStatus


@router.get("/health", response_model=HealthResponse, summary="Service health check")
async def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return service liveness metadata without exposing any credentials."""
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        llm_provider=settings.llm_provider,
        providers=ProviderStatus(
            sarvam_configured=settings.is_sarvam_configured,
            llm_configured=settings.is_llm_configured,
        ),
    )
