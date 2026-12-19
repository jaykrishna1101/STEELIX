"""Tests for P4 Identity Anonymisation and Safe Public Projections."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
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
            email="auditor@nanded.gov.in",
        )
    return TestClient(app)


def test_p4_unauthenticated_request_rejected_401() -> None:
    client = _make_client()
    res = client.get("/api/v1/privacy/anonymised-grievance/LS-2026-TEST001")
    assert res.status_code == 401


def test_p4_normal_grievance_anonymised_safely() -> None:
    user_id = uuid.uuid4()
    g_id = uuid.uuid4()
    client = _make_client(user_id)
    now = datetime.now(UTC)

    mock_row = (
        g_id,
        "LS-2026-CIVIC001",
        "Pothole repair required on Station Road",
        "IN_PROGRESS",
        "HIGH",
        "Road Maintenance",
        "Station Road",
        "Nanded",
        False,  # is_sensitive
        False,  # identity_hiding
        now,
        now,
    )

    class _FakeCursor:
        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            return None

        def fetchone(self) -> tuple[object, ...] | None:
            return mock_row

        def fetchall(self) -> list[tuple[object, ...]]:
            return [("supervisor", None, None)]

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.identity_anonymisation.service.open_rls_transaction", _fake_rls):
        res = client.get("/api/v1/privacy/anonymised-grievance/LS-2026-CIVIC001?audience=PUBLIC")

    assert res.status_code == 200
    data = res.json()
    assert data["tracking_ref"] == "LS-2026-CIVIC001"
    assert data["title"] == "Pothole repair required on Station Road"
    assert data["is_sensitive"] is False
    assert data["pseudonym_reporter"].startswith("Citizen #")
    assert data["exact_coordinates_withheld"] is True
    assert "exact_gps_coordinates" in data["redacted_fields"]


def test_p4_sensitive_grievance_obfuscates_title_and_identity() -> None:
    user_id = uuid.uuid4()
    g_id = uuid.uuid4()
    client = _make_client(user_id)
    now = datetime.now(UTC)

    mock_row = (
        g_id,
        "LS-2026-SENS099",
        "Confidential Workplace Harassment Complaint",
        "SUBMITTED",
        "CRITICAL",
        "Women and Child Welfare",
        "VIP Road",
        "Nanded",
        True,  # is_sensitive
        True,  # identity_hiding
        now,
        now,
    )

    class _FakeCursor:
        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            return None

        def fetchone(self) -> tuple[object, ...] | None:
            return mock_row

        def fetchall(self) -> list[tuple[object, ...]]:
            return [("supervisor", None, None)]

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.identity_anonymisation.service.open_rls_transaction", _fake_rls):
        res = client.get("/api/v1/privacy/anonymised-grievance/LS-2026-SENS099")

    assert res.status_code == 200
    data = res.json()
    assert data["is_sensitive"] is True
    assert data["pseudonym_reporter"] == "Confidential Complainant"
    assert "[Protected Redaction" in data["title"]


def test_p4_not_found_returns_404() -> None:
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

        def fetchall(self) -> list[tuple[object, ...]]:
            return [("supervisor", None, None)]

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.identity_anonymisation.service.open_rls_transaction", _fake_rls):
        res = client.get("/api/v1/privacy/anonymised-grievance/LS-2026-NONEXIST")
        assert res.status_code == 404
