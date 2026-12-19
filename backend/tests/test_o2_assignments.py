"""Tests for O2 Single Grievance Assignment Foundation."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import patch

from fastapi.testclient import TestClient
from psycopg import errors

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app


class _FakeCursor:
    def __init__(self, responses: list[object]) -> None:
        self._responses = responses
        self._current: object = None
        self._executed: list[tuple[str, object]] = []

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self, sql: str, params: object = None) -> None:
        self._executed.append((sql, params))
        if self._responses:
            next_item = self._responses.pop(0)
            if isinstance(next_item, Exception):
                raise next_item
            self._current = next_item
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
        cur = _FakeCursor(self._responses)
        cur._executed = self.executed
        return cur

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
        email="officer@nanded.gov.in",
    )
    return TestClient(app)


def test_o2_rejects_unauthenticated_and_non_staff() -> None:
    """Unauthenticated callers get 401; citizens without staff role get 403."""
    anon = TestClient(
        create_app(
            Settings(
                app_env="test",
                supabase_url="https://example.supabase.co",
                supabase_project_ref="example",
            )
        )
    )
    dept_id = uuid.uuid4()
    assert anon.get(f"/api/v1/officer/departments/{dept_id}/staff").status_code == 401

    client = _client(uuid.uuid4())

    @contextmanager
    def _citizen_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection([[]])

    with patch("app.features.assignments.service.open_rls_transaction", _citizen_rls):
        assert client.get(f"/api/v1/officer/departments/{dept_id}/staff").status_code == 403


def test_o2_staff_directory_fallback_when_migration_pending() -> None:
    """Falls back cleanly to self-only staff row when SQL function is not deployed yet."""
    actor_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    taluka_id = uuid.uuid4()
    client = _client(actor_id)

    @contextmanager
    def _fallback_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection(
            [
                [("officer",)],
                (),  # SAVEPOINT o2_staff_dir
                errors.UndefinedFunction("function app.list_department_staff does not exist"),
                (),  # ROLLBACK TO SAVEPOINT o2_staff_dir
                [(actor_id, "Officer Joshi", "officer", dept_id, taluka_id, "Nanded")],
            ]
        )

    with patch("app.features.assignments.service.open_rls_transaction", _fallback_rls):
        res = client.get(f"/api/v1/officer/departments/{dept_id}/staff")

    assert res.status_code == 200
    body = res.json()
    assert body["directory_mode"] == "self_only_migration_pending"
    assert len(body["staff"]) == 1
    assert body["staff"][0]["display_name"] == "Officer Joshi"


def test_o2_assign_grievance_and_reject_closed() -> None:
    """Assigns open TRIAGE_PENDING case into ASSIGNED and rejects CLOSED case with 422."""
    actor_id = uuid.uuid4()
    assignee_id = uuid.uuid4()
    gid = uuid.uuid4()
    dept_id = uuid.uuid4()
    taluka_id = uuid.uuid4()
    assign_id = uuid.uuid4()
    client = _client(actor_id)

    audit_id = uuid.uuid4()
    recorded_conn: list[_FakeConnection] = []

    @contextmanager
    def _assign_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConnection]:
        conn = _FakeConnection(
            [
                [("admin",)],
                (gid, "LS-2026-O201", dept_id, taluka_id, "TRIAGE_PENDING"),
                (),  # UPDATE app.grievances
                (),  # SAVEPOINT o2_close_prior_assign
                (),  # UPDATE app.grievance_assignments
                (),  # RELEASE SAVEPOINT
                (assign_id,),  # INSERT INTO app.grievance_assignments
                (),  # INSERT status_history
                (audit_id,),  # SELECT app.append_audit_event
            ]
        )
        recorded_conn.append(conn)
        yield conn

    with patch("app.features.assignments.service.open_rls_transaction", _assign_rls):
        res = client.post(
            "/api/v1/officer/grievances/LS-2026-O201/assign",
            json={
                "assigned_officer_id": str(assignee_id),
                "assignment_reason": "Taluka field duty",
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["assignment_id"] == str(assign_id)
    assert body["canonical_status"] == "ASSIGNED"
    audit_calls = [
        call for call in recorded_conn[0].executed if "app.append_audit_event" in call[0]
    ]
    assert len(audit_calls) == 1
    assert audit_calls[0][1][:5] == (
        gid,
        "supervisor",
        "grievance.assigned",
        "app.grievances",
        str(gid),
    )
    assert not any("INSERT INTO app.audit_events" in sql for sql, _ in recorded_conn[0].executed)

    @contextmanager
    def _closed_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConnection]:
        yield _FakeConnection([[("officer",)], (gid, "LS-2026-O202", dept_id, taluka_id, "CLOSED")])

    with patch("app.features.assignments.service.open_rls_transaction", _closed_rls):
        res_closed = client.post(
            "/api/v1/officer/grievances/LS-2026-O202/assign",
            json={"assigned_officer_id": str(assignee_id)},
        )
    assert res_closed.status_code == 422


def test_o2_assignment_history_list() -> None:
    """Returns chronological assignment records marking latest open row as current."""
    actor_id = uuid.uuid4()
    gid = uuid.uuid4()
    now = datetime.now(UTC)
    client = _client(actor_id)

    @contextmanager
    def _hist_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConnection]:
        yield _FakeConnection(
            [
                [("officer",)],
                (gid, "LS-2026-O203"),
                [
                    (
                        uuid.uuid4(),
                        uuid.uuid4(),
                        uuid.uuid4(),
                        actor_id,
                        actor_id,
                        "Initial triage",
                        now,
                        None,
                        now,
                    )
                ],
            ]
        )

    with patch("app.features.assignments.service.open_rls_transaction", _hist_rls):
        res = client.get("/api/v1/officer/grievances/LS-2026-O203/assignments")

    assert res.status_code == 200
    assert res.json()["items"][0]["is_current"] is True
