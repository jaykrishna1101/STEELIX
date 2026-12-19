"""Tests for O3 Canonical Status Transition Engine and C9 transition port."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.status_transitions.transition_port import CanonicalTransitionAdapter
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
        email="officer@nanded.gov.in",
    )
    return TestClient(app)


def test_o3_rejects_unauthenticated_and_non_staff() -> None:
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
    assert anon.get("/api/v1/officer/grievances/LS-2026-1/allowed-transitions").status_code == 401

    client = _client(uuid.uuid4())

    @contextmanager
    def _citizen_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection([[]])

    with patch("app.features.status_transitions.service.open_rls_transaction", _citizen_rls):
        res = client.post(
            "/api/v1/officer/grievances/LS-2026-1/status",
            json={"to_status": "IN_PROGRESS"},
        )
    assert res.status_code == 403


def test_o3_allowed_transitions_respects_auto_resolution_policy() -> None:
    """Plain officer cannot directly resolve when auto_resolution_allowed is False."""
    actor_id = uuid.uuid4()
    gid = uuid.uuid4()
    client = _client(actor_id)

    @contextmanager
    def _rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConnection]:
        yield _FakeConnection([[("officer",)], (gid, "LS-2026-O301", "IN_PROGRESS", 2, False)])

    with patch("app.features.status_transitions.service.open_rls_transaction", _rls):
        res = client.get("/api/v1/officer/grievances/LS-2026-O301/allowed-transitions")

    assert res.status_code == 200
    targets = [item["to_status"] for item in res.json()["allowed_transitions"]]
    assert "RESOLUTION_PENDING_REVIEW" in targets
    assert "RESOLVED" not in targets


def test_o3_valid_transition_version_conflict_and_invalid_edge() -> None:
    """Test 200 commit, 409 optimistic lock conflict, and 422 illegal jump."""
    actor_id = uuid.uuid4()
    gid = uuid.uuid4()
    hist_id = uuid.uuid4()
    now = datetime.now(UTC)
    client = _client(actor_id)

    audit_id = uuid.uuid4()
    recorded: list[_FakeConnection] = []

    @contextmanager
    def _ok_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConnection]:
        conn = _FakeConnection(
            [
                [("officer",)],
                (gid, "LS-2026-O302", "ASSIGNED", 1, True, None, None),
                (2, now),
                (hist_id,),
                (audit_id,),
            ]
        )
        recorded.append(conn)
        yield conn

    with patch("app.features.status_transitions.service.open_rls_transaction", _ok_rls):
        res_ok = client.post(
            "/api/v1/officer/grievances/LS-2026-O302/status",
            json={
                "to_status": "IN_PROGRESS",
                "reason_code": "FIELD_INSPECTION",
                "expected_version": 1,
            },
        )
    assert res_ok.status_code == 200
    assert res_ok.json()["to_status"] == "IN_PROGRESS"
    assert res_ok.json()["status_history_id"] == str(hist_id)
    audit_calls = [call for call in recorded[0].executed if "app.append_audit_event" in call[0]]
    assert len(audit_calls) == 1
    assert audit_calls[0][1][:5] == (
        gid,
        "officer",
        "grievance.status_transition",
        "app.grievances",
        str(gid),
    )

    @contextmanager
    def _conflict_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection(
            [[("officer",)], (gid, "LS-2026-O302", "ASSIGNED", 3, True, None, None)]
        )

    with patch("app.features.status_transitions.service.open_rls_transaction", _conflict_rls):
        res_conflict = client.post(
            "/api/v1/officer/grievances/LS-2026-O302/status",
            json={"to_status": "IN_PROGRESS", "expected_version": 1},
        )
    assert res_conflict.status_code == 409

    @contextmanager
    def _invalid_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection(
            [[("officer",)], (gid, "LS-2026-O302", "ASSIGNED", 3, True, None, None)]
        )

    with patch("app.features.status_transitions.service.open_rls_transaction", _invalid_rls):
        res_bad = client.post(
            "/api/v1/officer/grievances/LS-2026-O302/status",
            json={"to_status": "CLOSED", "reason_code": "SKIP"},
        )
    assert res_bad.status_code == 422


def test_o3_canonical_transition_adapter_reopens_from_dispute() -> None:
    """Verify CanonicalTransitionAdapter matches the C9 CanonicalTransitionPort contract."""
    gid = uuid.uuid4()
    did = uuid.uuid4()
    uid = uuid.uuid4()
    hist_id = uuid.uuid4()
    now = datetime.now(UTC)
    conn = _FakeConnection(
        [
            (gid, "LS-2026-C901", "RESOLVED", 4, False, now, None),
            (5, now),
            (hist_id,),
            (uuid.uuid4(),),
        ]
    )

    adapter = CanonicalTransitionAdapter()
    hook_res = adapter.request_reopen_from_dispute(
        conn,  # type: ignore[arg-type]
        grievance_id=gid,
        dispute_id=did,
        actor_user_id=uid,
        dispute_reason="Leak resumed",
    )
    assert hook_res.integration_status == "CONNECTED"
    assert hook_res.transition_applied is True
    assert hook_res.related_status_history_id == hist_id
