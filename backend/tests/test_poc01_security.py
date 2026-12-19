"""POC-01: Supabase Data and Security Validation tests.

Covers:
1. Offline frontend secret-exposure checks (always run).
2. Live PostgreSQL/Supabase extension, RLS, NULL-scope, sensitivity, and
   privilege-escalation checks (skipped cleanly when POC01_DATABASE_URL /
   DATABASE_URL is not configured).
"""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = REPO_ROOT / "infrastructure" / "database" / "poc01"
FRONTEND_DIR = REPO_ROOT / "frontend"

DB_URL = os.environ.get("POC01_DATABASE_URL") or os.environ.get("DATABASE_URL")
REQUIRES_DB = pytest.mark.skipif(
    not DB_URL,
    reason=(
        "POC01_DATABASE_URL / DATABASE_URL not configured; live Supabase/Postgres tests blocked."
    ),
)

# Synthetic test UUIDs (no real user/citizen data)
CITIZEN_A = uuid.UUID("10000000-0000-4000-8000-000000000001")
CITIZEN_B = uuid.UUID("10000000-0000-4000-8000-000000000002")
OFFICER_WATER_W1 = uuid.UUID("20000000-0000-4000-8000-000000000001")
OFFICER_ROADS_R1 = uuid.UUID("20000000-0000-4000-8000-000000000002")
OFFICER_NULL_DEPT = uuid.UUID("20000000-0000-4000-8000-000000000003")
SUPERVISOR_WATER = uuid.UUID("30000000-0000-4000-8000-000000000001")

DEPT_WATER = uuid.UUID("40000000-0000-4000-8000-000000000001")
DEPT_ROADS = uuid.UUID("40000000-0000-4000-8000-000000000002")
JURIS_W1 = uuid.UUID("50000000-0000-4000-8000-000000000001")
JURIS_W2 = uuid.UUID("50000000-0000-4000-8000-000000000002")
JURIS_R1 = uuid.UUID("50000000-0000-4000-8000-000000000003")

GRIEV_CITIZEN_A_WATER_PUBLIC = uuid.UUID("60000000-0000-4000-8000-000000000001")
GRIEV_CITIZEN_A_WATER_SENSITIVE_ASSIGNED = uuid.UUID("60000000-0000-4000-8000-000000000002")
GRIEV_CITIZEN_B_ROADS_PUBLIC = uuid.UUID("60000000-0000-4000-8000-000000000003")
GRIEV_CITIZEN_B_WATER_SENSITIVE_UNASSIGNED = uuid.UUID("60000000-0000-4000-8000-000000000004")
GRIEV_NULL_DEPT = uuid.UUID("60000000-0000-4000-8000-000000000005")
GRIEV_WATER_W2_PUBLIC = uuid.UUID("60000000-0000-4000-8000-000000000006")


def test_no_service_role_or_backend_secrets_in_frontend() -> None:
    """Confirm no service-role key or backend secret identifiers exist in frontend source/build."""
    forbidden = re.compile(
        r"(SUPABASE_SERVICE_ROLE_KEY|LLM_API_KEY|SPEECH_API_KEY|LANGFUSE_SECRET_KEY|DATABASE_URL)"
    )
    targets = [
        FRONTEND_DIR / "index.html",
        FRONTEND_DIR / "vite.config.ts",
        *list((FRONTEND_DIR / "src").rglob("*")),
    ]
    dist_dir = FRONTEND_DIR / "dist"
    if dist_dir.exists():
        targets.extend(dist_dir.rglob("*"))

    for path in targets:
        if path.is_file():
            content = path.read_text(encoding="utf-8", errors="ignore")
            match = forbidden.search(content)
            assert match is None, f"Forbidden secret identifier {match.group(0)} in {path}"


def test_env_example_never_prefixes_service_role_with_vite() -> None:
    """Ensure .env.example keeps privileged Supabase keys out of VITE_ prefix."""
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    for line in env_example.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key = stripped.split("=", 1)[0]
        if key.startswith("VITE_"):
            assert "SERVICE_ROLE" not in key
            assert "SECRET" not in key


@pytest.fixture(scope="module")
def poc01_db() -> Iterator[psycopg.Connection]:
    """Provision disposable POC-01 tables, extensions, policies, and synthetic fixtures."""
    assert DB_URL is not None
    setup_sql = (SQL_DIR / "01_setup_extensions_and_model.sql").read_text(encoding="utf-8")
    rls_sql = (SQL_DIR / "02_enable_rls_and_policies.sql").read_text(encoding="utf-8")

    with psycopg.connect(DB_URL, autocommit=True) as conn:
        conn.execute(setup_sql)
        conn.execute(rls_sql)
        _seed_synthetic_data(conn)
        yield conn


def _seed_synthetic_data(conn: psycopg.Connection) -> None:
    """Insert deterministic synthetic fixtures for RLS, PostGIS, and pgvector checks."""
    conn.execute(
        """
        TRUNCATE public.poc01_grievance_sensitive_details,
                 public.poc01_grievances,
                 public.poc01_staff_assignments,
                 public.poc01_jurisdictions,
                 public.poc01_departments;
        """
    )
    conn.execute(
        """
        INSERT INTO public.poc01_departments (id, code, name) VALUES
            (%s, 'WATER', 'Water Supply Department'),
            (%s, 'ROADS', 'Roads & Public Works');
        """,
        (DEPT_WATER, DEPT_ROADS),
    )
    conn.execute(
        """
        INSERT INTO public.poc01_jurisdictions (id, department_id, code, boundary) VALUES
            (%s, %s, 'WARD-1', extensions.ST_GeomFromText(
                'POLYGON((72.80 19.00, 72.90 19.00, 72.90 19.10, 72.80 19.10, 72.80 19.00))', 4326
            )),
            (%s, %s, 'WARD-2', extensions.ST_GeomFromText(
                'POLYGON((72.90 19.00, 73.00 19.00, 73.00 19.10, 72.90 19.10, 72.90 19.00))', 4326
            )),
            (%s, %s, 'ROAD-W1', extensions.ST_GeomFromText(
                'POLYGON((72.80 19.00, 72.90 19.00, 72.90 19.10, 72.80 19.10, 72.80 19.00))', 4326
            ));
        """,
        (JURIS_W1, DEPT_WATER, JURIS_W2, DEPT_WATER, JURIS_R1, DEPT_ROADS),
    )
    conn.execute(
        """
        INSERT INTO public.poc01_staff_assignments
            (user_id, role, department_id, jurisdiction_id)
        VALUES
            (%s, 'officer', %s, %s),
            (%s, 'officer', %s, %s),
            (%s, 'officer', NULL, NULL),
            (%s, 'supervisor', %s, NULL);
        """,
        (
            OFFICER_WATER_W1,
            DEPT_WATER,
            JURIS_W1,
            OFFICER_ROADS_R1,
            DEPT_ROADS,
            JURIS_R1,
            OFFICER_NULL_DEPT,
            SUPERVISOR_WATER,
            DEPT_WATER,
        ),
    )
    conn.execute(
        """
        INSERT INTO public.poc01_grievances (
            id, citizen_user_id, department_id, jurisdiction_id,
            assigned_officer_id, is_sensitive, title, location, embedding
        ) VALUES
            (%s, %s, %s, %s, NULL, false, 'Broken pipe in Ward 1',
             extensions.ST_SetSRID(extensions.ST_MakePoint(72.85, 19.05), 4326), '[1,0,0,0]'),
            (%s, %s, %s, %s, %s, true, 'Sensitive assigned water grievance',
             extensions.ST_SetSRID(extensions.ST_MakePoint(72.86, 19.06), 4326), '[0.9,0.1,0,0]'),
            (%s, %s, %s, %s, NULL, false, 'Pothole on main road',
             extensions.ST_SetSRID(extensions.ST_MakePoint(72.84, 19.04), 4326), '[0,1,0,0]'),
            (%s, %s, %s, %s, NULL, true, 'Sensitive unassigned water grievance',
             extensions.ST_SetSRID(extensions.ST_MakePoint(72.87, 19.07), 4326), '[0.8,0.2,0,0]'),
            (%s, %s, NULL, NULL, NULL, false, 'Unrouted NULL department grievance',
             extensions.ST_SetSRID(extensions.ST_MakePoint(72.88, 19.08), 4326), '[0,0,1,0]'),
            (%s, %s, %s, %s, NULL, false, 'Ward 2 water leak',
             extensions.ST_SetSRID(extensions.ST_MakePoint(72.95, 19.05), 4326), '[0.95,0,0.05,0]');
        """,
        (
            GRIEV_CITIZEN_A_WATER_PUBLIC,
            CITIZEN_A,
            DEPT_WATER,
            JURIS_W1,
            GRIEV_CITIZEN_A_WATER_SENSITIVE_ASSIGNED,
            CITIZEN_A,
            DEPT_WATER,
            JURIS_W1,
            OFFICER_WATER_W1,
            GRIEV_CITIZEN_B_ROADS_PUBLIC,
            CITIZEN_B,
            DEPT_ROADS,
            JURIS_R1,
            GRIEV_CITIZEN_B_WATER_SENSITIVE_UNASSIGNED,
            CITIZEN_B,
            DEPT_WATER,
            JURIS_W1,
            GRIEV_NULL_DEPT,
            CITIZEN_B,
            GRIEV_WATER_W2_PUBLIC,
            CITIZEN_B,
            DEPT_WATER,
            JURIS_W2,
        ),
    )
    conn.execute(
        """
        INSERT INTO public.poc01_grievance_sensitive_details
            (grievance_id, reporter_phone, private_narrative)
        VALUES
            (%s, '+91-9000000001', 'Synthetic private narrative A'),
            (%s, '+91-9000000002', 'Synthetic private narrative B');
        """,
        (GRIEV_CITIZEN_A_WATER_SENSITIVE_ASSIGNED, GRIEV_CITIZEN_B_WATER_SENSITIVE_UNASSIGNED),
    )


def _fetch_ids_as(conn: psycopg.Connection, role: str, user_id: uuid.UUID | None) -> set[uuid.UUID]:
    with conn.transaction():
        conn.execute(f"SET LOCAL ROLE {role}")
        if user_id is None:
            conn.execute("SELECT set_config('request.jwt.claim.sub', '', true)")
        else:
            conn.execute("SELECT set_config('request.jwt.claim.sub', %s, true)", (str(user_id),))
        rows = conn.execute("SELECT id FROM public.poc01_grievances").fetchall()
        return {row[0] for row in rows}


@REQUIRES_DB
def test_postgis_and_pgvector_functional(poc01_db: psycopg.Connection) -> None:
    """Verify PostGIS and pgvector installed versions and real spatial/vector operations."""
    postgis_ver = poc01_db.execute("SELECT extensions.PostGIS_Full_Version()").fetchone()
    vector_ver = poc01_db.execute(
        "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
    ).fetchone()
    assert postgis_ver and postgis_ver[0]
    assert vector_ver and vector_ver[0]

    contained = poc01_db.execute(
        """
        SELECT g.id
        FROM public.poc01_grievances g
        JOIN public.poc01_jurisdictions j ON j.id = %s
        WHERE extensions.ST_Contains(j.boundary, g.location)
          AND g.id = %s;
        """,
        (JURIS_W1, GRIEV_CITIZEN_A_WATER_PUBLIC),
    ).fetchall()
    assert [r[0] for r in contained] == [GRIEV_CITIZEN_A_WATER_PUBLIC]

    nearest = poc01_db.execute(
        """
        SELECT id, embedding <=> '[1,0,0,0]'::extensions.vector AS distance
        FROM public.poc01_grievances
        ORDER BY distance ASC
        LIMIT 1;
        """
    ).fetchone()
    assert nearest is not None
    assert nearest[0] == GRIEV_CITIZEN_A_WATER_PUBLIC


@REQUIRES_DB
def test_anonymous_cannot_read_grievances(poc01_db: psycopg.Connection) -> None:
    """Anonymous role has no SELECT grant and cannot read grievances."""
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _fetch_ids_as(poc01_db, "poc01_anon", None)


@REQUIRES_DB
def test_citizen_ownership_isolation(poc01_db: psycopg.Connection) -> None:
    """Citizen A sees only Citizen A rows; Citizen B sees only Citizen B rows."""
    a_ids = _fetch_ids_as(poc01_db, "poc01_authenticated", CITIZEN_A)
    assert a_ids == {GRIEV_CITIZEN_A_WATER_PUBLIC, GRIEV_CITIZEN_A_WATER_SENSITIVE_ASSIGNED}

    b_ids = _fetch_ids_as(poc01_db, "poc01_authenticated", CITIZEN_B)
    assert b_ids == {
        GRIEV_CITIZEN_B_ROADS_PUBLIC,
        GRIEV_CITIZEN_B_WATER_SENSITIVE_UNASSIGNED,
        GRIEV_NULL_DEPT,
        GRIEV_WATER_W2_PUBLIC,
    }


@REQUIRES_DB
def test_officer_department_and_sensitive_isolation(poc01_db: psycopg.Connection) -> None:
    """Water officer in Ward 1 sees Ward 1 non-sensitive + assigned sensitive only."""
    water_ids = _fetch_ids_as(poc01_db, "poc01_authenticated", OFFICER_WATER_W1)
    assert water_ids == {GRIEV_CITIZEN_A_WATER_PUBLIC, GRIEV_CITIZEN_A_WATER_SENSITIVE_ASSIGNED}
    assert GRIEV_CITIZEN_B_ROADS_PUBLIC not in water_ids
    assert GRIEV_CITIZEN_B_WATER_SENSITIVE_UNASSIGNED not in water_ids
    assert GRIEV_NULL_DEPT not in water_ids


@REQUIRES_DB
def test_supervisor_scope_and_sensitive_restriction(poc01_db: psycopg.Connection) -> None:
    """Water supervisor sees non-sensitive Water cases only, never sensitive or Roads."""
    sup_ids = _fetch_ids_as(poc01_db, "poc01_authenticated", SUPERVISOR_WATER)
    assert sup_ids == {GRIEV_CITIZEN_A_WATER_PUBLIC, GRIEV_WATER_W2_PUBLIC}
    assert GRIEV_CITIZEN_A_WATER_SENSITIVE_ASSIGNED not in sup_ids
    assert GRIEV_CITIZEN_B_WATER_SENSITIVE_UNASSIGNED not in sup_ids


@REQUIRES_DB
def test_null_department_scope_fails_closed(poc01_db: psycopg.Connection) -> None:
    """Staff with NULL department_id sees zero grievances; NULL-dept rows stay hidden."""
    null_staff_ids = _fetch_ids_as(poc01_db, "poc01_authenticated", OFFICER_NULL_DEPT)
    assert null_staff_ids == set()


@REQUIRES_DB
def test_sensitive_details_isolated_from_broad_queries(poc01_db: psycopg.Connection) -> None:
    """Sensitive details table returns only owner or explicitly assigned officer rows."""
    with poc01_db.transaction():
        poc01_db.execute("SET LOCAL ROLE poc01_authenticated")
        poc01_db.execute(
            "SELECT set_config('request.jwt.claim.sub', %s, true)", (str(SUPERVISOR_WATER),)
        )
        rows = poc01_db.execute(
            "SELECT grievance_id FROM public.poc01_grievance_sensitive_details"
        ).fetchall()
        assert rows == []


@REQUIRES_DB
def test_staff_cannot_escalate_own_assignment(poc01_db: psycopg.Connection) -> None:
    """Authenticated user cannot INSERT/UPDATE staff_assignments to escalate privileges."""
    with poc01_db.transaction():
        poc01_db.execute("SET LOCAL ROLE poc01_authenticated")
        poc01_db.execute("SELECT set_config('request.jwt.claim.sub', %s, true)", (str(CITIZEN_A),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            poc01_db.execute(
                """
                INSERT INTO public.poc01_staff_assignments (user_id, role, department_id)
                VALUES (%s, 'supervisor', %s)
                """,
                (CITIZEN_A, DEPT_WATER),
            )
