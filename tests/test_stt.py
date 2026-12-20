from __future__ import annotations

import asyncio

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import ConfigurationError, STTError
from app.services.stt import SarvamSTTService

FAKE_AUDIO = b"RIFFfakewavdata"


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "sarvam_api_key": "test-sarvam-key",
        "sarvam_base_url": "https://api.sarvam.ai",
        "default_language": "hi-IN",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _run_transcribe(service: SarvamSTTService, audio: bytes = FAKE_AUDIO, **kwargs: object):
    return asyncio.run(service.transcribe(audio, **kwargs))


def test_transcribe_hindi_sends_expected_request_and_parses_result() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("api-subscription-key")
        captured["content_type"] = request.headers.get("content-type", "")
        captured["body"] = request.read()
        return httpx.Response(
            200,
            json={
                "request_id": "req-123",
                "transcript": "मेरा ऑर्डर अभी तक नहीं आया",
                "language_code": "hi-IN",
                "language_probability": 0.99,
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    service = SarvamSTTService(settings=_make_settings(), http_client=client)

    result = _run_transcribe(service)

    assert captured["method"] == "POST"
    assert captured["url"] == "https://api.sarvam.ai/speech-to-text"
    assert captured["api_key"] == "test-sarvam-key"
    assert "multipart/form-data" in captured["content_type"]
    body = captured["body"]
    assert isinstance(body, bytes)
    assert b'name="model"\r\n\r\nsaaras:v4' in body
    assert b'name="mode"\r\n\r\ntranscribe' in body
    assert b'name="language_code"\r\n\r\nhi-IN' in body
    assert FAKE_AUDIO in body

    assert result.text == "मेरा ऑर्डर अभी तक नहीं आया"
    assert result.language_code == "hi-IN"
    assert result.language_probability == 0.99
    assert result.request_id == "req-123"


def test_transcribe_supports_english_and_other_indian_languages() -> None:
    seen_bodies: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_bodies.append(request.read())
        return httpx.Response(200, json={"transcript": "ok"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    service = SarvamSTTService(settings=_make_settings(), http_client=client)

    _run_transcribe(service, language_code="en-IN")
    _run_transcribe(service, language_code="ta-IN")
    _run_transcribe(service, language_code="unknown")

    assert b'name="language_code"\r\n\r\nen-IN' in seen_bodies[0]
    assert b'name="language_code"\r\n\r\nta-IN' in seen_bodies[1]
    assert b'name="language_code"' not in seen_bodies[2]


def test_transcribe_raw_pcm_requires_and_forwards_input_audio_codec() -> None:
    seen_bodies: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_bodies.append(request.read())
        return httpx.Response(200, json={"transcript": "hello"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    service = SarvamSTTService(settings=_make_settings(), http_client=client)

    with pytest.raises(STTError, match="input_audio_codec"):
        _run_transcribe(service, content_type="audio/pcm")

    result = _run_transcribe(
        service,
        content_type="audio/pcm",
        filename="stream.pcm",
        input_audio_codec="pcm_s16le",
    )
    assert result.text == "hello"
    assert b'name="input_audio_codec"\r\n\r\npcm_s16le' in seen_bodies[0]


def test_transcribe_raises_configuration_error_when_key_missing() -> None:
    service = SarvamSTTService(settings=_make_settings(sarvam_api_key=None))

    with pytest.raises(ConfigurationError, match="SARVAM_API_KEY"):
        _run_transcribe(service)


@pytest.mark.parametrize(
    ("audio", "content_type", "expected"),
    [
        (b"", "audio/wav", "empty"),
        (FAKE_AUDIO, "text/plain", "Unsupported audio content type"),
    ],
)
def test_transcribe_rejects_invalid_audio_before_http_call(
    audio: bytes,
    content_type: str,
    expected: str,
) -> None:
    called = False

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"transcript": "should not run"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    service = SarvamSTTService(settings=_make_settings(), http_client=client)

    with pytest.raises(STTError, match=expected):
        _run_transcribe(service, audio=audio, content_type=content_type)

    assert called is False


def test_transcribe_handles_api_error_response() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={"error": {"message": "Invalid subscription key"}},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    service = SarvamSTTService(settings=_make_settings(), http_client=client)

    with pytest.raises(STTError, match=r"401.*Invalid subscription key") as exc_info:
        _run_transcribe(service)

    assert "test-sarvam-key" not in str(exc_info.value)


def test_transcribe_handles_timeout_and_network_errors() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    timeout_service = SarvamSTTService(
        settings=_make_settings(),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler)),
    )
    with pytest.raises(STTError, match="timed out"):
        _run_transcribe(timeout_service)

    network_service = SarvamSTTService(
        settings=_make_settings(),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(connect_handler)),
    )
    with pytest.raises(STTError, match="request failed"):
        _run_transcribe(network_service)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, json={"request_id": "req-1"}),
        httpx.Response(200, json={"transcript": "ok", "language_probability": "bad-float"}),
    ],
)
def test_transcribe_handles_invalid_response_payload(response: httpx.Response) -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response))
    service = SarvamSTTService(settings=_make_settings(), http_client=client)

    with pytest.raises(STTError):
        _run_transcribe(service)
