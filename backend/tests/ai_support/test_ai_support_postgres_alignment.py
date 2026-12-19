"""Phase C tests verifying AI Support Postgres repository alignment & shared handoff store."""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.core.config import Settings
from app.features.ai_support import dependencies as support_deps
from app.features.ai_support.handoff import HandoffTicketRecord
from app.features.ai_support.postgres_sessions import (
    PostgresHandoffTicketRepository,
    PostgresSupportSessionRepository,
)
from app.features.ai_support.schemas import (
    ConversationState,
    CreateSupportSessionRequest,
    SupportMessageRecord,
    SupportSessionRecord,
)
from app.features.ai_support.session_manager import SupportSessionManager
from app.features.ai_support.tool_validation import ToolExecutionContext


class _FakeResult:
    def __init__(self, one: Any = None, many: list[Any] | None = None) -> None:
        self._one = one
        self._many = many if many is not None else []

    def fetchone(self) -> Any:
        return self._one

    def fetchall(self) -> list[Any]:
        return list(self._many)


class _FakeConn:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.scripted: list[_FakeResult] = []

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _FakeResult:
        self.calls.append((sql, params))
        if self.scripted:
            return self.scripted.pop(0)
        return _FakeResult()


def test_postgres_repositories_conform_to_support_protocols() -> None:
    settings = Settings(database_url="postgresql://user:pass@localhost:5432/loksuno")
    sess_repo = PostgresSupportSessionRepository(settings=settings)
    handoff_repo = PostgresHandoffTicketRepository(settings=settings)

    for method in ("create_session", "get_session", "save_session"):
        assert callable(getattr(sess_repo, method))
    for method in ("create", "get", "get_by_idempotency", "list_by_session", "list_queue", "save"):
        assert callable(getattr(handoff_repo, method))


def test_postgres_support_session_create_get_and_save_updates_expires_at(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = _FakeConn()
    settings = Settings(database_url="postgresql://user:pass@localhost:5432/loksuno")
    repo = PostgresSupportSessionRepository(settings=settings)
    actor = uuid.uuid4()
    session_id = uuid.uuid4()
    created_at = datetime.now(UTC)
    expires_at = created_at + timedelta(days=7)

    monkeypatch.setattr(
        "app.features.ai_support.postgres_sessions.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(conn),
    )

    session = SupportSessionRecord(
        session_id=session_id,
        owner_user_id=actor,
        anon_token_hash=None,
        owner_type="citizen",
        status="ACTIVE",
        preferred_language="en",
        conversation_state=ConversationState(),
        last_activity_at=created_at,
        created_at=created_at,
        updated_at=created_at,
        expires_at=expires_at,
        messages=[
            SupportMessageRecord(
                message_id=uuid.uuid4(),
                session_id=session_id,
                turn_index=0,
                role="citizen",
                content="Storm drain near Ward 4 is flooded.",
                language="en",
                created_at=created_at,
            )
        ],
    )
    created = repo.create_session(session)
    assert created.session_id == session_id
    assert any("INSERT INTO app.support_sessions" in sql for sql, _ in conn.calls)
    assert any("INSERT INTO app.support_messages" in sql for sql, _ in conn.calls)

    # save_session must persist refreshed expires_at alongside updated_at & last_activity_at
    conn.calls.clear()
    new_expiry = expires_at + timedelta(days=7)
    session.expires_at = new_expiry
    session.updated_at = created_at + timedelta(minutes=2)
    session.last_activity_at = session.updated_at
    session.messages.append(
        SupportMessageRecord(
            message_id=uuid.uuid4(),
            session_id=session_id,
            turn_index=1,
            role="assistant",
            content="Please attach location pin and photo if available.",
            language="en",
            created_at=session.updated_at,
        )
    )
    repo.save_session(session)
    update_calls = [
        (sql, params) for sql, params in conn.calls if "UPDATE app.support_sessions" in sql
    ]
    assert len(update_calls) == 1
    assert "expires_at = %s" in update_calls[0][0]
    assert new_expiry in update_calls[0][1]

    # get_session reconstructs session + messages
    conn.calls.clear()
    conn.scripted = [
        _FakeResult(
            one=(
                session_id,
                actor,
                None,
                "citizen",
                "ACTIVE",
                "en",
                ConversationState().model_dump(),
                created_at,
                new_expiry,
                session.last_activity_at,
                session.updated_at,
            )
        ),
        _FakeResult(
            many=[
                (
                    session.messages[0].message_id,
                    session_id,
                    0,
                    "citizen",
                    session.messages[0].content,
                    "en",
                    None,
                    [],
                    [],
                    created_at,
                ),
            ]
        ),
    ]
    loaded = repo.get_session(session_id)
    assert loaded is not None
    assert loaded.expires_at == new_expiry
    assert len(loaded.messages) == 1


def test_postgres_handoff_repository_crud_and_queue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = _FakeConn()
    settings = Settings(database_url="postgresql://user:pass@localhost:5432/loksuno")
    repo = PostgresHandoffTicketRepository(settings=settings)
    monkeypatch.setattr(
        "app.features.ai_support.postgres_sessions.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(conn),
    )
    now = datetime.now(UTC)
    ticket = HandoffTicketRecord(
        ticket_id=uuid.uuid4(),
        idempotency_key="handoff-key-1",
        owner_user_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        request_type="callback_request",
        status="QUEUED",
        consent_to_share_summary=True,
        summary="Citizen requested human callback on stalled road repair.",
        preferred_language="en",
        preferred_time_window="EVENING_16_19",
        contact_hint="9876543210",
        created_at=now,
        updated_at=now,
    )
    repo.create(ticket)
    assert any("INSERT INTO app.support_handoff_tickets" in sql for sql, _ in conn.calls)

    conn.calls.clear()
    conn.scripted = [
        _FakeResult(
            many=[
                (
                    ticket.ticket_id,
                    ticket.session_id,
                    ticket.owner_user_id,
                    None,
                    ticket.request_type,
                    ticket.status,
                    ticket.consent_to_share_summary,
                    ticket.summary,
                    ticket.preferred_language,
                    ticket.preferred_time_window,
                    ticket.contact_hint,
                    ticket.idempotency_key,
                    None,
                    now,
                    now,
                )
            ]
        )
    ]
    queue = repo.list_queue()
    assert len(queue) == 1
    assert queue[0].ticket_id == ticket.ticket_id


def test_support_tool_registry_and_handoff_service_share_exact_repository(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    support_deps.get_handoff_repository.cache_clear()
    support_deps.get_support_session_repository.cache_clear()
    support_deps.get_support_tool_registry.cache_clear()
    monkeypatch.setattr(
        "app.features.ai_support.dependencies.get_settings",
        lambda: SimpleNamespace(database_url="", app_env="development"),
    )
    shared_repo = support_deps.get_handoff_repository()
    registry = support_deps.get_support_tool_registry()
    sess_mgr = SupportSessionManager(
        support_deps.get_support_session_repository(), support_deps.get_ai_support_settings()
    )
    handoff_service = support_deps.get_handoff_service(
        repo=shared_repo,
        sessions=sess_mgr,
        telemetry=support_deps.get_support_telemetry(),
    )

    assert registry._handoff_repo is shared_repo
    assert handoff_service._repo is shared_repo

    # Callback created via assistant tool must immediately appear in human rep queue
    session = sess_mgr.create_session(
        CreateSupportSessionRequest(preferred_language="en"), citizen=None
    )
    tool_res = asyncio.run(
        registry.execute_tool(
            "callback_request",
            {
                "session_id": str(session.session_id),
                "consent_to_share_summary": True,
                "contact_phone_or_hint": "9876543210",
                "preferred_time_window": "MORNING_9_12",
                "topic_summary": "Need urgent callback for Ward 2 flooding case.",
                "idempotency_key": "shared-store-1234",
            },
            ToolExecutionContext(
                session_id=session.session_id,
                citizen=None,
                preferred_language="en",
                trace_id="trace-1",
            ),
        )
    )
    assert tool_res.summary.status == "succeeded"
    assert tool_res.data is not None
    rep_queue = handoff_service.list_rep_queue()
    assert any(str(t.ticket_id) == tool_res.data["ticket_id"] for t in rep_queue)


def test_phase_c_migration_sql_defines_support_tables_and_cancelled_job_status() -> None:
    migration = (
        Path(__file__).resolve().parents[3]
        / "supabase"
        / "migrations"
        / "20261204000700_phase_c_support_sessions_handoff_and_fencing.sql"
    )
    sql = migration.read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS app.support_sessions" in sql
    assert "CREATE TABLE IF NOT EXISTS app.support_messages" in sql
    assert "CREATE TABLE IF NOT EXISTS app.support_handoff_tickets" in sql
    assert "'CANCELLED'" in sql
    assert "loksuno_service_worker" in sql
    assert "GRANT EXECUTE ON FUNCTION app.finish_department_ai_run" in sql
