from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

MessageRole = Literal["user", "assistant"]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SessionMessage(BaseModel):
    role: MessageRole
    content: str
    timestamp: datetime = Field(default_factory=_utc_now)


class SessionData(BaseModel):
    session_id: str
    language_code: str
    messages: list[SessionMessage] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)
