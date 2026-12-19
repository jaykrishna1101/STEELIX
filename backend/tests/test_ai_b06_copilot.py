"""Tests for B06 Officer Investigation Copilot and DB-enforced BL-01 authorization."""

from __future__ import annotations

import contextlib
import uuid
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app


class _FakeCursor:
    def __init__(self, row: tuple[Any, ...] | None) -> None:
        self._row = row

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, _sql: str, _params: object = None) -> None:
        return None

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._row


class _FakeConn:
    def __init__(self, grievance_row: tuple[Any, ...] | None) -> None:
        self._grievance_row = grievance_row

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self._grievance_row)


def _make_client(uid: uuid.UUID | None = None) -> tuple[TestClient, uuid.UUID]:
    actor_id = uid or uuid.uuid4()
    app = create_app(Settings())
    citizen = AuthenticatedCitizen(user_id=actor_id, email="officer@example.com")
    app.dependency_overrides[get_current_citizen] = lambda: citizen
    return TestClient(app), actor_id


def _scope(
    *,
    role: str = "officer",
    department_id: uuid.UUID,
    department_code: str = "D002",
    department_name: str = "Water Supply Department",
    jurisdiction_id: uuid.UUID | None,
) -> Any:
    from app.features.officer_dashboard.schemas import StaffScopeItem

    return StaffScopeItem(
        assignment_id=uuid.uuid4(),
        role=role,  # type: ignore[arg-type]
        department_id=department_id,
        department_code=department_code,
        department_name=department_name,
        jurisdiction_id=jurisdiction_id,
        jurisdiction_name="Nanded",
        is_active=True,
    )


def test_b06_unauthenticated_copilot_rejected_401() -> None:
    app = create_app(Settings())
    client = TestClient(app)
    resp = client.post(
        "/api/v1/ai/case/copilot/brief",
        json={
            "grievance_id": str(uuid.uuid4()),
            "title": "Water leak",
            "description": "Main pipe burst near school.",
        },
    )
    assert resp.status_code == 401
    assert client.get("/api/v1/ai/case/copilot/sops").status_code == 401


def test_b06_officer_brief_succeeds_from_db_scope_and_separates_internal_notes() -> None:
    client, officer_id = _make_client()
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    g_id = uuid.uuid4()

    scope = _scope(role="officer", department_id=dept_id, jurisdiction_id=jur_id)
    grievance_row = (g_id, officer_id, dept_id, "D002", "Water Supply Department", jur_id, False)

    with (
        patch(
            "app.features.ai_case.copilot_service.open_rls_transaction",
            lambda _uid, settings=None: contextlib.nullcontext(_FakeConn(grievance_row)),
        ),
        patch(
            "app.features.ai_case.copilot_service.resolve_staff_scopes",
            return_value=[scope],
        ),
    ):
        resp = client.post(
            "/api/v1/ai/case/copilot/brief",
            # Even a forged citizen header cannot downgrade or bypass DB authority
            headers={"X-Actor-Scope": "citizen"},
            json={
                "grievance_id": str(g_id),
                "department_code": "DEPT-WATER",
                "title": "Water main burst near school",
                "description": "Continuous water leak flooding street.",
                "internal_notes": ["CONFIDENTIAL_INTERNAL_NOTE_DO_NOT_EXPOSE"],
                "evidence_summaries": ["Water pooling observed"],
            },
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["is_draft_only"] is True
    assert "SOP-WATER-01" in data["sop_references"][0]
    assert "CONFIDENTIAL_INTERNAL_NOTE_DO_NOT_EXPOSE" not in data["draft_citizen_reply"]


def test_b06_denies_citizen_forged_headers_and_forged_assignments() -> None:
    from fastapi import HTTPException

    client, officer_id = _make_client()
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    g_id = uuid.uuid4()
    other_officer = uuid.uuid4()

    # 1. Citizen pretending to be officer via X-Actor-Scope header -> 403
    with (
        patch(
            "app.features.ai_case.copilot_service.open_rls_transaction",
            lambda _uid, settings=None: contextlib.nullcontext(_FakeConn(None)),
        ),
        patch(
            "app.features.ai_case.copilot_service.resolve_staff_scopes",
            side_effect=HTTPException(status_code=403, detail="Active staff required"),
        ),
    ):
        citizen_resp = client.post(
            "/api/v1/ai/case/copilot/brief",
            headers={"X-Actor-Scope": "officer"},
            json={
                "grievance_id": str(g_id),
                "assigned_officer_user_id": str(officer_id),
                "title": "Water leak",
                "description": "Water leak on road.",
            },
        )
        assert citizen_resp.status_code == 403

    # 2. Ordinary officer pretending to be supervisor via header on another's case -> 403
    officer_scope = _scope(role="officer", department_id=dept_id, jurisdiction_id=jur_id)
    unassigned_row = (
        g_id,
        other_officer,
        dept_id,
        "D002",
        "Water Supply Department",
        jur_id,
        False,
    )
    with (
        patch(
            "app.features.ai_case.copilot_service.open_rls_transaction",
            lambda _uid, settings=None: contextlib.nullcontext(_FakeConn(unassigned_row)),
        ),
        patch(
            "app.features.ai_case.copilot_service.resolve_staff_scopes",
            return_value=[officer_scope],
        ),
    ):
        forged_sup_resp = client.post(
            "/api/v1/ai/case/copilot/brief",
            headers={"X-Actor-Scope": "supervisor"},
            json={
                "grievance_id": str(g_id),
                "assigned_officer_user_id": str(officer_id),  # Forged assignment claim
                "title": "Water leak",
                "description": "Water leak on road.",
            },
        )
        assert forged_sup_resp.status_code == 403


def test_b06_denies_cross_department_cross_jurisdiction_and_sensitive_cases() -> None:
    client, _officer_id = _make_client()
    water_dept = uuid.uuid4()
    roads_dept = uuid.uuid4()
    jur_a = uuid.uuid4()
    jur_b = uuid.uuid4()
    g_id = uuid.uuid4()

    water_officer = _scope(role="officer", department_id=water_dept, jurisdiction_id=jur_a)

    # Cross-department
    with (
        patch(
            "app.features.ai_case.copilot_service.open_rls_transaction",
            lambda _uid, settings=None: contextlib.nullcontext(
                _FakeConn((g_id, None, roads_dept, "D001", "Roads", jur_a, False))
            ),
        ),
        patch(
            "app.features.ai_case.copilot_service.resolve_staff_scopes",
            return_value=[water_officer],
        ),
    ):
        resp = client.post(
            "/api/v1/ai/case/copilot/brief",
            json={"grievance_id": str(g_id), "title": "Pothole", "description": "Deep pothole."},
        )
        assert resp.status_code == 403

    # Cross-jurisdiction
    with (
        patch(
            "app.features.ai_case.copilot_service.open_rls_transaction",
            lambda _uid, settings=None: contextlib.nullcontext(
                _FakeConn((g_id, None, water_dept, "D002", "Water", jur_b, False))
            ),
        ),
        patch(
            "app.features.ai_case.copilot_service.resolve_staff_scopes",
            return_value=[water_officer],
        ),
    ):
        resp_jur = client.post(
            "/api/v1/ai/case/copilot/brief",
            json={"grievance_id": str(g_id), "title": "Leak", "description": "Valve leak."},
        )
        assert resp_jur.status_code == 403

    # Sensitive case denied to unassigned officer and supervisor
    sup_scope = _scope(role="supervisor", department_id=water_dept, jurisdiction_id=None)
    with (
        patch(
            "app.features.ai_case.copilot_service.open_rls_transaction",
            lambda _uid, settings=None: contextlib.nullcontext(
                _FakeConn((g_id, uuid.uuid4(), water_dept, "D002", "Water", jur_a, True))
            ),
        ),
        patch(
            "app.features.ai_case.copilot_service.resolve_staff_scopes",
            return_value=[sup_scope],
        ),
    ):
        resp_sens = client.post(
            "/api/v1/ai/case/copilot/brief",
            json={"grievance_id": str(g_id), "title": "Sensitive", "description": "Private case."},
        )
        assert resp_sens.status_code == 403


def test_b06_sops_requires_authorized_staff_department_scope() -> None:
    from fastapi import HTTPException

    client, _ = _make_client()
    water_dept = uuid.uuid4()
    water_scope = _scope(role="officer", department_id=water_dept, jurisdiction_id=None)

    with (
        patch(
            "app.features.ai_case.copilot_service.open_rls_transaction",
            lambda _uid, settings=None: contextlib.nullcontext(_FakeConn(None)),
        ),
        patch(
            "app.features.ai_case.copilot_service.resolve_staff_scopes",
            side_effect=HTTPException(status_code=403, detail="Citizen forbidden"),
        ),
    ):
        assert (
            client.get("/api/v1/ai/case/copilot/sops?department_code=DEPT-WATER").status_code == 403
        )

    with (
        patch(
            "app.features.ai_case.copilot_service.open_rls_transaction",
            lambda _uid, settings=None: contextlib.nullcontext(_FakeConn(None)),
        ),
        patch(
            "app.features.ai_case.copilot_service.resolve_staff_scopes",
            return_value=[water_scope],
        ),
    ):
        assert (
            client.get("/api/v1/ai/case/copilot/sops?department_code=DEPT-ELECTRICAL").status_code
            == 403
        )
        ok = client.get("/api/v1/ai/case/copilot/sops?department_code=DEPT-WATER")
        assert ok.status_code == 200
        assert "SOP-WATER-01" in ok.json()[0]["sop_id"]
