"""Tests for O10 Automatic SLA Escalation Rules & Notifications."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
from psycopg import errors

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.sla_escalation.service import classify_escalation
from app.main import create_app


class _FakeCursor:
    def __init__(
        self, responses: list[object], executed: list[tuple[str, object]] | None = None
    ) -> None:
        self._responses = responses
        self._current: object = None
        self._executed = executed if executed is not None else []

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self, sql: str, params: object = None) -> None:
        self._executed.append((sql, params))
        if self._responses:
            nxt = self._responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            self._current = nxt
        else:
            self._current = []

    def fetchall(self) -> list[tuple[object, ...]]:
        return self._current if isinstance(self._current, list) else []

    def fetchone(self) -> tuple[object, ...] | None:
        return self._current if isinstance(self._current, tuple) else None


class _FakeConnection:
    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)
        self.executed: list[tuple[str, object]] = []

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self._responses, self.executed)

    def execute(self, sql: str, params: object = None) -> _FakeCursor:
        cur = self.cursor()
        cur.execute(sql, params)
        return cur

    @contextmanager
    def transaction(self) -> Iterator[None]:
        yield


def _client(actor_id: uuid.UUID) -> TestClient:
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=actor_id,
        email="supervisor@nanded.gov.in",
    )
    return TestClient(app)


def test_o10_classify_escalation_rules() -> None:
    """Verify tier precedence across CRITICAL ack breach, overdue SLA, and 24h warning."""
    now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    assert (
        classify_escalation(
            now=now,
            canonical_status="ASSIGNED",
            priority="CRITICAL",
            sla_due_at=now + timedelta(days=2),
            critical_ack_due_at=now - timedelta(hours=1),
        )[0]
        == "L2_CRITICAL_ACK"
    )

    assert (
        classify_escalation(
            now=now,
            canonical_status="IN_PROGRESS",
            priority="HIGH",
            sla_due_at=now - timedelta(hours=3),
            critical_ack_due_at=None,
        )[0]
        == "L2_OVERDUE"
    )

    assert (
        classify_escalation(
            now=now,
            canonical_status="IN_PROGRESS",
            priority="MEDIUM",
            sla_due_at=now + timedelta(hours=8),
            critical_ack_due_at=None,
        )[0]
        == "L1_WARNING"
    )

    assert (
        classify_escalation(
            now=now,
            canonical_status="RESOLVED",
            priority="CRITICAL",
            sla_due_at=now - timedelta(hours=5),
            critical_ack_due_at=now - timedelta(hours=2),
        )
        is None
    )


def test_o10_auth_and_migration_pending_fallback() -> None:
    """Reject 401 anon and gracefully return computed_migration_pending if SQL not applied."""
    anon = TestClient(
        create_app(
            Settings(
                app_env="test",
                supabase_url="https://example.supabase.co",
                supabase_project_ref="example",
            )
        )
    )
    assert anon.get("/api/v1/officer/escalations").status_code == 401

    actor_id = uuid.uuid4()
    gid = uuid.uuid4()
    dept_id = uuid.uuid4()
    now = datetime.now(UTC)
    client = _client(actor_id)

    @contextmanager
    def _fallback_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection(
            [
                [("supervisor",)],
                [
                    (
                        gid,
                        "LS-2026-E10",
                        "Emergency drainage block",
                        "ASSIGNED",
                        "CRITICAL",
                        dept_id,
                        "Sanitation",
                        actor_id,
                        now + timedelta(hours=10),
                        now - timedelta(hours=2),
                    )
                ],
                (),  # SAVEPOINT
                errors.UndefinedTable("relation app.sla_escalations does not exist"),
                (),  # ROLLBACK TO SAVEPOINT
            ]
        )

    with patch("app.features.sla_escalation.service.open_rls_transaction", _fallback_rls):
        res = client.get("/api/v1/officer/escalations")

    assert res.status_code == 200
    body = res.json()
    assert body["evaluation_mode"] == "computed_migration_pending"
    assert body["total"] == 1
    assert body["items"][0]["escalation_tier"] == "L2_CRITICAL_ACK"


def test_o10_evaluate_idempotent_emission() -> None:
    """Evaluate emits notification once and counts repeat as duplicate_skipped."""
    actor_id = uuid.uuid4()
    gid1 = uuid.uuid4()
    gid2 = uuid.uuid4()
    dept_id = uuid.uuid4()
    now = datetime.now(UTC)
    client = _client(actor_id)

    recorded: list[_FakeConnection] = []

    @contextmanager
    def _eval_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConnection]:
        conn = _FakeConnection(
            [
                [("admin",)],
                [
                    (
                        gid1,
                        "LS-2026-E11",
                        "Overdue water supply",
                        "IN_PROGRESS",
                        "HIGH",
                        dept_id,
                        "Water Supply",
                        actor_id,
                        now - timedelta(hours=6),
                        None,
                    ),
                    (
                        gid2,
                        "LS-2026-E12",
                        "Approaching culvert repair",
                        "ASSIGNED",
                        "MEDIUM",
                        dept_id,
                        "Roads",
                        actor_id,
                        now + timedelta(hours=12),
                        None,
                    ),
                ],
                (),  # SAVEPOINT item 1
                (uuid.uuid4(), uuid.uuid4(), False),
                (),  # RELEASE item 1
                (),  # SAVEPOINT item 2
                (uuid.uuid4(), uuid.uuid4(), True),
                (),  # RELEASE item 2
                (uuid.uuid4(),),  # SELECT app.append_audit_event
            ]
        )
        recorded.append(conn)
        yield conn

    with patch("app.features.sla_escalation.service.open_rls_transaction", _eval_rls):
        res = client.post("/api/v1/officer/escalations/evaluate")

    assert res.status_code == 200
    body = res.json()
    assert body["evaluation_mode"] == "persisted"
    assert body["newly_escalated_count"] == 1
    assert body["duplicate_skipped_count"] == 1
    audit_calls = [call for call in recorded[0].executed if "app.append_audit_event" in call[0]]
    assert len(audit_calls) == 1
    assert audit_calls[0][1][:4] == (
        None,
        "supervisor",
        "sla.escalation_evaluated",
        "app.grievances",
    )
