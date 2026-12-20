from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from pydantic import BaseModel


class SynthesisResult(BaseModel):
    audio_bytes: bytes
    language_code: str
    output_audio_codec: str = "wav"
    sample_rate: int = 22050
    request_id: Optional[str] = None


class TTSProvider(ABC):
    @abstractmethod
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
        """Synthesize text into spoken audio bytes."""
