from __future__ import annotations

import base64
from collections.abc import Awaitable, Callable
from contextvars import Token
from typing import Optional

from pydantic import BaseModel

from app.core.exceptions import LLMError, STTError
from app.core.logging import get_logger, turn_id_var
from app.schemas.messages import (
    AssistantTextDeltaEvent,
    AssistantTextDoneEvent,
    AudioOutputEvent,
    TranscriptEvent,
    TurnStateEvent,
)
from app.services.llm.base import ChatMessage, LLMProvider
from app.services.session.manager import InMemorySessionManager
from app.services.stt.base import STTProvider
from app.services.tts.base import TTSProvider

EventSender = Callable[[BaseModel], Awaitable[None]]
logger = get_logger(__name__)


class VoicePipeline:
    """Runs a single cancellable voice turn: STT -> LLM stream -> REST TTS.

    Cancelling the task during STT leaves history untouched. Cancelling during
    LLM streaming preserves the user message without saving a partial assistant
    reply. Cancelling during TTS keeps the completed text reply aligned with the
    already-emitted assistant.text.done event while suppressing audio output.
    """

    def __init__(
        self,
        *,
        session_manager: InMemorySessionManager,
        stt: STTProvider,
        llm: LLMProvider,
        tts: TTSProvider,
    ) -> None:
        self._session_manager = session_manager
        self._stt = stt
        self._llm = llm
        self._tts = tts

    async def process_turn(
        self,
        *,
        session_id: str,
        audio_bytes: bytes,
        send_event: EventSender,
        content_type: str = "audio/wav",
        filename: str = "audio.wav",
        input_audio_codec: Optional[str] = None,
        language_code: Optional[str] = None,
        turn_id: Optional[int] = None,
    ) -> None:
        turn_token: Optional[Token[str]] = (
            turn_id_var.set(str(turn_id)) if turn_id is not None else None
        )
        try:
            session = await self._session_manager.get_session(session_id)
            stt_language = (language_code or session.language_code).strip()

            await send_event(TurnStateEvent(session_id=session_id, state="thinking", turn_id=turn_id))

            transcription = await self._stt.transcribe(
                audio_bytes,
                language_code=stt_language,
                content_type=content_type,
                filename=filename,
                input_audio_codec=input_audio_codec,
            )
            user_text = transcription.text.strip()
            if not user_text:
                raise STTError("No speech detected in audio.")

            await send_event(
                TranscriptEvent(
                    session_id=session_id,
                    text=user_text,
                    language_code=transcription.language_code,
                    language_probability=transcription.language_probability,
                    request_id=transcription.request_id,
                )
            )
            await self._session_manager.add_message(session_id, "user", user_text)

            # Resolve concrete BCP-47 locale for LLM and TTS when STT used auto-detect.
            response_language = (
                transcription.language_code or session.language_code
                if stt_language.lower() == "unknown"
                else stt_language
            )

            history = await self._session_manager.get_history(session_id)
            messages = [ChatMessage(role=m.role, content=m.content) for m in history]

            chunks: list[str] = []
            async for delta in self._llm.stream(messages, language_code=response_language):
                if delta:
                    chunks.append(delta)
                    await send_event(AssistantTextDeltaEvent(session_id=session_id, delta=delta))

            assistant_text = "".join(chunks).strip()
            if not assistant_text:
                raise LLMError("Assistant generated an empty response.")

            await send_event(AssistantTextDoneEvent(session_id=session_id, text=assistant_text))
            await self._session_manager.add_message(session_id, "assistant", assistant_text)

            # Current Sarvam TTS integration is REST-only and returns complete audio.
            await send_event(TurnStateEvent(session_id=session_id, state="speaking", turn_id=turn_id))
            synthesis = await self._tts.synthesize(assistant_text, language_code=response_language)
            encoded_audio = base64.b64encode(synthesis.audio_bytes).decode("ascii")
            await send_event(
                AudioOutputEvent(
                    session_id=session_id,
                    audio=encoded_audio,
                    output_audio_codec=synthesis.output_audio_codec,
                    sample_rate=synthesis.sample_rate,
                    language_code=synthesis.language_code,
                    request_id=synthesis.request_id,
                )
            )
            logger.info("Voice turn completed", extra={"operation": "pipeline.turn"})
        finally:
            if turn_token is not None:
                turn_id_var.reset(turn_token)
