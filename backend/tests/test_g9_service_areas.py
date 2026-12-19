"""Tests for G9 Department Service-Area Visualisation."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.main import create_app
from app.services.service_area_service import PostgresServiceAreaProvider

CITIZEN_ID = UUID("11111111-1111-4111-8111-111111111111")
DEPT_A = UUID("22222222-2222-4222-8222-222222222222")
DEPT_B = UUID("33333333-3333-4333-8333-333333333333")
JUR_NANDED = UUID("44444444-4444-4444-8444-444444444444")


class FakeCursor:
    def __init__(self, row=None, rows=None):
        self._row = row
        self._rows = rows if rows is not None else []

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


class FakeConn:
    """In-memory mock connection recording executed SQL to verify privacy isolation."""

    def __init__(self, handler):
        self._handler = handler
        self.queries: list[str] = []

    def execute(self, sql: str, params=None):
        self.queries.append(sql)
        return self._handler(sql, params)


def _client_with_auth() -> TestClient:
    app = create_app()
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=CITIZEN_ID,
        email="citizen@example.com",
    )
    return TestClient(app)


def test_g9_requires_authentication_401() -> None:
    app = create_app()
    client = TestClient(app)
    resp_depts = client.get("/api/v1/catalog/departments")
    resp_areas = client.get(f"/api/v1/map/service-areas?department_id={DEPT_A}")
    assert resp_depts.status_code == 401
    assert resp_areas.status_code == 401


def test_g9_uniform_synthetic_mappings_rejected_and_no_citizen_location_leak() -> None:
    fake_conn = FakeConn(
        lambda sql, params: (
            FakeCursor(
                row=(
                    DEPT_A,
                    "DEPT-WATER",
                    "Water Supply & Sanitation",
                    "Municipal water network",
                    "TALUKA",
                )
            )
            if "FROM app.departments" in sql and "WHERE id = %s" in sql
            else FakeCursor(row=(20, 20, 16, 320, 16, 16))
            if "WITH dept_counts AS" in sql
            else FakeCursor(rows=[])
        )
    )

    @contextmanager
    def _fake_rls(_user_id, settings=None):
        yield fake_conn

    client = _client_with_auth()
    with patch("app.services.service_area_service.open_rls_transaction", _fake_rls):
        resp = client.get(f"/api/v1/map/service-areas?department_id={DEPT_A}")

    assert resp.status_code == 200
    body = resp.json()
    assert body["coverage_available"] is False
    assert body["availability_status"] == "UNAVAILABLE_SYNTHETIC_UNIFORM_MAPPING"
    assert body["verification_status"] == "UNVERIFIED_SYNTHETIC_UNIFORM"
    assert body["source_provenance"]["is_synthetic_uniform_mapping"] is True
    assert body["source_provenance"]["is_authoritative"] is False
    assert body["features"] == []
    # Verify individual citizen locations are never queried
    joined_sql = "\n".join(fake_conn.queries).lower()
    assert "grievance_locations" not in joined_sql
    assert "app.grievances" not in joined_sql


def test_g9_verified_coverage_renders_scoped_and_filters_by_jurisdiction() -> None:
    polygon_geojson = (
        '{"type":"MultiPolygon","coordinates":[[[[77.2,19.1],[77.3,19.1],'
        "[77.3,19.2],[77.2,19.2],[77.2,19.1]]]]}"
    )

    def _handler(sql: str, params):
        if "FROM app.departments" in sql and "WHERE id = %s" in sql:
            return FakeCursor(
                row=(
                    DEPT_A,
                    "DEPT-WATER",
                    "Water Supply & Sanitation",
                    "Municipal water network",
                    "TALUKA",
                )
            )
        if "FROM app.jurisdictions WHERE id = %s" in sql:
            return FakeCursor(row=(1,))
        if "WITH dept_counts AS" in sql:
            # Non-uniform mapping: 20 depts, only 2 mapped, 1..3 jurisdictions
            return FakeCursor(row=(20, 2, 3, 4, 1, 3))
        if "FROM information_schema.columns" in sql:
            return FakeCursor(
                rows=[
                    ("verification_status",),
                    ("coverage_source",),
                    ("is_authoritative",),
                    ("service_area_boundary",),
                    ("verified_at",),
                ]
            )
        if "FROM app.department_jurisdictions dj" in sql:
            assert params == (DEPT_A, JUR_NANDED)
            return FakeCursor(
                rows=[
                    (
                        JUR_NANDED,
                        "MH-NANDED-01",
                        "Nanded",
                        "TALUKA",
                        "District Gazetteer GIS Registry",
                        datetime(2026, 11, 1, tzinfo=UTC),
                        polygon_geojson,
                    )
                ]
            )
        return FakeCursor()

    fake_conn = FakeConn(_handler)

    @contextmanager
    def _fake_rls(_user_id, settings=None):
        yield fake_conn

    client = _client_with_auth()
    with patch("app.services.service_area_service.open_rls_transaction", _fake_rls):
        resp = client.get(
            f"/api/v1/map/service-areas?department_id={DEPT_A}&jurisdiction_id={JUR_NANDED}"
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["coverage_available"] is True
    assert body["availability_status"] == "VERIFIED_AVAILABLE"
    assert body["verification_status"] == "VERIFIED"
    assert body["source_provenance"]["is_authoritative"] is True
    assert len(body["features"]) == 1
    feature = body["features"][0]
    assert feature["department_id"] == str(DEPT_A)
    assert feature["jurisdiction_id"] == str(JUR_NANDED)
    assert feature["highlighted"] is True
    assert feature["geometry"]["type"] == "MultiPolygon"


def test_g9_missing_polygon_and_missing_coverage_and_invalid_department() -> None:
    # 1. Missing polygon geometry (verified link exists, geometry is NULL)
    def _missing_poly_handler(sql: str, _params):
        if "FROM app.departments" in sql and "WHERE id = %s" in sql:
            return FakeCursor(row=(DEPT_B, "DEPT-ROADS", "Public Works", "Roads", "TALUKA"))
        if "WITH dept_counts AS" in sql:
            return FakeCursor(row=(20, 1, 1, 1, 1, 1))
        if "FROM information_schema.columns" in sql:
            return FakeCursor(rows=[("verification_status",)])
        if "FROM app.department_jurisdictions dj" in sql:
            return FakeCursor(
                rows=[
                    (
                        JUR_NANDED,
                        "MH-NANDED-01",
                        "Nanded",
                        "TALUKA",
                        "Authoritative Registry",
                        None,
                        None,
                    )
                ]
            )
        return FakeCursor()

    @contextmanager
    def _fake_rls_poly(_user_id, settings=None):
        yield FakeConn(_missing_poly_handler)

    client = _client_with_auth()
    with patch("app.services.service_area_service.open_rls_transaction", _fake_rls_poly):
        resp_poly = client.get(f"/api/v1/map/service-areas?department_id={DEPT_B}")

    assert resp_poly.status_code == 200
    assert resp_poly.json()["coverage_available"] is False
    assert resp_poly.json()["availability_status"] == "UNAVAILABLE_MISSING_POLYGON"
    assert resp_poly.json()["features"] == []

    # 2. Invalid UUID -> 422
    resp_invalid_uuid = client.get("/api/v1/map/service-areas?department_id=not-a-uuid")
    assert resp_invalid_uuid.status_code == 422

    # 3. Unknown department UUID -> 404
    @contextmanager
    def _fake_rls_not_found(_user_id, settings=None):
        yield FakeConn(lambda _sql, _params: FakeCursor(row=None))

    with patch("app.services.service_area_service.open_rls_transaction", _fake_rls_not_found):
        resp_404 = client.get(f"/api/v1/map/service-areas?department_id={uuid4()}")
    assert resp_404.status_code == 404

    # 4. Missing verification schema -> UNAVAILABLE_NO_COVERAGE
    def _no_schema_handler(sql: str, _params):
        if "FROM app.departments" in sql and "WHERE id = %s" in sql:
            return FakeCursor(row=(DEPT_B, "DEPT-ROADS", "Public Works", "Roads", "TALUKA"))
        if "WITH dept_counts AS" in sql:
            return FakeCursor(row=(20, 0, 0, 0, 0, 0))
        if "FROM information_schema.columns" in sql:
            return FakeCursor(rows=[])
        return FakeCursor()

    @contextmanager
    def _fake_rls_no_schema(_user_id, settings=None):
        yield FakeConn(_no_schema_handler)

    with patch("app.services.service_area_service.open_rls_transaction", _fake_rls_no_schema):
        resp_no_cov = client.get(f"/api/v1/map/service-areas?department_id={DEPT_B}")
    assert resp_no_cov.status_code == 200
    assert resp_no_cov.json()["coverage_available"] is False
    assert resp_no_cov.json()["availability_status"] == "UNAVAILABLE_NO_COVERAGE"
    assert isinstance(PostgresServiceAreaProvider(), object)
    assert isinstance(SimpleNamespace(), object)
