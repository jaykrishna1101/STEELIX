"""Unit and API tests for G7 polygon & rectangle geographical area search."""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.schemas.citizen import AreaSearchGrievanceItem, AreaSearchRequest, AreaSearchResponse
from app.services.citizen_service import search_citizen_grievances_within_area


class _FakeResult:
    def __init__(self, rows: list[tuple], single: tuple | None = None) -> None:
        self._rows = rows
        self._single = single

    def fetchone(self) -> tuple | None:
        return self._single

    def fetchall(self) -> list[tuple]:
        return self._rows


class _RecordingAreaConnection:
    def __init__(
        self,
        *,
        valid: bool = True,
        area_sq_km: float = 2.4,
        rows: list[tuple] | None = None,
    ) -> None:
        self.queries: list[tuple[str, tuple]] = []
        self._valid = valid
        self._area_sq_km = area_sq_km
        self._rows = rows or []

    def execute(self, sql: str, params: tuple = ()) -> _FakeResult:
        self.queries.append((sql, params))
        if "ST_IsValid" in sql:
            return _FakeResult([], (self._valid, self._area_sq_km))
        return _FakeResult(self._rows)


def _sample_box_ring() -> list[list[float]]:
    return [
        [77.315, 19.132],
        [77.328, 19.132],
        [77.328, 19.145],
        [77.315, 19.145],
        [77.315, 19.132],
    ]


def test_area_search_uses_postgis_st_covers_and_read_only_semantics() -> None:
    """Verify ST_Covers GeoJSON query, ownership/privacy filtering, and no boundary writes."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.org")
    now = datetime.now(UTC)

    fake_rows = [
        (
            uuid.UUID("00000000-0000-4000-8000-000000000951"),
            "LS-2026-AR01",
            "Streetlight failure inside drawn polygon",
            "C003",
            "Streetlight",
            "Pole outage",
            "SUBMITTED",
            now - timedelta(hours=1),
            19.138,
            77.321,
            2,
        ),
        (
            uuid.UUID("00000000-0000-4000-8000-000000000952"),
            "LS-2026-AR02",
            "Boundary pin along western edge (ST_Covers includes boundary)",
            "C002",
            "Drainage",
            "Blocked drain",
            "IN_PROGRESS",
            now - timedelta(hours=3),
            19.138,
            77.315,
            2,
        ),
    ]
    fake_conn = _RecordingAreaConnection(area_sq_km=1.968, rows=fake_rows)

    @contextmanager
    def _fake_rls(user_id, *, settings):  # noqa: ARG001
        yield fake_conn

    payload = AreaSearchRequest(
        geometry={"type": "Polygon", "coordinates": [_sample_box_ring()]},
        shape_kind="rectangle",
        page=1,
        page_size=20,
    )

    with patch("app.services.citizen_service.open_rls_transaction", _fake_rls):
        result = search_citizen_grievances_within_area(citizen, payload, Settings(app_env="test"))

    assert len(fake_conn.queries) == 2
    geom_sql, geom_params = fake_conn.queries[0]
    search_sql, search_params = fake_conn.queries[1]

    assert "ST_IsValid" in geom_sql
    assert "ST_Area" in geom_sql
    assert "ST_GeomFromGeoJSON" in geom_sql
    assert json.loads(geom_params[0])["type"] == "Polygon"

    # Must never write or alter official jurisdiction boundaries
    assert "UPDATE" not in search_sql.upper()
    assert "INSERT" not in search_sql.upper()
    assert "app.jurisdictions" not in search_sql

    # Spatial predicate + strict privacy & ownership clauses
    assert "ST_Covers" in search_sql
    assert "ST_SetSRID" in search_sql
    assert "gl.exact_point IS NOT NULL" in search_sql
    assert "gl.confirmed_by_citizen_at IS NOT NULL" in search_sql
    assert "g.citizen_user_id = %s" in search_sql
    assert "g.is_sensitive = false" in search_sql
    assert "g.identity_hiding = false" in search_sql
    assert "gl.location_source IN (" in search_sql
    assert "'BROWSER_GPS_CONFIRMED'" in search_sql
    assert "'GEOCODED_SEARCH_CONFIRMED'" in search_sql
    assert "'MANUAL_MAP_PIN_CONFIRMED'" in search_sql
    assert "ORDER BY g.created_at DESC, g.id ASC" in search_sql

    assert search_params[0] == citizen.user_id
    assert json.loads(search_params[1])["coordinates"][0][0] == [77.315, 19.132]

    assert result.shape_kind == "rectangle"
    assert result.vertex_count == 4
    assert result.area_sq_km == 1.968
    assert result.total_count == 2
    assert result.has_more is False
    assert [item.tracking_ref for item in result.items] == ["LS-2026-AR01", "LS-2026-AR02"]


def test_area_search_rejects_invalid_self_intersecting_and_oversized_shapes() -> None:
    """Reject bowtie polygons, zero-area shapes, too many vertices, and oversized boxes."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.org")

    bowtie_ring = [
        [77.31, 19.13],
        [77.33, 19.15],
        [77.33, 19.13],
        [77.31, 19.15],
        [77.31, 19.13],
    ]
    bowtie = AreaSearchRequest(geometry={"type": "Polygon", "coordinates": [bowtie_ring]})
    with pytest.raises(HTTPException) as exc_bowtie:
        search_citizen_grievances_within_area(citizen, bowtie, Settings(app_env="test"))
    assert exc_bowtie.value.status_code == 422

    # Collinear zero-area polygon
    collinear_ring = [
        [77.31, 19.13],
        [77.32, 19.14],
        [77.33, 19.15],
        [77.31, 19.13],
    ]
    collinear = AreaSearchRequest(geometry={"type": "Polygon", "coordinates": [collinear_ring]})
    with pytest.raises(HTTPException) as exc_zero:
        search_citizen_grievances_within_area(citizen, collinear, Settings(app_env="test"))
    assert exc_zero.value.status_code == 422

    # Excessive vertices beyond configured ceiling
    many_pts = [[77.31 + i * 0.0001, 19.13 + (0.001 if i % 2 else 0.0)] for i in range(60)]
    many_ring = many_pts + [many_pts[0]]
    too_many = AreaSearchRequest(geometry={"type": "Polygon", "coordinates": [many_ring]})
    with pytest.raises(HTTPException) as exc_verts:
        search_citizen_grievances_within_area(
            citizen, too_many, Settings(app_env="test", area_search_max_vertices=25)
        )
    assert exc_verts.value.status_code == 422

    # Oversized selection area flagged by PostGIS ST_Area check
    fake_huge_conn = _RecordingAreaConnection(area_sq_km=950.0)

    @contextmanager
    def _fake_rls_huge(user_id, *, settings):  # noqa: ARG001
        yield fake_huge_conn

    normal_box = AreaSearchRequest(
        geometry={"type": "Polygon", "coordinates": [_sample_box_ring()]}
    )
    with patch("app.services.citizen_service.open_rls_transaction", _fake_rls_huge):
        with pytest.raises(HTTPException) as exc_area:
            search_citizen_grievances_within_area(
                citizen,
                normal_box,
                Settings(app_env="test", area_search_max_area_sq_km=250.0),
            )
    assert exc_area.value.status_code == 422


@pytest.mark.parametrize(
    "bad_body",
    [
        {"geometry": {"type": "Point", "coordinates": [77.32, 19.13]}},
        {"geometry": {"type": "Polygon", "coordinates": []}},
        {
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[77.31, 19.13], [77.32, 19.14], [77.31, 19.13]]],
            }
        },
        {
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[77.31, 19.13], [77.32, 19.13], [77.32, 19.14], [77.31, 19.14]]],
            }
        },
        {
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[185.0, 19.13], [77.32, 19.13], [77.32, 19.14], [185.0, 19.13]]],
            }
        },
        {"geometry": {"type": "Polygon", "coordinates": _sample_box_ring()}},
        {
            "geometry": {"type": "Polygon", "coordinates": [_sample_box_ring()]},
            "citizen_user_id": str(uuid.uuid4()),
        },
    ],
)
def test_area_search_schema_rejects_malformed_geojson_and_spoofed_fields(bad_body: dict) -> None:
    """Malformed GeoJSON types, unclosed rings, out-of-range coords, and extra user_id fail fast."""
    with pytest.raises(ValidationError):
        AreaSearchRequest.model_validate(bad_body)


def test_area_search_endpoint_pagination_and_jwt_ownership() -> None:
    """POST /api/v1/map/area-search uses JWT identity and paginates distance-independently."""
    app = create_app(Settings(app_env="test", supabase_url="https://example.supabase.co"))
    citizen_a = AuthenticatedCitizen(
        user_id=uuid.UUID("00000000-0000-4000-8000-000000000401"),
        email="a@example.org",
    )
    app.dependency_overrides[get_current_citizen] = lambda: citizen_a
    client = TestClient(app)

    seen_users: list[uuid.UUID] = []

    def _fake_area_search(citizen, payload, settings):  # noqa: ARG001
        seen_users.append(citizen.user_id)
        all_items = [
            AreaSearchGrievanceItem(
                id=uuid.UUID(f"00000000-0000-4000-8000-00000000070{idx}"),
                tracking_ref=f"LS-2026-PG7{idx}",
                title=f"Area item {idx}",
                category_id="C001",
                category_name="Water Supply",
                subcategory="Pipe leakage",
                canonical_status="SUBMITTED",
                status_label="Submitted",
                created_at=datetime(2026, 11, 28, 12, 10 - idx, tzinfo=UTC),
                latitude=19.138,
                longitude=77.321,
            )
            for idx in range(1, 4)
        ]
        start = (payload.page - 1) * payload.page_size
        sliced = all_items[start : start + payload.page_size]
        return AreaSearchResponse(
            shape_kind=payload.shape_kind,
            vertex_count=4,
            area_sq_km=1.968,
            total_count=len(all_items),
            page=payload.page,
            page_size=payload.page_size,
            has_more=(start + len(sliced)) < len(all_items),
            items=sliced,
        )

    with patch(
        "app.services.citizen_service.search_citizen_grievances_within_area",
        _fake_area_search,
    ):
        res1 = client.post(
            "/api/v1/map/area-search",
            json={
                "geometry": {"type": "Polygon", "coordinates": [_sample_box_ring()]},
                "shape_kind": "polygon",
                "page": 1,
                "page_size": 2,
            },
        )
        assert res1.status_code == 200
        assert res1.json()["has_more"] is True
        assert [i["tracking_ref"] for i in res1.json()["items"]] == [
            "LS-2026-PG71",
            "LS-2026-PG72",
        ]

        res2 = client.post(
            "/api/v1/map/area-search",
            json={
                "geometry": {"type": "Polygon", "coordinates": [_sample_box_ring()]},
                "shape_kind": "polygon",
                "page": 2,
                "page_size": 2,
            },
        )
        assert res2.status_code == 200
        assert res2.json()["has_more"] is False
        assert [i["tracking_ref"] for i in res2.json()["items"]] == ["LS-2026-PG73"]

    assert seen_users == [citizen_a.user_id, citizen_a.user_id]
