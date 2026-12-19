"""Tests for O11 Reassignment History & Reason Capture."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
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


def test_o11_rejects_short_reason_and_unauthenticated() -> None:
    """Missing/short reason fails Pydantic 422; anon fails 401."""
    anon = TestClient(
        create_app(
            Settings(
                app_env="test",
                supabase_url="https://example.supabase.co",
                supabase_project_ref="example",
            )
        )
    )
    assert anon.get("/api/v1/officer/grievances/LS-2026-1/reassignments").status_code == 401

    client = _client(uuid.uuid4())
    res = client.post(
        "/api/v1/officer/grievances/LS-2026-O11/reassign",
        json={"new_officer_id": str(uuid.uuid4()), "reassignment_reason": "no"},
    )
    assert res.status_code == 422


def test_o11_reassign_rejects_duplicate_target_and_commits_handoff() -> None:
    """Rejects no-op reassignment to same officer and commits valid handoff."""
    actor_id = uuid.uuid4()
    old_officer = uuid.uuid4()
    new_officer = uuid.uuid4()
    gid = uuid.uuid4()
    assign_id = uuid.uuid4()
    client = _client(actor_id)

    @contextmanager
    def _same_target_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection(
            [
                [("supervisor",)],
                (gid, "LS-2026-O11", uuid.uuid4(), uuid.uuid4(), old_officer, "ASSIGNED", 2),
            ]
        )

    with patch("app.features.reassignment.service.open_rls_transaction", _same_target_rls):
        res_dup = client.post(
            "/api/v1/officer/grievances/LS-2026-O11/reassign",
            json={"new_officer_id": str(old_officer), "reassignment_reason": "Same officer"},
        )
    assert res_dup.status_code == 422

    recorded: list[_FakeConnection] = []

    @contextmanager
    def _handoff_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        conn = _FakeConnection(
            [
                [("officer",)],
                (gid, "LS-2026-O11", uuid.uuid4(), uuid.uuid4(), old_officer, "IN_PROGRESS", 2),
                (),
                (),
                (),
                (),
                (assign_id,),
                (uuid.uuid4(),),
            ]
        )
        recorded.append(conn)
        yield conn

    with patch("app.features.reassignment.service.open_rls_transaction", _handoff_rls):
        res_ok = client.post(
            "/api/v1/officer/grievances/LS-2026-O11/reassign",
            json={
                "new_officer_id": str(new_officer),
                "reassignment_reason": "Officer on medical leave",
                "expected_version": 2,
            },
        )
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["previous_officer_id"] == str(old_officer)
    assert body["new_officer_id"] == str(new_officer)
    audit_calls = [call for call in recorded[0].executed if "app.append_audit_event" in call[0]]
    assert len(audit_calls) == 1
    assert audit_calls[0][1][:5] == (
        gid,
        "officer",
        "grievance.reassigned",
        "app.grievance_assignments",
        str(assign_id),
    )


def test_o11_reassignment_history_reconstructs_handoff_chain() -> None:
    """Timeline shows handoff count and links previous_officer_id cleanly."""
    actor_id = uuid.uuid4()
    first_off = uuid.uuid4()
    second_off = uuid.uuid4()
    gid = uuid.uuid4()
    t0 = datetime.now(UTC) - timedelta(days=1)
    t1 = datetime.now(UTC)
    client = _client(actor_id)

    @contextmanager
    def _hist_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConnection]:
        yield _FakeConnection(
            [
                [("supervisor",)],
                (gid, "LS-2026-O11H", second_off),
                [
                    (uuid.uuid4(), first_off, actor_id, "Initial assignment", t0, None),
                    (uuid.uuid4(), second_off, actor_id, "REASSIGNED: Workload balance", t1, None),
                ],
            ]
        )

    with patch("app.features.reassignment.service.open_rls_transaction", _hist_rls):
        res = client.get("/api/v1/officer/grievances/LS-2026-O11H/reassignments")

    assert res.status_code == 200
    body = res.json()
    assert body["total_handoffs"] == 1
    assert body["items"][0]["is_current"] is True
    assert body["items"][0]["previous_officer_id"] == str(first_off)
    assert body["items"][1]["effective_to"] == t1.isoformat().replace("+00:00", "Z")
