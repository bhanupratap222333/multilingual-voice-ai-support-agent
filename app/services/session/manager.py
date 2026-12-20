from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from app.core.config import Settings, get_settings
from app.core.exceptions import SessionError
from app.schemas.session import MessageRole, SessionData, SessionMessage


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class InMemorySessionManager:
    """In-memory session store with sliding TTL expiry and bounded message history."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        *,
        ttl_seconds: Optional[int] = None,
        max_history_turns: Optional[int] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        resolved = settings or get_settings()
        self._default_language = resolved.default_language
        self._ttl_seconds = (
            resolved.session_ttl_seconds if ttl_seconds is None else ttl_seconds
        )
        self._max_history_turns = (
            resolved.max_history_turns if max_history_turns is None else max_history_turns
        )
        if self._ttl_seconds <= 0:
            raise SessionError("ttl_seconds must be positive.")
        if self._max_history_turns <= 0:
            raise SessionError("max_history_turns must be positive.")

        # Each turn represents one user + assistant exchange.
        self._max_messages = self._max_history_turns * 2
        self._clock = clock or _utc_now
        self._sessions: dict[str, SessionData] = {}
        self._lock = asyncio.Lock()

    async def create_session(
        self,
        *,
        session_id: Optional[str] = None,
        language_code: Optional[str] = None,
    ) -> SessionData:
        resolved_id = uuid4().hex if session_id is None else self._clean_required(session_id, "session_id")
        resolved_language = (
            self._default_language
            if language_code is None
            else self._clean_required(language_code, "language_code")
        )

        async with self._lock:
            now = self._clock()
            self._purge_if_expired(resolved_id, now)
            if resolved_id in self._sessions:
                raise SessionError(f"Session '{resolved_id}' already exists.", status_code=409)

            session = SessionData(
                session_id=resolved_id,
                language_code=resolved_language,
                created_at=now,
                updated_at=now,
            )
            self._sessions[resolved_id] = session
            return session.model_copy(deep=True)

    async def get_session(self, session_id: str) -> SessionData:
        cleaned_id = self._clean_required(session_id, "session_id")
        async with self._lock:
            session = self._get_active(cleaned_id, self._clock())
            return session.model_copy(deep=True)

    async def update_session(
        self,
        session_id: str,
        *,
        language_code: Optional[str] = None,
    ) -> SessionData:
        cleaned_id = self._clean_required(session_id, "session_id")
        async with self._lock:
            now = self._clock()
            session = self._get_active(cleaned_id, now)
            if language_code is not None:
                session.language_code = self._clean_required(language_code, "language_code")
            session.updated_at = now
            return session.model_copy(deep=True)

    async def delete_session(self, session_id: str) -> None:
        cleaned_id = self._clean_required(session_id, "session_id")
        async with self._lock:
            self._get_active(cleaned_id, self._clock())
            del self._sessions[cleaned_id]

    async def add_message(
        self,
        session_id: str,
        role: MessageRole,
        content: str,
    ) -> SessionMessage:
        cleaned_id = self._clean_required(session_id, "session_id")
        cleaned_content = self._clean_required(content, "content")

        async with self._lock:
            now = self._clock()
            session = self._get_active(cleaned_id, now)
            message = SessionMessage(role=role, content=cleaned_content, timestamp=now)
            session.messages.append(message)
            if len(session.messages) > self._max_messages:
                session.messages = session.messages[-self._max_messages :]
            session.updated_at = now
            return message.model_copy(deep=True)

    async def get_history(self, session_id: str) -> list[SessionMessage]:
        cleaned_id = self._clean_required(session_id, "session_id")
        async with self._lock:
            session = self._get_active(cleaned_id, self._clock())
            return [message.model_copy(deep=True) for message in session.messages]

    async def cleanup_expired(self) -> int:
        async with self._lock:
            now = self._clock()
            expired_ids = [
                sid
                for sid, session in self._sessions.items()
                if self._is_expired(session, now)
            ]
            for sid in expired_ids:
                del self._sessions[sid]
            return len(expired_ids)

    def _get_active(self, session_id: str, now: datetime) -> SessionData:
        self._purge_if_expired(session_id, now)
        session = self._sessions.get(session_id)
        if session is None:
            raise SessionError(f"Session '{session_id}' not found or expired.", status_code=404)
        return session

    def _purge_if_expired(self, session_id: str, now: datetime) -> None:
        session = self._sessions.get(session_id)
        if session is not None and self._is_expired(session, now):
            del self._sessions[session_id]

    def _is_expired(self, session: SessionData, now: datetime) -> bool:
        return (now - session.updated_at).total_seconds() >= self._ttl_seconds

    @staticmethod
    def _clean_required(value: str, field_name: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise SessionError(f"{field_name} cannot be empty.")
        return cleaned
