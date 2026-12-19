"""Tests for G10 Time-based Geographic Views."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.main import create_app

USER_ID = UUID("11111111-1111-4111-8111-111111111111")
DEPT_A = UUID("22222222-2222-4222-8222-222222222222")
DEPT_B = UUID("33333333-3333-4333-8333-333333333333")
JUR_NANDED = UUID("44444444-4444-4444-8444-444444444444")
JUR_KINWAT = UUID("55555555-5555-4555-8555-555555555555")

POLY_GEOJSON = (
    '{"type":"MultiPolygon","coordinates":[[[[77.2,19.1],[77.3,19.1],'
    "[77.3,19.2],[77.2,19.2],[77.2,19.1]]]]}"
)


class FakeCursor:
    def __init__(self, rows=None):
        self._rows = rows if rows is not None else []

    def fetchall(self):
        return self._rows


class FakeConn:
    def __init__(self, handler):
        self._handler = handler
        self.queries: list[str] = []

    def execute(self, sql: str, params=None):
        self.queries.append(sql)
        return self._handler(sql, params)


def _client_with_auth() -> TestClient:
    app = create_app()
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=USER_ID,
        email="supervisor@loksuno.gov.in",
    )
    return TestClient(app)


def test_g10_auth_scope_and_date_validation() -> None:
    app = create_app()
    anon_client = TestClient(app)
    assert (
        anon_client.get(
            "/api/v1/map/temporal-views?date_from=2026-10-01&date_to=2026-11-30"
        ).status_code
        == 401
    )

    client = _client_with_auth()
    # Missing required dates -> 422
    assert client.get("/api/v1/map/temporal-views").status_code == 422
    # Inverted date range -> 422
    assert (
        client.get("/api/v1/map/temporal-views?date_from=2026-11-30&date_to=2026-10-01").status_code
        == 422
    )
    # Daily span > 366 days -> 422
    assert (
        client.get(
            "/api/v1/map/temporal-views?grain=daily&date_from=2025-01-01&date_to=2026-11-30"
        ).status_code
        == 422
    )

    # Non-staff user -> 403
    @contextmanager
    def _no_staff(_uid, settings=None):
        yield FakeConn(lambda _sql, _p: FakeCursor(rows=[]))

    with patch("app.services.temporal_geo_service.open_rls_transaction", _no_staff):
        resp_403 = client.get("/api/v1/map/temporal-views?date_from=2026-10-01&date_to=2026-11-30")
    assert resp_403.status_code == 403

    # Supervisor scoped to DEPT_A requesting DEPT_B -> 403
    @contextmanager
    def _dept_a_supervisor(_uid, settings=None):
        yield FakeConn(
            lambda sql, _p: (
                FakeCursor(rows=[("supervisor", DEPT_A, None)])
                if "FROM app.staff_assignments" in sql
                else FakeCursor(rows=[])
            )
        )

    with patch("app.services.temporal_geo_service.open_rls_transaction", _dept_a_supervisor):
        resp_cross = client.get(
            f"/api/v1/map/temporal-views?date_from=2026-10-01&date_to=2026-11-30&department_id={DEPT_B}"
        )
    assert resp_cross.status_code == 403


def test_g10_temporal_aggregation_suppression_boundaries_and_comparison() -> None:
    fake_conn = FakeConn(
        lambda sql, _p: (
            FakeCursor(rows=[("supervisor", DEPT_A, None)])
            if "FROM app.staff_assignments" in sql
            else FakeCursor(
                rows=[
                    # Oct 2026: Nanded (12, has polygon) and Kinwat (3 -> suppressed, NULL boundary)
                    (
                        date(2026, 10, 1),
                        JUR_NANDED,
                        "MH-NANDED-01",
                        "Nanded",
                        "TALUKA",
                        12,
                        POLY_GEOJSON,
                    ),
                    (
                        date(2026, 10, 1),
                        JUR_KINWAT,
                        "MH-KINWAT-02",
                        "Kinwat",
                        "TALUKA",
                        3,
                        None,
                    ),
                    # Nov 2026: Nanded (18, has polygon)
                    (
                        date(2026, 11, 1),
                        JUR_NANDED,
                        "MH-NANDED-01",
                        "Nanded",
                        "TALUKA",
                        18,
                        POLY_GEOJSON,
                    ),
                ]
            )
        )
    )

    @contextmanager
    def _fake_rls(_uid, settings=None):
        yield fake_conn

    client = _client_with_auth()
    with patch("app.services.temporal_geo_service.open_rls_transaction", _fake_rls):
        resp = client.get(
            "/api/v1/map/temporal-views?grain=monthly&data_source=LIVE_OPERATIONAL"
            "&date_from=2026-10-01&date_to=2026-11-30"
            "&active_period=2026-11-01&compare_period=2026-10-01"
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["source_provenance"]["timezone"] == "Asia/Kolkata"
    assert body["source_provenance"]["is_synthetic"] is False
    assert len(body["periods"]) == 2
    assert body["comparison_summary"]["active_total"] == 18
    assert body["comparison_summary"]["compare_total"] == 15
    assert body["comparison_summary"]["delta"] == 3

    # Verify Kinwat (< 5) is suppressed and marked missing boundary without fake geometry
    kinwat = next(
        a for a in body["jurisdiction_aggregates"] if a["jurisdiction_id"] == str(JUR_KINWAT)
    )
    assert kinwat["suppressed"] is True
    assert kinwat["count"] is None
    assert kinwat["boundary_available"] is False
    assert kinwat["geometry"] is None
    assert len(body["missing_boundary_jurisdictions"]) == 1
    assert body["missing_boundary_jurisdictions"][0]["jurisdiction_code"] == "MH-KINWAT-02"

    # Verify Asia/Kolkata timezone, sensitive exclusion, and no raw GPS location leakage
    joined_sql = "\n".join(fake_conn.queries).lower()
    assert "asia/kolkata" in joined_sql
    assert "is_sensitive = false" in joined_sql
    assert "identity_hiding = false" in joined_sql
    assert "grievance_locations" not in joined_sql


def test_g10_synthetic_demo_separation_and_daily_weekly_grains() -> None:
    for grain, expected_trunc in [("daily", "day"), ("weekly", "week")]:
        fake_conn = FakeConn(
            lambda sql, _p: (
                FakeCursor(rows=[("admin", DEPT_A, None)])
                if "FROM app.staff_assignments" in sql
                else FakeCursor(
                    rows=[
                        (
                            date(2026, 11, 2),
                            JUR_NANDED,
                            "MH-NANDED-01",
                            "Nanded",
                            "TALUKA",
                            9,
                            POLY_GEOJSON,
                        )
                    ]
                )
            )
        )

        @contextmanager
        def _fake_rls(_uid, settings=None, _conn=fake_conn):
            yield _conn

        client = _client_with_auth()
        with patch("app.services.temporal_geo_service.open_rls_transaction", _fake_rls):
            resp = client.get(
                f"/api/v1/map/temporal-views?grain={grain}&data_source=SYNTHETIC_DEMO"
                "&date_from=2026-11-01&date_to=2026-11-30"
            )

        assert resp.status_code == 200
        body = resp.json()
        assert body["source_provenance"]["data_source"] == "SYNTHETIC_DEMO"
        assert body["source_provenance"]["is_synthetic"] is True
        joined_sql = "\n".join(fake_conn.queries).lower()
        assert "app.historical_grievances" in joined_sql
        assert "data_origin = 'synthetic_demo'" in joined_sql
        assert f"date_trunc('{expected_trunc}'" in joined_sql
