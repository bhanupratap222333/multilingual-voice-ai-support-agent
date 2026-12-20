from __future__ import annotations

import asyncio
import base64
from collections.abc import AsyncIterator, Sequence
from typing import Optional

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.exceptions import LLMError, SessionError, STTError
from app.main import create_app
from app.orchestrator.voice_pipeline import VoicePipeline
from app.schemas.messages import inbound_event_adapter
from app.services.llm.base import ChatMessage, LLMProvider, LLMResponse
from app.services.session.manager import InMemorySessionManager
from app.services.stt.base import STTProvider, TranscriptionResult
from app.services.tts.base import SynthesisResult, TTSProvider

FAKE_AUDIO_IN = b"RIFFfakeinput"
FAKE_AUDIO_OUT = b"RIFFfakeoutput"


class FakeSTT(STTProvider):
    def __init__(
        self,
        result: Optional[TranscriptionResult] = None,
        error: Optional[Exception] = None,
    ) -> None:
        self.result = result or TranscriptionResult(
            text="मेरा ऑर्डर कहाँ है?",
            language_code="hi-IN",
            language_probability=0.98,
            request_id="stt-1",
        )
        self.error = error
        self.calls: list[dict[str, object]] = []

    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        language_code: Optional[str] = None,
        content_type: str = "audio/wav",
        filename: str = "audio.wav",
        input_audio_codec: Optional[str] = None,
    ) -> TranscriptionResult:
        self.calls.append(
            {
                "audio_bytes": audio_bytes,
                "language_code": language_code,
                "content_type": content_type,
                "filename": filename,
                "input_audio_codec": input_audio_codec,
            }
        )
        if self.error:
            raise self.error
        return self.result


class FakeLLM(LLMProvider):
    def __init__(self, chunks: Optional[list[str]] = None) -> None:
        self.chunks = ["आपका ऑर्डर ", "रास्ते में है।"] if chunks is None else chunks
        self.calls: list[dict[str, object]] = []

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        system_prompt: Optional[str] = None,
        language_code: Optional[str] = None,
        max_output_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> LLMResponse:
        return LLMResponse(text="".join(self.chunks), provider="gemini", model="fake")

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        system_prompt: Optional[str] = None,
        language_code: Optional[str] = None,
        max_output_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> AsyncIterator[str]:
        self.calls.append(
            {
                "messages": list(messages),
                "language_code": language_code,
            }
        )
        for chunk in self.chunks:
            yield chunk


class FakeTTS(TTSProvider):
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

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
        self.calls.append({"text": text, "language_code": language_code})
        return SynthesisResult(
            audio_bytes=FAKE_AUDIO_OUT,
            language_code=language_code or "hi-IN",
            output_audio_codec="wav",
            sample_rate=22050,
            request_id="tts-1",
        )


def _make_settings() -> Settings:
    return Settings(_env_file=None, default_language="hi-IN")


def test_inbound_event_schema_validation() -> None:
    start = inbound_event_adapter.validate_json('{"type": "session.start", "language_code": "ta-IN"}')
    assert start.type == "session.start"
    assert start.language_code == "ta-IN"

    audio = inbound_event_adapter.validate_json(
        '{"type": "audio.input", "audio": "YWJj", "is_final": false}'
    )
    assert audio.type == "audio.input"
    assert audio.is_final is False

    interrupt = inbound_event_adapter.validate_json('{"type": "interrupt"}')
    assert interrupt.type == "interrupt"

    with pytest.raises(ValidationError):
        inbound_event_adapter.validate_json('{"type": "unknown.event"}')

    with pytest.raises(ValidationError):
        inbound_event_adapter.validate_json("not-json")


def test_pipeline_runs_full_turn_in_order_and_saves_history() -> None:
    manager = InMemorySessionManager(settings=_make_settings())
    stt = FakeSTT()
    llm = FakeLLM()
    tts = FakeTTS()
    pipeline = VoicePipeline(session_manager=manager, stt=stt, llm=llm, tts=tts)

    events: list[dict[str, object]] = []

    async def send(event: BaseModel) -> None:
        events.append(event.model_dump())

    async def run() -> None:
        session = await manager.create_session(session_id="s1")
        await pipeline.process_turn(
            session_id=session.session_id,
            audio_bytes=FAKE_AUDIO_IN,
            send_event=send,
            turn_id=1,
        )

    asyncio.run(run())

    assert [e["type"] for e in events] == [
        "turn.state",
        "transcript",
        "assistant.text.delta",
        "assistant.text.delta",
        "assistant.text.done",
        "turn.state",
        "audio.output",
    ]
    assert events[0]["state"] == "thinking"
    assert events[1]["text"] == "मेरा ऑर्डर कहाँ है?"
    assert events[4]["text"] == "आपका ऑर्डर रास्ते में है।"
    assert events[5]["state"] == "speaking"
    assert base64.b64decode(events[6]["audio"]) == FAKE_AUDIO_OUT

    assert [(m.role, m.content) for m in llm.calls[0]["messages"]] == [
        ("user", "मेरा ऑर्डर कहाँ है?")
    ]
    assert tts.calls == [{"text": "आपका ऑर्डर रास्ते में है।", "language_code": "hi-IN"}]

    history = asyncio.run(manager.get_history("s1"))
    assert [(m.role, m.content) for m in history] == [
        ("user", "मेरा ऑर्डर कहाँ है?"),
        ("assistant", "आपका ऑर्डर रास्ते में है।"),
    ]


def test_pipeline_resolves_auto_detected_language_for_llm_and_tts() -> None:
    manager = InMemorySessionManager(settings=_make_settings())
    stt = FakeSTT(
        result=TranscriptionResult(text="Vanakkam", language_code="ta-IN", language_probability=0.95)
    )
    llm = FakeLLM(chunks=["வணக்கம்!"])
    tts = FakeTTS()
    pipeline = VoicePipeline(session_manager=manager, stt=stt, llm=llm, tts=tts)

    async def noop(_: BaseModel) -> None:
        return None

    async def run() -> None:
        await manager.create_session(session_id="s1", language_code="hi-IN")
        await pipeline.process_turn(
            session_id="s1",
            audio_bytes=FAKE_AUDIO_IN,
            language_code="unknown",
            send_event=noop,
        )

    asyncio.run(run())
    assert llm.calls[0]["language_code"] == "ta-IN"
    assert tts.calls[0]["language_code"] == "ta-IN"


def test_pipeline_stops_on_empty_transcript_or_empty_llm_output() -> None:
    manager = InMemorySessionManager(settings=_make_settings())
    empty_stt = FakeSTT(result=TranscriptionResult(text="   "))
    llm = FakeLLM(chunks=["   "])
    tts = FakeTTS()

    async def noop(_: BaseModel) -> None:
        return None

    async def run_empty_stt() -> None:
        await manager.create_session(session_id="s1")
        pipeline = VoicePipeline(session_manager=manager, stt=empty_stt, llm=llm, tts=tts)
        await pipeline.process_turn(session_id="s1", audio_bytes=FAKE_AUDIO_IN, send_event=noop)

    with pytest.raises(STTError, match="No speech"):
        asyncio.run(run_empty_stt())
    assert asyncio.run(manager.get_history("s1")) == []
    assert llm.calls == []
    assert tts.calls == []

    async def run_empty_llm() -> None:
        await manager.create_session(session_id="s2")
        pipeline = VoicePipeline(session_manager=manager, stt=FakeSTT(), llm=llm, tts=tts)
        await pipeline.process_turn(session_id="s2", audio_bytes=FAKE_AUDIO_IN, send_event=noop)

    with pytest.raises(LLMError, match="empty response"):
        asyncio.run(run_empty_llm())
    assert [(m.role, m.content) for m in asyncio.run(manager.get_history("s2"))] == [
        ("user", "मेरा ऑर्डर कहाँ है?")
    ]
    assert tts.calls == []


def test_pipeline_propagates_cancellation_and_keeps_history_consistent() -> None:
    cancelled_in_llm = False
    cancelled_in_tts = False

    class SlowLLM(LLMProvider):
        async def generate(self, messages: Sequence[ChatMessage], **kwargs: object) -> LLMResponse:
            return LLMResponse(text="", provider="gemini", model="fake")

        async def stream(self, messages: Sequence[ChatMessage], **kwargs: object) -> AsyncIterator[str]:
            nonlocal cancelled_in_llm
            yield "partial "
            try:
                await asyncio.sleep(10)
                yield "stale"
            except asyncio.CancelledError:
                cancelled_in_llm = True
                raise

    class SlowTTS(TTSProvider):
        async def synthesize(self, text: str, **kwargs: object) -> SynthesisResult:
            nonlocal cancelled_in_tts
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                cancelled_in_tts = True
                raise
            return SynthesisResult(audio_bytes=FAKE_AUDIO_OUT, language_code="hi-IN")

    async def run() -> None:
        manager = InMemorySessionManager(settings=_make_settings())
        await manager.create_session(session_id="s-llm")
        emitted: list[str] = []

        async def record(event: BaseModel) -> None:
            emitted.append(event.model_dump()["type"])

        pipeline_llm = VoicePipeline(
            session_manager=manager,
            stt=FakeSTT(),
            llm=SlowLLM(),
            tts=FakeTTS(),
        )
        task = asyncio.create_task(
            pipeline_llm.process_turn(session_id="s-llm", audio_bytes=FAKE_AUDIO_IN, send_event=record)
        )
        while "assistant.text.delta" not in emitted:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        assert cancelled_in_llm is True
        assert "audio.output" not in emitted
        assert [(m.role, m.content) for m in await manager.get_history("s-llm")] == [
            ("user", "मेरा ऑर्डर कहाँ है?")
        ]

        await manager.create_session(session_id="s-tts")
        emitted_tts: list[dict[str, object]] = []

        async def record_tts(event: BaseModel) -> None:
            emitted_tts.append(event.model_dump())

        pipeline_tts = VoicePipeline(
            session_manager=manager,
            stt=FakeSTT(),
            llm=FakeLLM(),
            tts=SlowTTS(),
        )
        task_tts = asyncio.create_task(
            pipeline_tts.process_turn(session_id="s-tts", audio_bytes=FAKE_AUDIO_IN, send_event=record_tts)
        )
        while not any(e.get("state") == "speaking" for e in emitted_tts):
            await asyncio.sleep(0.01)
        task_tts.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task_tts

        assert cancelled_in_tts is True
        assert not any(e["type"] == "audio.output" for e in emitted_tts)
        assert [(m.role, m.content) for m in await manager.get_history("s-tts")] == [
            ("user", "मेरा ऑर्डर कहाँ है?"),
            ("assistant", "आपका ऑर्डर रास्ते में है।"),
        ]

    asyncio.run(run())


def test_websocket_buffers_audio_streams_text_sends_audio_and_cleans_up_session() -> None:
    app = create_app()
    manager = InMemorySessionManager(settings=_make_settings())
    stt = FakeSTT()
    llm = FakeLLM()
    tts = FakeTTS()
    app.state.session_manager = manager
    app.state.voice_pipeline = VoicePipeline(session_manager=manager, stt=stt, llm=llm, tts=tts)

    part1 = base64.b64encode(FAKE_AUDIO_IN[:6]).decode("ascii")
    part2 = base64.b64encode(FAKE_AUDIO_IN[6:]).decode("ascii")

    with TestClient(app) as client:
        with client.websocket_connect("/ws/voice") as ws:
            ws.send_json({"type": "session.start", "session_id": "call-1", "language_code": "hi-IN"})
            assert ws.receive_json() == {
                "type": "session.ready",
                "session_id": "call-1",
                "language_code": "hi-IN",
            }

            ws.send_json({"type": "session.update", "language_code": "en-IN"})
            assert ws.receive_json() == {
                "type": "session.updated",
                "session_id": "call-1",
                "language_code": "en-IN",
            }

            ws.send_json({"type": "audio.input", "audio": part1, "is_final": False})
            ws.send_json({"type": "audio.input", "audio": part2, "is_final": True})

            received = [ws.receive_json() for _ in range(8)]

    assert [e["type"] for e in received] == [
        "turn.state",
        "transcript",
        "assistant.text.delta",
        "assistant.text.delta",
        "assistant.text.done",
        "turn.state",
        "audio.output",
        "turn.state",
    ]
    assert [received[i]["state"] for i in (0, 5, 7)] == ["thinking", "speaking", "listening"]
    assert stt.calls[0]["audio_bytes"] == FAKE_AUDIO_IN
    assert stt.calls[0]["language_code"] == "en-IN"
    assert base64.b64decode(received[6]["audio"]) == FAKE_AUDIO_OUT

    with pytest.raises(SessionError) as exc_info:
        asyncio.run(manager.get_session("call-1"))
    assert exc_info.value.status_code == 404


def test_websocket_interrupt_cancels_in_flight_turn_and_suppresses_stale_output() -> None:
    app = create_app()
    manager = InMemorySessionManager(settings=_make_settings())

    class BlockingLLM(LLMProvider):
        async def generate(self, messages: Sequence[ChatMessage], **kwargs: object) -> LLMResponse:
            return LLMResponse(text="", provider="gemini", model="fake")

        async def stream(self, messages: Sequence[ChatMessage], **kwargs: object) -> AsyncIterator[str]:
            yield "partial "
            await asyncio.sleep(10)
            yield "stale-chunk"

    app.state.session_manager = manager
    app.state.voice_pipeline = VoicePipeline(
        session_manager=manager,
        stt=FakeSTT(),
        llm=BlockingLLM(),
        tts=FakeTTS(),
    )

    with TestClient(app) as client:
        with client.websocket_connect("/ws/voice") as ws:
            ws.send_json({"type": "session.start", "session_id": "barge-1"})
            assert ws.receive_json()["type"] == "session.ready"

            # Idle interrupt returns cleanly to listening.
            ws.send_json({"type": "interrupt"})
            assert ws.receive_json() == {
                "type": "turn.state",
                "session_id": "barge-1",
                "state": "listening",
                "turn_id": None,
            }

            ws.send_json(
                {"type": "audio.input", "audio": base64.b64encode(FAKE_AUDIO_IN).decode("ascii")}
            )
            assert ws.receive_json()["state"] == "thinking"
            assert ws.receive_json()["type"] == "transcript"
            assert ws.receive_json()["delta"] == "partial "

            ws.send_json({"type": "interrupt"})
            interrupted = ws.receive_json()
            listening = ws.receive_json()

            assert interrupted == {
                "type": "turn.interrupted",
                "session_id": "barge-1",
                "turn_id": 1,
            }
            assert listening == {
                "type": "turn.state",
                "session_id": "barge-1",
                "state": "listening",
                "turn_id": None,
            }

            history = asyncio.run(manager.get_history("barge-1"))
            assert [(m.role, m.content) for m in history] == [
                ("user", "मेरा ऑर्डर कहाँ है?")
            ]

    with pytest.raises(SessionError) as exc_info:
        asyncio.run(manager.get_session("barge-1"))
    assert exc_info.value.status_code == 404


def test_websocket_returns_structured_errors_without_leaking_internals() -> None:
    app = create_app()
    manager = InMemorySessionManager(settings=_make_settings())
    stt = FakeSTT(error=RuntimeError("secret-db-password-leak"))
    app.state.session_manager = manager
    app.state.voice_pipeline = VoicePipeline(
        session_manager=manager,
        stt=stt,
        llm=FakeLLM(),
        tts=FakeTTS(),
    )

    with TestClient(app) as client:
        with client.websocket_connect("/ws/voice") as ws:
            ws.send_json({"type": "session.update", "language_code": "en-IN"})
            assert ws.receive_json()["code"] == "session_error"

            ws.send_text("{bad json")
            assert ws.receive_json()["code"] == "invalid_event"

            ws.send_json({"type": "session.start", "session_id": "err-1"})
            assert ws.receive_json()["type"] == "session.ready"

            ws.send_json({"type": "audio.input", "audio": "%%%invalid%%%"})
            assert ws.receive_json()["code"] == "invalid_audio"

            ws.send_json({"type": "audio.input", "audio": base64.b64encode(FAKE_AUDIO_IN).decode("ascii")})
            assert ws.receive_json()["state"] == "thinking"
            err = ws.receive_json()
            assert ws.receive_json()["state"] == "listening"
            assert err["type"] == "error"
            assert err["code"] == "internal_error"
            assert "secret-db-password-leak" not in err["message"]

            stt.error = STTError("Sarvam STT request timed out.")
            ws.send_json({"type": "audio.input", "audio": base64.b64encode(FAKE_AUDIO_IN).decode("ascii")})
            assert ws.receive_json()["state"] == "thinking"
            domain_err = ws.receive_json()
            assert ws.receive_json()["state"] == "listening"
            assert domain_err == {
                "type": "error",
                "code": "stt_error",
                "message": "Sarvam STT request timed out.",
                "session_id": "err-1",
            }
