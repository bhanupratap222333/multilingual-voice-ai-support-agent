from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from typing import Optional

import httpx2
from google import genai
from google.genai import errors, types

from app.core.config import Settings, get_settings
from app.core.exceptions import ConfigurationError, LLMError, redact_secret
from app.core.logging import get_logger
from app.services.llm.base import ChatMessage, LLMProvider, LLMResponse
from app.services.llm.prompts import build_system_prompt

logger = get_logger(__name__)

DEFAULT_TIMEOUT_SECONDS = 30.0
_ROLE_MAP = {"user": "user", "assistant": "model"}


class GeminiLLMService(LLMProvider):
    """Google Gemini adapter backed by the official google-genai async client."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        client: Optional[genai.Client] = None,
        *,
        model: Optional[str] = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._settings = settings or get_settings()
        self._client = client
        self._model = model or self._settings.gemini_model
        self._timeout_seconds = timeout_seconds

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        system_prompt: Optional[str] = None,
        language_code: Optional[str] = None,
        max_output_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> LLMResponse:
        if not messages:
            raise LLMError("Cannot generate a response without any messages.")

        client = self._get_client()
        contents = self._to_contents(messages)
        config = self._build_config(system_prompt, language_code, max_output_tokens, temperature)

        try:
            response = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model=self._model,
                    contents=contents,
                    config=config,
                ),
                timeout=self._timeout_seconds,
            )
        except (TimeoutError, httpx2.TimeoutException) as exc:
            logger.warning(
                "Gemini generate request timed out after %.1fs",
                self._timeout_seconds,
                extra={"operation": "llm.generate", "error_code": "llm_error"},
            )
            raise LLMError(
                "Gemini request timed out.",
                public_message="Assistant response timed out.",
            ) from exc
        except errors.APIError as exc:
            raise self._handle_api_error(exc, operation="llm.generate") from exc
        except httpx2.RequestError as exc:
            safe_exc = self._redact(str(exc))
            logger.error(
                "Gemini network error: %s",
                safe_exc,
                extra={"operation": "llm.generate", "error_code": "llm_error"},
            )
            raise LLMError(
                f"Gemini request failed: {safe_exc}",
                public_message="Assistant service is temporarily unavailable.",
            ) from exc

        text = response.text or ""
        if not text.strip():
            raise LLMError("Gemini returned an empty response.")

        return LLMResponse(text=text, provider="gemini", model=self._model)

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        system_prompt: Optional[str] = None,
        language_code: Optional[str] = None,
        max_output_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> AsyncIterator[str]:
        if not messages:
            raise LLMError("Cannot stream a response without any messages.")

        client = self._get_client()
        contents = self._to_contents(messages)
        config = self._build_config(system_prompt, language_code, max_output_tokens, temperature)

        try:
            response_stream = await asyncio.wait_for(
                client.aio.models.generate_content_stream(
                    model=self._model,
                    contents=contents,
                    config=config,
                ),
                timeout=self._timeout_seconds,
            )
            async for chunk in response_stream:
                if chunk.text:
                    yield chunk.text
        except (TimeoutError, httpx2.TimeoutException) as exc:
            logger.warning(
                "Gemini stream timed out after %.1fs",
                self._timeout_seconds,
                extra={"operation": "llm.stream", "error_code": "llm_error"},
            )
            raise LLMError(
                "Gemini request timed out.",
                public_message="Assistant response timed out.",
            ) from exc
        except errors.APIError as exc:
            raise self._handle_api_error(exc, operation="llm.stream") from exc
        except httpx2.RequestError as exc:
            safe_exc = self._redact(str(exc))
            logger.error(
                "Gemini streaming network error: %s",
                safe_exc,
                extra={"operation": "llm.stream", "error_code": "llm_error"},
            )
            raise LLMError(
                f"Gemini request failed: {safe_exc}",
                public_message="Assistant service is temporarily unavailable.",
            ) from exc

    def _get_client(self) -> genai.Client:
        if self._client is not None:
            return self._client

        api_key = self._settings.gemini_api_key
        if api_key is None:
            raise ConfigurationError(
                "GEMINI_API_KEY is not configured.",
                public_message="Assistant service is not configured.",
            )

        self._client = genai.Client(
            api_key=api_key.get_secret_value(),
            # google-genai expects HttpOptions.timeout in milliseconds.
            http_options=types.HttpOptions(timeout=int(self._timeout_seconds * 1000)),
        )
        return self._client

    def _build_config(
        self,
        system_prompt: Optional[str],
        language_code: Optional[str],
        max_output_tokens: Optional[int],
        temperature: Optional[float],
    ) -> types.GenerateContentConfig:
        instruction = (
            system_prompt
            if system_prompt is not None
            else build_system_prompt(language_code or self._settings.default_language)
        )
        return types.GenerateContentConfig(
            system_instruction=instruction,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )

    @staticmethod
    def _to_contents(messages: Sequence[ChatMessage]) -> list[types.Content]:
        return [
            types.Content(
                role=_ROLE_MAP[message.role],
                parts=[types.Part.from_text(text=message.content)],
            )
            for message in messages
        ]

    def _redact(self, text: str) -> str:
        api_key = self._settings.gemini_api_key
        return redact_secret(text, api_key.get_secret_value() if api_key else None)

    def _handle_api_error(self, exc: errors.APIError, *, operation: str) -> LLMError:
        detail = self._redact(exc.message or exc.status or "Unexpected error")
        logger.error(
            "Gemini API error (%s): %s",
            exc.code,
            detail,
            extra={"operation": operation, "error_code": "llm_error"},
        )
        if exc.code in (408, 504):
            return LLMError(
                "Gemini request timed out.",
                public_message="Assistant response timed out.",
            )
        if exc.code == 429:
            return LLMError(
                f"Gemini API error ({exc.code}): {detail}",
                public_message="Assistant service is busy. Please try again shortly.",
            )
        return LLMError(
            f"Gemini API error ({exc.code}): {detail}",
            public_message="Assistant service failed to generate a response.",
        )
