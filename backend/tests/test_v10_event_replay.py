"""Tests for V10 Operational Event Replay and Historical State Reconstruction."""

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


def _make_client(user_id: uuid.UUID | None = None) -> TestClient:
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    if user_id is not None:
        app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
            user_id=user_id,
            email="supervisor@nanded.gov.in",
        )
    return TestClient(app)


def test_v10_unauthenticated_request_rejected_401() -> None:
    client = _make_client()
    res = client.get(f"/api/v1/replay/timeline/{uuid.uuid4()}")
    assert res.status_code == 401


def test_v10_timeline_aggregates_transitions_and_assignments() -> None:
    user_id = uuid.uuid4()
    g_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    officer_id = uuid.uuid4()
    client = _make_client(user_id)

    t0 = datetime.now(UTC) - timedelta(days=5)
    t1 = t0 + timedelta(days=1)
    t2 = t0 + timedelta(days=2)

    class _FakeCursor:
        def __init__(self) -> None:
            self._step = 0

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            return None

        def fetchone(self) -> tuple[object, ...] | None:
            # 1. Grievance root query
            return ("LS-2026-REPLAY01", t0, "SUBMITTED", None, None)

        def fetchall(self) -> list[tuple[object, ...]]:
            self._step += 1
            if self._step == 1:
                # Status history
                return [
                    (
                        t2,
                        "ASSIGNED",
                        "IN_PROGRESS",
                        "OFFICER",
                        "WORK_STARTED",
                        "Field crew dispatched",
                    )
                ]
            elif self._step == 2:
                # Assignments
                return [(t1, dept_id, officer_id, "Assigned to road maintenance division")]
            return []

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.event_replay.service.open_rls_transaction", _fake_rls):
        res = client.get(f"/api/v1/replay/timeline/{g_id}")

    assert res.status_code == 200
    data = res.json()
    assert data["tracking_ref"] == "LS-2026-REPLAY01"
    assert data["total_events"] == 3

    # Chronological ordering check
    events = data["events"]
    assert events[0]["sequence_index"] == 0
    assert events[0]["event_type"] == "STATUS_TRANSITION"  # Registration
    assert events[1]["sequence_index"] == 1
    assert events[1]["event_type"] == "ASSIGNMENT"  # Assignment at t1
    assert events[2]["sequence_index"] == 2
    assert events[2]["event_type"] == "STATUS_TRANSITION"  # Work started at t2


def test_v10_historical_state_reconstruction_advances_properly() -> None:
    user_id = uuid.uuid4()
    g_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    officer_id = uuid.uuid4()
    client = _make_client(user_id)

    t0 = datetime(2026, 11, 20, 10, 0, 0, tzinfo=UTC)
    t1 = datetime(2026, 11, 21, 10, 0, 0, tzinfo=UTC)
    t2 = datetime(2026, 11, 22, 10, 0, 0, tzinfo=UTC)

    class _FakeCursor:
        def __init__(self) -> None:
            self._step = 0

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            return None

        def fetchone(self) -> tuple[object, ...] | None:
            return ("LS-2026-REPLAY02", t0, "SUBMITTED", None, None)

        def fetchall(self) -> list[tuple[object, ...]]:
            self._step += 1
            if self._step == 1:
                return [(t2, "ASSIGNED", "IN_PROGRESS", "OFFICER", "WORK_STARTED", None)]
            elif self._step == 2:
                return [(t1, dept_id, officer_id, "Assigned to road maintenance division")]
            return []

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.event_replay.service.open_rls_transaction", _fake_rls):
        # Query state between t1 and t2: officer assigned, status not yet IN_PROGRESS
        midpoint = "2026-11-21T18:00:00Z"
        res = client.get(f"/api/v1/replay/state/{g_id}?as_of={midpoint}")

    assert res.status_code == 200
    data = res.json()
    assert data["events_replayed"] == 2
    assert data["assigned_officer_id"] == str(officer_id)
    assert data["department_id"] == str(dept_id)
    assert data["status_at_time"] == "SUBMITTED"


def test_v10_not_found_returns_404() -> None:
    user_id = uuid.uuid4()
    client = _make_client(user_id)

    class _FakeCursor:
        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            return None

        def fetchone(self) -> tuple[object, ...] | None:
            return None

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.event_replay.service.open_rls_transaction", _fake_rls):
        res = client.get(f"/api/v1/replay/timeline/{uuid.uuid4()}")
    assert res.status_code == 404
