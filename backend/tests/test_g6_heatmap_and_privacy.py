"""Backend tests for G6 server-aggregated spatial heatmaps & privacy enforcement."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.services.citizen_service import get_citizen_heatmap, get_citizen_map_layers


def test_heatmap_aggregates_via_postgis_snap_to_grid_and_suppresses_low_density() -> None:
    """Server aggregates via ST_SnapToGrid, suppresses below threshold, and blocks shared map."""
    citizen_id = uuid.uuid4()
    citizen = AuthenticatedCitizen(user_id=citizen_id, email="citizen@example.org")
    settings = Settings(
        app_env="test",
        database_url="postgresql://unused",
        heatmap_min_cell_threshold=2,
        heatmap_grid_size_deg=0.005,
    )

    executed: list[tuple[str, tuple[object, ...] | None]] = []

    class _FakeCursor:
        def __init__(self, rows: list[tuple[object, ...]]) -> None:
            self._rows = rows

        def fetchall(self) -> list[tuple[object, ...]]:
            return self._rows

    fake_conn = MagicMock()

    def _fake_execute(sql: str, params: tuple[object, ...] | None = None) -> _FakeCursor:
        executed.append((" ".join(sql.split()), params))
        return _FakeCursor(
            [
                # Cell A: count=4 (kept)
                (19.14, 77.32, 4),
                # Cell B: count=2 (kept)
                (19.15, 77.33, 2),
                # Cell C: count=1 (< threshold 2 -> suppressed)
                (19.16, 77.34, 1),
            ]
        )

    fake_conn.execute.side_effect = _fake_execute
    fake_cm = MagicMock()
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    with patch("app.services.citizen_service.open_rls_transaction", return_value=fake_cm):
        res = get_citizen_heatmap(citizen, settings, category_id="C003", zoom=14)

    sql, params = executed[0]
    assert "extensions.ST_SnapToGrid" in sql
    assert "g.citizen_user_id = %s" in sql
    assert "g.is_sensitive = false" in sql
    assert "g.identity_hiding = false" in sql
    assert "gl.location_source IN (" in sql
    assert "'BROWSER_GPS_CONFIRMED'" in sql
    assert "'GEOCODED_SEARCH_CONFIRMED'" in sql
    assert "'MANUAL_MAP_PIN_CONFIRMED'" in sql
    assert "gl.exact_point IS NOT NULL" in sql
    assert "gl.confirmed_by_citizen_at IS NOT NULL" in sql
    assert "g.category_id = %s" in sql
    assert params == (0.005, 0.005, citizen_id, "C003")

    assert res.available is True
    assert res.scope == "citizen_own"
    assert res.min_cell_threshold == 2
    assert res.total_eligible_records == 7
    assert res.suppressed_records == 1
    assert res.max_cell_count == 4
    assert len(res.cells) == 2
    assert res.cells[0].count == 4
    assert res.cells[0].intensity == 1.0
    assert res.cells[1].count == 2
    assert res.cells[1].intensity == 0.5
    assert res.shared_heatmap_available is False
    assert res.shared_heatmap_unavailable_reason == "CROSS_CITIZEN_AGGREGATION_NOT_AUTHORISED"


def test_heatmap_returns_empty_when_all_cells_suppressed_or_no_records() -> None:
    """Sparse or empty data returns empty cells cleanly without weakening threshold."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.org")
    settings = Settings(
        app_env="test",
        database_url="postgresql://unused",
        heatmap_min_cell_threshold=3,
    )

    fake_cm = MagicMock()
    fake_conn = MagicMock()
    fake_cursor = MagicMock()
    fake_cursor.fetchall.return_value = [(19.14, 77.32, 2)]
    fake_conn.execute.return_value = fake_cursor
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    with patch("app.services.citizen_service.open_rls_transaction", return_value=fake_cm):
        res = get_citizen_heatmap(citizen, settings, zoom=11)

    assert res.grid_size_deg == 0.02
    assert res.total_eligible_records == 2
    assert res.suppressed_records == 2
    assert res.cells == []
    assert res.max_cell_count == 0


def test_map_layers_exposes_g6_clusters_and_keeps_shared_heatmap_unavailable() -> None:
    """G5/G6 layers endpoint marks clusters/own-heatmap available and shared heatmap blocked."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.org")
    settings = Settings(app_env="test", database_url="postgresql://unused")

    fake_cm = MagicMock()
    fake_conn = MagicMock()
    fake_cursor = MagicMock()
    fake_cursor.fetchall.return_value = []
    fake_conn.execute.return_value = fake_cursor
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    with patch("app.services.citizen_service.open_rls_transaction", return_value=fake_cm):
        res = get_citizen_map_layers(citizen, settings)

    by_id = {layer.id: layer for layer in res.layers}
    assert by_id["grievance_clusters"].available is True
    assert by_id["grievance_heatmap"].available is True
    assert by_id["shared_grievance_heatmap"].available is False
    assert (
        by_id["shared_grievance_heatmap"].unavailable_reason
        == "CROSS_CITIZEN_AGGREGATION_NOT_AUTHORISED"
    )


def test_map_heatmap_endpoint_returns_authenticated_json() -> None:
    """GET /api/v1/map/heatmap enforces citizen auth and returns aggregated grid cells."""
    settings = Settings(
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_project_ref="example",
    )
    app = create_app(settings)
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=uuid.uuid4(),
        email="citizen@example.org",
    )
    client = TestClient(app)

    fake_cm = MagicMock()
    fake_conn = MagicMock()
    fake_cursor = MagicMock()
    fake_cursor.fetchall.return_value = [(19.14, 77.32, 3), (19.15, 77.33, 1)]
    fake_conn.execute.return_value = fake_cursor
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    with patch("app.services.citizen_service.open_rls_transaction", return_value=fake_cm):
        res = client.get("/api/v1/map/heatmap?zoom=15")

    assert res.status_code == 200
    body = res.json()
    assert body["available"] is True
    assert body["shared_heatmap_available"] is False
    assert body["suppressed_records"] == 1
    assert len(body["cells"]) == 1
    assert body["cells"][0]["count"] == 3
