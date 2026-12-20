from __future__ import annotations

from functools import lru_cache
from typing import Literal, Optional

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Multilingual Voice AI Customer Support Agent"
    app_version: str = "0.1.0"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    host: str = "0.0.0.0"
    port: int = Field(default=8000, ge=1, le=65535)

    # Sarvam AI (STT & TTS) - optional so the app starts without credentials configured
    sarvam_api_key: Optional[SecretStr] = None
    sarvam_base_url: str = "https://api.sarvam.ai"

    # LLM provider selection (Gemini first; OpenAI-ready)
    llm_provider: Literal["gemini", "openai"] = "gemini"
    gemini_api_key: Optional[SecretStr] = None
    gemini_model: str = "gemini-2.0-flash"
    openai_api_key: Optional[SecretStr] = None
    openai_model: str = "gpt-4o-mini"

    # Session & language defaults
    default_language: str = "hi-IN"
    session_ttl_seconds: int = Field(default=1800, gt=0)
    max_history_turns: int = Field(default=20, gt=0)

    @field_validator("sarvam_api_key", "gemini_api_key", "openai_api_key", mode="before")
    @classmethod
    def _empty_secret_to_none(cls, value: object) -> object:
        """Normalize empty or whitespace-only API key values to None."""
        if isinstance(value, str) and not value.strip():
            return None
        if isinstance(value, SecretStr) and not value.get_secret_value().strip():
            return None
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @property
    def is_sarvam_configured(self) -> bool:
        return self.sarvam_api_key is not None

    @property
    def is_llm_configured(self) -> bool:
        if self.llm_provider == "gemini":
            return self.gemini_api_key is not None
        if self.llm_provider == "openai":
            return self.openai_api_key is not None
        return False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
