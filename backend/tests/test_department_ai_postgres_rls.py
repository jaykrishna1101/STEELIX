"""PostgreSQL repository, RLS isolation, and migration verification tests.

Includes:
1. Always-on migration & PostgresDepartmentAiRepository contract tests (via mocked
   open_rls_transaction) checking atomic FOR UPDATE locking, 409 conflicts,
   audit correlation, and SQL-level staff capability sanitization.
2. Live isolated PostgreSQL RLS + concurrent transaction race tests gated on
   TEST_POSTGRES_URL (never points at hosted Supabase production DATABASE_URL).
"""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.department_ai import repository as repo_mod
from app.features.department_ai.repository import PostgresDepartmentAiRepository
from app.features.department_ai.schemas import (
    DepartmentEmployeeDraftInput,
    EscalationPolicy,
    OperationalLimits,
    ToolGrantInput,
)

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
PHASE1_MIGRATION = MIGRATIONS_DIR / "20261203000100_department_ai_employees.sql"

LOCAL_TEST_PG_MIGRATION_URL = os.environ.get("LOCAL_TEST_POSTGRES_MIGRATION_URL")
LOCAL_TEST_PG_APP_URL = os.environ.get("LOCAL_TEST_POSTGRES_APP_URL")
REQUIRES_LOCAL_PG = pytest.mark.skipif(
    not (LOCAL_TEST_PG_MIGRATION_URL and LOCAL_TEST_PG_APP_URL),
    reason=(
        "LOCAL_TEST_POSTGRES_MIGRATION_URL / LOCAL_TEST_POSTGRES_APP_URL not set; "
        "isolated live PostgreSQL execution skipped."
    ),
)


def test_phase1_migration_enforces_sanitized_staff_access_and_immutability() -> None:
    sql = PHASE1_MIGRATION.read_text(encoding="utf-8")

    # Direct table access to revisions & draft employees must remain admin-only
    assert "DROP POLICY IF EXISTS department_agent_revisions_staff_select" in sql
    assert "CREATE POLICY department_agent_revisions_staff_select" not in sql
    assert "CREATE POLICY department_agents_staff_select" not in sql

    # Sanitized capability projection RPC must exist with least-privilege execute grant
    assert "CREATE OR REPLACE FUNCTION app.get_department_published_capabilities" in sql
    assert (
        "REVOKE ALL ON FUNCTION app.get_department_published_capabilities(uuid) FROM PUBLIC, anon"
        in sql
    )
    assert (
        "GRANT EXECUTE ON FUNCTION app.get_department_published_capabilities(uuid) TO authenticated"
        in sql
    )

    # Sensitive draft/admin fields must not be projected by staff function
    fn_block = sql.split("CREATE OR REPLACE FUNCTION app.get_department_published_capabilities")[1]
    assert "secret_ref" not in fn_block
    assert "endpoint_ref" not in fn_block
    assert "effective_prompt_preview" not in fn_block
    assert "r.config_snapshot->>'instructions'" not in fn_block

    # Revisions retain immutable triggers + source_draft_version tracking
    assert "trg_department_agent_revisions_immutable" in sql
    assert "source_draft_version integer NOT NULL" in sql


class _RecordingCursor:
    def __init__(self, responses: list[Any], executed: list[tuple[str, Any]]) -> None:
        self._responses = responses
        self._executed = executed
        self._current: Any = None

    def __enter__(self) -> _RecordingCursor:
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def execute(self, sql: str, params: Any = None) -> None:
        self._executed.append((" ".join(sql.split()), params))
        if self._responses:
            self._current = self._responses.pop(0)
        else:
            self._current = None

    def fetchone(self) -> Any:
        return self._current

    def fetchall(self) -> list[Any]:
        return list(self._current or [])


class _RecordingConn:
    def __init__(self, responses: list[Any], executed: list[tuple[str, Any]]) -> None:
        self._responses = responses
        self._executed = executed

    def cursor(self) -> _RecordingCursor:
        return _RecordingCursor(self._responses, self._executed)

    def execute(self, sql: str, params: Any = None) -> _RecordingCursor:
        cur = self.cursor()
        cur.execute(sql, params)
        return cur


def test_postgres_repo_locks_draft_atomically_and_rejects_stale_version(monkeypatch) -> None:
    admin_id = uuid4()
    dept_id = uuid4()
    agent_id = uuid4()
    jur_id = uuid4()
    rev_id = uuid4()
    now = datetime.now(UTC)
    executed: list[tuple[str, Any]] = []

    # 1. Stale draft_version under FOR UPDATE lock raises 409 before reading grants
    stale_responses = [
        (True,),  # _require_active_platform_admin
        [(jur_id, "NANDED", "Nanded", "TALUKA")],  # jurisdictions
        [(dept_id, jur_id)],  # department_jurisdictions
        [(dept_id, "D001", "Water Supply", "Potable water", "TALUKA", True)],  # departments
        [],  # category_master
        (
            agent_id,
            dept_id,
            None,
            None,
            "Water AI",
            "Assist water team.",
            "Escalate leaks.",
            "google_gemini",
            "gemini-2.5-flash",
            "department_all",
            [],
            0.2,
            ["grievance_triage"],
            {},
            {},
            "draft",
            None,
            3,  # locked DB draft_version == 3
            admin_id,
            now,
            now,
        ),
    ]

    @contextmanager
    def _fake_tx_stale(
        user_id: UUID, settings: Settings | None = None, role: str = "authenticated"
    ):
        yield _RecordingConn(stale_responses, executed)

    monkeypatch.setattr(repo_mod, "open_rls_transaction", _fake_tx_stale)
    pg_repo = PostgresDepartmentAiRepository(Settings(database_url="postgresql://unused"))

    with pytest.raises(HTTPException) as exc_info:
        pg_repo.publish_employee_revision(
            admin_id,
            "admin@loksuno.gov.in",
            dept_id,
            expected_draft_version=2,
            publish_note="Stale publish attempt",
        )
    assert exc_info.value.status_code == 409
    assert any("FOR UPDATE" in sql for sql, _ in executed)
    assert not any("INSERT INTO app.department_agent_revisions" in sql for sql, _ in executed)

    # 2. Matching expected_draft_version executes snapshot + insert + update + audit in ONE tx
    executed.clear()
    agent_row = (
        agent_id,
        dept_id,
        None,
        None,
        "Water AI",
        "Assist water team.",
        "Escalate leaks.",
        "google_gemini",
        "gemini-2.5-flash",
        "department_all",
        [],
        0.2,
        ["grievance_triage"],
        {},
        {},
        "draft",
        None,
        3,
        admin_id,
        now,
        now,
    )
    rev_row = (
        rev_id,
        agent_id,
        dept_id,
        1,
        3,
        {"employee_name": "Water AI"},
        "a" * 64,
        "Initial publish",
        admin_id,
        "admin@loksuno.gov.in",
        now,
    )
    valid_responses = [
        (True,),  # admin check
        [(jur_id, "NANDED", "Nanded", "TALUKA")],
        [(dept_id, jur_id)],
        [(dept_id, "D001", "Water Supply", "Potable water", "TALUKA", True)],
        [],
        agent_row,  # SELECT ... FROM app.department_agents ... FOR UPDATE
        [(uuid4(), "case.get", "allow", [], {})],  # grants in locked hydrate
        [],  # connectors in locked hydrate
        (1,),  # next revision_number
        rev_row,  # INSERT INTO app.department_agent_revisions RETURNING ...
        (*agent_row[:15], "active", rev_id, 3, admin_id, now, now),  # UPDATE department_agents
        None,  # SELECT app.append_audit_event(...)
        [(uuid4(), "case.get", "allow", [], {})],  # final hydrate grants
        [],  # final hydrate connectors
        rev_row,  # final hydrate active_rev
    ]
    tx_count = 0

    @contextmanager
    def _fake_tx_valid(
        user_id: UUID, settings: Settings | None = None, role: str = "authenticated"
    ):
        nonlocal tx_count
        tx_count += 1
        yield _RecordingConn(valid_responses, executed)

    monkeypatch.setattr(repo_mod, "open_rls_transaction", _fake_tx_valid)
    updated, published_rev = pg_repo.publish_employee_revision(
        admin_id,
        "admin@loksuno.gov.in",
        dept_id,
        expected_draft_version=3,
        publish_note="Initial publish",
    )
    assert tx_count == 1
    assert published_rev.source_draft_version == 3
    assert updated.active_published_revision_id == rev_id
    lock_idx = next(i for i, (s, _) in enumerate(executed) if "FOR UPDATE" in s)
    insert_idx = next(
        i for i, (s, _) in enumerate(executed) if "INSERT INTO app.department_agent_revisions" in s
    )
    audit_idx = next(i for i, (s, _) in enumerate(executed) if "append_audit_event" in s)
    assert lock_idx < insert_idx < audit_idx


def test_postgres_repo_staff_uses_sanitized_rpc_and_maps_42501_to_403(monkeypatch) -> None:
    officer_id = uuid4()
    dept_id = uuid4()
    executed: list[tuple[str, Any]] = []

    class _PrivilegeErrorCursor:
        def __enter__(self) -> _PrivilegeErrorCursor:
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def execute(self, sql: str, params: Any = None) -> None:
            executed.append((" ".join(sql.split()), params))
            raise psycopg.errors.InsufficientPrivilege("Access denied by SQL guard")

    class _PrivilegeErrorConn:
        def cursor(self) -> _PrivilegeErrorCursor:
            return _PrivilegeErrorCursor()

    @contextmanager
    def _fake_tx_denied(
        user_id: UUID, settings: Settings | None = None, role: str = "authenticated"
    ):
        yield _PrivilegeErrorConn()

    monkeypatch.setattr(repo_mod, "open_rls_transaction", _fake_tx_denied)
    pg_repo = PostgresDepartmentAiRepository(Settings(database_url="postgresql://unused"))

    with pytest.raises(HTTPException) as exc_info:
        pg_repo.list_staff_published_capabilities(officer_id, department_id=dept_id)
    assert exc_info.value.status_code == 403
    assert any("app.get_department_published_capabilities" in sql for sql, _ in executed)
    assert not any("FROM app.department_agent_revisions" in sql for sql, _ in executed)


@REQUIRES_LOCAL_PG
def test_real_postgres_rls_concurrency_and_restart_persistence() -> None:
    """Real PostgreSQL RLS, concurrency race, and immutability checks on isolated DB."""
    assert LOCAL_TEST_PG_MIGRATION_URL is not None and LOCAL_TEST_PG_APP_URL is not None
    admin_id = uuid4()
    officer_water_id = uuid4()
    officer_water_other_jur_id = uuid4()
    inactive_officer_id = uuid4()

    # Apply Phase 1 migration idempotently and verify hackfusion_app role lacks BYPASSRLS
    with psycopg.connect(LOCAL_TEST_PG_MIGRATION_URL) as mig_conn:
        with mig_conn.transaction():
            mig_conn.execute(PHASE1_MIGRATION.read_text(encoding="utf-8"))

    with psycopg.connect(LOCAL_TEST_PG_APP_URL) as role_conn:
        row = role_conn.execute(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        ).fetchone()
        assert row == (False, False)

    with psycopg.connect(LOCAL_TEST_PG_MIGRATION_URL) as mig_conn:
        with mig_conn.transaction():
            for uid in (
                admin_id,
                officer_water_id,
                officer_water_other_jur_id,
                inactive_officer_id,
            ):
                mig_conn.execute(
                    """
                    INSERT INTO auth.users (
                        id, instance_id, aud, role, email, created_at, updated_at
                    )
                    VALUES (%s, '00000000-0000-0000-0000-000000000000',
                            'authenticated', 'authenticated', %s, now(), now())
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (uid, f"pg-test-{uid}@example.invalid"),
                )
            mig_conn.execute(
                """
                INSERT INTO app.platform_admins (user_id, is_active)
                VALUES (%s, true)
                ON CONFLICT (user_id) DO UPDATE SET is_active = true
                """,
                (admin_id,),
            )
            dept_rows = mig_conn.execute(
                "SELECT id FROM app.departments ORDER BY source_department_id ASC LIMIT 2"
            ).fetchall()
            assert len(dept_rows) == 2
            dept_a, dept_b = dept_rows[0][0], dept_rows[1][0]
            jurs_a = [
                r[0]
                for r in mig_conn.execute(
                    """
                    SELECT jurisdiction_id
                    FROM app.department_jurisdictions
                    WHERE department_id = %s
                    LIMIT 2
                    """,
                    (dept_a,),
                ).fetchall()
            ]
            assert len(jurs_a) >= 1
            jur_1 = jurs_a[0]
            jur_other = jurs_a[1] if len(jurs_a) > 1 else None
            mig_conn.execute(
                """
                INSERT INTO app.staff_assignments (
                    user_id, role, department_id, jurisdiction_id, is_active
                )
                VALUES (%s, 'officer', %s, %s, true),
                       (%s, 'officer', %s, NULL, false)
                """,
                (officer_water_id, dept_a, jur_1, inactive_officer_id, dept_a),
            )
            if jur_other is not None:
                mig_conn.execute(
                    """
                    INSERT INTO app.staff_assignments (
                        user_id, role, department_id, jurisdiction_id, is_active
                    )
                    VALUES (%s, 'officer', %s, %s, true)
                    """,
                    (officer_water_other_jur_id, dept_a, jur_other),
                )

    runtime_settings = Settings(database_url=LOCAL_TEST_PG_APP_URL)
    pg_repo = PostgresDepartmentAiRepository(runtime_settings)

    try:
        draft_a = DepartmentEmployeeDraftInput(
            department_id=dept_a,
            employee_name="Water PG Employee",
            purpose="Test Water coordination under PostgreSQL RLS.",
            instructions="Internal admin prompt hidden from officer role.",
            model_provider="google_gemini",
            model_name="gemini-2.5-flash",
            scope_mode="selected_jurisdictions",
            jurisdiction_ids=[jur_1],
            enabled_capabilities=["grievance_triage"],
            tool_grants=[ToolGrantInput(tool_name="case.get", permission_mode="allow")],
            operational_limits=OperationalLimits(),
            escalation_policy=EscalationPolicy(),
        )
        draft_b = DepartmentEmployeeDraftInput(
            department_id=dept_b,
            employee_name="Roads PG Employee",
            purpose="Test Roads coordination under PostgreSQL RLS.",
            instructions="Internal Roads prompt.",
            model_provider="google_gemini",
            model_name="gemini-2.5-flash",
            scope_mode="department_all",
            jurisdiction_ids=[],
            enabled_capabilities=["policy_lookup"],
            tool_grants=[ToolGrantInput(tool_name="case.search", permission_mode="allow")],
            operational_limits=OperationalLimits(),
            escalation_policy=EscalationPolicy(),
        )
        saved_a = pg_repo.upsert_employee_draft(admin_id, draft_a)
        pg_repo.upsert_employee_draft(admin_id, draft_b)
        _, rev_a = pg_repo.publish_employee_revision(
            admin_id, "admin@test.local", dept_a, saved_a.draft_version, "v1"
        )
        pg_repo.publish_employee_revision(admin_id, "admin@test.local", dept_b, 1, "v1")

        # Simulate concurrent edit racing against stale publish
        barrier = threading.Barrier(2)
        outcomes: list[Any] = []

        def _edit_task() -> None:
            barrier.wait(timeout=5)
            upd = draft_a.model_copy(update={"employee_name": "Water Concurrent v2"})
            outcomes.append(("edit", pg_repo.upsert_employee_draft(admin_id, upd).draft_version))

        def _publish_task() -> None:
            barrier.wait(timeout=5)
            try:
                pg_repo.publish_employee_revision(
                    admin_id, "admin@test.local", dept_a, saved_a.draft_version, "stale-race"
                )
                outcomes.append(("publish", "ok"))
            except HTTPException as exc:
                outcomes.append(("publish", exc.status_code))

        t1 = threading.Thread(target=_edit_task)
        t2 = threading.Thread(target=_publish_task)
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)
        assert ("edit", 2) in outcomes
        assert any(kind == "publish" and val in {"ok", 409} for kind, val in outcomes)

        # Direct SQL query as officer on department_agent_revisions MUST return 0 rows
        with open_rls_transaction(officer_water_id, runtime_settings) as conn:
            direct_rows = conn.execute(
                "SELECT id, config_snapshot FROM app.department_agent_revisions"
            ).fetchall()
            assert direct_rows == []

        # Sanitized RPC works for authorized officer & denies cross-dept/inactive/jurisdiction
        caps = pg_repo.list_staff_published_capabilities(officer_water_id)
        assert len(caps) == 1 and caps[0].department_id == dept_a
        with pytest.raises(HTTPException) as cross_exc:
            pg_repo.list_staff_published_capabilities(officer_water_id, department_id=dept_b)
        assert cross_exc.value.status_code == 403
        with pytest.raises(HTTPException) as inactive_exc:
            pg_repo.list_staff_published_capabilities(inactive_officer_id)
        assert inactive_exc.value.status_code == 403
        if jur_other is not None:
            with pytest.raises(HTTPException) as jur_exc:
                pg_repo.list_staff_published_capabilities(
                    officer_water_other_jur_id, department_id=dept_a
                )
            assert jur_exc.value.status_code == 403

        # Revision immutability trigger rejects UPDATE/DELETE even for privileged caller
        with psycopg.connect(LOCAL_TEST_PG_MIGRATION_URL) as mig_conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with mig_conn.transaction():
                    mig_conn.execute(
                        """
                        UPDATE app.department_agent_revisions
                        SET publish_note = 'tamper'
                        WHERE id = %s
                        """,
                        (rev_a.id,),
                    )

        # Fresh repo instance (simulated restart) still observes published configs
        restarted_repo = PostgresDepartmentAiRepository(runtime_settings)
        assert len(restarted_repo.list_employees(admin_id)) >= 2
    finally:
        with psycopg.connect(LOCAL_TEST_PG_MIGRATION_URL) as cleanup_conn:
            with cleanup_conn.transaction():
                cleanup_conn.execute(
                    "DELETE FROM app.department_agents WHERE department_id IN (%s, %s)",
                    (dept_a, dept_b),
                )
                cleanup_conn.execute(
                    "DELETE FROM app.staff_assignments WHERE user_id IN (%s, %s, %s)",
                    (officer_water_id, officer_water_other_jur_id, inactive_officer_id),
                )
                cleanup_conn.execute(
                    "DELETE FROM app.platform_admins WHERE user_id = %s", (admin_id,)
                )
