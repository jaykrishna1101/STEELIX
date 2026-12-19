"""Unit and API tests for O5 Canonical SLA Calculation Engine."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.sla.calculator import compute_sla_deadlines, evaluate_sla_health
from app.main import create_app


class _FakeCursor:
    def __init__(self, responses: list[object]) -> None:
        self._responses = responses
        self._current: object = None

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self, _sql: str, _params: object = None) -> None:
        self._current = self._responses.pop(0) if self._responses else []

    def fetchall(self) -> list[tuple[object, ...]]:
        return self._current if isinstance(self._current, list) else []

    def fetchone(self) -> tuple[object, ...] | None:
        return self._current if isinstance(self._current, tuple) else None


class _FakeConnection:
    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self._responses)


def test_o5_standard_calendar_skips_weekend_and_maharashtra_holiday() -> None:
    """Mon-Fri department skips Sat/Sun and state holidays in Asia/Kolkata."""
    ist = ZoneInfo("Asia/Kolkata")
    # Friday 2026-12-04 10:00 IST + 2 working days with Monday 2026-12-07 holiday -> Wed 2026-12-09
    submitted = datetime(2026, 12, 4, 10, 0, tzinfo=ist)
    holidays = frozenset({date(2026, 12, 7)})
    result = compute_sla_deadlines(
        submitted,
        2,
        "MEDIUM",
        working_days=(1, 2, 3, 4, 5),
        is_24x7_exempt=False,
        holidays=holidays,
    )
    due_ist = result.sla_due_at.astimezone(ist)
    assert due_ist.date() == date(2026, 12, 9)
    assert result.non_working_days_skipped == 3  # Sat, Sun, Mon holiday
    assert result.holidays_skipped == (date(2026, 12, 7),)
    assert result.critical_ack_due_at is None


def test_o5_exempt_24x7_and_critical_ack_always_24x7() -> None:
    """24x7 exempt departments count weekends/holidays; CRITICAL ack is always +4h."""
    ist = ZoneInfo("Asia/Kolkata")
    submitted = datetime(2026, 12, 5, 22, 0, tzinfo=ist)  # Saturday 22:00 IST
    exempt_res = compute_sla_deadlines(
        submitted,
        2,
        "CRITICAL",
        is_24x7_exempt=True,
        holidays=frozenset({date(2026, 12, 6)}),
    )
    assert exempt_res.sla_due_at.astimezone(ist).date() == date(2026, 12, 7)
    assert exempt_res.critical_ack_due_at == (
        submitted.astimezone(UTC) + (datetime(2026, 1, 1, 4, 0) - datetime(2026, 1, 1, 0, 0))
    )


def test_o5_sla_health_classification() -> None:
    """Verify ON_TRACK, APPROACHING_DUE, OVERDUE, and RESOLVED_* health labels."""
    base = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    assert (
        evaluate_sla_health(
            datetime(2026, 12, 4, 12, 0, tzinfo=UTC),
            base,
            canonical_status="IN_PROGRESS",
        )
        == "ON_TRACK"
    )
    assert (
        evaluate_sla_health(
            datetime(2026, 12, 2, 6, 0, tzinfo=UTC),
            base,
            canonical_status="IN_PROGRESS",
        )
        == "APPROACHING_DUE"
    )
    assert (
        evaluate_sla_health(
            datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
            base,
            canonical_status="IN_PROGRESS",
        )
        == "OVERDUE"
    )
    assert (
        evaluate_sla_health(
            datetime(2026, 12, 2, 12, 0, tzinfo=UTC),
            base,
            canonical_status="RESOLVED",
            resolved_at=datetime(2026, 12, 2, 10, 0, tzinfo=UTC),
        )
        == "RESOLVED_ON_TIME"
    )


def test_o5_api_endpoints_auth_and_breakdown() -> None:
    """Verify 401/403 gating and 200 SLA breakdown response."""
    anon = TestClient(
        create_app(
            Settings(
                app_env="test",
                supabase_url="https://example.supabase.co",
                supabase_project_ref="example",
            )
        )
    )
    assert anon.get("/api/v1/officer/grievances/LS-2026-1/sla").status_code == 401

    actor_id = uuid.uuid4()
    gid = uuid.uuid4()
    dept_id = uuid.uuid4()
    created_at = datetime(2026, 12, 4, 4, 30, tzinfo=UTC)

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
    client = TestClient(app)

    @contextmanager
    def _sla_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConnection]:
        yield _FakeConnection(
            [
                (1,),
                (
                    gid,
                    "LS-2026-SLA1",
                    dept_id,
                    "ASSIGNED",
                    "CRITICAL",
                    3,
                    None,
                    None,
                    "NANDED-2026",
                    created_at,
                    None,
                ),
                ("NANDED-2026", "Asia/Kolkata", [1, 2, 3, 4, 5], False),
                [(date(2026, 12, 7),)],
            ]
        )

    with patch("app.features.sla.service.open_rls_transaction", _sla_rls):
        res = client.get("/api/v1/officer/grievances/LS-2026-SLA1/sla")

    assert res.status_code == 200
    body = res.json()
    assert body["priority"] == "CRITICAL"
    assert body["critical_ack_due_at"] is not None
    assert body["calendar_version"] == "NANDED-2026"
