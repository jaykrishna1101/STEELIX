"""Phase 5A security, role-fencing, governance authorization, and cleanup tests."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from psycopg import errors as pg_errors

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.jobs.workflow_worker import PostgresWorkflowWorker
from app.main import create_app


def _make_client(
    user_id: uuid.UUID | None = None, email: str = "actor@nanded.gov.in"
) -> TestClient:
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
            email=email,
        )
    return TestClient(app)


# ---------------------------------------------------------------------------
# BL-07: Access Hierarchy, Provisioning, Self-Escalation & Migration Contract
# ---------------------------------------------------------------------------


def test_bl07_migration_enforces_promote_demote_cleanup_locks_and_rls() -> None:
    mig = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "20261213000100_phase5_access_hierarchy_and_governance_fixes.sql"
    )
    sql = mig.read_text(encoding="utf-8")
    assert "pg_advisory_xact_lock" in sql
    assert "p_target_user_id = v_actor_id" in sql
    assert "PROMOTE requires an existing active lower-tier assignment" in sql
    assert "DEMOTE requires an existing active higher-tier assignment" in sql
    assert "AND department_id = p_department_id" in sql
    assert "ERRCODE = 'P0002'" in sql
    assert "app.is_platform_admin(app.current_actor_id())" in sql
    for tbl in ("staff_provisioning_audit", "retention_holds", "retention_execution_logs"):
        assert tbl in sql


def test_bl07_denies_self_modification_supervisor_and_handles_missing_revoke() -> None:
    admin_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    client = _make_client(admin_id)

    # 1. Self-modification / self-escalation blocked cleanly with 403 before DB call
    self_res = client.post(
        "/api/v1/access/provision-staff",
        json={
            "target_user_id": str(admin_id),
            "assigned_role": "admin",
            "department_id": str(dept_id),
            "action": "PROMOTE",
            "reason": "Self escalation attempt",
        },
    )
    assert self_res.status_code == 403

    # 2. Supervisor without admin role is denied provisioning (403)
    class _SupervisorCursor:
        def __init__(self) -> None:
            self._sql = ""

        def __enter__(self) -> _SupervisorCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._sql = sql

        def fetchone(self):
            return (False,)

        def fetchall(self):
            return [("supervisor",)]

    class _SupervisorConn:
        def cursor(self) -> _SupervisorCursor:
            return _SupervisorCursor()

    @contextmanager
    def _sup_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_SupervisorConn]:
        yield _SupervisorConn()

    target_id = uuid.uuid4()
    with patch("app.features.access_hierarchy.service.open_rls_transaction", _sup_rls):
        sup_res = client.post(
            "/api/v1/access/provision-staff",
            json={
                "target_user_id": str(target_id),
                "assigned_role": "supervisor",
                "department_id": str(dept_id),
                "action": "ASSIGN",
                "reason": "Supervisor attempting provisioning",
            },
        )
    assert sup_res.status_code == 403

    # 3. REVOKE returning NULL or NoDataFound returns 404 instead of 200 OK
    class _MissingRevokeCursor:
        def __init__(self) -> None:
            self._sql = ""

        def __enter__(self) -> _MissingRevokeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._sql = sql
            if "admin_provision_staff_role" in sql:
                raise pg_errors.NoDataFound("No active staff assignment found.")

        def fetchone(self):
            if "FROM app.platform_admins" in self._sql:
                return (True,)
            return None

        def fetchall(self):
            return []

    class _MissingRevokeConn:
        def cursor(self) -> _MissingRevokeCursor:
            return _MissingRevokeCursor()

    @contextmanager
    def _admin_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_MissingRevokeConn]:
        yield _MissingRevokeConn()

    with patch("app.features.access_hierarchy.service.open_rls_transaction", _admin_rls):
        revoke_404 = client.post(
            "/api/v1/access/provision-staff",
            json={
                "target_user_id": str(target_id),
                "assigned_role": "officer",
                "department_id": str(dept_id),
                "action": "REVOKE",
                "reason": "Revoke absent assignment",
            },
        )
    assert revoke_404.status_code == 404


def test_bl07_audit_rls_failure_fails_closed_instead_of_200_migration_pending() -> None:
    admin_id = uuid.uuid4()
    target_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    client = _make_client(admin_id)

    class _BrokenAuditCursor:
        def __init__(self) -> None:
            self._sql = ""

        def __enter__(self) -> _BrokenAuditCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._sql = sql
            if "INSERT INTO app.staff_provisioning_audit" in sql:
                raise pg_errors.InsufficientPrivilege("rls violation")

        def fetchone(self):
            if "FROM app.platform_admins" in self._sql:
                return (True,)
            if "app.admin_provision_staff_role" in self._sql:
                return (uuid.uuid4(),)
            return None

        def fetchall(self):
            return []

    class _BrokenAuditConn:
        def cursor(self) -> _BrokenAuditCursor:
            return _BrokenAuditCursor()

    @contextmanager
    def _rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_BrokenAuditConn]:
        yield _BrokenAuditConn()

    with patch("app.features.access_hierarchy.service.open_rls_transaction", _rls):
        res = client.post(
            "/api/v1/access/provision-staff",
            json={
                "target_user_id": str(target_id),
                "assigned_role": "supervisor",
                "department_id": str(dept_id),
                "action": "ASSIGN",
                "reason": "Assign supervisor cleanly",
            },
        )
    assert res.status_code == 403


# ---------------------------------------------------------------------------
# BL-08: Retention, Notifications & Anonymisation Authorization & Failure Semantics
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("role_rows", [[], [("officer", uuid.uuid4(), uuid.uuid4())]])
def test_bl08_retention_routes_reject_citizen_and_ordinary_officer_with_403(
    role_rows: list[tuple[object, ...]],
) -> None:
    actor_id = uuid.uuid4()
    g_id = uuid.uuid4()
    client = _make_client(actor_id)

    class _DenyCursor:
        def __init__(self) -> None:
            self._sql = ""

        def __enter__(self) -> _DenyCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._sql = sql

        def fetchone(self):
            if "FROM app.platform_admins" in self._sql:
                return (False,)
            return None

        def fetchall(self):
            return role_rows

    class _DenyConn:
        def cursor(self) -> _DenyCursor:
            return _DenyCursor()

    @contextmanager
    def _deny_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_DenyConn]:
        yield _DenyConn()

    with patch("app.features.retention_policies.service.open_rls_transaction", _deny_rls):
        assert client.get("/api/v1/retention/policies").status_code == 403
        assert (
            client.post(
                "/api/v1/retention/simulate", json={"data_category": "EVIDENCE_ATTACHMENTS"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/retention/execute", json={"data_category": "EVIDENCE_ATTACHMENTS"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/retention/legal-hold",
                json={
                    "grievance_id": str(g_id),
                    "hold_reason": "Unauthorized hold test",
                    "is_active": True,
                },
            ).status_code
            == 403
        )
        assert client.get("/api/v1/retention/legal-holds").status_code == 403
        assert client.post("/api/v1/retention/cleanup-staged").status_code == 403


def test_bl08_retention_errors_never_return_200_migration_pending() -> None:
    actor_id = uuid.uuid4()
    g_id = uuid.uuid4()
    client = _make_client(actor_id)

    class _RlsFailCursor:
        def __init__(self) -> None:
            self._sql = ""

        def __enter__(self) -> _RlsFailCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._sql = sql
            if (
                "UPDATE app.grievance_attachments" in sql
                or "INSERT INTO app.retention_holds" in sql
                or "FROM app.retention_holds WHERE is_active" in sql
            ):
                raise pg_errors.InsufficientPrivilege("rls policy failed")

        def fetchone(self):
            if "FROM app.platform_admins" in self._sql:
                return (True,)
            return (0,)

        def fetchall(self):
            return []

    class _RlsFailConn:
        def cursor(self) -> _RlsFailCursor:
            return _RlsFailCursor()

    @contextmanager
    def _rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_RlsFailConn]:
        yield _RlsFailConn()

    with patch("app.features.retention_policies.service.open_rls_transaction", _rls):
        assert client.get("/api/v1/retention/policies").status_code == 403
        assert (
            client.post(
                "/api/v1/retention/execute", json={"data_category": "EVIDENCE_ATTACHMENTS"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/retention/legal-hold",
                json={"grievance_id": str(g_id), "hold_reason": "Audit check", "is_active": True},
            ).status_code
            == 403
        )


def test_bl08_notifications_enforces_staff_vs_citizen_vs_officer_suppression() -> None:
    actor_id = uuid.uuid4()
    dept_a = uuid.uuid4()
    dept_b = uuid.uuid4()
    client = _make_client(actor_id)

    # 1. Citizen denied all notification outbox / suppression routes
    class _CitizenCursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def execute(self, sql: str, params: object = None) -> None:
            return None

        def fetchone(self):
            return (False,)

        def fetchall(self):
            return []

    class _CitizenConn:
        def cursor(self):
            return _CitizenCursor()

    @contextmanager
    def _cit_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_CitizenConn]:
        yield _CitizenConn()

    with patch("app.features.notifications.service.open_rls_transaction", _cit_rls):
        assert client.get("/api/v1/notifications/outbox").status_code == 403
        assert client.get("/api/v1/notifications/suppressions").status_code == 403
        assert client.post("/api/v1/notifications/dispatch-outbox").status_code == 403
        assert (
            client.post(
                "/api/v1/notifications/suppress",
                json={"email": "x@example.com", "reason": "No permission"},
            ).status_code
            == 403
        )

    # 2. Officer can view own-dept outbox, but cross-dept enqueue & suppress write are denied
    executed_queries: list[str] = []

    class _OfficerCursor:
        def __init__(self) -> None:
            self._sql = ""

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._sql = sql
            executed_queries.append(" ".join(sql.split()))

        def fetchone(self):
            if "FROM app.platform_admins" in self._sql:
                return (False,)
            return None

        def fetchall(self):
            if "FROM app.staff_assignments" in self._sql:
                return [("officer", dept_a, uuid.uuid4())]
            return []

    class _OfficerConn:
        def cursor(self):
            return _OfficerCursor()

    @contextmanager
    def _off_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_OfficerConn]:
        yield _OfficerConn()

    with patch("app.features.notifications.service.open_rls_transaction", _off_rls):
        assert client.get("/api/v1/notifications/outbox").status_code == 200
        assert any("WHERE department_id = ANY" in q for q in executed_queries)
        assert (
            client.post(
                "/api/v1/notifications/enqueue",
                json={
                    "recipient_email": "c@example.com",
                    "subject": "Hi",
                    "body_text": "Update",
                    "idempotency_key": "k-cross-dept-1",
                    "department_id": str(dept_b),
                },
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/notifications/suppress",
                json={"email": "c@example.com", "reason": "Officer cannot suppress globally"},
            ).status_code
            == 403
        )


def test_bl08_privacy_projection_blocks_non_staff_platform_admin_and_cross_scope() -> None:
    actor_id = uuid.uuid4()
    dept_case = uuid.uuid4()
    dept_other = uuid.uuid4()
    juris_case = uuid.uuid4()
    juris_other = uuid.uuid4()
    g_id = uuid.uuid4()
    now = datetime.now(UTC)
    client = _make_client(actor_id)

    def _run_with_assignments(assignments: list[tuple[object, ...]], *, is_sensitive: bool = False):
        class _Cur:
            def __init__(self) -> None:
                self._sql = ""

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def execute(self, sql: str, params: object = None) -> None:
                self._sql = sql

            def fetchall(self):
                return assignments

            def fetchone(self):
                if "FROM app.grievances" in self._sql:
                    return (
                        g_id,
                        "LS-2026-SCOPE1",
                        "Broken Drain",
                        "IN_PROGRESS",
                        "HIGH",
                        "Drainage",
                        "Main Road",
                        "Nanded",
                        is_sensitive,
                        False,
                        now,
                        now,
                        dept_case,
                        juris_case,
                    )
                return None

        class _Conn:
            def cursor(self):
                return _Cur()

        @contextmanager
        def _rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_Conn]:
            yield _Conn()

        with patch("app.features.identity_anonymisation.service.open_rls_transaction", _rls):
            return client.get("/api/v1/privacy/anonymised-grievance/LS-2026-SCOPE1")

    # Citizen or pure platform_admin without staff_assignments -> 403
    assert _run_with_assignments([]).status_code == 403
    # Cross-department officer -> 403
    assert _run_with_assignments([("officer", dept_other, juris_case)]).status_code == 403
    # Cross-jurisdiction officer -> 403
    assert _run_with_assignments([("officer", dept_case, juris_other)]).status_code == 403
    # Ordinary officer on sensitive grievance -> 403
    assert (
        _run_with_assignments([("officer", dept_case, juris_case)], is_sensitive=True).status_code
        == 403
    )
    # Valid in-scope officer on non-sensitive grievance -> 200 (Phase 3 preserved)
    assert _run_with_assignments([("officer", dept_case, juris_case)]).status_code == 200
    # Department supervisor on sensitive grievance in own department -> 200
    assert (
        _run_with_assignments([("supervisor", dept_case, None)], is_sensitive=True).status_code
        == 200
    )


def test_lifecycle_hold_protects_evidence_and_worker_runs_cleanup_hook(monkeypatch) -> None:
    admin_id = uuid.uuid4()
    g_id = uuid.uuid4()
    client = _make_client(admin_id)
    sql_log: list[str] = []

    class _HoldCursor:
        def __init__(self) -> None:
            self._sql = ""
            self.rowcount = 1

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._sql = sql
            sql_log.append(" ".join(sql.split()))

        def fetchone(self):
            if "FROM app.platform_admins" in self._sql:
                return (True,)
            return None

        def fetchall(self):
            return []

    class _HoldConn:
        def cursor(self):
            return _HoldCursor()

    @contextmanager
    def _hold_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_HoldConn]:
        yield _HoldConn()

    with patch("app.features.retention_policies.service.open_rls_transaction", _hold_rls):
        res = client.post(
            "/api/v1/retention/legal-hold",
            json={
                "grievance_id": str(g_id),
                "hold_reason": "Protect lifecycle resolution evidence under inquiry",
                "is_active": True,
            },
        )
    assert res.status_code == 200
    assert any(
        "UPDATE app.grievance_lifecycle_evidence SET legal_hold_protected = true" in q
        for q in sql_log
    )

    # Worker maintenance sweep executes on interval when enabled
    cleanup_calls: list[int] = []
    worker = PostgresWorkflowWorker(
        Settings(app_env="test", _env_file=None),
        staged_cleanup_interval_seconds=60.0,
    )
    monkeypatch.setattr(
        "app.features.department_ai.operations_repository.PostgresOperationsRepository.activate_due_department_splits",
        lambda _self: [],
    )
    monkeypatch.setattr(worker, "claim_next_job", lambda: None)
    monkeypatch.setattr(
        worker,
        "run_staged_evidence_cleanup",
        lambda: cleanup_calls.append(1) or 0,
    )
    worker.run_once(max_jobs=1)
    worker.run_once(max_jobs=1)  # Second immediate call throttled by 60s interval
    assert len(cleanup_calls) == 1


def test_overlapping_legal_holds_release_only_target_hold_and_preserve_protection() -> None:
    """Releasing one hold_id targets only that row and re-evaluates remaining active holds."""
    admin_id = uuid.uuid4()
    g_id = uuid.uuid4()
    hold_1 = uuid.uuid4()
    client = _make_client(admin_id)
    executed: list[tuple[str, object]] = []

    class _OverlapCursor:
        def __init__(self) -> None:
            self._sql = ""
            self.rowcount = 1

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._sql = sql
            executed.append((" ".join(sql.split()), params))

        def fetchone(self):
            if "FROM app.platform_admins" in self._sql:
                return (True,)
            return None

        def fetchall(self):
            return []

    class _OverlapConn:
        def cursor(self):
            return _OverlapCursor()

    @contextmanager
    def _overlap_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_OverlapConn]:
        yield _OverlapConn()

    with patch("app.features.retention_policies.service.open_rls_transaction", _overlap_rls):
        res = client.post(
            "/api/v1/retention/legal-hold",
            json={
                "grievance_id": str(g_id),
                "hold_id": str(hold_1),
                "hold_reason": "Release first hold while secondary hold remains active",
                "is_active": False,
            },
        )
    assert res.status_code == 200
    assert res.json()["hold_id"] == str(hold_1)
    release_stmt = [
        (sql, params)
        for sql, params in executed
        if "UPDATE app.retention_holds SET is_active = false" in sql
    ]
    assert len(release_stmt) == 1
    assert "WHERE id = %s AND grievance_id = %s AND is_active = true" in release_stmt[0][0]
    assert release_stmt[0][1] == (hold_1, g_id)
    assert any(
        "legal_hold_protected = EXISTS ( SELECT 1 FROM app.retention_holds h" in sql
        for sql, _ in executed
    )


def test_post_hold_staged_evidence_sets_hold_flag_and_cleanup_handles_concurrent_hold() -> None:
    """Staged lifecycle evidence inherits grievance holds; cleanup skips concurrent holds."""
    from io import BytesIO

    from PIL import Image

    from app.services import lifecycle_evidence_service

    officer_id = uuid.uuid4()
    citizen_id = uuid.uuid4()
    g_id = uuid.uuid4()
    attempt_id = uuid.uuid4()
    settings = Settings(app_env="test", _env_file=None)

    buf = BytesIO()
    Image.new("RGB", (32, 32), (10, 80, 140)).save(buf, format="PNG")
    png_bytes = buf.getvalue()

    res_sql: list[str] = []

    class _StageConn:
        _supports_lifecycle_evidence = True

        def __init__(self, row_tuple: tuple[object, ...], count_rows: bool = True) -> None:
            self._row = row_tuple
            self._count_rows = count_rows
            self._step = 0

        def execute(self, sql: str, params: object = None) -> _StageConn:
            res_sql.append(" ".join(sql.split()))
            self._step += 1
            return self

        def fetchone(self):
            if self._step == 1:
                return (True,)
            if self._step == 2:
                return (attempt_id, g_id, officer_id, "PENDING")
            if self._step == 3:
                return None
            return self._row

        def fetchall(self):
            return []

    now = datetime.now(UTC)
    res_row = (
        uuid.uuid4(),
        g_id,
        "RESOLUTION_EVIDENCE",
        attempt_id,
        None,
        officer_id,
        "officer",
        "proof.png",
        "image/png",
        "image",
        len(png_bytes),
        "abc",
        True,
        True,
        32,
        32,
        "STAFF_ONLY_STAGED",
        "STAGED",
        now,
        None,
    )

    stage_rls_calls = {"n": 0}

    @contextmanager
    def _res_rls(_uid: uuid.UUID, settings: Settings | None = None):
        stage_rls_calls["n"] += 1
        if stage_rls_calls["n"] == 1:
            yield _StageConn(res_row)
        else:

            class _InsertConn:
                def execute(self, sql: str, params: object = None) -> _InsertConn:
                    res_sql.append(" ".join(sql.split()))
                    return self

                def fetchone(self):
                    return res_row

            yield _InsertConn()

    with (
        patch.object(
            lifecycle_evidence_service,
            "_authorize_officer_grievance",
            return_value=(g_id, "Leak", "Details", "officer"),
        ),
        patch.object(lifecycle_evidence_service, "open_rls_transaction", _res_rls),
        patch.object(lifecycle_evidence_service, "upload_storage_object_server_side"),
    ):
        lifecycle_evidence_service.stage_resolution_evidence(
            actor=AuthenticatedCitizen(user_id=officer_id, email="off@gov.in"),
            ref_or_id=str(g_id),
            attempt_id=attempt_id,
            raw_bytes=png_bytes,
            raw_filename="proof.png",
            declared_mime_type="image/png",
            settings=settings,
        )

    assert any(
        "INSERT INTO app.grievance_lifecycle_evidence" in q and "legal_hold_protected" in q
        for q in res_sql
    )

    # Also verify dispute staging propagates legal_hold_protected
    dispute_sql: list[str] = []

    class _DisputeStageConn:
        _supports_lifecycle_evidence = True

        def __init__(self, row_tuple: tuple[object, ...]) -> None:
            self._row = row_tuple
            self._step = 0

        def execute(self, sql: str, params: object = None) -> _DisputeStageConn:
            dispute_sql.append(" ".join(sql.split()))
            self._step += 1
            return self

        def fetchone(self):
            if self._step == 1:
                return (True,)
            if self._step == 2:
                return (g_id, "LS-2026-D1", "RESOLVED")
            if self._step in {3, 4}:
                return None
            return self._row

        def fetchall(self):
            return []

    dispute_row = (
        uuid.uuid4(),
        g_id,
        "DISPUTE_EVIDENCE",
        None,
        None,
        citizen_id,
        "citizen",
        "counter.png",
        "image/png",
        "image",
        len(png_bytes),
        "def",
        True,
        True,
        32,
        32,
        "CITIZEN_OWNER_STAGED",
        "STAGED",
        now,
        None,
    )

    disp_rls_calls = {"n": 0}

    @contextmanager
    def _disp_rls(_uid: uuid.UUID, settings: Settings | None = None):
        disp_rls_calls["n"] += 1
        if disp_rls_calls["n"] == 1:
            yield _DisputeStageConn(dispute_row)
        else:

            class _DispInsertConn:
                def execute(self, sql: str, params: object = None) -> _DispInsertConn:
                    dispute_sql.append(" ".join(sql.split()))
                    return self

                def fetchone(self):
                    return dispute_row

            yield _DispInsertConn()

    with (
        patch.object(lifecycle_evidence_service, "open_rls_transaction", _disp_rls),
        patch.object(lifecycle_evidence_service, "upload_storage_object_server_side"),
    ):
        lifecycle_evidence_service.stage_dispute_evidence(
            citizen=AuthenticatedCitizen(user_id=citizen_id, email="c@example.com"),
            ref_or_id=str(g_id),
            raw_bytes=png_bytes,
            raw_filename="counter.png",
            declared_mime_type="image/png",
            settings=settings,
        )

    assert any(
        "INSERT INTO app.grievance_lifecycle_evidence" in q and "legal_hold_protected" in q
        for q in dispute_sql
    )

    # Concurrent finalization or hold during cleanup returns rowcount=0 and is counted as skipped
    ev_race = uuid.uuid4()

    class _RaceCleanupRes:
        def __init__(self, rows: object = None, rowcount: int = 1) -> None:
            self._rows = rows
            self.rowcount = rowcount

        def fetchone(self):
            return self._rows

        def fetchall(self):
            return self._rows if isinstance(self._rows, list) else []

    class _RaceCleanupConn:
        _supports_lifecycle_evidence = True

        def __init__(self) -> None:
            self._step = 0

        def execute(self, sql: str, params: object = None) -> _RaceCleanupRes:
            self._step += 1
            if self._step == 1:
                return _RaceCleanupRes((True,))
            if self._step == 2:
                return _RaceCleanupRes(
                    [(ev_race, g_id, "Greviance_uploads", "lifecycle/race.png", False)]
                )
            return _RaceCleanupRes(None, rowcount=0)

    @contextmanager
    def _race_tx(_settings: Settings, **_k: object):
        yield _RaceCleanupConn()

    with patch.object(lifecycle_evidence_service, "open_backend_service_transaction", _race_tx):
        race_summary = lifecycle_evidence_service.cleanup_expired_staged_lifecycle_evidence(
            settings=settings,
            delete_fn=lambda **_k: None,
        )

    assert race_summary.cleaned_count == 0
    assert race_summary.skipped_hold_count == 1
    assert race_summary.storage_errors == 0
