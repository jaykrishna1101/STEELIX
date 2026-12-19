"""Tests for O9 Bulk Assignment preview and savepoint-isolated execution."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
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


def test_o9_rejects_unauthenticated_and_non_staff() -> None:
    """Reject 401 anon and 403 non-staff callers."""
    anon = TestClient(
        create_app(
            Settings(
                app_env="test",
                supabase_url="https://example.supabase.co",
                supabase_project_ref="example",
            )
        )
    )
    payload = {
        "grievance_ids": [str(uuid.uuid4())],
        "assigned_officer_id": str(uuid.uuid4()),
        "assignment_reason": "Morning batch triage",
    }
    assert (
        anon.post("/api/v1/officer/grievances/bulk-assign/preview", json=payload).status_code == 401
    )

    client = _client(uuid.uuid4())

    @contextmanager
    def _citizen_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection([[]])

    with patch("app.features.bulk_assignment.service.open_rls_transaction", _citizen_rls):
        assert (
            client.post("/api/v1/officer/grievances/bulk-assign/execute", json=payload).status_code
            == 403
        )


def test_o9_preview_dedupes_and_classifies_mixed_eligibility() -> None:
    """Preview separates eligible cases from CLOSED and out-of-scope cases."""
    actor_id = uuid.uuid4()
    officer_id = uuid.uuid4()
    gid1 = uuid.uuid4()
    gid2 = uuid.uuid4()
    gid3 = uuid.uuid4()
    client = _client(actor_id)

    @contextmanager
    def _preview_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection(
            [
                [("supervisor",)],
                ("LS-2026-B1", "TRIAGE_PENDING", None),
                ("LS-2026-B2", "CLOSED", None),
                None,
            ]
        )

    with patch("app.features.bulk_assignment.service.open_rls_transaction", _preview_rls):
        res = client.post(
            "/api/v1/officer/grievances/bulk-assign/preview",
            json={
                "grievance_ids": [str(gid1), str(gid1), str(gid2), str(gid3)],
                "assigned_officer_id": str(officer_id),
                "assignment_reason": "Taluka dispatch",
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["total_requested"] == 3
    assert body["eligible_count"] == 1
    assert body["ineligible_count"] == 2


def test_o9_execute_partial_failure_isolation() -> None:
    """Execute assigns eligible cases and skips closed cases via savepoints."""
    actor_id = uuid.uuid4()
    officer_id = uuid.uuid4()
    gid_ok = uuid.uuid4()
    gid_closed = uuid.uuid4()
    assign_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    taluka_id = uuid.uuid4()
    client = _client(actor_id)

    audit_id = uuid.uuid4()
    recorded: list[_FakeConnection] = []

    @contextmanager
    def _exec_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConnection]:
        conn = _FakeConnection(
            [
                [("supervisor",)],
                (),  # SAVEPOINT o9_item_0
                ("LS-2026-B1", dept_id, taluka_id, "SUBMITTED", None),
                (),  # UPDATE app.grievances
                (assign_id,),  # INSERT grievance_assignments
                (),  # INSERT status_history
                (audit_id,),  # SELECT app.append_audit_event
                (),  # RELEASE SAVEPOINT
                (),  # SAVEPOINT o9_item_1
                ("LS-2026-B2", dept_id, taluka_id, "CLOSED", None),
                (),  # ROLLBACK TO SAVEPOINT
            ]
        )
        recorded.append(conn)
        yield conn

    with patch("app.features.bulk_assignment.service.open_rls_transaction", _exec_rls):
        res = client.post(
            "/api/v1/officer/grievances/bulk-assign/execute",
            json={
                "grievance_ids": [str(gid_ok), str(gid_closed)],
                "assigned_officer_id": str(officer_id),
                "assignment_reason": "Zone ward allocation",
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["assigned_count"] == 1
    assert body["skipped_count"] == 1
    assert body["failed_count"] == 0
    assert body["items"][0]["outcome"] == "assigned"
    assert body["items"][1]["outcome"] == "skipped"
    audit_calls = [call for call in recorded[0].executed if "app.append_audit_event" in call[0]]
    assert len(audit_calls) == 1
    assert audit_calls[0][1][:5] == (
        gid_ok,
        "supervisor",
        "grievance.bulk_assigned",
        "app.grievances",
        str(gid_ok),
    )
