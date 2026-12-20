from __future__ import annotations

import base64
import binascii
from typing import Any, Optional

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    ConfigurationError,
    TTSError,
    format_provider_error_detail,
    redact_secret,
)
from app.core.logging import get_logger
from app.services.tts.base import SynthesisResult, TTSProvider

logger = get_logger(__name__)

DEFAULT_MODEL = "bulbul:v3"
DEFAULT_SPEAKER = "shubh"
DEFAULT_SAMPLE_RATE = 22050
DEFAULT_OUTPUT_CODEC = "wav"
DEFAULT_TIMEOUT_SECONDS = 30.0
MAX_TEXT_LENGTH = 2500

SUPPORTED_SAMPLE_RATES = frozenset({8000, 16000, 22050, 24000, 32000, 44100, 48000})
SUPPORTED_OUTPUT_CODECS = frozenset(
    {"wav", "mp3", "aac", "flac", "linear16", "mulaw", "alaw", "opus"}
)
OPUS_SAMPLE_RATES = frozenset({8000, 16000, 24000, 48000})


class SarvamTTSService(TTSProvider):
    """Sarvam AI REST TTS client (/text-to-speech; max 2,500 chars per request).

    Real-time HTTP/WebSocket TTS streaming is a separate Phase 3 integration.
    """

    def __init__(
        self,
        settings: Optional[Settings] = None,
        http_client: Optional[httpx.AsyncClient] = None,
        *,
        model: str = DEFAULT_MODEL,
        speaker: str = DEFAULT_SPEAKER,
        sample_rate: int = DEFAULT_SAMPLE_RATE,
        output_audio_codec: str = DEFAULT_OUTPUT_CODEC,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._settings = settings or get_settings()
        self._client = http_client
        self._model = model
        self._speaker = speaker
        self._sample_rate = sample_rate
        self._output_audio_codec = output_audio_codec
        self._timeout_seconds = timeout_seconds
        self._endpoint = f"{self._settings.sarvam_base_url.rstrip('/')}/text-to-speech"

    async def synthesize(
        self,
        text: str,
        *,
        language_code: Optional[str] = None,
        speaker: Optional[str] = None,
        sample_rate: Optional[int] = None,
        output_audio_codec: Optional[str] = None,
        pace: Optional[float] = None,
    ) -> SynthesisResult:
        api_key = self._settings.sarvam_api_key
        if api_key is None:
            raise ConfigurationError(
                "SARVAM_API_KEY is not configured.",
                public_message="Text-to-speech service is not configured.",
            )

        secret = api_key.get_secret_value()
        cleaned_text = text.strip()
        resolved_language = (
            self._settings.default_language if language_code is None else language_code.strip()
        )
        resolved_speaker = (speaker or self._speaker).strip()
        resolved_rate = self._sample_rate if sample_rate is None else sample_rate
        resolved_codec = (output_audio_codec or self._output_audio_codec).strip().lower()

        self._validate_request(cleaned_text, resolved_language, resolved_rate, resolved_codec, pace)

        payload: dict[str, Any] = {
            "text": cleaned_text,
            "target_language_code": resolved_language,
            "model": self._model,
            "speaker": resolved_speaker,
            "speech_sample_rate": resolved_rate,
            "output_audio_codec": resolved_codec,
        }
        if pace is not None:
            payload["pace"] = pace

        headers = {
            "api-subscription-key": secret,
            "Content-Type": "application/json",
        }

        try:
            response = await self._post_json(headers=headers, payload=payload)
        except httpx.TimeoutException as exc:
            logger.warning(
                "Sarvam TTS request timed out after %.1fs",
                self._timeout_seconds,
                extra={"operation": "tts.synthesize", "error_code": "tts_error"},
            )
            raise TTSError(
                "Sarvam TTS request timed out.",
                public_message="Text-to-speech request timed out.",
            ) from exc
        except httpx.RequestError as exc:
            safe_exc = redact_secret(str(exc), secret)
            logger.error(
                "Sarvam TTS network error: %s",
                safe_exc,
                extra={"operation": "tts.synthesize", "error_code": "tts_error"},
            )
            raise TTSError(
                f"Sarvam TTS request failed: {safe_exc}",
                public_message="Text-to-speech service is temporarily unavailable.",
            ) from exc

        if response.is_error:
            detail = self._extract_error_detail(response, secret)
            logger.error(
                "Sarvam TTS API returned HTTP %s: %s",
                response.status_code,
                detail,
                extra={"operation": "tts.synthesize", "error_code": "tts_error"},
            )
            raise TTSError(
                f"Sarvam TTS API error ({response.status_code}): {detail}",
                public_message="Text-to-speech service failed to synthesize audio.",
            )

        return self._parse_response(response, resolved_language, resolved_codec, resolved_rate)

    @staticmethod
    def _validate_request(
        text: str,
        language_code: str,
        sample_rate: int,
        output_audio_codec: str,
        pace: Optional[float],
    ) -> None:
        if not text:
            raise TTSError("Text to synthesize cannot be empty.")
        if len(text) > MAX_TEXT_LENGTH:
            raise TTSError(f"Text exceeds Sarvam REST TTS limit of {MAX_TEXT_LENGTH} characters.")
        if not language_code:
            raise TTSError("Target language code cannot be empty.")
        if sample_rate not in SUPPORTED_SAMPLE_RATES:
            raise TTSError(f"Unsupported sample rate: {sample_rate}")
        if output_audio_codec not in SUPPORTED_OUTPUT_CODECS:
            raise TTSError(f"Unsupported output audio codec: {output_audio_codec}")
        # Sarvam rejects opus at the default 22050 Hz sample rate.
        if output_audio_codec == "opus" and sample_rate not in OPUS_SAMPLE_RATES:
            raise TTSError(
                f"Codec 'opus' requires one of {sorted(OPUS_SAMPLE_RATES)} Hz (got {sample_rate})."
            )
        if pace is not None and not (0.5 <= pace <= 2.0):
            raise TTSError("Pace must be between 0.5 and 2.0.")

    async def _post_json(
        self,
        *,
        headers: dict[str, str],
        payload: dict[str, Any],
    ) -> httpx.Response:
        if self._client is not None:
            return await self._client.post(
                self._endpoint,
                headers=headers,
                json=payload,
                timeout=self._timeout_seconds,
            )

        async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
            return await client.post(self._endpoint, headers=headers, json=payload)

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
    def _parse_response(
        response: httpx.Response,
        language_code: str,
        output_audio_codec: str,
        sample_rate: int,
    ) -> SynthesisResult:
        try:
            payload = response.json()
        except ValueError as exc:
            raise TTSError("Invalid JSON response from Sarvam TTS API.") from exc

        if not isinstance(payload, dict):
            raise TTSError("Sarvam TTS response payload is invalid.")

        audios = payload.get("audios")
        if not isinstance(audios, list) or not audios or not isinstance(audios[0], str):
            raise TTSError("Sarvam TTS response is missing audio data.")

        try:
            audio_bytes = base64.b64decode(audios[0], validate=True)
        except (binascii.Error, ValueError) as exc:
            raise TTSError("Sarvam TTS returned invalid base64 audio data.") from exc

        if not audio_bytes:
            raise TTSError("Sarvam TTS returned empty audio data.")

        return SynthesisResult(
            audio_bytes=audio_bytes,
            language_code=language_code,
            output_audio_codec=output_audio_codec,
            sample_rate=sample_rate,
            request_id=payload.get("request_id"),
        )
