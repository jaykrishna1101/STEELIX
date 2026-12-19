"""Tests for P8 Data Retention, Archival Schedules, and Legal Holds."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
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


def test_p8_unauthenticated_request_rejected_401() -> None:
    client = _make_client()
    res = client.get("/api/v1/retention/policies")
    assert res.status_code == 401


def test_p8_list_retention_policies_returns_statutory_schedules() -> None:
    user_id = uuid.uuid4()
    client = _make_client(user_id)

    class _FakeCursor:
        def __init__(self) -> None:
            self._last_sql = ""

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._last_sql = sql

        def fetchone(self) -> tuple[object, ...] | None:
            if "FROM app.platform_admins" in self._last_sql:
                return (True,)
            return (2,)  # 2 active holds

        def fetchall(self) -> list[tuple[object, ...]]:
            return []

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.retention_policies.service.open_rls_transaction", _fake_rls):
        res = client.get("/api/v1/retention/policies")

    assert res.status_code == 200
    data = res.json()
    assert len(data["policies"]) == 4
    categories = [p["data_category"] for p in data["policies"]]
    assert "EVIDENCE_ATTACHMENTS" in categories
    assert "CITIZEN_PII_PRIVATE_DETAILS" in categories
    assert "AUDIT_LOGS" in categories
    assert data["active_holds_count"] == 2


def test_p8_simulate_retention_run_returns_metrics() -> None:
    user_id = uuid.uuid4()
    client = _make_client(user_id)

    class _FakeCursor:
        def __init__(self) -> None:
            self._responses = [(100,), (15,), (3,)]
            self._last_sql = ""

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._last_sql = sql

        def fetchone(self) -> tuple[object, ...] | None:
            if "FROM app.platform_admins" in self._last_sql:
                return (True,)
            if self._responses:
                return self._responses.pop(0)
            return (0,)

        def fetchall(self) -> list[tuple[object, ...]]:
            return []

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.retention_policies.service.open_rls_transaction", _fake_rls):
        res = client.post(
            "/api/v1/retention/simulate",
            json={"data_category": "EVIDENCE_ATTACHMENTS"},
        )

    assert res.status_code == 200
    data = res.json()
    assert data["data_category"] == "EVIDENCE_ATTACHMENTS"
    assert data["items_evaluated"] == 100
    assert data["items_eligible_for_archival"] == 15
    assert data["items_protected_by_hold"] == 3


def test_p8_execute_retention_run() -> None:
    user_id = uuid.uuid4()
    client = _make_client(user_id)

    class _FakeCursor:
        def __init__(self) -> None:
            self.rowcount = 12
            self._last_sql = ""

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._last_sql = sql

        def fetchone(self) -> tuple[object, ...] | None:
            if "FROM app.platform_admins" in self._last_sql:
                return (True,)
            return (2,)  # 2 held

        def fetchall(self) -> list[tuple[object, ...]]:
            return []

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.retention_policies.service.open_rls_transaction", _fake_rls):
        res = client.post(
            "/api/v1/retention/execute",
            json={"data_category": "EVIDENCE_ATTACHMENTS"},
        )

    assert res.status_code == 200
    data = res.json()
    assert data["data_category"] == "EVIDENCE_ATTACHMENTS"
    assert data["items_archived"] == 12
    assert data["items_held"] == 2


def test_p8_toggle_legal_hold() -> None:
    user_id = uuid.uuid4()
    g_id = uuid.uuid4()
    client = _make_client(user_id)

    class _FakeCursor:
        def __init__(self) -> None:
            self._last_sql = ""

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._last_sql = sql

        def fetchone(self) -> tuple[object, ...] | None:
            if "FROM app.platform_admins" in self._last_sql:
                return (True,)
            return None

        def fetchall(self) -> list[tuple[object, ...]]:
            return []

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.retention_policies.service.open_rls_transaction", _fake_rls):
        res = client.post(
            "/api/v1/retention/legal-hold",
            json={
                "grievance_id": str(g_id),
                "hold_reason": "Pending Lokayukta formal inquiry",
                "is_active": True,
            },
        )

    assert res.status_code == 200
    data = res.json()
    assert data["grievance_id"] == str(g_id)
    assert data["is_active"] is True
