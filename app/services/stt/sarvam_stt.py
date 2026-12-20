from __future__ import annotations

from typing import Optional

import httpx
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    ConfigurationError,
    STTError,
    format_provider_error_detail,
    redact_secret,
)
from app.core.logging import get_logger
from app.services.stt.base import STTProvider, TranscriptionResult

logger = get_logger(__name__)

DEFAULT_MODEL = "saaras:v4"
DEFAULT_MODE = "transcribe"
DEFAULT_TIMEOUT_SECONDS = 30.0

SUPPORTED_CONTENT_TYPES = frozenset(
    {
        "audio/wav",
        "audio/x-wav",
        "audio/wave",
        "audio/mpeg",
        "audio/mp3",
        "audio/aac",
        "audio/flac",
        "audio/ogg",
        "audio/opus",
        "audio/mp4",
        "audio/m4a",
        "audio/x-m4a",
        "audio/aiff",
        "audio/x-aiff",
        "audio/amr",
        "audio/x-ms-wma",
        "audio/webm",
        "audio/pcm",
    }
)


class SarvamSTTService(STTProvider):
    """Sarvam AI REST STT client (/speech-to-text; max 30s audio per request).

    Duration is not pre-decoded locally across compressed formats; requests
    exceeding Sarvam's 30s REST limit fail with STTError. Real-time streaming
    requires a separate WebSocket integration.
    """

    def __init__(
        self,
        settings: Optional[Settings] = None,
        http_client: Optional[httpx.AsyncClient] = None,
        *,
        model: str = DEFAULT_MODEL,
        mode: str = DEFAULT_MODE,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._settings = settings or get_settings()
        self._client = http_client
        self._model = model
        self._mode = mode
        self._timeout_seconds = timeout_seconds
        self._endpoint = f"{self._settings.sarvam_base_url.rstrip('/')}/speech-to-text"

    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        language_code: Optional[str] = None,
        content_type: str = "audio/wav",
        filename: str = "audio.wav",
        input_audio_codec: Optional[str] = None,
    ) -> TranscriptionResult:
        api_key = self._settings.sarvam_api_key
        if api_key is None:
            raise ConfigurationError(
                "SARVAM_API_KEY is not configured.",
                public_message="Speech-to-text service is not configured.",
            )

        secret = api_key.get_secret_value()
        normalized_type = self._validate_audio(audio_bytes, content_type, input_audio_codec)
        data = self._build_form_data(language_code, input_audio_codec)
        headers = {"api-subscription-key": secret}
        files = {"file": (filename, audio_bytes, normalized_type)}

        try:
            response = await self._post_audio(headers=headers, files=files, data=data)
        except httpx.TimeoutException as exc:
            logger.warning(
                "Sarvam STT request timed out after %.1fs",
                self._timeout_seconds,
                extra={"operation": "stt.transcribe", "error_code": "stt_error"},
            )
            raise STTError(
                "Sarvam STT request timed out.",
                public_message="Speech-to-text request timed out.",
            ) from exc
        except httpx.RequestError as exc:
            safe_exc = redact_secret(str(exc), secret)
            logger.error(
                "Sarvam STT network error: %s",
                safe_exc,
                extra={"operation": "stt.transcribe", "error_code": "stt_error"},
            )
            raise STTError(
                f"Sarvam STT request failed: {safe_exc}",
                public_message="Speech-to-text service is temporarily unavailable.",
            ) from exc

        if response.is_error:
            detail = self._extract_error_detail(response, secret)
            logger.error(
                "Sarvam STT API returned HTTP %s: %s",
                response.status_code,
                detail,
                extra={"operation": "stt.transcribe", "error_code": "stt_error"},
            )
            raise STTError(
                f"Sarvam STT API error ({response.status_code}): {detail}",
                public_message="Speech-to-text service failed to process the audio.",
            )

        return self._parse_response(response)

    def _validate_audio(
        self,
        audio_bytes: bytes,
        content_type: str,
        input_audio_codec: Optional[str],
    ) -> str:
        if not audio_bytes:
            raise STTError("Audio data is empty.")

        normalized_type = content_type.split(";", 1)[0].strip().lower()
        if normalized_type not in SUPPORTED_CONTENT_TYPES:
            raise STTError(f"Unsupported audio content type: {normalized_type or content_type}")

        # Sarvam requires input_audio_codec (e.g. pcm_s16le) for raw headerless PCM.
        if normalized_type == "audio/pcm" and not input_audio_codec:
            raise STTError("input_audio_codec is required for raw audio/pcm input.")

        return normalized_type

    def _build_form_data(
        self,
        language_code: Optional[str],
        input_audio_codec: Optional[str],
    ) -> dict[str, str]:
        data: dict[str, str] = {
            "model": self._model,
            "mode": self._mode,
        }

        resolved_language = (
            self._settings.default_language if language_code is None else language_code.strip()
        )
        # Omitting language_code triggers auto-detection on Sarvam AI.
        if resolved_language and resolved_language.lower() != "unknown":
            data["language_code"] = resolved_language

        if input_audio_codec:
            data["input_audio_codec"] = input_audio_codec.strip()

        return data

    async def _post_audio(
        self,
        *,
        headers: dict[str, str],
        files: dict[str, tuple[str, bytes, str]],
        data: dict[str, str],
    ) -> httpx.Response:
        if self._client is not None:
            return await self._client.post(
                self._endpoint,
                headers=headers,
                files=files,
                data=data,
                timeout=self._timeout_seconds,
            )

        async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
            return await client.post(
                self._endpoint,
                headers=headers,
                files=files,
                data=data,
            )

    @staticmethod
    def _extract_error_detail(response: httpx.Response, secret: str) -> str:
        try:
            body = response.json()
        except ValueError:
            body = None
        return format_provider_error_detail(
            json_body=body,
            raw_text=response.text if body is None else "",
            secret=secret,
        )

    @staticmethod
    def _parse_response(response: httpx.Response) -> TranscriptionResult:
        try:
            payload = response.json()
        except ValueError as exc:
            raise STTError("Invalid JSON response from Sarvam STT API.") from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("transcript"), str):
            raise STTError("Sarvam STT response is missing a valid transcript field.")

        try:
            return TranscriptionResult(
                text=payload["transcript"],
                language_code=payload.get("language_code"),
                language_probability=payload.get("language_probability"),
                request_id=payload.get("request_id"),
            )
        except ValidationError as exc:
            raise STTError("Sarvam STT response contained invalid field types.") from exc
