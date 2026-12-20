from __future__ import annotations

import asyncio
import base64
import binascii
from contextvars import Token
from typing import Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.core.exceptions import AppError, SessionError
from app.core.logging import get_logger, session_id_var
from app.orchestrator.voice_pipeline import VoicePipeline
from app.schemas.messages import (
    AudioInputEvent,
    ErrorEvent,
    InterruptEvent,
    SessionReadyEvent,
    SessionStartEvent,
    SessionUpdatedEvent,
    SessionUpdateEvent,
    TurnInterruptedEvent,
    TurnStateEvent,
    inbound_event_adapter,
)
from app.services.llm.factory import create_llm_provider
from app.services.session.manager import InMemorySessionManager
from app.services.stt.sarvam_stt import SarvamSTTService
from app.services.tts.sarvam_tts import SarvamTTSService

logger = get_logger(__name__)
router = APIRouter(tags=["voice"])

MAX_AUDIO_BUFFER_BYTES = 10 * 1024 * 1024


def _get_session_manager(websocket: WebSocket) -> InMemorySessionManager:
    manager: Optional[InMemorySessionManager] = getattr(
        websocket.app.state, "session_manager", None
    )
    if manager is None:
        manager = InMemorySessionManager(settings=get_settings())
        websocket.app.state.session_manager = manager
    return manager


def _get_voice_pipeline(websocket: WebSocket) -> VoicePipeline:
    pipeline: Optional[VoicePipeline] = getattr(websocket.app.state, "voice_pipeline", None)
    if pipeline is None:
        settings = get_settings()
        pipeline = VoicePipeline(
            session_manager=_get_session_manager(websocket),
            stt=SarvamSTTService(settings=settings),
            llm=create_llm_provider(settings),
            tts=SarvamTTSService(settings=settings),
        )
        websocket.app.state.voice_pipeline = pipeline
    return pipeline


@router.websocket("/ws/voice")
async def voice_websocket(websocket: WebSocket) -> None:
    await websocket.accept()
    session_manager = _get_session_manager(websocket)
    session_id: Optional[str] = None
    session_token: Optional[Token[str]] = None
    audio_buffer = bytearray()
    buffer_meta: dict[str, Optional[str]] = {}
    send_lock = asyncio.Lock()
    connection_open = True
    current_turn_id = 0
    active_task: Optional[asyncio.Task[None]] = None
    active_turn_id: Optional[int] = None

    async def send(event: BaseModel, *, expected_turn_id: Optional[int] = None) -> None:
        async with send_lock:
            if not connection_open:
                return
            if expected_turn_id is not None and expected_turn_id != current_turn_id:
                return
            await websocket.send_json(event.model_dump())

    async def handle_error(
        exc: Exception,
        *,
        operation: str,
        target_session_id: Optional[str] = None,
        expected_turn_id: Optional[int] = None,
    ) -> None:
        resolved_session = target_session_id if target_session_id is not None else session_id
        if isinstance(exc, AppError):
            logger.warning(
                "WebSocket error: %s",
                exc.message,
                extra={"operation": operation, "error_code": exc.code},
            )
            await send(
                ErrorEvent(
                    code=exc.code,
                    message=exc.public_message,
                    session_id=resolved_session,
                ),
                expected_turn_id=expected_turn_id,
            )
            return

        logger.exception(
            "Unexpected WebSocket error",
            extra={"operation": operation, "error_code": "internal_error"},
        )
        await send(
            ErrorEvent(
                code="internal_error",
                message="An unexpected error occurred.",
                session_id=resolved_session,
            ),
            expected_turn_id=expected_turn_id,
        )

    async def cancel_active_turn(
        *,
        emit_interrupted: bool,
        return_to_listening: bool,
    ) -> None:
        nonlocal active_task, active_turn_id, current_turn_id
        task = active_task
        interrupted_turn = active_turn_id
        active_task = None
        active_turn_id = None
        if task is None:
            return

        # Bump generation before cancelling so stale queued sends are dropped immediately.
        current_turn_id += 1
        if not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            if emit_interrupted and session_id is not None and interrupted_turn is not None:
                await send(TurnInterruptedEvent(session_id=session_id, turn_id=interrupted_turn))
        else:
            # Surface completed task state cleanly without losing unexpected errors.
            try:
                await task
            except asyncio.CancelledError:
                pass

        if return_to_listening and session_id is not None:
            await send(TurnStateEvent(session_id=session_id, state="listening"))

    async def run_turn(
        *,
        turn_id: int,
        active_session_id: str,
        audio_bytes: bytes,
        meta: dict[str, Optional[str]],
    ) -> None:
        nonlocal active_task, active_turn_id

        async def send_for_turn(event: BaseModel) -> None:
            await send(event, expected_turn_id=turn_id)

        cancelled = False
        try:
            try:
                pipeline = _get_voice_pipeline(websocket)
                await pipeline.process_turn(
                    session_id=active_session_id,
                    audio_bytes=audio_bytes,
                    send_event=send_for_turn,
                    content_type=meta.get("content_type") or "audio/wav",
                    filename=meta.get("filename") or "audio.wav",
                    input_audio_codec=meta.get("input_audio_codec"),
                    language_code=meta.get("language_code"),
                    turn_id=turn_id,
                )
            except asyncio.CancelledError:
                cancelled = True
                logger.info(
                    "Voice turn cancelled",
                    extra={"operation": "ws.turn", "error_code": "cancelled"},
                )
                raise
            except Exception as exc:
                await handle_error(
                    exc,
                    operation="ws.turn",
                    target_session_id=active_session_id,
                    expected_turn_id=turn_id,
                )
            if not cancelled:
                await send(
                    TurnStateEvent(session_id=active_session_id, state="listening", turn_id=turn_id),
                    expected_turn_id=turn_id,
                )
        finally:
            if active_turn_id == turn_id:
                active_task = None
                active_turn_id = None

    try:
        while True:
            raw_message = await websocket.receive_text()
            try:
                event = inbound_event_adapter.validate_json(raw_message)
            except ValidationError:
                await send(
                    ErrorEvent(
                        code="invalid_event",
                        message="Message is not valid JSON or does not match the event schema.",
                        session_id=session_id,
                    )
                )
                continue

            try:
                if isinstance(event, SessionStartEvent):
                    if session_id is not None:
                        await send(
                            ErrorEvent(
                                code="session_error",
                                message="Session already started for this connection.",
                                session_id=session_id,
                            )
                        )
                        continue
                    session = await session_manager.create_session(
                        session_id=event.session_id,
                        language_code=event.language_code,
                    )
                    session_id = session.session_id
                    session_token = session_id_var.set(session_id)
                    await send(
                        SessionReadyEvent(
                            session_id=session_id,
                            language_code=session.language_code,
                        )
                    )
                    continue

                if session_id is None:
                    await send(
                        ErrorEvent(
                            code="session_error",
                            message="Send session.start before other events.",
                        )
                    )
                    continue

                if isinstance(event, SessionUpdateEvent):
                    updated = await session_manager.update_session(
                        session_id,
                        language_code=event.language_code,
                    )
                    await send(
                        SessionUpdatedEvent(
                            session_id=session_id,
                            language_code=updated.language_code,
                        )
                    )
                    continue

                if isinstance(event, InterruptEvent):
                    audio_buffer.clear()
                    buffer_meta.clear()
                    if active_task is not None and not active_task.done():
                        await cancel_active_turn(emit_interrupted=True, return_to_listening=True)
                    else:
                        await cancel_active_turn(emit_interrupted=False, return_to_listening=False)
                        await send(TurnStateEvent(session_id=session_id, state="listening"))
                    continue

                if isinstance(event, AudioInputEvent):
                    try:
                        chunk = base64.b64decode(event.audio, validate=True)
                    except (binascii.Error, ValueError):
                        await send(
                            ErrorEvent(
                                code="invalid_audio",
                                message="Audio payload is not valid base64.",
                                session_id=session_id,
                            )
                        )
                        continue

                    if len(audio_buffer) + len(chunk) > MAX_AUDIO_BUFFER_BYTES:
                        audio_buffer.clear()
                        buffer_meta.clear()
                        await send(
                            ErrorEvent(
                                code="audio_too_large",
                                message="Buffered audio exceeds maximum allowed size.",
                                session_id=session_id,
                            )
                        )
                        continue

                    if not buffer_meta:
                        buffer_meta = {
                            "content_type": event.content_type,
                            "filename": event.filename,
                            "input_audio_codec": event.input_audio_codec,
                            "language_code": event.language_code,
                        }
                    audio_buffer.extend(chunk)

                    if not event.is_final:
                        continue

                    complete_audio = bytes(audio_buffer)
                    meta = buffer_meta
                    audio_buffer.clear()
                    buffer_meta = {}

                    # New utterance interrupts any in-flight turn before starting the next.
                    await cancel_active_turn(emit_interrupted=True, return_to_listening=False)
                    current_turn_id += 1
                    turn_id = current_turn_id
                    active_turn_id = turn_id
                    # Buffer until utterance end because current Sarvam STT integration is REST-only.
                    active_task = asyncio.create_task(
                        run_turn(
                            turn_id=turn_id,
                            active_session_id=session_id,
                            audio_bytes=complete_audio,
                            meta=meta,
                        )
                    )

            except Exception as exc:
                await handle_error(exc, operation="ws.event")

    except WebSocketDisconnect:
        logger.info("Voice WebSocket disconnected", extra={"operation": "ws.disconnect"})
    finally:
        connection_open = False
        audio_buffer.clear()
        await cancel_active_turn(emit_interrupted=False, return_to_listening=False)
        if session_id is not None:
            try:
                await session_manager.delete_session(session_id)
            except SessionError:
                pass
        if session_token is not None:
            session_id_var.reset(session_token)
