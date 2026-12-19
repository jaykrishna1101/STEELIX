"""Unit, API, and live RLS immutability tests for LS-204 P1 audit foundation."""

from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import psycopg
import pytest
from fastapi import HTTPException, status
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.audit.schemas import (
    AuditEventInput,
    AuditEventItem,
    AuditEventListResponse,
    sanitize_audit_metadata,
)
from app.features.audit.service import (
    AuditPersistenceError,
    list_grievance_audit_events,
    record_audit_event,
)
from app.main import create_app


def test_sanitize_audit_metadata_strips_pii_and_secrets() -> None:
    """Sensitive keys and control chars must be stripped at all nesting depths."""
    raw = {
        "tracking_ref": "LS-2026-ABC12345\x00\n",
        "category_id": "C003",
        "email": "citizen@example.com",
        "raw_complaint_text": "Private grievance details",
        "access_token": "jwt-secret-value",
        "exact_point": {"latitude": 19.15, "longitude": 77.31},
        "nested": {
            "department_id": "D002",
            "reporter_display_name": "Should Not Appear",
            "password_hash": "hash",
        },
    }
    cleaned = sanitize_audit_metadata(raw)
    assert cleaned == {
        "tracking_ref": "LS-2026-ABC12345",
        "category_id": "C003",
        "nested": {"department_id": "D002"},
    }


def test_audit_event_input_rejects_extra_fields_and_invalid_actor() -> None:
    """AuditEventInput enforces strict schema and canonical actor/outcome enums."""
    with pytest.raises(ValueError):
        AuditEventInput.model_validate(
            {
                "actor_kind": "citizen",
                "action": "GRIEVANCE_SUBMITTED",
                "target_table": "app.grievances",
                "target_id": "g-1",
                "unexpected": "nope",
            }
        )

    with pytest.raises(ValueError):
        AuditEventInput.model_validate(
            {
                "actor_kind": "anonymous_hacker",
                "action": "GRIEVANCE_SUBMITTED",
                "target_table": "app.grievances",
                "target_id": "g-1",
            }
        )

    with pytest.raises(ValueError):
        AuditEventInput(
            actor_kind="citizen",
            action="   ",
            target_table="app.grievances",
            target_id="g-1",
        )


def test_audit_endpoints_require_auth_and_forbid_mutations() -> None:
    """Audit endpoint rejects unauthenticated callers (401) and has no write methods (405)."""
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    client = TestClient(app)

    res_get = client.get("/api/v1/grievances/LS-2026-ABC12345/audit")
    assert res_get.status_code == 401

    for method in ("POST", "PUT", "PATCH", "DELETE"):
        res_write = client.request(method, "/api/v1/grievances/LS-2026-ABC12345/audit")
        assert res_write.status_code == 405, f"{method} returned {res_write.status_code}"


def test_authenticated_citizen_reads_own_audit_trail_and_denies_other_user() -> None:
    """GET /api/v1/grievances/{ref}/audit returns sanitized items for owner, 404 for others."""
    owner = AuthenticatedCitizen(user_id=uuid.uuid4(), email="owner@example.com")
    other = AuthenticatedCitizen(user_id=uuid.uuid4(), email="other@example.com")
    g_id = uuid.uuid4()
    ev_id = uuid.uuid4()
    now = datetime(2026, 11, 30, 7, 30, 0, tzinfo=UTC)

    app = create_app(Settings(app_env="test"))
    current_user = {"user": owner}
    app.dependency_overrides[get_current_citizen] = lambda: current_user["user"]
    client = TestClient(app)

    expected = AuditEventListResponse(
        grievance_id=g_id,
        tracking_ref="LS-2026-AUDIT001",
        items=[
            AuditEventItem(
                id=ev_id,
                grievance_id=g_id,
                actor_user_id=owner.user_id,
                actor_kind="citizen",
                action="GRIEVANCE_SUBMITTED",
                target_table="app.grievances",
                target_id=str(g_id),
                policy_version="CATEGORY_MASTER_V1",
                outcome="SUCCEEDED",
                safe_metadata={"tracking_ref": "LS-2026-AUDIT001", "category_id": "C003"},
                occurred_at=now,
            )
        ],
    )

    def _mock_list(
        citizen: AuthenticatedCitizen,
        ref_or_id: str,
        settings: Settings,
    ) -> AuditEventListResponse:
        if citizen.user_id != owner.user_id or ref_or_id != "LS-2026-AUDIT001":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found.",
            )
        return expected

    with patch("app.features.audit.service.list_grievance_audit_events", side_effect=_mock_list):
        ok_res = client.get("/api/v1/grievances/LS-2026-AUDIT001/audit")
        assert ok_res.status_code == 200
        body = ok_res.json()
        assert body["tracking_ref"] == "LS-2026-AUDIT001"
        assert len(body["items"]) == 1
        assert body["items"][0]["action"] == "GRIEVANCE_SUBMITTED"
        assert body["items"][0]["actor_user_id"] == str(owner.user_id)

        current_user["user"] = other
        denied_res = client.get("/api/v1/grievances/LS-2026-AUDIT001/audit")
        assert denied_res.status_code == 404


def test_list_grievance_audit_events_sanitizes_projected_metadata() -> None:
    """Service-layer projection strips any unexpected sensitive keys stored in JSONB."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="c@example.com")
    g_id = uuid.uuid4()
    ev_id = uuid.uuid4()
    now = datetime(2026, 11, 30, 8, 0, 0, tzinfo=UTC)

    fake_conn = MagicMock()
    g_cursor = MagicMock()
    g_cursor.fetchone.return_value = (g_id, "LS-2026-AUDIT002")
    a_cursor = MagicMock()
    a_cursor.fetchall.return_value = [
        (
            ev_id,
            g_id,
            citizen.user_id,
            "citizen",
            "GRIEVANCE_SUBMITTED",
            "app.grievances",
            str(g_id),
            "CATEGORY_MASTER_V1",
            "SUCCEEDED",
            {"tracking_ref": "LS-2026-AUDIT002", "email": "leak@example.com"},
            now,
        )
    ]
    fake_conn.execute.side_effect = [g_cursor, a_cursor]

    @contextmanager
    def _fake_tx(user_id: uuid.UUID, settings: Settings | None = None, role: str = "authenticated"):
        assert user_id == citizen.user_id
        yield fake_conn

    with patch("app.features.audit.service.open_rls_transaction", side_effect=_fake_tx):
        result = list_grievance_audit_events(citizen, "LS-2026-AUDIT002", Settings(app_env="test"))

    assert result.grievance_id == g_id
    assert result.items[0].safe_metadata == {"tracking_ref": "LS-2026-AUDIT002"}


def test_record_audit_event_calls_append_fn_and_handles_unprovisioned_db() -> None:
    """record_audit_event persists via app.append_audit_event and fails closed unless fallback."""
    event = AuditEventInput(
        grievance_id=uuid.uuid4(),
        actor_user_id=uuid.uuid4(),
        actor_kind="citizen",
        action="GRIEVANCE_SUBMITTED",
        target_table="app.grievances",
        target_id="g-1",
        safe_metadata={"tracking_ref": "LS-2026-1", "email": "hidden@example.com"},
    )
    created_id = uuid.uuid4()

    tx_cm = MagicMock()
    tx_cm.__enter__.return_value = None
    tx_cm.__exit__.return_value = False

    conn = MagicMock()
    conn.transaction.return_value = tx_cm
    conn.execute.return_value.fetchone.return_value = (created_id,)

    returned = record_audit_event(conn, event)
    assert returned == created_id
    sql_arg, params_arg = conn.execute.call_args[0]
    assert "app.append_audit_event" in sql_arg
    assert "hidden@example.com" not in params_arg[7]

    # Missing DB function raises AuditPersistenceError in strict mode, returns None in fallback
    conn.execute.side_effect = psycopg.errors.UndefinedFunction("missing app.append_audit_event")
    with pytest.raises(AuditPersistenceError):
        record_audit_event(conn, event, allow_unprovisioned_fallback=False)

    assert record_audit_event(conn, event, allow_unprovisioned_fallback=True) is None


def test_live_supabase_audit_events_is_immutable_under_rls() -> None:
    """Verify configured live runtime DB denies INSERT/UPDATE/DELETE on app.audit_events."""
    live_db_url = os.environ.get("TEST_POSTGRES_URL") or os.environ.get("DATABASE_URL")
    if not live_db_url:
        pytest.skip(
            "TEST_POSTGRES_URL / DATABASE_URL not exported; skipping live RLS immutability check."
        )
    settings = Settings(database_url=live_db_url, _env_file=None)

    random_actor = uuid.uuid4()
    with open_rls_transaction(random_actor, settings=settings) as conn:
        assert conn.execute("SELECT id FROM app.audit_events").fetchall() == []

        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conn.transaction():
                conn.execute("UPDATE app.audit_events SET outcome = 'FAILED';")

        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conn.transaction():
                conn.execute("DELETE FROM app.audit_events;")

        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conn.transaction():
                conn.execute(
                    """
                    INSERT INTO app.audit_events (
                        actor_user_id, actor_kind, action, target_table, target_id, outcome
                    ) VALUES (%s, 'citizen', 'FORGED', 'app.grievances', 'x', 'SUCCEEDED');
                    """,
                    (random_actor,),
                )
