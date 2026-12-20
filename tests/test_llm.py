from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx2
import pytest
from google.genai import errors

from app.core.config import Settings
from app.core.exceptions import ConfigurationError, LLMError
from app.services.llm import (
    ChatMessage,
    GeminiLLMService,
    build_system_prompt,
    create_llm_provider,
)


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "llm_provider": "gemini",
        "gemini_api_key": "test-gemini-secret",
        "gemini_model": "gemini-2.0-flash",
        "default_language": "hi-IN",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _make_mock_client(*, generate_mock=None, stream_mock=None) -> MagicMock:
    models = SimpleNamespace(
        generate_content=generate_mock or AsyncMock(),
        generate_content_stream=stream_mock or AsyncMock(),
    )
    client = MagicMock()
    client.aio = SimpleNamespace(models=models)
    return client


async def _async_chunks(*texts: str | None):
    for text in texts:
        yield SimpleNamespace(text=text)


def test_generate_maps_roles_and_applies_multilingual_prompt() -> None:
    generate_mock = AsyncMock(return_value=SimpleNamespace(text="मैं आपकी मदद कर सकता हूँ।"))
    client = _make_mock_client(generate_mock=generate_mock)
    service = GeminiLLMService(settings=_make_settings(), client=client)

    messages = [
        ChatMessage(role="user", content="नमस्ते"),
        ChatMessage(role="assistant", content="नमस्ते! मैं कैसे मदद कर सकता हूँ?"),
        ChatMessage(role="user", content="मेरा ऑर्डर कहाँ है?"),
    ]

    result = asyncio.run(
        service.generate(
            messages,
            language_code="hi-IN",
            temperature=0.3,
            max_output_tokens=150,
        )
    )

    assert result.text == "मैं आपकी मदद कर सकता हूँ।"
    assert result.provider == "gemini"
    assert result.model == "gemini-2.0-flash"

    kwargs = generate_mock.await_args.kwargs
    assert kwargs["model"] == "gemini-2.0-flash"
    assert [c.role for c in kwargs["contents"]] == ["user", "model", "user"]
    assert kwargs["contents"][2].parts[0].text == "मेरा ऑर्डर कहाँ है?"
    assert "Hindi (hi-IN)" in kwargs["config"].system_instruction
    assert kwargs["config"].temperature == 0.3
    assert kwargs["config"].max_output_tokens == 150


def test_stream_yields_non_empty_chunks_in_order() -> None:
    stream_mock = AsyncMock(return_value=_async_chunks("नमस्ते, ", "", None, "कैसे मदद करूँ?"))
    client = _make_mock_client(stream_mock=stream_mock)
    service = GeminiLLMService(settings=_make_settings(), client=client)

    async def collect() -> list[str]:
        return [
            chunk
            async for chunk in service.stream(
                [ChatMessage(role="user", content="Hi")],
                system_prompt="Custom instruction",
            )
        ]

    chunks = asyncio.run(collect())
    assert chunks == ["नमस्ते, ", "कैसे मदद करूँ?"]
    assert stream_mock.await_args.kwargs["config"].system_instruction == "Custom instruction"


def test_missing_api_key_raises_configuration_error_on_call() -> None:
    service = GeminiLLMService(settings=_make_settings(gemini_api_key=None))

    with pytest.raises(ConfigurationError, match="GEMINI_API_KEY"):
        asyncio.run(service.generate([ChatMessage(role="user", content="Hello")]))

    async def consume_stream() -> None:
        async for _ in service.stream([ChatMessage(role="user", content="Hello")]):
            pass

    with pytest.raises(ConfigurationError, match="GEMINI_API_KEY"):
        asyncio.run(consume_stream())


def test_empty_messages_and_empty_response_raise_llm_error() -> None:
    generate_mock = AsyncMock(return_value=SimpleNamespace(text="   "))
    client = _make_mock_client(generate_mock=generate_mock)
    service = GeminiLLMService(settings=_make_settings(), client=client)

    with pytest.raises(LLMError, match="without any messages"):
        asyncio.run(service.generate([]))

    with pytest.raises(LLMError, match="empty response"):
        asyncio.run(service.generate([ChatMessage(role="user", content="Hi")]))


def test_api_error_maps_to_llm_error_without_exposing_secret() -> None:
    api_err = errors.APIError(
        429,
        {"error": {"message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}},
    )
    client = _make_mock_client(generate_mock=AsyncMock(side_effect=api_err))
    service = GeminiLLMService(settings=_make_settings(), client=client)

    with pytest.raises(LLMError, match=r"429.*Quota exceeded") as exc_info:
        asyncio.run(service.generate([ChatMessage(role="user", content="Hi")]))

    assert "test-gemini-secret" not in str(exc_info.value)


def test_timeout_and_network_errors_map_to_llm_error() -> None:
    timeout_err = errors.APIError(
        504,
        {"error": {"message": "Deadline exceeded", "status": "DEADLINE_EXCEEDED"}},
    )
    stream_timeout = httpx2.ReadTimeout("timed out")
    connect_err = httpx2.ConnectError("connection refused")

    for side_effect, match in [
        (timeout_err, "timed out"),
        (TimeoutError(), "timed out"),
        (connect_err, "request failed"),
    ]:
        client = _make_mock_client(generate_mock=AsyncMock(side_effect=side_effect))
        service = GeminiLLMService(settings=_make_settings(), client=client)
        with pytest.raises(LLMError, match=match):
            asyncio.run(service.generate([ChatMessage(role="user", content="Hi")]))

    async def failing_stream():
        yield SimpleNamespace(text="partial")
        raise stream_timeout

    client = _make_mock_client(stream_mock=AsyncMock(return_value=failing_stream()))
    service = GeminiLLMService(settings=_make_settings(), client=client)

    async def collect() -> list[str]:
        return [c async for c in service.stream([ChatMessage(role="user", content="Hi")])]

    with pytest.raises(LLMError, match="timed out"):
        asyncio.run(collect())


def test_factory_selects_gemini_and_guards_unimplemented_openai() -> None:
    provider = create_llm_provider(_make_settings(llm_provider="gemini"))
    assert isinstance(provider, GeminiLLMService)

    with pytest.raises(ConfigurationError, match="OpenAI"):
        create_llm_provider(_make_settings(llm_provider="openai"))


def test_build_system_prompt_handles_known_and_unknown_languages() -> None:
    assert "Hindi (hi-IN)" in build_system_prompt("hi-IN")
    assert "Tamil (ta-IN)" in build_system_prompt("ta-IN")
    assert "fr-FR (fr-FR)" in build_system_prompt("fr-FR")
