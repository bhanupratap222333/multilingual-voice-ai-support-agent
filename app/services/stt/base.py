from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from pydantic import BaseModel


class TranscriptionResult(BaseModel):
    text: str
    language_code: Optional[str] = None
    language_probability: Optional[float] = None
    request_id: Optional[str] = None


class STTProvider(ABC):
    @abstractmethod
    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        language_code: Optional[str] = None,
        content_type: str = "audio/wav",
        filename: str = "audio.wav",
        input_audio_codec: Optional[str] = None,
    ) -> TranscriptionResult:
        """Transcribe spoken audio bytes into text."""
