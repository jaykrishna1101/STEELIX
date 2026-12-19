"""Phase B regression tests for unified intake, SLA parity, idempotency, admin & worker DB
boundaries.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from psycopg import errors

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.core.database import open_backend_service_transaction
from app.features.sla.service import compute_intake_sla
from app.main import create_app


def test_unified_intake_sla_skips_state_holidays_and_weekends() -> None:
    """Intake SLA shares holiday/working-day calendar engine instead of naive weekend math."""
    dept_id = uuid.uuid4()
    submitted_at = datetime(2026, 12, 4, 5, 30, tzinfo=UTC)  # Friday 11:00 IST
    holiday_mon = date(2026, 12, 7)

    conn = MagicMock()

    def _exec(sql: str, _params=None):
        res = MagicMock()
        if "FROM app.departments" in sql:
            res.fetchone.return_value = (
                "MAHARASHTRA-2026-V1",
                "Asia/Kolkata",
                [1, 2, 3, 4, 5],
                False,
            )
        elif "FROM app.holiday_calendars" in sql:
            res.fetchall.return_value = [(holiday_mon,)]
        else:
            res.fetchone.return_value = None
            res.fetchall.return_value = []
        return res

    conn.execute.side_effect = _exec

    result = compute_intake_sla(
        conn,
        department_id=dept_id,
        sla_days=2,
        priority="CRITICAL",
        submitted_at=submitted_at,
    )
    assert result.calendar_version == "MAHARASHTRA-2026-V1"
    assert holiday_mon in result.holidays_skipped
    # Fri -> skip Sat/Sun (2) + skip Mon holiday (1) -> Tue (1) + Wed (2)
    assert result.sla_due_at.date() == date(2026, 12, 9)
    # CRITICAL ack remains 24x7 (+4 hours)
    assert result.critical_ack_due_at == datetime(2026, 12, 4, 9, 30, tzinfo=UTC)


def test_manual_intake_idempotency_and_background_classifier(monkeypatch) -> None:
    """Idempotency-Key replays existing grievance without duplicating classifier work; mismatch
    -> 409.
    """
    citizen_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    gid = uuid.uuid4()
    hist_id = uuid.uuid4()
    now = datetime.now(UTC)

    classifier_calls: list[uuid.UUID] = []
    fake_classifier = SimpleNamespace(
        classify_grievance_after_intake=lambda **kwargs: classifier_calls.append(
            kwargs["grievance_id"]
        )
    )

    idem_store: dict[str, tuple[str, uuid.UUID, str]] = {}

    class _FakeRes:
        def __init__(self, row=None, rows=None):
            self._row = row
            self._rows = rows or []

        def fetchone(self):
            return self._row

        def fetchall(self):
            return self._rows

    class _FakeConn:
        def execute(self, raw_sql: str, params=None):
            sql = " ".join(raw_sql.split())
            if (
                "SELECT payload_sha256, grievance_id, tracking_ref FROM "
                "app.grievance_intake_idempotency" in sql
            ):
                return _FakeRes(idem_store.get(str(params[1])))
            if "FROM app.user_profiles" in sql:
                return _FakeRes(("Ananya Joshi", "en"))
            if "FROM app.category_master" in sql:
                return _FakeRes(
                    (
                        "CAT-ROADS-01",
                        "Roads & Bridges",
                        "Pothole",
                        dept_id,
                        "Public Works Department",
                        False,
                        5,
                        False,
                        False,
                        "HIGH",
                        True,
                    )
                )
            if "FROM app.jurisdictions" in sql:
                return _FakeRes((jur_id, "Nanded"))
            if "FROM app.department_sla_calendars" in sql:
                return _FakeRes(("MAHARASHTRA-V1", "Asia/Kolkata", [1, 2, 3, 4, 5], False))
            if "FROM app.holiday_calendars" in sql:
                return _FakeRes(rows=[])
            if "INSERT INTO app.grievances" in sql:
                return _FakeRes((gid, str(params[0]), now, now))
            if "INSERT INTO app.grievance_status_history" in sql:
                return _FakeRes((hist_id, now))
            if "INSERT INTO app.grievance_intake_idempotency" in sql:
                idem_store[str(params[1])] = (str(params[2]), params[3], str(params[4]))
                return _FakeRes(None)
            if "app.append_audit_event" in sql or "app.enqueue_grievance_classification_job" in sql:
                return _FakeRes((uuid.uuid4(),))
            return _FakeRes(None)

        @contextmanager
        def transaction(self):
            yield

    @contextmanager
    def _fake_rls(_uid, settings=None):
        yield _FakeConn()

    from app.api.v1 import citizen as citizen_router
    from app.schemas.citizen import GrievanceDetailResponse, GrievanceStatusHistoryItem

    app = create_app(Settings(app_env="test", _env_file=None))
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=citizen_id, email="citizen@example.com"
    )
    app.dependency_overrides[citizen_router.get_intake_classifier] = lambda: fake_classifier
    client = TestClient(app)

    payload = {
        "title": "Large road crater near bus depot",
        "category_id": "CAT-ROADS-01",
        "subcategory": "Pothole",
        "description": "Deep road crater blocking two-wheeler traffic outside main depot.",
        "jurisdiction_id": str(jur_id),
        "locality": "Bus Depot Road",
    }

    with (
        patch("app.services.grievance_intake_service.open_rls_transaction", _fake_rls),
        patch(
            "app.services.citizen_service.get_citizen_grievance_detail",
            return_value=GrievanceDetailResponse(
                id=gid,
                tracking_ref="LS-2026-IDEM0001",
                title=payload["title"],
                description=payload["description"],
                category_id="CAT-ROADS-01",
                category_name="Roads & Bridges",
                subcategory="Pothole",
                department_name="Public Works Department",
                taluka_name="Nanded",
                locality=payload["locality"],
                canonical_status="SUBMITTED",
                status_label="Submitted",
                priority="HIGH",
                is_sensitive=False,
                identity_hiding=False,
                sla_days=5,
                sla_due_at=now,
                created_at=now,
                updated_at=now,
                status_history=[
                    GrievanceStatusHistoryItem(
                        id=hist_id,
                        from_status=None,
                        to_status="SUBMITTED",
                        to_status_label="Submitted",
                        actor_kind="citizen",
                        reason_code="CITIZEN_SUBMITTED",
                        safe_note="Submitted",
                        created_at=now,
                    )
                ],
                location=None,
            ),
        ),
    ):
        r1 = client.post(
            "/api/v1/grievances", json=payload, headers={"Idempotency-Key": "client-k1"}
        )
        assert r1.status_code == 201
        assert len(classifier_calls) == 1

        # Replay returns existing grievance without re-scheduling classifier
        r2 = client.post(
            "/api/v1/grievances", json=payload, headers={"Idempotency-Key": "client-k1"}
        )
        assert r2.status_code == 201
        assert r2.json()["id"] == str(gid)
        assert len(classifier_calls) == 1

        # Reusing key with mutated payload fails 409 Conflict
        mutated = {**payload, "title": "Completely different issue title"}
        r3 = client.post(
            "/api/v1/grievances", json=mutated, headers={"Idempotency-Key": "client-k1"}
        )
        assert r3.status_code == 409


def test_open_backend_service_transaction_activates_restricted_worker_role() -> None:
    """Backend service transactions explicitly switch to loksuno_service_worker & backend_worker."""
    actor_id = uuid.uuid4()
    executed: list[tuple[str, object]] = []

    class _MockConn:
        def execute(self, sql: str, params=None):
            executed.append((" ".join(sql.split()), params))
            return MagicMock()

        @contextmanager
        def transaction(self):
            yield

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    with patch("app.core.database.psycopg.connect", return_value=_MockConn()):
        with open_backend_service_transaction(
            Settings(
                database_url="postgresql://hackfusion_app:pw@localhost:5432/db", _env_file=None
            ),
            actor_user_id=actor_id,
        ):
            pass

    sql_lines = [s for s, _ in executed]
    assert any("SET LOCAL ROLE loksuno_service_worker" in s for s in sql_lines)
    assert any(
        "set_config('app.execution_context', 'backend_worker', true)" in s for s in sql_lines
    )
    assert any(p == (str(actor_id),) for _, p in executed)

    mig = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "20261204000600_phase_b_intake_idempotency_and_worker_role.sql"
    ).read_text(encoding="utf-8")
    assert "CREATE ROLE loksuno_service_worker NOLOGIN NOSUPERUSER NOBYPASSRLS" in mig
    assert "NOINHERIT" in mig
    assert "GRANT loksuno_service_worker TO hackfusion_app" in mig
    assert "REVOKE UPDATE, DELETE ON TABLE app.audit_events FROM loksuno_service_worker" in mig


def test_admin_invite_prevalidates_department_and_reports_step2_recovery(monkeypatch) -> None:
    """Invite validates dept/jurisdiction BEFORE auth invite and reports user_id if step 2 fails."""
    admin_id = uuid.uuid4()
    invited_id = uuid.uuid4()
    settings = Settings(
        supabase_url="https://example.supabase.co",
        supabase_project_ref="example",
        supabase_publishable_key="sb_publishable_test",
        supabase_secret_key="sb_secret_test",
        database_url="postgresql://hackfusion_app:pw@localhost:5432/db",
        _env_file=None,
    )
    app = create_app(settings)
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=admin_id, email="admin@loksuno.gov.in"
    )
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)

    invite_called = {"count": 0}
    mode = {"valid_dept": False, "step2_fail": False}

    @contextmanager
    def _admin_tx(_uid, settings=None, role="authenticated"):
        conn = MagicMock()

        def _exec(sql: str, params=None):
            res = MagicMock()
            if "FROM app.platform_admins" in sql:
                res.fetchone.return_value = (True,)
            elif "FROM app.departments" in sql:
                res.fetchone.return_value = (
                    (uuid.uuid4(), uuid.uuid4()) if mode["valid_dept"] else None
                )
            elif "app.admin_appoint_officer" in sql:
                if mode["step2_fail"]:
                    raise errors.RaiseException("Jurisdiction capacity limit reached")
                res.fetchone.return_value = (uuid.uuid4(),)
            return res

        conn.execute.side_effect = _exec
        yield conn

    def _fake_post(*args, **kwargs):
        invite_called["count"] += 1
        return SimpleNamespace(status_code=200, json=lambda: {"id": str(invited_id)})

    monkeypatch.setattr("app.services.admin_service.open_rls_transaction", _admin_tx)
    monkeypatch.setattr("app.services.admin_service.httpx.post", _fake_post)

    # 1. Invalid department/jurisdiction fails BEFORE sending invite
    r_bad = client.post(
        "/api/v1/admin/officers/invite",
        json={
            "email": "bad.dept@example.com",
            "source_department_id": "UNKNOWN",
            "jurisdiction_code": "UNKNOWN",
        },
    )
    assert r_bad.status_code == 422
    assert invite_called["count"] == 0

    # 2. Valid dept -> invite succeeds -> step-2 failure reports created user_id explicitly
    mode["valid_dept"] = True
    mode["step2_fail"] = True
    r_partial = client.post(
        "/api/v1/admin/officers/invite",
        json={
            "email": "partial.officer@example.com",
            "source_department_id": "DEPT-WATER",
            "jurisdiction_code": "NANDED",
        },
    )
    assert r_partial.status_code == 422
    assert invite_called["count"] == 1
    assert str(invited_id) in r_partial.json()["detail"]
    assert "Appoint Existing Officer" in r_partial.json()["detail"]
