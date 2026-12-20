from __future__ import annotations

from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, Field, TypeAdapter


class SessionStartEvent(BaseModel):
    type: Literal["session.start"] = "session.start"
    session_id: Optional[str] = None
    language_code: Optional[str] = None


class SessionUpdateEvent(BaseModel):
    type: Literal["session.update"] = "session.update"
    language_code: str = Field(min_length=1)


class AudioInputEvent(BaseModel):
    type: Literal["audio.input"] = "audio.input"
    audio: str = Field(min_length=1)
    content_type: str = "audio/wav"
    filename: str = "audio.wav"
    input_audio_codec: Optional[str] = None
    language_code: Optional[str] = None
    is_final: bool = True


class InterruptEvent(BaseModel):
    type: Literal["interrupt"] = "interrupt"


InboundEvent = Annotated[
    Union[SessionStartEvent, SessionUpdateEvent, AudioInputEvent, InterruptEvent],
    Field(discriminator="type"),
]

inbound_event_adapter: TypeAdapter[InboundEvent] = TypeAdapter(InboundEvent)


class SessionReadyEvent(BaseModel):
    type: Literal["session.ready"] = "session.ready"
    session_id: str
    language_code: str


class SessionUpdatedEvent(BaseModel):
    type: Literal["session.updated"] = "session.updated"
    session_id: str
    language_code: str


class TranscriptEvent(BaseModel):
    type: Literal["transcript"] = "transcript"
    session_id: str
    text: str
    language_code: Optional[str] = None
    language_probability: Optional[float] = None
    request_id: Optional[str] = None


class AssistantTextDeltaEvent(BaseModel):
    type: Literal["assistant.text.delta"] = "assistant.text.delta"
    session_id: str
    delta: str


class AssistantTextDoneEvent(BaseModel):
    type: Literal["assistant.text.done"] = "assistant.text.done"
    session_id: str
    text: str


class AudioOutputEvent(BaseModel):
    type: Literal["audio.output"] = "audio.output"
    session_id: str
    audio: str
    output_audio_codec: str
    sample_rate: int
    language_code: str
    request_id: Optional[str] = None


TurnState = Literal["listening", "thinking", "speaking"]


class TurnStateEvent(BaseModel):
    type: Literal["turn.state"] = "turn.state"
    session_id: str
    state: TurnState
    turn_id: Optional[int] = None


class TurnInterruptedEvent(BaseModel):
    type: Literal["turn.interrupted"] = "turn.interrupted"
    session_id: str
    turn_id: int


class ErrorEvent(BaseModel):
    type: Literal["error"] = "error"
    code: str
    message: str
    session_id: Optional[str] = None
