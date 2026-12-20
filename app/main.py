from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes.health import router as health_router
from app.api.ws.voice import router as voice_router
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import configure_logging, get_logger
from app.services.session.manager import InMemorySessionManager

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Handle application startup and shutdown lifecycle events."""
    settings = get_settings()
    logger.info(
        "Starting %s v%s (env=%s, llm_provider=%s, default_language=%s)",
        settings.app_name,
        settings.app_version,
        settings.app_env,
        settings.llm_provider,
        settings.default_language,
    )

    if not settings.is_sarvam_configured:
        logger.warning("SARVAM_API_KEY is not configured; STT/TTS services will be unavailable until set.")
    if not settings.is_llm_configured:
        logger.warning(
            "API key for active LLM provider '%s' is not configured; LLM calls will be unavailable until set.",
            settings.llm_provider,
        )

    yield

    logger.info("Shutting down %s", settings.app_name)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    configure_logging(settings.log_level)

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
        lifespan=lifespan,
    )

    @application.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
        logger.error(
            "Application error: %s",
            exc.message,
            extra={"operation": "http", "error_code": exc.code},
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.public_message}},
        )

    application.state.session_manager = InMemorySessionManager(settings=settings)
    application.include_router(health_router)
    application.include_router(voice_router)
    return application


app = create_app()
