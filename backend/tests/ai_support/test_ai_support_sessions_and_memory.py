"""Session ownership, anonymous token hashing, TTL expiry, and bounded memory tests (A01)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core.auth import AuthenticatedCitizen
from app.features.ai_support.config import AiSupportSettings
from app.features.ai_support.errors import SupportErrorCode, SupportRuntimeError
from app.features.ai_support.memory import BoundedMemoryManager
from app.features.ai_support.schemas import (
    ConversationState,
    CreateSupportSessionRequest,
    SupportMessageRecord,
)
from app.features.ai_support.session_manager import (
    InMemorySupportSessionRepository,
    SupportSessionManager,
    hash_session_token,
)


def test_authenticated_session_ownership_and_resume() -> None:
    repo = InMemorySupportSessionRepository()
    mgr = SupportSessionManager(repo, AiSupportSettings())
    citizen_a = AuthenticatedCitizen(user_id=uuid.uuid4(), email="a@example.com")
    citizen_b = AuthenticatedCitizen(user_id=uuid.uuid4(), email="b@example.com")

    created = mgr.create_session(
        CreateSupportSessionRequest(preferred_language="hi"), citizen=citizen_a
    )
    assert created.owner_type == "citizen"
    assert created.anonymous_session_token is None

    loaded = mgr.load_owned_session(created.session_id, citizen=citizen_a, anon_token=None)
    assert loaded.owner_user_id == citizen_a.user_id

    # Cross-citizen access rejected uniformly
    with pytest.raises(SupportRuntimeError) as exc_info:
        mgr.load_owned_session(created.session_id, citizen=citizen_b, anon_token=None)
    assert exc_info.value.code == SupportErrorCode.SESSION_FORBIDDEN

    # Anonymous caller cannot access citizen session
    with pytest.raises(SupportRuntimeError) as exc_anon:
        mgr.load_owned_session(created.session_id, citizen=None, anon_token=None)
    assert exc_anon.value.code == SupportErrorCode.SESSION_FORBIDDEN


def test_anonymous_session_stores_only_token_hash_and_enforces_token() -> None:
    repo = InMemorySupportSessionRepository()
    mgr = SupportSessionManager(repo, AiSupportSettings())

    created = mgr.create_session(CreateSupportSessionRequest(), citizen=None)
    assert created.owner_type == "anonymous"
    assert created.anonymous_session_token is not None

    stored = repo.get_session(created.session_id)
    assert stored is not None
    assert stored.anon_token_hash == hash_session_token(created.anonymous_session_token)
    assert stored.anon_token_hash != created.anonymous_session_token

    loaded = mgr.load_owned_session(
        created.session_id,
        citizen=None,
        anon_token=created.anonymous_session_token,
    )
    assert loaded.session_id == created.session_id

    with pytest.raises(SupportRuntimeError) as exc_wrong:
        mgr.load_owned_session(created.session_id, citizen=None, anon_token="wrong-token")
    assert exc_wrong.value.code == SupportErrorCode.SESSION_FORBIDDEN


def test_session_ttl_expiration_for_auth_and_anonymous() -> None:
    repo = InMemorySupportSessionRepository()
    mgr = SupportSessionManager(
        repo, AiSupportSettings(auth_session_ttl_hours=24, anon_session_ttl_hours=2)
    )
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="c@example.com")
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)

    auth_sess = mgr.create_session(CreateSupportSessionRequest(), citizen=citizen, now=t0)
    anon_sess = mgr.create_session(CreateSupportSessionRequest(), citizen=None, now=t0)

    # Valid before TTL
    mgr.load_owned_session(
        anon_sess.session_id,
        citizen=None,
        anon_token=anon_sess.anonymous_session_token,
        now=t0 + timedelta(hours=1, minutes=59),
    )

    # Anonymous expires at 2h
    with pytest.raises(SupportRuntimeError) as exc_anon:
        mgr.load_owned_session(
            anon_sess.session_id,
            citizen=None,
            anon_token=anon_sess.anonymous_session_token,
            now=t0 + timedelta(hours=2, minutes=1),
        )
    assert exc_anon.value.code == SupportErrorCode.SESSION_EXPIRED

    # Authenticated still valid at 23h, expires at 24h
    mgr.load_owned_session(
        auth_sess.session_id, citizen=citizen, anon_token=None, now=t0 + timedelta(hours=23)
    )
    with pytest.raises(SupportRuntimeError) as exc_auth:
        mgr.load_owned_session(
            auth_sess.session_id,
            citizen=citizen,
            anon_token=None,
            now=t0 + timedelta(hours=24, minutes=1),
        )
    assert exc_auth.value.code == SupportErrorCode.SESSION_EXPIRED


def test_bounded_memory_enforces_20_turns_and_token_limit() -> None:
    mgr = BoundedMemoryManager(max_turns=20, max_tokens=200)
    sid = uuid.uuid4()
    now = datetime.now(UTC)

    messages = [
        SupportMessageRecord(
            message_id=uuid.uuid4(),
            session_id=sid,
            turn_index=i,
            role="citizen" if i % 2 == 0 else "assistant",
            content=f"Turn {i}: " + ("civic support context " * 8),
            language="en",
            created_at=now,
        )
        for i in range(30)
    ]

    window = mgr.build_context_window(messages, ConversationState())
    assert len(window.messages) <= 20
    assert window.estimated_tokens <= 200
    assert window.truncated_turns == 30 - len(window.messages)
