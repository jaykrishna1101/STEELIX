"""Tests for LokSuno Platform Admin authorization, user listing, and officer provisioning."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from psycopg import errors

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.main import create_app


def _make_settings() -> Settings:
    return Settings(
        supabase_url="https://example.supabase.co",
        supabase_project_ref="example",
        supabase_publishable_key="sb_publishable_test",
        supabase_secret_key="sb_secret_test",
        database_url="postgresql://hackfusion_app:pw@localhost:5432/postgres",
    )


def _client_for(actor: AuthenticatedCitizen) -> TestClient:
    app = create_app(_make_settings())
    app.dependency_overrides[get_current_citizen] = lambda: actor
    app.dependency_overrides[get_settings] = _make_settings
    return TestClient(app)


def test_non_admin_and_inactive_admin_receive_403(monkeypatch) -> None:
    actor = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.com")
    client = _client_for(actor)

    @contextmanager
    def _no_admin_tx(_user_id, settings=None, role="authenticated"):
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = None
        yield conn

    monkeypatch.setattr("app.services.admin_service.open_rls_transaction", _no_admin_tx)

    for method, path, body in [
        ("GET", "/api/v1/admin/me", None),
        ("GET", "/api/v1/admin/summary", None),
        ("GET", "/api/v1/admin/users", None),
        ("GET", "/api/v1/admin/options", None),
        (
            "POST",
            "/api/v1/admin/officers/appoint",
            {
                "user_id": str(uuid.uuid4()),
                "source_department_id": "DEPT-01",
                "jurisdiction_code": "NANDED",
            },
        ),
        (
            "POST",
            "/api/v1/admin/officers/invite",
            {
                "email": "new.officer@example.com",
                "source_department_id": "DEPT-01",
                "jurisdiction_code": "NANDED",
            },
        ),
    ]:
        resp = client.request(method, path, json=body)
        assert resp.status_code == 403, f"Expected 403 for {method} {path}, got {resp.status_code}"


def test_admin_summary_users_and_options(monkeypatch) -> None:
    admin_id = uuid.uuid4()
    officer_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    assign_id = uuid.uuid4()
    now = datetime.now(UTC)

    client = _client_for(AuthenticatedCitizen(user_id=admin_id, email="greviance@gmail.com"))

    @contextmanager
    def _admin_tx(_user_id, settings=None, role="authenticated"):
        conn = MagicMock()

        def _exec(sql: str, params=None):
            res = MagicMock()
            if "FROM app.platform_admins" in sql:
                res.fetchone.return_value = (True,)
            elif "app.admin_get_user_summary" in sql:
                res.fetchone.return_value = (5, 2, 1)
            elif "app.admin_list_users_and_officers" in sql:
                res.fetchall.return_value = [
                    (
                        officer_id,
                        "Officer Asha",
                        "asha@example.com",
                        "Officer",
                        dept_id,
                        "Water Supply",
                        jur_id,
                        "Nanded",
                        "Active",
                        assign_id,
                        now,
                        1,
                    )
                ]
            elif "FROM app.departments" in sql:
                res.fetchall.return_value = [(dept_id, "DEPT-01", "Water Supply")]
            elif "FROM app.jurisdictions" in sql:
                res.fetchall.return_value = [(jur_id, "NANDED", "Nanded", "TALUKA")]
            return res

        conn.execute.side_effect = _exec
        yield conn

    monkeypatch.setattr("app.services.admin_service.open_rls_transaction", _admin_tx)

    me_resp = client.get("/api/v1/admin/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["is_admin"] is True

    sum_resp = client.get("/api/v1/admin/summary")
    assert sum_resp.status_code == 200
    assert sum_resp.json() == {"total_users": 5, "total_officers": 2, "active_officers": 1}

    users_resp = client.get(
        "/api/v1/admin/users?user_type=officer&officer_status=active&search=asha"
    )
    assert users_resp.status_code == 200
    data = users_resp.json()
    assert data["total"] == 1
    assert data["items"][0]["email"] == "asha@example.com"
    assert data["items"][0]["user_type"] == "Officer"

    opt_resp = client.get("/api/v1/admin/options")
    assert opt_resp.status_code == 200
    assert len(opt_resp.json()["departments"]) == 1
    assert len(opt_resp.json()["jurisdictions"]) == 1


def test_appoint_existing_officer_and_duplicate_conflict(monkeypatch) -> None:
    admin_id = uuid.uuid4()
    target_id = uuid.uuid4()
    assign_id = uuid.uuid4()
    client = _client_for(AuthenticatedCitizen(user_id=admin_id, email="greviance@gmail.com"))

    duplicate_mode = {"active": False}

    @contextmanager
    def _admin_tx(_user_id, settings=None, role="authenticated"):
        conn = MagicMock()

        def _exec(sql: str, params=None):
            res = MagicMock()
            if "FROM app.platform_admins" in sql:
                res.fetchone.return_value = (True,)
            elif "app.admin_appoint_officer" in sql:
                if duplicate_mode["active"]:
                    raise errors.UniqueViolation("duplicate active officer assignment")
                res.fetchone.return_value = (assign_id,)
            return res

        conn.execute.side_effect = _exec
        yield conn

    monkeypatch.setattr("app.services.admin_service.open_rls_transaction", _admin_tx)

    ok_resp = client.post(
        "/api/v1/admin/officers/appoint",
        json={
            "user_id": str(target_id),
            "source_department_id": "DEPT-01",
            "jurisdiction_code": "NANDED",
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["assignment_id"] == str(assign_id)
    assert ok_resp.json()["role"] == "officer"

    duplicate_mode["active"] = True
    dup_resp = client.post(
        "/api/v1/admin/officers/appoint",
        json={
            "user_id": str(target_id),
            "source_department_id": "DEPT-01",
            "jurisdiction_code": "NANDED",
        },
    )
    assert dup_resp.status_code == 409


def test_invite_officer_via_supabase_admin_api(monkeypatch) -> None:
    admin_id = uuid.uuid4()
    invited_id = uuid.uuid4()
    assign_id = uuid.uuid4()
    client = _client_for(AuthenticatedCitizen(user_id=admin_id, email="greviance@gmail.com"))

    @contextmanager
    def _admin_tx(_user_id, settings=None, role="authenticated"):
        conn = MagicMock()

        def _exec(sql: str, params=None):
            res = MagicMock()
            if "FROM app.platform_admins" in sql:
                res.fetchone.return_value = (True,)
            elif "app.admin_appoint_officer" in sql:
                res.fetchone.return_value = (assign_id,)
            return res

        conn.execute.side_effect = _exec
        yield conn

    monkeypatch.setattr("app.services.admin_service.open_rls_transaction", _admin_tx)
    monkeypatch.setattr(
        "app.services.admin_service.httpx.post",
        lambda *args, **kwargs: SimpleNamespace(
            status_code=200,
            json=lambda: {"id": str(invited_id), "email": "invited.officer@example.com"},
        ),
    )

    resp = client.post(
        "/api/v1/admin/officers/invite",
        json={
            "email": "invited.officer@example.com",
            "display_name": "Invited Officer",
            "source_department_id": "DEPT-01",
            "jurisdiction_code": "NANDED",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "INVITED_AND_APPOINTED"
    assert body["user_id"] == str(invited_id)
    assert body["role"] == "officer"
    assert "sb_secret" not in resp.text


def test_admin_user_type_promotion_and_citizen_filter_isolation(monkeypatch) -> None:
    """Admin actor row reports user_type='Admin' and is omitted under citizen filter."""
    admin_id = uuid.uuid4()
    citizen_id = uuid.uuid4()
    now = datetime.now(UTC)
    client = _client_for(AuthenticatedCitizen(user_id=admin_id, email="greviance@gmail.com"))

    @contextmanager
    def _admin_tx(_user_id, settings=None, role="authenticated"):
        conn = MagicMock()

        def _exec(sql: str, params=None):
            res = MagicMock()
            if "FROM app.platform_admins" in sql:
                res.fetchone.return_value = (True,)
            elif "app.admin_list_users_and_officers" in sql:
                res.fetchall.return_value = [
                    (
                        admin_id,
                        "Platform Administrator",
                        "greviance@gmail.com",
                        "Citizen",
                        None,
                        None,
                        None,
                        None,
                        "Active",
                        None,
                        now,
                        2,
                    ),
                    (
                        citizen_id,
                        "Om Bhurke",
                        "ombhurke101@gmail.com",
                        "Citizen",
                        None,
                        None,
                        None,
                        None,
                        "Active",
                        None,
                        now,
                        2,
                    ),
                ]
            return res

        conn.execute.side_effect = _exec
        yield conn

    monkeypatch.setattr("app.services.admin_service.open_rls_transaction", _admin_tx)

    all_resp = client.get("/api/v1/admin/users?user_type=all")
    assert all_resp.status_code == 200
    items_by_id = {item["user_id"]: item for item in all_resp.json()["items"]}
    assert items_by_id[str(admin_id)]["user_type"] == "Admin"
    assert items_by_id[str(citizen_id)]["user_type"] == "Citizen"

    citizen_only = client.get("/api/v1/admin/users?user_type=citizen")
    assert citizen_only.status_code == 200
    assert [item["user_id"] for item in citizen_only.json()["items"]] == [str(citizen_id)]
