"""Security & functional tests for P7 Public Transparency Aggregate API."""

from __future__ import annotations

import uuid
from datetime import date
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.disclosure_contracts import SmallCellSuppressionEngine


class _FakeCursor:
    def __init__(self, one=None, all_rows=None) -> None:
        self._one = one
        self._all = all_rows or []

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._all


def test_p7_fails_closed_when_p4_anonymisation_unavailable() -> None:
    """Default configuration keeps P4 unavailable and returns 503 fail-closed."""
    app = create_app(Settings(app_env="test", p4_anonymisation_enabled=False))
    client = TestClient(app)

    for path in (
        "/api/v1/public/transparency/summary",
        "/api/v1/public/transparency/departments",
        "/api/v1/public/transparency/categories",
        "/api/v1/public/transparency/trends",
    ):
        resp = client.get(path)
        assert resp.status_code == 503
        assert "P4" in resp.json()["detail"]


def test_p7_primary_and_secondary_suppression_prevents_deduction() -> None:
    """When exactly one non-zero cell is < 5, a second smallest cell is also suppressed."""
    engine = SmallCellSuppressionEngine()
    res = engine.apply_cell_suppression([3, 12, 40], k_threshold=5)

    assert res[0].suppressed is True
    assert res[0].visible_count is None
    assert res[0].suppression_reason == "PRIMARY_K_THRESHOLD"

    # Secondary suppression hides 12 so (55 - 40) cannot reveal 3
    assert res[1].suppressed is True
    assert res[1].visible_count is None
    assert res[1].suppression_reason == "SECONDARY_DIFFERENCING_GUARD"

    assert res[2].suppressed is False
    assert res[2].visible_count == 40


def test_p7_summary_excludes_sensitive_identity_hiding_and_reuses_o15_metrics() -> None:
    """Summary SQL excludes sensitive/identity-hidden/draft rows and applies suppression."""
    executed_sql: list[str] = []
    fake_conn = MagicMock()

    def _fake_execute(sql: str, params=()):
        executed_sql.append(sql)
        if "PERCENTILE_CONT" in sql:
            return _FakeCursor(one=(20, 6, 14, 18.5))
        if "GROUP BY g.status" in sql:
            return _FakeCursor(all_rows=[("SUBMITTED", 3), ("IN_PROGRESS", 10), ("RESOLVED", 14)])
        if "GROUP BY 1" in sql:
            return _FakeCursor(all_rows=[("HIGH", 8), ("MEDIUM", 12)])
        return _FakeCursor()

    fake_conn.execute.side_effect = _fake_execute
    fake_cm = MagicMock()
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    app = create_app(
        Settings(
            app_env="test",
            database_url="postgresql://unused",
            p4_anonymisation_enabled=True,
        )
    )
    client = TestClient(app)

    with patch(
        "app.services.public_transparency_service.open_rls_transaction", return_value=fake_cm
    ):
        resp = client.get("/api/v1/public/transparency/summary")

    assert resp.status_code == 200
    body = resp.json()
    assert body["provenance"]["data_source"] == "LIVE_OPERATIONAL"
    assert body["provenance"]["sensitive_excluded"] is True
    assert body["provenance"]["identity_hiding_excluded"] is True
    assert body["provenance"]["synthetic_blended"] is False
    assert body["total_eligible"]["value"] == 20
    assert body["resolution_rate_pct"] == 70.0
    assert body["sla_compliance"]["status"] == "unavailable"

    # Status distribution had 1 cell < 5 (SUBMITTED=3), so IN_PROGRESS=10 must also be suppressed
    statuses = {item["key"]: item["count"] for item in body["status_distribution"]}
    assert statuses["SUBMITTED"]["suppressed"] is True
    assert statuses["SUBMITTED"]["value"] is None
    assert statuses["IN_PROGRESS"]["suppressed"] is True
    assert statuses["IN_PROGRESS"]["suppression_reason"] == "SECONDARY_DIFFERENCING_GUARD"
    assert statuses["RESOLVED"]["suppressed"] is False
    assert statuses["RESOLVED"]["value"] == 14

    # Verify SQL excludes drafts, sensitive, and identity_hiding
    joined_sql = "\n".join(executed_sql)
    assert "g.status <> 'DRAFT'" in joined_sql
    assert "COALESCE(g.is_sensitive, false) = false" in joined_sql
    assert "COALESCE(g.identity_hiding, false) = false" in joined_sql


def test_p7_synthetic_demo_separation_and_query_differencing_guards() -> None:
    """SYNTHETIC_DEMO is blocked by default; narrow differencing queries are rejected."""
    app = create_app(
        Settings(
            app_env="test",
            p4_anonymisation_enabled=True,
            allow_public_synthetic_demo=False,
        )
    )
    client = TestClient(app)

    # Synthetic demo disabled by default
    r_synth = client.get("/api/v1/public/transparency/summary?data_source=SYNTHETIC_DEMO")
    assert r_synth.status_code == 403

    # >2 filter dimensions rejected (query differencing resistance)
    r_dims = client.get(
        f"/api/v1/public/transparency/summary?department_id={uuid.uuid4()}"
        f"&jurisdiction_id={uuid.uuid4()}&category_id=C001"
    )
    assert r_dims.status_code == 400
    assert "differencing" in r_dims.json()["detail"].lower()

    # Window < 7 days rejected
    r_narrow = client.get(
        "/api/v1/public/transparency/summary?date_from=2026-11-01&date_to=2026-11-03"
    )
    assert r_narrow.status_code == 400

    # Window > 366 days rejected
    r_wide = client.get(
        "/api/v1/public/transparency/summary?date_from=2025-01-01&date_to=2026-11-01"
    )
    assert r_wide.status_code == 400

    # Day grain disallowed on public trends
    r_grain = client.get("/api/v1/public/transparency/trends?grain=day")
    assert r_grain.status_code == 422


def test_p7_departments_and_trends_with_synthetic_enabled_stay_labelled() -> None:
    """When explicitly enabled, SYNTHETIC_DEMO stays strictly labelled and separated."""
    dept_id = uuid.uuid4()
    fake_conn = MagicMock()

    def _fake_execute(sql: str, params=()):
        if "FROM app.departments" in sql:
            return _FakeCursor(all_rows=[(dept_id, "PWD", "Public Works", 15, 4, 11, 24.0)])
        if "DATE_TRUNC" in sql:
            return _FakeCursor(all_rows=[(date(2026, 11, 1), 15, 11)])
        return _FakeCursor()

    fake_conn.execute.side_effect = _fake_execute
    fake_cm = MagicMock()
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    app = create_app(
        Settings(
            app_env="test",
            database_url="postgresql://unused",
            p4_anonymisation_enabled=True,
            allow_public_synthetic_demo=True,
        )
    )
    client = TestClient(app)

    with patch(
        "app.services.public_transparency_service.open_rls_transaction", return_value=fake_cm
    ):
        r_dept = client.get("/api/v1/public/transparency/departments?data_source=SYNTHETIC_DEMO")
        r_trend = client.get(
            "/api/v1/public/transparency/trends?grain=month&data_source=SYNTHETIC_DEMO"
        )

    assert r_dept.status_code == 200
    assert r_dept.json()["provenance"]["data_source"] == "SYNTHETIC_DEMO"
    assert r_dept.json()["provenance"]["synthetic_blended"] is False
    # active_backlog=4 < 5 must be suppressed
    assert r_dept.json()["items"][0]["active_backlog"]["suppressed"] is True

    assert r_trend.status_code == 200
    assert r_trend.json()["items"][0]["period_key"] == "2026-11-01"
    assert r_trend.json()["items"][0]["total_eligible"]["value"] == 15
