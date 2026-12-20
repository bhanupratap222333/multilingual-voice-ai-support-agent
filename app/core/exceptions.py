from __future__ import annotations

from typing import Any, Optional


def redact_secret(text: str, secret: Optional[str]) -> str:
    """Replace any occurrence of a secret value in error or log text."""
    if secret and secret in text:
        return text.replace(secret, "[REDACTED]")
    return text


def format_provider_error_detail(
    *,
    json_body: Any = None,
    raw_text: str = "",
    secret: Optional[str] = None,
    max_length: int = 200,
) -> str:
    """Extract a bounded, secret-redacted diagnostic detail from a provider error response."""
    detail = ""
    if isinstance(json_body, dict):
        error = json_body.get("error")
        if isinstance(error, dict) and error.get("message"):
            detail = str(error["message"])
        elif json_body.get("message"):
            detail = str(json_body["message"])
        elif json_body.get("detail"):
            detail = str(json_body["detail"])

    if not detail:
        detail = raw_text.strip()

    detail = redact_secret(detail, secret)[:max_length].strip()
    return detail or "Unexpected error response"


class AppError(Exception):
    """Base exception for application-level errors.

    ``message`` holds internal diagnostic context for logs/tests while
    ``public_message`` is safe to return to HTTP/WebSocket clients.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str = "app_error",
        status_code: int = 500,
        public_message: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.public_message = public_message if public_message is not None else message


class ConfigurationError(AppError):
    """Raised when required runtime configuration or credentials are missing or invalid."""

    def __init__(self, message: str, *, public_message: Optional[str] = None) -> None:
        super().__init__(
            message,
            code="configuration_error",
            status_code=500,
            public_message=public_message or "Required service configuration is unavailable.",
        )


class STTError(AppError):
    """Raised when Speech-to-Text processing fails."""

    def __init__(self, message: str, *, public_message: Optional[str] = None) -> None:
        super().__init__(
            message,
            code="stt_error",
            status_code=502,
            public_message=public_message,
        )


class LLMError(AppError):
    """Raised when LLM generation or streaming fails."""

    def __init__(self, message: str, *, public_message: Optional[str] = None) -> None:
        super().__init__(
            message,
            code="llm_error",
            status_code=502,
            public_message=public_message,
        )


class TTSError(AppError):
    """Raised when Text-to-Speech synthesis fails."""

    def __init__(self, message: str, *, public_message: Optional[str] = None) -> None:
        super().__init__(
            message,
            code="tts_error",
            status_code=502,
            public_message=public_message,
        )


class SessionError(AppError):
    """Raised when a conversation session cannot be created, retrieved, or updated."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        public_message: Optional[str] = None,
    ) -> None:
        super().__init__(
            message,
            code="session_error",
            status_code=status_code,
            public_message=public_message,
        )
