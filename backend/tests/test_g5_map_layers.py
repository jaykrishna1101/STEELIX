"""Backend privacy, availability, and SQL filter tests for LokSuno G5 map layers."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.services.citizen_service import get_citizen_map_layers


def test_map_layers_filters_citizen_non_sensitive_confirmed_and_reports_null_boundaries() -> None:
    """Queries own non-sensitive confirmed GPS pins only and marks NULL boundaries unavailable."""
    citizen_id = uuid.uuid4()
    citizen = AuthenticatedCitizen(user_id=citizen_id, email="citizen@example.org")
    settings = Settings(app_env="test", database_url="postgresql://unused")
    grievance_id = uuid.uuid4()
    now = datetime.now(UTC)

    executed: list[tuple[str, tuple[object, ...] | None]] = []

    class _FakeCursor:
        def __init__(self, rows: list[tuple[object, ...]]) -> None:
            self._rows = rows

        def fetchall(self) -> list[tuple[object, ...]]:
            return self._rows

    fake_conn = MagicMock()

    def _fake_execute(sql: str, params: tuple[object, ...] | None = None) -> _FakeCursor:
        normalized = " ".join(sql.split())
        executed.append((normalized, params))
        if "FROM app.grievances g" in sql:
            return _FakeCursor(
                [
                    (
                        grievance_id,
                        "LS-2026-MAP001",
                        "Pipeline leak near Ward 4",
                        "C003",
                        "Water Supply",
                        "SUBMITTED",
                        19.138312,
                        77.321045,
                        18.5,
                        now,
                    )
                ]
            )
        if "FROM app.jurisdictions" in sql:
            return _FakeCursor([])
        return _FakeCursor([])

    fake_conn.execute.side_effect = _fake_execute
    fake_cm = MagicMock()
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    with patch("app.services.citizen_service.open_rls_transaction", return_value=fake_cm):
        res = get_citizen_map_layers(citizen, settings)

    marker_sql, marker_params = executed[0]
    assert "g.citizen_user_id = %s" in marker_sql
    assert "g.is_sensitive = false" in marker_sql
    assert "g.identity_hiding = false" in marker_sql
    assert "gl.location_source IN (" in marker_sql
    assert "'BROWSER_GPS_CONFIRMED'" in marker_sql
    assert "'GEOCODED_SEARCH_CONFIRMED'" in marker_sql
    assert "'MANUAL_MAP_PIN_CONFIRMED'" in marker_sql
    assert "gl.exact_point IS NOT NULL" in marker_sql
    assert "gl.confirmed_by_citizen_at IS NOT NULL" in marker_sql
    assert marker_params == (citizen_id,)

    assert len(res.my_grievances) == 1
    assert res.my_grievances[0].tracking_ref == "LS-2026-MAP001"
    assert res.my_grievances[0].latitude == 19.138312
    assert res.my_grievances[0].longitude == 77.321045

    assert res.taluka_boundaries == []
    assert res.department_service_areas == []

    meta_by_id = {layer.id: layer for layer in res.layers}
    assert meta_by_id["my_submitted_grievances"].available is True
    assert meta_by_id["my_submitted_grievances"].feature_count == 1
    assert meta_by_id["taluka_boundaries"].available is False
    assert meta_by_id["taluka_boundaries"].unavailable_reason == "NO_VERIFIED_BOUNDARY_GEOMETRY"
    assert meta_by_id["department_service_areas"].available is False
    assert (
        meta_by_id["department_service_areas"].unavailable_reason
        == "NO_VERIFIED_SERVICE_AREA_GEOMETRY"
    )


def test_map_layers_parses_verified_boundary_polygons_when_present() -> None:
    """Verified non-NULL jurisdiction polygons make taluka_boundaries available cleanly."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.org")
    settings = Settings(app_env="test", database_url="postgresql://unused")
    juris_id = uuid.uuid4()
    polygon = {
        "type": "MultiPolygon",
        "coordinates": [[[[77.3, 19.1], [77.4, 19.1], [77.4, 19.2], [77.3, 19.2], [77.3, 19.1]]]],
    }

    class _FakeCursor:
        def __init__(self, rows: list[tuple[object, ...]]) -> None:
            self._rows = rows

        def fetchall(self) -> list[tuple[object, ...]]:
            return self._rows

    fake_conn = MagicMock()

    def _fake_execute(sql: str, _params: tuple[object, ...] | None = None) -> _FakeCursor:
        if "FROM app.jurisdictions" in sql:
            return _FakeCursor([(juris_id, "TALUKA-NANDED", "Nanded", json.dumps(polygon))])
        return _FakeCursor([])

    fake_conn.execute.side_effect = _fake_execute
    fake_cm = MagicMock()
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    with patch("app.services.citizen_service.open_rls_transaction", return_value=fake_cm):
        res = get_citizen_map_layers(citizen, settings)

    assert len(res.taluka_boundaries) == 1
    assert res.taluka_boundaries[0].name == "Nanded"
    assert res.taluka_boundaries[0].geometry["type"] == "MultiPolygon"
    taluka_meta = next(layer for layer in res.layers if layer.id == "taluka_boundaries")
    assert taluka_meta.available is True
    assert taluka_meta.feature_count == 1
    assert taluka_meta.unavailable_reason is None


def test_map_layers_endpoint_returns_authenticated_payload() -> None:
    """GET /api/v1/map/layers returns serialized CitizenMapLayersResponse for signed-in citizen."""
    settings = Settings(
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_project_ref="example",
    )
    app = create_app(settings)
    user_id = uuid.uuid4()
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=user_id,
        email="citizen@example.org",
    )
    client = TestClient(app)

    fake_cm = MagicMock()
    fake_conn = MagicMock()
    fake_cursor = MagicMock()
    fake_cursor.fetchall.return_value = []
    fake_conn.execute.return_value = fake_cursor
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    with patch("app.services.citizen_service.open_rls_transaction", return_value=fake_cm):
        res = client.get("/api/v1/map/layers")

    assert res.status_code == 200
    body = res.json()
    assert body["my_grievances"] == []
    assert body["taluka_boundaries"] == []
    assert body["department_service_areas"] == []
    assert len(body["layers"]) == 6
