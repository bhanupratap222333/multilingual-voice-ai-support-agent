from __future__ import annotations

from typing import Optional

from app.core.config import Settings, get_settings
from app.core.exceptions import ConfigurationError
from app.services.llm.base import LLMProvider
from app.services.llm.gemini import GeminiLLMService


def create_llm_provider(settings: Optional[Settings] = None) -> LLMProvider:
    """Instantiate the configured LLM provider adapter."""
    resolved = settings or get_settings()

    if resolved.llm_provider == "gemini":
        return GeminiLLMService(settings=resolved)
    if resolved.llm_provider == "openai":
        raise ConfigurationError("OpenAI LLM provider is not implemented yet.")

    raise ConfigurationError(f"Unsupported LLM provider: {resolved.llm_provider}")
