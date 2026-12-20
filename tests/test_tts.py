from __future__ import annotations

import asyncio
import base64
import json

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import ConfigurationError, TTSError
from app.services.tts import SarvamTTSService

FAKE_AUDIO = b"RIFFfakewavbytes"
FAKE_AUDIO_B64 = base64.b64encode(FAKE_AUDIO).decode("ascii")


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "sarvam_api_key": "test-sarvam-secret",
        "sarvam_base_url": "https://api.sarvam.ai",
        "default_language": "hi-IN",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _run_synthesize(service: SarvamTTSService, text: str = "नमस्ते!", **kwargs: object):
    return asyncio.run(service.synthesize(text, **kwargs))


def test_synthesize_hindi_sends_expected_request_and_decodes_audio() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("api-subscription-key")
        captured["payload"] = json.loads(request.read())
        return httpx.Response(
            200,
            json={"request_id": "tts-123", "audios": [FAKE_AUDIO_B64]},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    service = SarvamTTSService(settings=_make_settings(), http_client=client)

    result = _run_synthesize(service)

    assert captured["method"] == "POST"
    assert captured["url"] == "https://api.sarvam.ai/text-to-speech"
    assert captured["api_key"] == "test-sarvam-secret"
    assert captured["payload"] == {
        "text": "नमस्ते!",
        "target_language_code": "hi-IN",
        "model": "bulbul:v3",
        "speaker": "shubh",
        "speech_sample_rate": 22050,
        "output_audio_codec": "wav",
    }

    assert result.audio_bytes == FAKE_AUDIO
    assert result.language_code == "hi-IN"
    assert result.output_audio_codec == "wav"
    assert result.sample_rate == 22050
    assert result.request_id == "tts-123"


def test_synthesize_supports_overrides_for_language_voice_codec_and_pace() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["payload"] = json.loads(request.read())
        return httpx.Response(200, json={"audios": [FAKE_AUDIO_B64]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    service = SarvamTTSService(settings=_make_settings(), http_client=client)

    result = _run_synthesize(
        service,
        "Hello, how can I help?",
        language_code="en-IN",
        speaker="priya",
        sample_rate=16000,
        output_audio_codec="opus",
        pace=1.15,
    )

    assert captured["payload"] == {
        "text": "Hello, how can I help?",
        "target_language_code": "en-IN",
        "model": "bulbul:v3",
        "speaker": "priya",
        "speech_sample_rate": 16000,
        "output_audio_codec": "opus",
        "pace": 1.15,
    }
    assert result.output_audio_codec == "opus"
    assert result.sample_rate == 16000


def test_missing_api_key_raises_configuration_error() -> None:
    service = SarvamTTSService(settings=_make_settings(sarvam_api_key=None))

    with pytest.raises(ConfigurationError, match="SARVAM_API_KEY"):
        _run_synthesize(service)


@pytest.mark.parametrize(
    ("text", "kwargs", "match"),
    [
        ("   ", {}, "empty"),
        ("a" * 2501, {}, "2500"),
        ("hi", {"sample_rate": 12345}, "sample rate"),
        ("hi", {"output_audio_codec": "ogg"}, "codec"),
        ("hi", {"output_audio_codec": "opus", "sample_rate": 22050}, "opus"),
        ("hi", {"pace": 0.4}, "Pace"),
        ("hi", {"pace": 2.5}, "Pace"),
    ],
)
def test_invalid_inputs_raise_tts_error_before_http_call(
    text: str,
    kwargs: dict[str, object],
    match: str,
) -> None:
    called = False

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"audios": [FAKE_AUDIO_B64]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    service = SarvamTTSService(settings=_make_settings(), http_client=client)

    with pytest.raises(TTSError, match=match):
        _run_synthesize(service, text, **kwargs)

    assert called is False


def test_api_error_response_does_not_leak_secret() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "Invalid speaker"}})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    service = SarvamTTSService(settings=_make_settings(), http_client=client)

    with pytest.raises(TTSError, match=r"400.*Invalid speaker") as exc_info:
        _run_synthesize(service)

    assert "test-sarvam-secret" not in str(exc_info.value)


def test_timeout_and_network_errors_raise_tts_error() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    timeout_service = SarvamTTSService(
        settings=_make_settings(),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler)),
    )
    with pytest.raises(TTSError, match="timed out"):
        _run_synthesize(timeout_service)

    network_service = SarvamTTSService(
        settings=_make_settings(),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(connect_handler)),
    )
    with pytest.raises(TTSError, match="request failed"):
        _run_synthesize(network_service)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, json={"audios": []}),
        httpx.Response(200, json={"audios": ["%%%invalid-base64%%%"]}),
        httpx.Response(200, json={"audios": [""]}),
    ],
)
def test_invalid_response_payload_raises_tts_error(response: httpx.Response) -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response))
    service = SarvamTTSService(settings=_make_settings(), http_client=client)

    with pytest.raises(TTSError):
        _run_synthesize(service)
