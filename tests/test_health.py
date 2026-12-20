from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.exceptions import STTError
from app.main import create_app


def test_health_check_starts_without_api_keys() -> None:
    app = create_app()
    unconfigured = Settings(
        _env_file=None,
        sarvam_api_key="",
        gemini_api_key="   ",
        openai_api_key=None,
    )
    app.dependency_overrides[get_settings] = lambda: unconfigured

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["llm_provider"] == "gemini"
    assert data["providers"] == {
        "sarvam_configured": False,
        "llm_configured": False,
    }


def test_health_check_reports_configured_providers_without_exposing_secrets() -> None:
    app = create_app()
    secret_sarvam = "test-sarvam-secret"
    secret_gemini = "test-gemini-secret"
    configured = Settings(
        _env_file=None,
        sarvam_api_key=secret_sarvam,
        gemini_api_key=secret_gemini,
        llm_provider="gemini",
    )
    app.dependency_overrides[get_settings] = lambda: configured

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    body = response.text
    assert secret_sarvam not in body
    assert secret_gemini not in body
    assert response.json()["providers"] == {
        "sarvam_configured": True,
        "llm_configured": True,
    }


def test_settings_active_llm_provider_tracks_openai_key() -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="openai",
        gemini_api_key="gemini-only",
        openai_api_key=None,
    )
    assert settings.is_llm_configured is False

    settings_with_openai = Settings(
        _env_file=None,
        llm_provider="openai",
        openai_api_key="openai-key",
    )
    assert settings_with_openai.is_llm_configured is True


def test_app_error_handler_returns_structured_json() -> None:
    app = create_app()

    @app.get("/_test-error")
    async def trigger_error() -> None:
        raise STTError("Simulated STT failure")

    with TestClient(app) as client:
        response = client.get("/_test-error")

    assert response.status_code == 502
    assert response.json() == {
        "error": {
            "code": "stt_error",
            "message": "Simulated STT failure",
        }
    }
