"""Backend validation and PostGIS persistence tests for LokSuno G1 GPS location support."""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.schemas.citizen import CreateGrievanceRequest, GrievanceLocationInput
from app.services.citizen_service import create_manual_grievance, get_citizen_grievance_detail


def test_location_input_validation_and_truncation() -> None:
    """Reject invalid ranges/NaN/unconfirmed consent and truncate to 6 decimal places."""
    valid = GrievanceLocationInput(
        latitude=19.13831234,
        longitude=77.32109876,
        accuracy_metres=18.456,
        location_source="BROWSER_GPS_CONFIRMED",
        consent_granted=True,
        confirmed_by_citizen=True,
    )
    assert valid.latitude == 19.138312
    assert valid.longitude == 77.321099
    assert valid.accuracy_metres == 18.46

    with pytest.raises(ValidationError):
        GrievanceLocationInput(
            latitude=91.0,
            longitude=77.3,
            consent_granted=True,
            confirmed_by_citizen=True,
        )

    with pytest.raises(ValidationError):
        GrievanceLocationInput(
            latitude=19.1,
            longitude=181.0,
            consent_granted=True,
            confirmed_by_citizen=True,
        )

    with pytest.raises(ValidationError):
        GrievanceLocationInput(
            latitude=math.nan,
            longitude=77.3,
            consent_granted=True,
            confirmed_by_citizen=True,
        )

    with pytest.raises(ValidationError):
        GrievanceLocationInput(
            latitude=19.1,
            longitude=77.3,
            accuracy_metres=-1.0,
            consent_granted=True,
            confirmed_by_citizen=True,
        )

    with pytest.raises(ValidationError):
        GrievanceLocationInput(
            latitude=19.1,
            longitude=77.3,
            consent_granted=False,
            confirmed_by_citizen=True,
        )

    with pytest.raises(ValidationError):
        GrievanceLocationInput(
            latitude=19.1,
            longitude=77.3,
            consent_granted=True,
            confirmed_by_citizen=False,
        )

    with pytest.raises(ValidationError):
        GrievanceLocationInput(
            latitude=19.1,
            longitude=77.3,
            location_source="MANUAL_MAP_PIN",  # type: ignore[arg-type]
            consent_granted=True,
            confirmed_by_citizen=True,
        )


def test_create_grievance_endpoint_rejects_unconfirmed_or_forged_location_payloads() -> None:
    """HTTP API returns 422 if location consent/confirmation or forged extras are supplied."""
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

    base = {
        "title": "Streetlight not working near Ward 4",
        "category_id": "C001",
        "subcategory": "Streetlight outage",
        "description": "Streetlight pole #14 has been unlit for five consecutive evenings.",
        "jurisdiction_id": str(uuid.uuid4()),
        "locality": "Shivaji Nagar",
    }

    bad_consent = {
        **base,
        "location": {
            "latitude": 19.1383,
            "longitude": 77.321,
            "location_source": "BROWSER_GPS_CONFIRMED",
            "consent_granted": False,
            "confirmed_by_citizen": True,
        },
    }
    assert client.post("/api/v1/grievances", json=bad_consent).status_code == 422

    forged_server_ts = {
        **base,
        "location": {
            "latitude": 19.1383,
            "longitude": 77.321,
            "location_source": "BROWSER_GPS_CONFIRMED",
            "consent_granted": True,
            "confirmed_by_citizen": True,
            "consent_granted_at": "2020-01-01T00:00:00Z",
        },
    }
    assert client.post("/api/v1/grievances", json=forged_server_ts).status_code == 422


def test_create_grievance_persists_postgis_lon_lat_order_and_server_timestamps() -> None:
    """Service inserts PostGIS Point(lon, lat) in EPSG:4326 and clamps captured_at."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.org")
    settings = Settings(app_env="test", database_url="postgresql://unused")
    dept_id = uuid.uuid4()
    juris_id = uuid.uuid4()
    grievance_id = uuid.uuid4()
    hist_id = uuid.uuid4()
    now = datetime.now(UTC)

    executed: list[tuple[str, tuple[object, ...] | None]] = []

    class _FakeCursor:
        def __init__(self, row: tuple[object, ...] | None) -> None:
            self._row = row

        def fetchone(self) -> tuple[object, ...] | None:
            return self._row

    fake_conn = MagicMock()

    def _fake_execute(sql: str, params: tuple[object, ...] | None = None) -> _FakeCursor:
        executed.append((" ".join(sql.split()), params))
        if "FROM app.user_profiles" in sql:
            return _FakeCursor(("Aarav Deshmukh", "en"))
        if "FROM app.category_master" in sql:
            return _FakeCursor(
                (
                    "C003",
                    "Water Supply",
                    "Pipeline leakage",
                    dept_id,
                    "Water Department",
                    False,
                    3,
                    False,
                    False,
                    "HIGH",
                    True,
                )
            )
        if "FROM app.jurisdictions" in sql:
            return _FakeCursor((juris_id, "Nanded"))
        if "INSERT INTO app.grievances" in sql:
            return _FakeCursor((grievance_id, "LS-2026-LOC12345", now, now))
        if "INSERT INTO app.grievance_status_history" in sql:
            return _FakeCursor((hist_id, now))
        return _FakeCursor(None)

    fake_conn.execute.side_effect = _fake_execute
    fake_cm = MagicMock()
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    future_captured = now + timedelta(days=2)
    payload = CreateGrievanceRequest(
        title="Broken water valve at crossroad",
        category_id="C003",
        subcategory="Pipeline leakage",
        description="Main water supply pipe leaking continuously near junction.",
        jurisdiction_id=juris_id,
        locality="Shivaji Nagar",
        location=GrievanceLocationInput(
            latitude=19.138312,
            longitude=77.321045,
            accuracy_metres=24.5,
            location_source="BROWSER_GPS_CONFIRMED",
            consent_granted=True,
            confirmed_by_citizen=True,
            captured_at=future_captured,
        ),
    )

    with patch("app.services.citizen_service.open_rls_transaction", return_value=fake_cm):
        res = create_manual_grievance(citizen, payload, settings)

    loc_calls = [entry for entry in executed if "INSERT INTO app.grievance_locations" in entry[0]]
    assert len(loc_calls) == 1
    loc_sql, loc_params = loc_calls[0]
    assert "extensions.ST_SetSRID(" in loc_sql
    assert "extensions.ST_MakePoint(%s, %s), 4326" in loc_sql
    assert loc_params is not None
    # Verify exact (longitude, latitude) parameter order for PostGIS ST_MakePoint(lon, lat)
    assert loc_params[0] == grievance_id
    assert loc_params[1] == 77.321045
    assert loc_params[2] == 19.138312
    assert loc_params[3] == "BROWSER_GPS_CONFIRMED"
    assert loc_params[4] == 24.5
    consent_ts = loc_params[5]
    captured_ts = loc_params[6]
    confirm_ts = loc_params[7]
    assert isinstance(consent_ts, datetime)
    assert isinstance(captured_ts, datetime)
    assert isinstance(confirm_ts, datetime)
    assert captured_ts <= consent_ts

    assert res.location is not None
    assert res.location.location_source == "BROWSER_GPS_CONFIRMED"
    assert res.location.latitude == 19.138312
    assert res.location.longitude == 77.321045
    assert res.location.accuracy_metres == 24.5


@pytest.mark.parametrize(
    "source_kind",
    ["GEOCODED_SEARCH_CONFIRMED", "MANUAL_MAP_PIN_CONFIRMED"],
)
def test_create_grievance_persists_non_gps_confirmed_provenance_without_gps_consent(
    source_kind: Literal["GEOCODED_SEARCH_CONFIRMED", "MANUAL_MAP_PIN_CONFIRMED"],
) -> None:
    """Geocoded search and manual map pin coordinates persist accurately without GPS consent."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.org")
    settings = Settings(app_env="test", database_url="postgresql://unused")
    dept_id = uuid.uuid4()
    juris_id = uuid.uuid4()
    grievance_id = uuid.uuid4()
    hist_id = uuid.uuid4()
    now = datetime.now(UTC)

    executed: list[tuple[str, tuple[object, ...] | None]] = []

    class _FakeCursor:
        def __init__(self, row: tuple[object, ...] | None) -> None:
            self._row = row

        def fetchone(self) -> tuple[object, ...] | None:
            return self._row

    fake_conn = MagicMock()

    def _fake_execute(sql: str, params: tuple[object, ...] | None = None) -> _FakeCursor:
        executed.append((sql, params))
        if "FROM app.user_profiles" in sql:
            return _FakeCursor(("Citizen One", "en"))
        if "FROM app.category_master" in sql:
            return _FakeCursor(
                (
                    "C003",
                    "Water Supply",
                    "Pipeline leakage",
                    dept_id,
                    "Water Supply Dept",
                    False,
                    5,
                    False,
                    False,
                    "NORMAL",
                    True,
                )
            )
        if "FROM app.jurisdictions" in sql:
            return _FakeCursor((juris_id, "Nanded"))
        if "INSERT INTO app.grievances" in sql:
            return _FakeCursor((grievance_id, "LS-2026-PIN01", now, now))
        if "INSERT INTO app.grievance_status_history" in sql:
            return _FakeCursor((hist_id, now))
        return _FakeCursor(None)

    fake_conn.execute.side_effect = _fake_execute
    fake_cm = MagicMock()
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    payload = CreateGrievanceRequest(
        title="Broken water valve at crossroad",
        category_id="C003",
        subcategory="Pipeline leakage",
        description="Main water supply pipe leaking continuously near junction.",
        jurisdiction_id=juris_id,
        locality="Shivaji Nagar",
        location=GrievanceLocationInput(
            latitude=19.138312,
            longitude=77.321045,
            location_source=source_kind,
            consent_granted=False,
            confirmed_by_citizen=True,
        ),
    )

    with patch("app.services.citizen_service.open_rls_transaction", return_value=fake_cm):
        res = create_manual_grievance(citizen, payload, settings)

    loc_calls = [entry for entry in executed if "INSERT INTO app.grievance_locations" in entry[0]]
    assert len(loc_calls) == 1
    _, loc_params = loc_calls[0]
    assert loc_params is not None
    assert loc_params[3] == source_kind
    assert loc_params[5] is None  # consent_granted_at stays NULL when device GPS not used
    assert res.location is not None
    assert res.location.location_source == source_kind
    assert res.location.latitude == 19.138312
    assert res.location.longitude == 77.321045


def test_create_grievance_without_location_uses_locality_fallback() -> None:
    """Manual-only grievance submission stores exact_point=NULL and LOCALITY_FALLBACK."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.org")
    settings = Settings(app_env="test", database_url="postgresql://unused")
    dept_id = uuid.uuid4()
    juris_id = uuid.uuid4()
    grievance_id = uuid.uuid4()
    hist_id = uuid.uuid4()
    now = datetime.now(UTC)

    executed: list[tuple[str, tuple[object, ...] | None]] = []

    class _FakeCursor:
        def __init__(self, row: tuple[object, ...] | None) -> None:
            self._row = row

        def fetchone(self) -> tuple[object, ...] | None:
            return self._row

    fake_conn = MagicMock()

    def _fake_execute(sql: str, params: tuple[object, ...] | None = None) -> _FakeCursor:
        executed.append((" ".join(sql.split()), params))
        if "FROM app.user_profiles" in sql:
            return _FakeCursor(("Aarav Deshmukh", "en"))
        if "FROM app.category_master" in sql:
            return _FakeCursor(
                (
                    "C017",
                    "Women Safety",
                    "Safety support",
                    dept_id,
                    "Women Cell",
                    True,
                    1,
                    True,
                    True,
                    "CRITICAL",
                    False,
                )
            )
        if "FROM app.jurisdictions" in sql:
            return _FakeCursor((juris_id, "Nanded"))
        if "INSERT INTO app.grievances" in sql:
            return _FakeCursor((grievance_id, "LS-2026-MAN99999", now, now))
        if "INSERT INTO app.grievance_status_history" in sql:
            return _FakeCursor((hist_id, now))
        return _FakeCursor(None)

    fake_conn.execute.side_effect = _fake_execute
    fake_cm = MagicMock()
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    payload = CreateGrievanceRequest(
        title="Need support near market area",
        category_id="C017",
        subcategory="Safety support",
        description="Requesting confidential assistance from Women Support Cell.",
        jurisdiction_id=juris_id,
        locality="Taroda",
        location=None,
    )

    with patch("app.services.citizen_service.open_rls_transaction", return_value=fake_cm):
        res = create_manual_grievance(citizen, payload, settings)

    loc_calls = [entry for entry in executed if "INSERT INTO app.grievance_locations" in entry[0]]
    assert len(loc_calls) == 1
    loc_sql, _ = loc_calls[0]
    assert "VALUES (%s, NULL, 'LOCALITY_FALLBACK')" in loc_sql
    assert res.location is not None
    assert res.location.location_source == "LOCALITY_FALLBACK"
    assert res.location.latitude is None
    assert res.location.longitude is None
    assert res.is_sensitive is True


def test_get_grievance_detail_extracts_st_y_lat_and_st_x_lon_cleanly() -> None:
    """Owner detail query extracts ST_Y as latitude and ST_X as longitude without swapping."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.org")
    settings = Settings(app_env="test", database_url="postgresql://unused")
    grievance_id = uuid.uuid4()
    hist_id = uuid.uuid4()
    now = datetime.now(UTC)

    class _FakeCursor:
        def __init__(self, rows: list[tuple[object, ...]]) -> None:
            self._rows = rows

        def fetchone(self) -> tuple[object, ...] | None:
            return self._rows[0] if self._rows else None

        def fetchall(self) -> list[tuple[object, ...]]:
            return self._rows

    fake_conn = MagicMock()

    def _fake_execute(sql: str, _params: tuple[object, ...] | None = None) -> _FakeCursor:
        if "FROM app.grievances g" in sql:
            return _FakeCursor(
                [
                    (
                        grievance_id,
                        "LS-2026-DET0001",
                        "Pipeline leak",
                        "Long pipeline leak complaint description here.",
                        "C003",
                        "Water Supply",
                        "Pipeline leakage",
                        "Water Department",
                        "Nanded",
                        "Shivaji Nagar",
                        "SUBMITTED",
                        "HIGH",
                        False,
                        False,
                        3,
                        now,
                        now,
                        now,
                    )
                ]
            )
        if "FROM app.grievance_status_history" in sql:
            return _FakeCursor(
                [(hist_id, None, "SUBMITTED", "citizen", "CITIZEN_SUBMITTED", "Saved", now)]
            )
        if "FROM app.grievance_locations" in sql:
            return _FakeCursor([("BROWSER_GPS_CONFIRMED", 19.138312, 77.321045, 16.2, now, now)])
        return _FakeCursor([])

    fake_conn.execute.side_effect = _fake_execute
    fake_cm = MagicMock()
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    with patch("app.services.citizen_service.open_rls_transaction", return_value=fake_cm):
        detail = get_citizen_grievance_detail(citizen, "LS-2026-DET0001", settings)

    assert detail.location is not None
    assert detail.location.latitude == 19.138312
    assert detail.location.longitude == 77.321045
    assert detail.location.accuracy_metres == 16.2
