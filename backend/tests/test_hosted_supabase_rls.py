"""Hosted Supabase PostgreSQL RLS, role-context, notification & outbox integration tests.

Requires:
- SUPABASE_MIGRATION_DATABASE_URL (privileged setup/fixture creation inside transaction)
- DATABASE_URL (restricted hackfusion_app runtime role with NOSUPERUSER & NOBYPASSRLS)

Offline tests (frontend secret exposure & config checks) always execute.
"""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

import psycopg
import pytest

from app.core.config import Settings
from app.core.database import open_rls_transaction

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = REPO_ROOT / "frontend"

MIGRATION_DB_URL = os.environ.get("SUPABASE_MIGRATION_DATABASE_URL")
RUNTIME_DB_URL = os.environ.get("DATABASE_URL")
REQUIRES_HOSTED_DB = pytest.mark.skipif(
    not (MIGRATION_DB_URL and RUNTIME_DB_URL),
    reason=(
        "Hosted Supabase credentials/migrations not yet approved & applied; "
        "live RLS tests await owner review."
    ),
)


def test_frontend_contains_no_supabase_secret_or_migration_keys() -> None:
    """Verify neither SUPABASE_SECRET_KEY nor SUPABASE_MIGRATION_DATABASE_URL leaks to frontend."""
    forbidden = re.compile(
        r"(SUPABASE_SECRET_KEY|SUPABASE_SERVICE_ROLE_KEY|"
        r"SUPABASE_MIGRATION_DATABASE_URL|DATABASE_URL|LLM_API_KEY)"
    )
    files = [
        FRONTEND_DIR / "index.html",
        FRONTEND_DIR / "vite.config.ts",
        *list((FRONTEND_DIR / "src").rglob("*")),
    ]
    dist_dir = FRONTEND_DIR / "dist"
    if dist_dir.exists():
        files.extend(dist_dir.rglob("*"))

    for path in files:
        if path.is_file():
            content = path.read_text(encoding="utf-8", errors="ignore")
            match = forbidden.search(content)
            assert match is None, f"Forbidden secret identifier {match.group(0)} in {path}"


@REQUIRES_HOSTED_DB
def test_runtime_role_cannot_bypass_rls() -> None:
    """Verify DATABASE_URL connects as a non-superuser, NOBYPASSRLS runtime role."""
    assert RUNTIME_DB_URL is not None
    with psycopg.connect(RUNTIME_DB_URL) as conn:
        row = conn.execute(
            """
            SELECT current_user, rolsuper, rolbypassrls
            FROM pg_roles
            WHERE rolname = current_user;
            """
        ).fetchone()
        assert row is not None
        role_name, is_super, can_bypass = row
        assert role_name != "postgres"
        assert is_super is False
        assert can_bypass is False


@REQUIRES_HOSTED_DB
def test_hosted_rls_citizen_officer_supervisor_notifications_and_outbox() -> None:
    """Verify full RLS matrix using real transaction-local identities on hosted Supabase."""
    assert MIGRATION_DB_URL is not None and RUNTIME_DB_URL is not None
    settings = Settings(database_url=RUNTIME_DB_URL)

    citizen_a = uuid.uuid4()
    citizen_b = uuid.uuid4()
    officer_water = uuid.uuid4()
    supervisor_water = uuid.uuid4()
    null_officer = uuid.uuid4()

    with psycopg.connect(MIGRATION_DB_URL) as admin_conn:
        with admin_conn.transaction():
            # Create isolated synthetic auth.users rows inside rolled-back test transaction?
            # Note: cross-connection tests require committed temp records cleaned up in finally.
            for uid in (citizen_a, citizen_b, officer_water, supervisor_water, null_officer):
                admin_conn.execute(
                    """
                    INSERT INTO auth.users (
                        id, instance_id, aud, role, email, created_at, updated_at
                    )
                    VALUES (%s, '00000000-0000-0000-0000-000000000000',
                            'authenticated', 'authenticated', %s, now(), now())
                    ON CONFLICT (id) DO NOTHING;
                    """,
                    (uid, f"poc-test-{uid}@example.invalid"),
                )

    try:
        with psycopg.connect(MIGRATION_DB_URL) as admin_conn:
            with admin_conn.transaction():
                dept_water = admin_conn.execute(
                    "SELECT id FROM app.departments WHERE source_department_id = 'D001';"
                ).fetchone()
                dept_roads = admin_conn.execute(
                    "SELECT id FROM app.departments WHERE source_department_id = 'D002';"
                ).fetchone()
                juris_nanded = admin_conn.execute(
                    "SELECT id FROM app.jurisdictions WHERE jurisdiction_code = 'TALUKA-NANDED';"
                ).fetchone()
                assert dept_water and dept_roads and juris_nanded

                admin_conn.execute(
                    """
                    SELECT
                        app.provision_staff_assignment(
                            %s, 'D001', 'TALUKA-NANDED', 'officer', NULL
                        ),
                        app.provision_staff_assignment(%s, 'D001', NULL, 'supervisor', NULL);
                    """,
                    (officer_water, supervisor_water),
                )
                # Direct staff assignment test row
                admin_conn.execute(
                    """
                    INSERT INTO app.staff_assignments (
                        user_id, department_id, jurisdiction_id, role
                    )
                    VALUES (%s, %s, NULL, 'supervisor');
                    """,
                    (null_officer, dept_roads[0]),
                )

                g_pub = admin_conn.execute(
                    """
                    INSERT INTO app.grievances (
                        tracking_ref, citizen_user_id, category_id, department_id, jurisdiction_id,
                        status, priority, is_sensitive, identity_hiding, auto_resolution_allowed,
                        title, public_summary
                    ) VALUES (
                        %s, %s, 'C001', %s, %s, 'SUBMITTED', 'HIGH', false, false, true,
                        'Synthetic water complaint', 'Public summary'
                    ) RETURNING id;
                    """,
                    (f"HF-TEST-{citizen_a.hex[:8]}", citizen_a, dept_water[0], juris_nanded[0]),
                ).fetchone()
                assert g_pub is not None

                # Sensitive category C017 enforces sensitive=true via DB trigger
                g_sens = admin_conn.execute(
                    """
                    INSERT INTO app.grievances (
                        tracking_ref, citizen_user_id, category_id, department_id, jurisdiction_id,
                        status, priority, is_sensitive, identity_hiding, auto_resolution_allowed,
                        title, public_summary
                    ) VALUES (
                        %s, %s, 'C017', %s, %s, 'SUBMITTED', 'CRITICAL', false, false, true,
                        'Synthetic sensitive case', 'Restricted summary'
                    ) RETURNING id, is_sensitive, auto_resolution_allowed;
                    """,
                    (f"HF-SENS-{citizen_b.hex[:8]}", citizen_b, dept_water[0], juris_nanded[0]),
                ).fetchone()
                assert g_sens is not None and g_sens[1] is True and g_sens[2] is False

                # Recipient-scoped in-app notification + transactional outbox item
                admin_conn.execute(
                    """
                    INSERT INTO app.notifications (
                        recipient_user_id, grievance_id, notification_type,
                        template_key, safe_message, idempotency_key
                    ) VALUES (%s, %s, 'STATUS_SUBMITTED', 'grievance.submitted',
                              'Your grievance was submitted successfully.', %s);
                    """,
                    (citizen_a, g_pub[0], f"notif-{g_pub[0]}"),
                )
                admin_conn.execute(
                    """
                    INSERT INTO app.outbox_events (
                        aggregate_type, aggregate_id, event_type, correlation_id,
                        actor_kind, actor_id, safe_payload, idempotency_key
                    ) VALUES ('grievance', %s, 'grievance.submitted', %s,
                              'citizen', %s, '{"status":"SUBMITTED"}'::jsonb, %s);
                    """,
                    (g_pub[0], uuid.uuid4(), str(citizen_a), f"outbox-{g_pub[0]}"),
                )

        # Citizen A sees own public grievance and own notification, never Citizen B's sensitive case
        with open_rls_transaction(citizen_a, settings=settings) as rls_conn:
            g_ids = {r[0] for r in rls_conn.execute("SELECT id FROM app.grievances").fetchall()}
            assert g_pub[0] in g_ids
            assert g_sens[0] not in g_ids
            notifs = rls_conn.execute("SELECT grievance_id FROM app.notifications").fetchall()
            assert [n[0] for n in notifs] == [g_pub[0]]

        # Citizen B sees ZERO Citizen A notifications and cannot escalate roles
        with open_rls_transaction(citizen_b, settings=settings) as rls_conn:
            assert rls_conn.execute("SELECT id FROM app.notifications").fetchall() == []
            # Citizen B cannot escalate staff_assignments
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                rls_conn.execute(
                    """
                    INSERT INTO app.staff_assignments (user_id, department_id, role)
                    VALUES (%s, %s, 'supervisor')
                    """,
                    (citizen_b, dept_water[0]),
                )

        # Officer sees Water public case in mapped taluka, NOT unassigned sensitive case
        with open_rls_transaction(officer_water, settings=settings) as off_conn:
            off_ids = {r[0] for r in off_conn.execute("SELECT id FROM app.grievances").fetchall()}
            assert g_pub[0] in off_ids
            assert g_sens[0] not in off_ids

        # Supervisor sees Water non-sensitive cases ONLY
        with open_rls_transaction(supervisor_water, settings=settings) as sup_conn:
            sup_ids = {r[0] for r in sup_conn.execute("SELECT id FROM app.grievances").fetchall()}
            assert g_pub[0] in sup_ids
            assert g_sens[0] not in sup_ids
            # Broad supervisor query cannot read private details or GPS locations
            assert (
                sup_conn.execute(
                    "SELECT grievance_id FROM app.grievance_private_details"
                ).fetchall()
                == []
            )
            assert (
                sup_conn.execute("SELECT grievance_id FROM app.grievance_locations").fetchall()
                == []
            )

        # Anonymous role denied access
        with open_rls_transaction(citizen_a, settings=settings, role="anon") as anon_conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                anon_conn.execute("SELECT id FROM app.grievances").fetchall()
    finally:
        with psycopg.connect(MIGRATION_DB_URL) as cleanup_conn:
            with cleanup_conn.transaction():
                cleanup_conn.execute(
                    "DELETE FROM app.grievances WHERE citizen_user_id IN (%s, %s);",
                    (citizen_a, citizen_b),
                )
                cleanup_conn.execute(
                    "DELETE FROM auth.users WHERE id = ANY(%s);",
                    ([citizen_a, citizen_b, officer_water, supervisor_water, null_officer],),
                )
