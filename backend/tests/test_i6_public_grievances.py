"""Security & functional tests for I6 Public Grievance Data API."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.disclosure_contracts import PUBLIC_GRIEVANCE_EXCLUDED_FIELDS


class _FakeCursor:
    def __init__(self, one=None, all_rows=None) -> None:
        self._one = one
        self._all = all_rows or []

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._all


def test_i6_fails_closed_when_shared_rate_limiter_or_p4_p6_unavailable() -> None:
    """Default production-like settings fail closed with 503."""
    app_no_rl = create_app(Settings(app_env="test", public_rate_limiter_backend="unavailable"))
    client_no_rl = TestClient(app_no_rl)
    assert client_no_rl.get("/api/v1/public/grievances/metadata").status_code == 503
    assert client_no_rl.get("/api/v1/public/grievances").status_code == 503

    app_no_p6 = create_app(
        Settings(
            app_env="test",
            public_rate_limiter_backend="memory",
            public_rate_limit_requests_per_minute=50,
            p4_anonymisation_enabled=True,
            p6_public_record_disclosure_enabled=False,
        )
    )
    client_no_p6 = TestClient(app_no_p6)
    meta = client_no_p6.get("/api/v1/public/grievances/metadata")
    assert meta.status_code == 200
    assert meta.json()["p6_record_release_available"] is False

    r_list = client_no_p6.get("/api/v1/public/grievances")
    assert r_list.status_code == 503
    assert "P6" in r_list.json()["detail"]


def test_i6_allowlist_projection_no_private_leakage_and_detail_lookup() -> None:
    """Public list and detail endpoints emit only allowlisted fields and exclude private rows."""
    executed_sql: list[str] = []
    fake_conn = MagicMock()
    now = datetime(2026, 11, 15, 10, 0, tzinfo=UTC)
    sample_row = (
        "LS-2026-PUB0001",
        "Streetlight outage near main road",
        "C003",
        "Electricity",
        "Streetlight",
        "ELEC",
        "Electricity Dept",
        "Nanded",
        "SUBMITTED",
        "MEDIUM",
        now,
        None,
    )

    def _fake_execute(sql: str, params=()):
        executed_sql.append(sql)
        if "SELECT COUNT(*)" in sql:
            return _FakeCursor(one=(1,))
        if "LIMIT %s OFFSET %s" in sql:
            return _FakeCursor(all_rows=[sample_row])
        if "WHERE g.tracking_ref = %s" in sql:
            return _FakeCursor(one=sample_row)
        return _FakeCursor()

    fake_conn.execute.side_effect = _fake_execute
    fake_cm = MagicMock()
    fake_cm.__enter__.return_value = fake_conn
    fake_cm.__exit__.return_value = False

    app = create_app(
        Settings(
            app_env="test",
            database_url="postgresql://unused",
            public_rate_limiter_backend="memory",
            public_rate_limit_requests_per_minute=50,
            p4_anonymisation_enabled=True,
            p6_public_record_disclosure_enabled=True,
        )
    )
    client = TestClient(app)

    with patch("app.services.public_grievance_service.open_rls_transaction", return_value=fake_cm):
        r_list = client.get("/api/v1/public/grievances?page=1&page_size=10")
        r_detail = client.get("/api/v1/public/grievances/LS-2026-PUB0001")

    assert r_list.status_code == 200
    item = r_list.json()["items"][0]
    assert item["public_reference"] == "LS-2026-PUB0001"
    assert item["filed_month"] == "2026-11"
    for forbidden in PUBLIC_GRIEVANCE_EXCLUDED_FIELDS:
        assert forbidden not in item

    assert r_detail.status_code == 200
    assert r_detail.json()["public_reference"] == "LS-2026-PUB0001"
    for forbidden in PUBLIC_GRIEVANCE_EXCLUDED_FIELDS:
        assert forbidden not in r_detail.json()

    joined_sql = "\n".join(executed_sql)
    assert "COALESCE(g.is_sensitive, false) = false" in joined_sql
    assert "COALESCE(g.identity_hiding, false) = false" in joined_sql
    assert "g.status <> 'DRAFT'" in joined_sql


def test_i6_pagination_bounds_invalid_ref_and_rate_limit_abuse_logging(caplog) -> None:
    """Enforces pagination caps, reference format validation, rate limits, and abuse logs."""
    app = create_app(
        Settings(
            app_env="test",
            database_url="postgresql://unused",
            public_rate_limiter_backend="memory",
            public_rate_limit_requests_per_minute=2,
            p4_anonymisation_enabled=True,
            p6_public_record_disclosure_enabled=True,
        )
    )
    client = TestClient(app)

    with caplog.at_level(logging.WARNING, logger="loksuno.public_security"):
        # 1. Excessive page_size (consumes 1/2 on /public/grievances)
        r_page = client.get("/api/v1/public/grievances?page=1&page_size=100")
        assert r_page.status_code == 400

        # 2. >2 filters suspicious combination (consumes 2/2 on /public/grievances)
        r_filters = client.get(
            "/api/v1/public/grievances?category_id=C001&department_code=PWD&broad_taluka=Nanded"
        )
        assert r_filters.status_code == 400

        # 3. Invalid public_reference format (blocks UUID probing on detail endpoint)
        r_ref = client.get("/api/v1/public/grievances/00000000-0000-4000-8000-000000000001")
        assert r_ref.status_code == 400

        # 4. Metadata endpoint has its own per-endpoint bucket (1/2)
        r_meta = client.get("/api/v1/public/grievances/metadata")
        assert r_meta.status_code == 200

        # 5. 3rd request to /public/grievances hits 429 rate limit
        r_429 = client.get("/api/v1/public/grievances?page=1&page_size=5")
        assert r_429.status_code == 429
        assert "Retry-After" in r_429.headers

    events = [rec.message for rec in caplog.records]
    assert any("EXCESSIVE_PAGINATION" in msg for msg in events)
    assert any("SUSPICIOUS_FILTER_COMBINATION" in msg for msg in events)
    assert any("REJECTED_QUERY_PARAM" in msg for msg in events)
    assert any("RATE_LIMIT_EXCEEDED" in msg for msg in events)
