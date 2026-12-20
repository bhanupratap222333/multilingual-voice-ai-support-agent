from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import Settings
from app.core.exceptions import SessionError
from app.services.session import InMemorySessionManager


class FakeClock:
    def __init__(self, start: datetime | None = None) -> None:
        self.now = start or datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: int) -> None:
        self.now += timedelta(seconds=seconds)


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "default_language": "hi-IN",
        "session_ttl_seconds": 60,
        "max_history_turns": 2,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_session_lifecycle_create_get_update_delete() -> None:
    clock = FakeClock()
    manager = InMemorySessionManager(settings=_make_settings(), clock=clock)

    session = asyncio.run(manager.create_session())
    assert session.session_id
    assert session.language_code == "hi-IN"
    assert session.messages == []
    assert session.created_at == clock.now
    assert session.updated_at == clock.now

    fetched = asyncio.run(manager.get_session(session.session_id))
    assert fetched == session

    clock.advance(10)
    updated = asyncio.run(manager.update_session(session.session_id, language_code="ta-IN"))
    assert updated.language_code == "ta-IN"
    assert updated.created_at < updated.updated_at

    asyncio.run(manager.delete_session(session.session_id))
    with pytest.raises(SessionError) as exc_info:
        asyncio.run(manager.get_session(session.session_id))
    assert exc_info.value.status_code == 404


def test_duplicate_active_session_id_raises_conflict() -> None:
    manager = InMemorySessionManager(settings=_make_settings())
    asyncio.run(manager.create_session(session_id="call-1"))

    with pytest.raises(SessionError) as exc_info:
        asyncio.run(manager.create_session(session_id="call-1"))
    assert exc_info.value.status_code == 409


def test_message_history_order_and_copy_isolation() -> None:
    clock = FakeClock()
    manager = InMemorySessionManager(settings=_make_settings(), clock=clock)
    session = asyncio.run(manager.create_session(session_id="s1"))

    asyncio.run(manager.add_message("s1", "user", "नमस्ते"))
    clock.advance(5)
    asyncio.run(manager.add_message("s1", "assistant", "नमस्ते! कैसे मदद करूँ?"))

    history = asyncio.run(manager.get_history("s1"))
    assert [(m.role, m.content) for m in history] == [
        ("user", "नमस्ते"),
        ("assistant", "नमस्ते! कैसे मदद करूँ?"),
    ]
    assert history[0].timestamp < history[1].timestamp

    # Mutating returned snapshots must not affect stored session state.
    session.language_code = "xx-XX"
    history[0].content = "mutated"
    refreshed = asyncio.run(manager.get_session("s1"))
    assert refreshed.language_code == "hi-IN"
    assert refreshed.messages[0].content == "नमस्ते"


def test_history_limit_retains_latest_turns() -> None:
    manager = InMemorySessionManager(settings=_make_settings(max_history_turns=2))
    asyncio.run(manager.create_session(session_id="s1"))

    for idx in range(1, 4):
        asyncio.run(manager.add_message("s1", "user", f"u{idx}"))
        asyncio.run(manager.add_message("s1", "assistant", f"a{idx}"))

    history = asyncio.run(manager.get_history("s1"))
    assert [(m.role, m.content) for m in history] == [
        ("user", "u2"),
        ("assistant", "a2"),
        ("user", "u3"),
        ("assistant", "a3"),
    ]


def test_missing_session_raises_404_across_operations() -> None:
    manager = InMemorySessionManager(settings=_make_settings())

    for coro in [
        manager.get_session("missing"),
        manager.update_session("missing", language_code="en-IN"),
        manager.delete_session("missing"),
        manager.add_message("missing", "user", "hello"),
        manager.get_history("missing"),
    ]:
        with pytest.raises(SessionError) as exc_info:
            asyncio.run(coro)
        assert exc_info.value.status_code == 404


def test_expired_session_is_rejected_recreatable_and_cleaned_up() -> None:
    clock = FakeClock()
    manager = InMemorySessionManager(settings=_make_settings(session_ttl_seconds=60), clock=clock)

    asyncio.run(manager.create_session(session_id="old"))
    clock.advance(40)
    asyncio.run(manager.create_session(session_id="fresh"))

    # Activity on "old" before expiry should extend its sliding TTL.
    asyncio.run(manager.add_message("old", "user", "still here"))
    clock.advance(40)
    assert asyncio.run(manager.get_session("old")).session_id == "old"
    assert asyncio.run(manager.get_session("fresh")).session_id == "fresh"

    clock.advance(20)
    # Now both "old" and "fresh" reached 60s since updated_at.
    removed = asyncio.run(manager.cleanup_expired())
    assert removed == 2

    recreated = asyncio.run(manager.create_session(session_id="old"))
    assert recreated.messages == []


def test_invalid_inputs_and_limits_raise_session_error() -> None:
    with pytest.raises(SessionError, match="ttl_seconds"):
        InMemorySessionManager(settings=_make_settings(), ttl_seconds=0)
    with pytest.raises(SessionError, match="max_history_turns"):
        InMemorySessionManager(settings=_make_settings(), max_history_turns=0)

    manager = InMemorySessionManager(settings=_make_settings())
    asyncio.run(manager.create_session(session_id="s1"))

    with pytest.raises(SessionError, match="session_id"):
        asyncio.run(manager.create_session(session_id="   "))
    with pytest.raises(SessionError, match="language_code"):
        asyncio.run(manager.update_session("s1", language_code="  "))
    with pytest.raises(SessionError, match="content"):
        asyncio.run(manager.add_message("s1", "user", "   "))
