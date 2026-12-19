"""Unit and API tests for G8 radius-based citizen grievance search."""

from __future__ import annotations

import math
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.schemas.citizen import ALLOWED_RADIUS_SEARCH_PRESETS
from app.services.citizen_service import search_citizen_grievances_within_radius


class _RecordingCursor:
    def __init__(self, rows: list[tuple]) -> None:
        self._rows = rows

    def fetchall(self) -> list[tuple]:
        return self._rows


class _RecordingConnection:
    def __init__(self, rows: list[tuple]) -> None:
        self.queries: list[tuple[str, tuple]] = []
        self._rows = rows

    def execute(self, sql: str, params: tuple = ()) -> _RecordingCursor:
        self.queries.append((sql, params))
        return _RecordingCursor(self._rows)


def _haversine_metres(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    earth_r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * earth_r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def test_radius_search_uses_postgis_st_dwithin_lon_lat_order_and_privacy_filters() -> None:
    """Verify ST_DWithin GiST-friendly filter, ownership & privacy exclusions, and sorting."""
    citizen = AuthenticatedCitizen(
        user_id=uuid.uuid4(),
        email="citizen@example.org",
    )
    center_lat, center_lng = 19.1383, 77.3210
    now = datetime.now(UTC)

    # Synthetic isolated grievance fixtures owned by the authenticated citizen
    synthetic_fixtures = [
        {
            "id": uuid.UUID("00000000-0000-4000-8000-000000000901"),
            "owner": citizen.user_id,
            "tracking_ref": "LS-2026-R001",
            "title": "Water leak near Vazirabad",
            "category_id": "C001",
            "category_name": "Water Supply",
            "subcategory": "Pipe leakage",
            "status": "SUBMITTED",
            "created_at": now - timedelta(hours=2),
            "lat": 19.1394,
            "lng": 77.3215,  # ~133m
            "is_sensitive": False,
            "identity_hiding": False,
            "source": "BROWSER_GPS_CONFIRMED",
        },
        {
            "id": uuid.UUID("00000000-0000-4000-8000-000000000902"),
            "owner": citizen.user_id,
            "tracking_ref": "LS-2026-R002",
            "title": "Broken culvert cover",
            "category_id": "C002",
            "category_name": "Drainage",
            "subcategory": "Stormwater drain",
            "status": "IN_PROGRESS",
            "created_at": now - timedelta(hours=1),
            "lat": 19.1445,
            "lng": 77.3240,  # ~758m
            "is_sensitive": False,
            "identity_hiding": False,
            "source": "BROWSER_GPS_CONFIRMED",
        },
        {
            "id": uuid.UUID("00000000-0000-4000-8000-000000000903"),
            "owner": citizen.user_id,
            "tracking_ref": "LS-2026-ROUT",
            "title": "Highway lamp out (outside 1km)",
            "category_id": "C003",
            "category_name": "Streetlight",
            "subcategory": "Pole outage",
            "status": "SUBMITTED",
            "created_at": now,
            "lat": 19.1650,
            "lng": 77.3450,  # ~3.9km -> outside 1000m
            "is_sensitive": False,
            "identity_hiding": False,
            "source": "BROWSER_GPS_CONFIRMED",
        },
        {
            "id": uuid.UUID("00000000-0000-4000-8000-000000000904"),
            "owner": uuid.uuid4(),  # Another citizen -> must never be visible
            "tracking_ref": "LS-2026-OTHER",
            "title": "Other citizen complaint",
            "category_id": "C001",
            "category_name": "Water Supply",
            "subcategory": "Pipe leakage",
            "status": "SUBMITTED",
            "created_at": now,
            "lat": 19.1384,
            "lng": 77.3211,
            "is_sensitive": False,
            "identity_hiding": False,
            "source": "BROWSER_GPS_CONFIRMED",
        },
        {
            "id": uuid.UUID("00000000-0000-4000-8000-000000000905"),
            "owner": citizen.user_id,
            "tracking_ref": "LS-2026-SENS",
            "title": "Sensitive grievance",
            "category_id": "C099",
            "category_name": "Protected",
            "subcategory": "Sensitive",
            "status": "SUBMITTED",
            "created_at": now,
            "lat": 19.1383,
            "lng": 77.3210,
            "is_sensitive": True,
            "identity_hiding": True,
            "source": "BROWSER_GPS_CONFIRMED",
        },
        {
            "id": uuid.UUID("00000000-0000-4000-8000-000000000906"),
            "owner": citizen.user_id,
            "tracking_ref": "LS-2026-NULLLOC",
            "title": "Manual fallback without GPS",
            "category_id": "C001",
            "category_name": "Water Supply",
            "subcategory": "No water",
            "status": "SUBMITTED",
            "created_at": now,
            "lat": None,
            "lng": None,
            "is_sensitive": False,
            "identity_hiding": False,
            "source": "LOCALITY_FALLBACK",
        },
    ]

    radius = 1000
    eligible = []
    for item in synthetic_fixtures:
        if (
            item["owner"] == citizen.user_id
            and not item["is_sensitive"]
            and not item["identity_hiding"]
            and item["source"] == "BROWSER_GPS_CONFIRMED"
            and item["lat"] is not None
            and item["lng"] is not None
        ):
            dist = _haversine_metres(center_lat, center_lng, item["lat"], item["lng"])
            if dist <= radius:
                eligible.append((item, dist))
    eligible.sort(
        key=lambda pair: (pair[1], -pair[0]["created_at"].timestamp(), str(pair[0]["id"]))
    )

    fake_rows = [
        (
            item["id"],
            item["tracking_ref"],
            item["title"],
            item["category_id"],
            item["category_name"],
            item["subcategory"],
            item["status"],
            item["created_at"],
            dist,
            item["lat"],
            item["lng"],
            len(eligible),
        )
        for item, dist in eligible
    ]
    fake_conn = _RecordingConnection(fake_rows)

    @contextmanager
    def _fake_rls(user_id, *, settings):  # noqa: ARG001
        yield fake_conn

    with patch("app.services.citizen_service.open_rls_transaction", _fake_rls):
        result = search_citizen_grievances_within_radius(
            citizen,
            Settings(app_env="test"),
            latitude=center_lat,
            longitude=center_lng,
            radius_metres=radius,
            page=1,
            page_size=20,
        )

    assert len(fake_conn.queries) == 1
    sql, params = fake_conn.queries[0]
    assert "ST_DWithin" in sql
    assert "ST_Distance" in sql
    assert "ST_MakePoint" in sql
    assert "gl.exact_point IS NOT NULL" in sql
    assert "gl.confirmed_by_citizen_at IS NOT NULL" in sql
    assert "g.is_sensitive = false" in sql
    assert "g.identity_hiding = false" in sql
    assert "gl.location_source IN (" in sql
    assert "'BROWSER_GPS_CONFIRMED'" in sql
    assert "'GEOCODED_SEARCH_CONFIRMED'" in sql
    assert "'MANUAL_MAP_PIN_CONFIRMED'" in sql
    assert "g.citizen_user_id = %s" in sql
    assert "ORDER BY distance_metres ASC, g.created_at DESC, g.id ASC" in sql

    # Coordinates must preserve PostGIS (longitude, latitude) axis order in ST_MakePoint
    assert params[0] == center_lng
    assert params[1] == center_lat
    assert params[2] == citizen.user_id
    assert params[3] == center_lng
    assert params[4] == center_lat
    assert params[5] == float(radius)

    assert result.total_count == 2
    assert result.radius_metres == 1000
    assert result.has_more is False
    assert [i.tracking_ref for i in result.items] == ["LS-2026-R001", "LS-2026-R002"]
    assert result.items[0].distance_metres < result.items[1].distance_metres
    assert result.items[0].canonical_status == "SUBMITTED"
    assert result.items[0].status_label == "Submitted"


@pytest.mark.parametrize(
    ("lat", "lng", "radius"),
    [
        (91.0, 77.32, 1000),
        (-90.5, 77.32, 1000),
        (19.13, 181.0, 1000),
        (19.13, -181.0, 1000),
        (float("nan"), 77.32, 1000),
        (19.13, float("inf"), 1000),
        (19.13, 77.32, 0),
        (19.13, 77.32, -250),
        (19.13, 77.32, 750),  # Non-preset radius rejected
        (19.13, 77.32, 10000),  # Excessive radius rejected
    ],
)
def test_radius_search_rejects_invalid_coordinates_and_radii(
    lat: float, lng: float, radius: int
) -> None:
    """Invalid WGS84 coordinates, non-finite values, and unsupported radii fail closed (422)."""
    citizen = AuthenticatedCitizen(
        user_id=uuid.uuid4(),
        email="citizen@example.org",
    )
    with pytest.raises(HTTPException) as exc:
        search_citizen_grievances_within_radius(
            citizen,
            Settings(app_env="test"),
            latitude=lat,
            longitude=lng,
            radius_metres=radius,
        )
    assert exc.value.status_code == 422


def test_radius_search_endpoint_all_presets_pagination_and_jwt_authority() -> None:
    """Endpoint enforces JWT authority, supports all 5 radius presets, and paginates cleanly."""
    app = create_app(Settings(app_env="test", supabase_url="https://example.supabase.co"))
    citizen_a = AuthenticatedCitizen(
        user_id=uuid.UUID("00000000-0000-4000-8000-000000000401"),
        email="a@example.org",
    )
    app.dependency_overrides[get_current_citizen] = lambda: citizen_a
    client = TestClient(app)

    observed_calls: list[dict] = []

    def _fake_search(citizen, settings, *, latitude, longitude, radius_metres, page, page_size):  # noqa: ARG001
        observed_calls.append(
            {
                "user_id": citizen.user_id,
                "latitude": latitude,
                "longitude": longitude,
                "radius_metres": radius_metres,
                "page": page,
                "page_size": page_size,
            }
        )
        from app.schemas.citizen import RadiusSearchGrievanceItem, RadiusSearchResponse

        all_items = [
            RadiusSearchGrievanceItem(
                id=uuid.UUID(f"00000000-0000-4000-8000-00000000080{idx}"),
                tracking_ref=f"LS-2026-PG0{idx}",
                title=f"Civic issue {idx}",
                category_id="C001",
                category_name="Water Supply",
                subcategory="Pipe leakage",
                canonical_status="SUBMITTED",
                status_label="Submitted",
                created_at=datetime(2026, 11, 28, 10, idx, tzinfo=UTC),
                distance_metres=float(idx * 100),
                latitude=19.1383 + idx * 0.0005,
                longitude=77.3210,
            )
            for idx in range(1, 4)
        ]
        start = (page - 1) * page_size
        sliced = all_items[start : start + page_size]
        return RadiusSearchResponse(
            center_lat=latitude,
            center_lng=longitude,
            radius_metres=radius_metres,
            total_count=len(all_items),
            page=page,
            page_size=page_size,
            has_more=(start + len(sliced)) < len(all_items),
            items=sliced,
        )

    with patch(
        "app.services.citizen_service.search_citizen_grievances_within_radius",
        _fake_search,
    ):
        for preset in ALLOWED_RADIUS_SEARCH_PRESETS:
            res = client.get(
                f"/api/v1/map/radius-search?latitude=19.1383&longitude=77.321&radius_metres={preset}&citizen_user_id=00000000-0000-4000-8000-000000000999"
            )
            assert res.status_code == 200
            body = res.json()
            assert body["radius_metres"] == preset
            assert body["total_count"] == 3
            assert body["has_more"] is False

        # Pagination check (page 1 & page 2 with page_size=2)
        p1 = client.get(
            "/api/v1/map/radius-search?latitude=19.1383&longitude=77.321&radius_metres=1000&page=1&page_size=2"
        )
        assert p1.status_code == 200
        assert p1.json()["has_more"] is True
        assert [i["tracking_ref"] for i in p1.json()["items"]] == ["LS-2026-PG01", "LS-2026-PG02"]

        p2 = client.get(
            "/api/v1/map/radius-search?latitude=19.1383&longitude=77.321&radius_metres=1000&page=2&page_size=2"
        )
        assert p2.status_code == 200
        assert p2.json()["has_more"] is False
        assert [i["tracking_ref"] for i in p2.json()["items"]] == ["LS-2026-PG03"]

        # Invalid preset rejected cleanly even before service layer if caught
        bad_radius = client.get(
            "/api/v1/map/radius-search?latitude=19.1383&longitude=77.321&radius_metres=9999"
        )
        assert bad_radius.status_code == 422

    # Service always received JWT-authenticated citizen A, never spoofed citizen_user_id param
    assert all(call["user_id"] == citizen_a.user_id for call in observed_calls)
