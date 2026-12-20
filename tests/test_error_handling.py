from __future__ import annotations

import asyncio
import base64
import logging
from collections.abc import AsyncIterator, Sequence
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient
from google.genai import errors

from app.core.config import Settings
from app.core.exceptions import (
    ConfigurationError,
    LLMError,
    STTError,
    TTSError,
    format_provider_error_detail,
    redact_secret,
)
from app.core.logging import SessionContextFilter, session_id_var, turn_id_var
from app.main import create_app
from app.orchestrator.voice_pipeline import VoicePipeline
from app.services.llm import ChatMessage, GeminiLLMService
from app.services.llm.base import LLMProvider, LLMResponse
from app.services.session.manager import InMemorySessionManager
from app.services.stt import SarvamSTTService
from app.services.stt.base import STTProvider, TranscriptionResult
from app.services.tts import SarvamTTSService
from app.services.tts.base import SynthesisResult, TTSProvider


def test_redact_secret_and_format_provider_error_detail() -> None:
    assert redact_secret("token=super-secret failed", "super-secret") == "token=[REDACTED] failed"
    assert (
        format_provider_error_detail(
            json_body={"error": {"message": "Bad key super-secret"}},
            secret="super-secret",
        )
        == "Bad key [REDACTED]"
    )
    assert format_provider_error_detail(json_body={"detail": "rate limited"}) == "rate limited"
    assert format_provider_error_detail(raw_text="x" * 250, max_length=20) == "x" * 20
    assert format_provider_error_detail(raw_text="   ") == "Unexpected error response"


def test_http_app_error_handler_returns_public_message_only() -> None:
    app = create_app()

    @app.get("/_test-secret-error")
    async def trigger_error() -> None:
        raise STTError(
            "Internal upstream detail with sk-secret-123",
            public_message="Speech-to-text service failed.",
        )

    with TestClient(app) as client:
        response = client.get("/_test-secret-error")

    assert response.status_code == 502
    assert response.json() == {
        "error": {
            "code": "stt_error",
            "message": "Speech-to-text service failed.",
        }
    }
    assert "sk-secret-123" not in response.text


def test_provider_errors_redact_secrets_and_hide_raw_details_from_clients() -> None:
    sarvam_secret = "sarvam-key-xyz"
    gemini_secret = "gemini-key-abc"

    stt_settings = Settings(_env_file=None, sarvam_api_key=sarvam_secret)
    stt_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(500, text=f"upstream boom key={sarvam_secret}")
        )
    )
    stt = SarvamSTTService(settings=stt_settings, http_client=stt_client)
    with pytest.raises(STTError) as stt_exc:
        asyncio.run(stt.transcribe(b"RIFFdata"))
    assert sarvam_secret not in stt_exc.value.message
    assert "[REDACTED]" in stt_exc.value.message
    assert stt_exc.value.public_message == "Speech-to-text service failed to process the audio."

    tts_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(500, json={"message": f"failed for {sarvam_secret}"})
        )
    )
    tts = SarvamTTSService(settings=stt_settings, http_client=tts_client)
    with pytest.raises(TTSError) as tts_exc:
        asyncio.run(tts.synthesize("नमस्ते"))
    assert sarvam_secret not in tts_exc.value.message
    assert "[REDACTED]" in tts_exc.value.message
    assert tts_exc.value.public_message == "Text-to-speech service failed to synthesize audio."

    llm_settings = Settings(_env_file=None, gemini_api_key=gemini_secret)
    api_err = errors.APIError(
        429,
        {"error": {"message": f"Quota hit for {gemini_secret}", "status": "RESOURCE_EXHAUSTED"}},
    )
    client = MagicMock()
    client.aio = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=AsyncMock(side_effect=api_err),
            generate_content_stream=AsyncMock(),
        )
    )
    llm = GeminiLLMService(settings=llm_settings, client=client)
    with pytest.raises(LLMError) as llm_exc:
        asyncio.run(llm.generate([ChatMessage(role="user", content="Hi")]))
    assert gemini_secret not in llm_exc.value.message
    assert "[REDACTED]" in llm_exc.value.message
    assert llm_exc.value.public_message == "Assistant service is busy. Please try again shortly."

    # Missing credential errors hide env var names from client-facing message.
    missing = SarvamSTTService(settings=Settings(_env_file=None, sarvam_api_key=None))
    with pytest.raises(ConfigurationError) as cfg_exc:
        asyncio.run(missing.transcribe(b"RIFFdata"))
    assert "SARVAM_API_KEY" not in cfg_exc.value.public_message


def test_websocket_emits_safe_public_message_for_app_errors() -> None:
    class FailingSTT(STTProvider):
        async def transcribe(self, audio_bytes: bytes, **kwargs: object) -> TranscriptionResult:
            raise STTError(
                "internal host=10.0.0.5 trace=abc",
                public_message="Speech-to-text service failed to process the audio.",
            )

    class UnusedLLM(LLMProvider):
        async def generate(self, messages: Sequence[ChatMessage], **kwargs: object) -> LLMResponse:
            return LLMResponse(text="", provider="gemini", model="fake")

        async def stream(self, messages: Sequence[ChatMessage], **kwargs: object) -> AsyncIterator[str]:
            if False:
                yield ""

    class UnusedTTS(TTSProvider):
        async def synthesize(self, text: str, **kwargs: object) -> SynthesisResult:
            return SynthesisResult(audio_bytes=b"", language_code="hi-IN")

    app = create_app()
    manager = InMemorySessionManager(settings=Settings(_env_file=None))
    app.state.session_manager = manager
    app.state.voice_pipeline = VoicePipeline(
        session_manager=manager,
        stt=FailingSTT(),
        llm=UnusedLLM(),
        tts=UnusedTTS(),
    )

    with TestClient(app) as client:
        with client.websocket_connect("/ws/voice") as ws:
            ws.send_json({"type": "session.start", "session_id": "safe-1"})
            assert ws.receive_json()["type"] == "session.ready"
            ws.send_json({"type": "audio.input", "audio": base64.b64encode(b"audio").decode("ascii")})
            assert ws.receive_json()["state"] == "thinking"
            err = ws.receive_json()
            assert ws.receive_json()["state"] == "listening"

    assert err == {
        "type": "error",
        "code": "stt_error",
        "message": "Speech-to-text service failed to process the audio.",
        "session_id": "safe-1",
    }
    assert "10.0.0.5" not in err["message"]


def test_logging_context_filter_and_turn_id_reset_on_cancel() -> None:
    log_filter = SessionContextFilter()
    s_token = session_id_var.set("sess-42")
    t_token = turn_id_var.set("7")
    try:
        record = logging.LogRecord("test", logging.ERROR, __file__, 1, "boom", (), None)
        assert log_filter.filter(record) is True
        assert record.session_id == "sess-42"
        assert record.turn_id == "7"
        assert record.operation == "-"
        assert record.error_code == "-"

        record_with_extra = logging.LogRecord("test", logging.ERROR, __file__, 1, "boom", (), None)
        record_with_extra.operation = "stt.transcribe"
        record_with_extra.error_code = "stt_error"
        assert log_filter.filter(record_with_extra) is True
        assert record_with_extra.operation == "stt.transcribe"
        assert record_with_extra.error_code == "stt_error"
    finally:
        turn_id_var.reset(t_token)
        session_id_var.reset(s_token)

    class CancellingSTT(STTProvider):
        async def transcribe(self, audio_bytes: bytes, **kwargs: object) -> TranscriptionResult:
            assert turn_id_var.get() == "9"
            raise asyncio.CancelledError

    class UnusedLLM(LLMProvider):
        async def generate(self, messages: Sequence[ChatMessage], **kwargs: object) -> LLMResponse:
            return LLMResponse(text="", provider="gemini", model="fake")

        async def stream(self, messages: Sequence[ChatMessage], **kwargs: object) -> AsyncIterator[str]:
            if False:
                yield ""

    class UnusedTTS(TTSProvider):
        async def synthesize(self, text: str, **kwargs: object) -> SynthesisResult:
            return SynthesisResult(audio_bytes=b"", language_code="hi-IN")

    async def run() -> None:
        manager = InMemorySessionManager(settings=Settings(_env_file=None))
        await manager.create_session(session_id="s-ctx")
        pipeline = VoicePipeline(
            session_manager=manager,
            stt=CancellingSTT(),
            llm=UnusedLLM(),
            tts=UnusedTTS(),
        )

        async def noop(_: object) -> None:
            return None

        with pytest.raises(asyncio.CancelledError):
            await pipeline.process_turn(
                session_id="s-ctx",
                audio_bytes=b"wav",
                send_event=noop,  # type: ignore[arg-type]
                turn_id=9,
            )

    assert turn_id_var.get() == "-"
    asyncio.run(run())
    assert turn_id_var.get() == "-"
