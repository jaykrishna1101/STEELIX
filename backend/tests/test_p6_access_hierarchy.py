"""Tests for P6 Configurable Access Hierarchy and Role Permissions."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app


def _make_client(user_id: uuid.UUID | None = None) -> TestClient:
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    if user_id is not None:
        app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
            user_id=user_id,
            email="user@nanded.gov.in",
        )
    return TestClient(app)


def test_p6_get_permission_matrix() -> None:
    client = _make_client()
    res = client.get("/api/v1/access/matrix")
    assert res.status_code == 200
    data = res.json()
    assert len(data["tiers"]) == 4
    roles = [t["role"] for t in data["tiers"]]
    assert roles == ["citizen", "officer", "supervisor", "admin"]
    assert data["total_permissions"] >= 10


def test_p6_citizen_allowed_own_denied_admin() -> None:
    user_id = uuid.uuid4()
    client = _make_client(user_id)

    class _FakeCursor:
        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            return None

        def fetchall(self) -> list[tuple[object, ...]]:
            return []  # No staff assignment -> citizen

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.access_hierarchy.service.open_rls_transaction", _fake_rls):
        # Citizen allowed to view own
        res_own = client.post(
            "/api/v1/access/check", json={"permission_code": "grievance:view_own"}
        )
        assert res_own.status_code == 200
        assert res_own.json()["is_allowed"] is True
        assert res_own.json()["effective_role"] == "citizen"

        # Citizen denied admin manage
        res_admin = client.post(
            "/api/v1/access/check", json={"permission_code": "admin:manage_staff"}
        )
        assert res_admin.status_code == 200
        assert res_admin.json()["is_allowed"] is False


def test_p6_officer_allowed_dept_view() -> None:
    user_id = uuid.uuid4()
    client = _make_client(user_id)

    class _FakeCursor:
        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            return None

        def fetchall(self) -> list[tuple[object, ...]]:
            return [("officer",)]

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.access_hierarchy.service.open_rls_transaction", _fake_rls):
        res = client.post("/api/v1/access/check", json={"permission_code": "grievance:view_dept"})
        assert res.status_code == 200
        assert res.json()["is_allowed"] is True
        assert res.json()["effective_role"] == "officer"


def test_p6_admin_can_provision_staff() -> None:
    admin_id = uuid.uuid4()
    target_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    assignment_id = uuid.uuid4()
    client = _make_client(admin_id)
    executed_sql: list[tuple[str, object]] = []

    class _FakeCursor:
        def __init__(self, row=None, rows=None) -> None:
            self._row = row
            self._rows = rows or []

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            executed_sql.append((" ".join(sql.split()), params))
            if "FROM app.staff_assignments" in sql:
                self._rows = [("admin",)]
            elif "FROM app.platform_admins" in sql:
                self._row = (True,)
            elif "app.admin_provision_staff_role" in sql:
                self._row = (assignment_id,)
            else:
                self._row = None

        def fetchall(self) -> list[tuple[object, ...]]:
            return self._rows

        def fetchone(self):
            return self._row

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

        def execute(self, sql: str, params: object = None) -> _FakeCursor:
            cur = _FakeCursor()
            cur.execute(sql, params)
            return cur

        @contextmanager
        def transaction(self) -> Iterator[None]:
            yield

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.access_hierarchy.service.open_rls_transaction", _fake_rls):
        # Missing jurisdiction_id for officer role must fail 422 before hitting DB trigger
        bad_res = client.post(
            "/api/v1/access/provision-staff",
            json={
                "target_user_id": str(target_id),
                "assigned_role": "officer",
                "department_id": str(dept_id),
                "action": "ASSIGN",
                "reason": "Missing jurisdiction should be rejected",
            },
        )
        assert bad_res.status_code == 422

        res = client.post(
            "/api/v1/access/provision-staff",
            json={
                "target_user_id": str(target_id),
                "assigned_role": "officer",
                "department_id": str(dept_id),
                "jurisdiction_id": str(jur_id),
                "action": "ASSIGN",
                "reason": "Assigning new field officer to water works",
            },
        )
    assert res.status_code == 200
    data = res.json()
    assert data["target_user_id"] == str(target_id)
    assert data["new_role"] == "officer"
    rpc_calls = [c for c in executed_sql if "app.admin_provision_staff_role" in c[0]]
    assert len(rpc_calls) == 1
    assert rpc_calls[0][1] == (target_id, dept_id, jur_id, "officer", "ASSIGN")

    # Scoped REVOKE requires department_id so unrelated multi-dept roles are never wiped
    revoke_no_dept = client.post(
        "/api/v1/access/provision-staff",
        json={
            "target_user_id": str(target_id),
            "assigned_role": "officer",
            "action": "REVOKE",
            "reason": "Revoke without department scope",
        },
    )
    assert revoke_no_dept.status_code == 422

    with patch("app.features.access_hierarchy.service.open_rls_transaction", _fake_rls):
        revoke_ok = client.post(
            "/api/v1/access/provision-staff",
            json={
                "target_user_id": str(target_id),
                "assigned_role": "officer",
                "department_id": str(dept_id),
                "jurisdiction_id": str(jur_id),
                "action": "REVOKE",
                "reason": "Transfer out of Nanded water division",
            },
        )
    assert revoke_ok.status_code == 200
    assert revoke_ok.json()["new_role"] == "citizen"


def test_p6_non_admin_provisioning_raises_403() -> None:
    officer_id = uuid.uuid4()
    target_id = uuid.uuid4()
    client = _make_client(officer_id)

    class _FakeCursor:
        def __init__(self, row=None, rows=None) -> None:
            self._row = row
            self._rows = rows or []

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            if "FROM app.platform_admins" in sql:
                self._row = (False,)
            elif "FROM app.staff_assignments" in sql:
                self._rows = [("officer",)]

        def fetchall(self) -> list[tuple[object, ...]]:
            return self._rows

        def fetchone(self):
            return self._row

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.access_hierarchy.service.open_rls_transaction", _fake_rls):
        res = client.post(
            "/api/v1/access/provision-staff",
            json={
                "target_user_id": str(target_id),
                "assigned_role": "supervisor",
                "department_id": str(uuid.uuid4()),
                "action": "PROMOTE",
                "reason": "Attempted privilege escalation",
            },
        )
    assert res.status_code == 403
