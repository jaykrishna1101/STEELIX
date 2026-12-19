"""Unit and API tests for LS-205 P3 explicit consent records and revocation."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.consent import service as consent_service
from app.features.consent.schemas import (
    CONSENT_PURPOSE_CATALOG,
    ConsentListResponse,
    ConsentRecordResponse,
    GrantConsentRequest,
    RevokeConsentRequest,
)
from app.main import create_app


def test_consent_endpoints_require_authentication() -> None:
    """Unauthenticated requests to consent routes must return 401."""
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    client = TestClient(app)
    cid = uuid.uuid4()

    assert client.get("/api/v1/me/consents").status_code == 401
    assert client.post("/api/v1/me/consents", json={}).status_code == 401
    assert client.post(f"/api/v1/me/consents/{cid}/revoke", json={}).status_code == 401


def test_grant_consent_validates_version_and_forbids_extra_fields() -> None:
    """GrantConsentRequest forbids extra fields and mismatched policy versions return 422."""
    with pytest.raises(ValueError):
        GrantConsentRequest.model_validate(
            {
                "purpose": "DEVICE_GPS_LOCATION",
                "consent_version": "v1",
                "actor_user_id": str(uuid.uuid4()),
            }
        )

    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="c@example.com")
    app = create_app(Settings(app_env="test"))
    app.dependency_overrides[get_current_citizen] = lambda: citizen
    client = TestClient(app)

    res = client.post(
        "/api/v1/me/consents",
        json={"purpose": "DEVICE_GPS_LOCATION", "consent_version": "v99"},
    )
    assert res.status_code == 422


def test_list_consents_degrades_to_migration_pending_when_table_missing() -> None:
    """GET /api/v1/me/consents returns migration_pending cleanly before DB migration runs."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="c@example.com")
    fake_conn = MagicMock()
    fake_conn.execute.side_effect = psycopg.errors.UndefinedTable(
        'relation "app.consent_records" does not exist'
    )

    @contextmanager
    def _fake_tx(user_id: uuid.UUID, settings: Settings | None = None, role: str = "authenticated"):
        yield fake_conn

    with patch("app.features.consent.service.open_rls_transaction", side_effect=_fake_tx):
        res = consent_service.list_citizen_consents(citizen, Settings(app_env="test"))

    assert res.persistence_mode == "migration_pending"
    assert res.records == []
    assert len(res.purposes) == len(CONSENT_PURPOSE_CATALOG)


def test_grant_and_revoke_consent_lifecycle_and_guards() -> None:
    """Granting records actor/version/timestamp; revoking sets revoked_at and blocks duplicates."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="c@example.com")
    consent_id = uuid.uuid4()
    granted_at = datetime(2026, 11, 30, 9, 0, 0, tzinfo=UTC)
    revoked_at = datetime(2026, 11, 30, 9, 5, 0, tzinfo=UTC)

    fake_conn = MagicMock()
    insert_cur = MagicMock()
    insert_cur.fetchone.return_value = (
        consent_id,
        citizen.user_id,
        "DEVICE_GPS_LOCATION",
        "v1",
        None,
        "GRANTED",
        "Opted in",
        granted_at,
        None,
        None,
    )
    fake_conn.execute.return_value = insert_cur

    @contextmanager
    def _fake_tx(user_id: uuid.UUID, settings: Settings | None = None, role: str = "authenticated"):
        assert user_id == citizen.user_id
        yield fake_conn

    with patch("app.features.consent.service.open_rls_transaction", side_effect=_fake_tx):
        created = consent_service.grant_citizen_consent(
            citizen,
            GrantConsentRequest(
                purpose="DEVICE_GPS_LOCATION",
                consent_version="v1",
                context_note="Opted in",
            ),
            Settings(app_env="test"),
        )
        assert created.id == consent_id
        assert created.actor_user_id == citizen.user_id
        assert created.status == "GRANTED"
        assert created.revoked_at is None

        # Revoke flow
        check_cur = MagicMock()
        check_cur.fetchone.return_value = ("DEVICE_GPS_LOCATION", "GRANTED")
        upd_cur = MagicMock()
        upd_cur.fetchone.return_value = (
            consent_id,
            citizen.user_id,
            "DEVICE_GPS_LOCATION",
            "v1",
            None,
            "REVOKED",
            "Opted in",
            granted_at,
            revoked_at,
            "No longer needed",
        )
        fake_conn.execute.side_effect = [check_cur, upd_cur]

        revoked = consent_service.revoke_citizen_consent(
            citizen,
            consent_id,
            RevokeConsentRequest(reason="No longer needed"),
            Settings(app_env="test"),
        )
        assert revoked.status == "REVOKED"
        assert revoked.revoked_at == revoked_at
        assert revoked.revocation_reason == "No longer needed"

        # Non-revocable mandatory routing consent returns 409
        mandatory_cur = MagicMock()
        mandatory_cur.fetchone.return_value = ("GRIEVANCE_SUBMISSION_ROUTING", "GRANTED")
        fake_conn.execute.side_effect = [mandatory_cur]
        with pytest.raises(Exception) as exc_info:
            consent_service.revoke_citizen_consent(
                citizen,
                consent_id,
                RevokeConsentRequest(),
                Settings(app_env="test"),
            )
        assert getattr(exc_info.value, "status_code", None) == 409


def test_consent_api_routes_roundtrip() -> None:
    """FastAPI routes return ConsentListResponse, 201 grant, and 200 revoke."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="c@example.com")
    cid = uuid.uuid4()
    now = datetime(2026, 11, 30, 9, 10, 0, tzinfo=UTC)

    app = create_app(Settings(app_env="test"))
    app.dependency_overrides[get_current_citizen] = lambda: citizen
    client = TestClient(app)

    sample_record = ConsentRecordResponse(
        id=cid,
        actor_user_id=citizen.user_id,
        purpose="NOTIFICATION_UPDATES",
        consent_version="v1",
        grievance_id=None,
        status="GRANTED",
        context_note=None,
        granted_at=now,
        revoked_at=None,
        revocation_reason=None,
    )

    with (
        patch(
            "app.features.consent.service.list_citizen_consents",
            return_value=ConsentListResponse(
                purposes=list(CONSENT_PURPOSE_CATALOG),
                records=[sample_record],
                persistence_mode="database",
            ),
        ),
        patch(
            "app.features.consent.service.grant_citizen_consent",
            return_value=sample_record,
        ),
        patch(
            "app.features.consent.service.revoke_citizen_consent",
            return_value=sample_record.model_copy(
                update={"status": "REVOKED", "revoked_at": now, "revocation_reason": "Muted"}
            ),
        ),
    ):
        get_res = client.get("/api/v1/me/consents")
        assert get_res.status_code == 200
        assert len(get_res.json()["records"]) == 1

        post_res = client.post(
            "/api/v1/me/consents",
            json={"purpose": "NOTIFICATION_UPDATES", "consent_version": "v1"},
        )
        assert post_res.status_code == 201
        assert post_res.json()["status"] == "GRANTED"

        rev_res = client.post(
            f"/api/v1/me/consents/{cid}/revoke",
            json={"reason": "Muted"},
        )
        assert rev_res.status_code == 200
        assert rev_res.json()["status"] == "REVOKED"
