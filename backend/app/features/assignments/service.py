"""Service logic for O2 Single Grievance Assignment Foundation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from psycopg import Connection, errors

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.assignments.schemas import (
    AssignGrievanceRequest,
    AssignGrievanceResponse,
    DepartmentStaffCandidate,
    DepartmentStaffDirectoryResponse,
    GrievanceAssignmentHistoryItem,
    GrievanceAssignmentHistoryResponse,
)
from app.features.audit.schemas import AuditEventInput
from app.features.audit.service import (
    AuditPersistenceError,
    record_audit_event,
    staff_actor_kind,
)

_ROLE_PRIORITY: dict[str, int] = {"admin": 3, "supervisor": 2, "officer": 1}


def _resolve_staff_role(conn: Connection[Any], user_id: uuid.UUID) -> str:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT role
            FROM app.staff_assignments
            WHERE user_id = %s
              AND is_active = true
              AND role IN ('officer', 'supervisor', 'admin')
            """,
            (user_id,),
        )
        rows = cur.fetchall()
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active officer or supervisor role required.",
        )
    return max((str(row[0]) for row in rows), key=lambda role: _ROLE_PRIORITY.get(role, 0))


def _lookup_where(ref_or_id: str) -> tuple[str, Any]:
    cleaned = ref_or_id.strip()
    try:
        return "g.id = %s", uuid.UUID(cleaned)
    except ValueError:
        return "UPPER(g.tracking_ref) = UPPER(%s)", cleaned


def list_department_staff(
    actor: AuthenticatedCitizen,
    department_id: uuid.UUID,
    jurisdiction_id: uuid.UUID | None,
    settings: Settings,
) -> DepartmentStaffDirectoryResponse:
    """List active staff candidates in the requested department."""
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _resolve_staff_role(conn, actor.user_id)
        try:
            with conn.cursor() as cur:
                cur.execute("SAVEPOINT o2_staff_dir")
                cur.execute(
                    """
                    SELECT
                        user_id,
                        display_name,
                        role,
                        department_id,
                        jurisdiction_id,
                        jurisdiction_name
                    FROM app.list_department_staff(%s, %s)
                    """,
                    (department_id, jurisdiction_id),
                )
                rows = cur.fetchall()
                cur.execute("RELEASE SAVEPOINT o2_staff_dir")
            candidates = [
                DepartmentStaffCandidate(
                    user_id=row[0],
                    display_name=row[1],
                    role=row[2],
                    department_id=row[3],
                    jurisdiction_id=row[4],
                    jurisdiction_name=row[5],
                )
                for row in rows
            ]
            return DepartmentStaffDirectoryResponse(
                department_id=department_id,
                directory_mode="department_directory",
                staff=candidates,
            )
        except (errors.UndefinedFunction, errors.InsufficientPrivilege):
            with conn.cursor() as cur:
                cur.execute("ROLLBACK TO SAVEPOINT o2_staff_dir")
                cur.execute(
                    """
                    SELECT
                        sa.user_id,
                        COALESCE(up.display_name, %s, sa.user_id::text),
                        sa.role,
                        sa.department_id,
                        sa.jurisdiction_id,
                        j.name
                    FROM app.staff_assignments sa
                    LEFT JOIN app.user_profiles up ON up.id = sa.user_id
                    LEFT JOIN app.jurisdictions j ON j.id = sa.jurisdiction_id
                    WHERE sa.user_id = %s
                      AND sa.is_active = true
                      AND sa.department_id = %s
                    """,
                    (actor.email, actor.user_id, department_id),
                )
                fallback_rows = cur.fetchall()
            candidates = [
                DepartmentStaffCandidate(
                    user_id=row[0],
                    display_name=row[1],
                    role=row[2],
                    department_id=row[3],
                    jurisdiction_id=row[4],
                    jurisdiction_name=row[5],
                )
                for row in fallback_rows
            ]
            return DepartmentStaffDirectoryResponse(
                department_id=department_id,
                directory_mode="self_only_migration_pending",
                staff=candidates,
            )


def assign_grievance(
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    payload: AssignGrievanceRequest,
    settings: Settings,
) -> AssignGrievanceResponse:
    """Assign an open grievance to a target officer within an RLS transaction."""
    where_sql, lookup_val = _lookup_where(ref_or_id)
    now = datetime.now(UTC)
    reason = (payload.assignment_reason or "").strip() or "Single officer assignment"

    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        actor_role = _resolve_staff_role(conn, actor.user_id)
        actor_kind = "supervisor" if actor_role in {"supervisor", "admin"} else "officer"

        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT g.id, g.tracking_ref, g.department_id, g.jurisdiction_id, g.status
                FROM app.grievances g
                WHERE {where_sql}
                FOR UPDATE
                """,
                (lookup_val,),
            )
            row = cur.fetchone()

        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found or outside your operational scope.",
            )

        grievance_id = row[0]
        tracking_ref = str(row[1])
        department_id = row[2]
        jurisdiction_id = payload.jurisdiction_id or row[3]
        current_status = str(row[4])

        if current_status == "CLOSED":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Closed grievances cannot be assigned without reopening.",
            )

        next_status = (
            "ASSIGNED"
            if current_status in {"SUBMITTED", "TRIAGE_PENDING", "NEEDS_CLARIFICATION"}
            else current_status
        )

        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE app.grievances
                    SET assigned_officer_id = %s,
                        status = %s,
                        updated_at = %s
                    WHERE id = %s
                    """,
                    (payload.assigned_officer_id, next_status, now, grievance_id),
                )

                cur.execute("SAVEPOINT o2_close_prior_assign")
                try:
                    cur.execute(
                        """
                        UPDATE app.grievance_assignments
                        SET effective_to = %s
                        WHERE grievance_id = %s
                          AND effective_to IS NULL
                        """,
                        (now, grievance_id),
                    )
                    cur.execute("RELEASE SAVEPOINT o2_close_prior_assign")
                except errors.InsufficientPrivilege:
                    cur.execute("ROLLBACK TO SAVEPOINT o2_close_prior_assign")

                cur.execute(
                    """
                    INSERT INTO app.grievance_assignments (
                        grievance_id,
                        department_id,
                        jurisdiction_id,
                        assigned_officer_id,
                        assigned_by_user_id,
                        assignment_reason,
                        effective_from
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        grievance_id,
                        department_id,
                        jurisdiction_id,
                        payload.assigned_officer_id,
                        actor.user_id,
                        reason,
                        now,
                    ),
                )
                assign_row = cur.fetchone()
                assignment_id = assign_row[0] if assign_row else uuid.uuid4()

                if next_status != current_status:
                    cur.execute(
                        """
                        INSERT INTO app.grievance_status_history (
                            grievance_id,
                            from_status,
                            to_status,
                            changed_by_user_id,
                            actor_kind,
                            reason_code,
                            safe_note
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            grievance_id,
                            current_status,
                            next_status,
                            actor.user_id,
                            actor_kind,
                            "OFFICER_ASSIGNED",
                            reason,
                        ),
                    )

            record_audit_event(
                conn,
                AuditEventInput(
                    grievance_id=grievance_id,
                    actor_user_id=actor.user_id,
                    actor_kind=staff_actor_kind(actor_role),
                    action="grievance.assigned",
                    target_table="app.grievances",
                    target_id=str(grievance_id),
                    safe_metadata={
                        "assigned_officer_id": str(payload.assigned_officer_id),
                        "assignment_reason": reason,
                    },
                ),
                allow_unprovisioned_fallback=False,
            )
        except (errors.InsufficientPrivilege, AuditPersistenceError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Database migration O2_staff_directory_and_assign.sql / "
                    "O3_supervisor_transitions.sql required for this assignment role."
                ),
            ) from exc

    return AssignGrievanceResponse(
        assignment_id=assignment_id,
        grievance_id=grievance_id,
        tracking_ref=tracking_ref,
        department_id=department_id,
        jurisdiction_id=jurisdiction_id,
        assigned_officer_id=payload.assigned_officer_id,
        canonical_status=next_status,
        assignment_reason=reason,
        effective_from=now,
    )


def get_assignment_history(
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    settings: Settings,
) -> GrievanceAssignmentHistoryResponse:
    """Return ordered assignment records for a grievance."""
    where_sql, lookup_val = _lookup_where(ref_or_id)
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _resolve_staff_role(conn, actor.user_id)
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT g.id, g.tracking_ref FROM app.grievances g WHERE {where_sql}",
                (lookup_val,),
            )
            g_row = cur.fetchone()
            if g_row is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Grievance not found or outside your operational scope.",
                )

            cur.execute(
                """
                SELECT
                    id,
                    department_id,
                    jurisdiction_id,
                    assigned_officer_id,
                    assigned_by_user_id,
                    assignment_reason,
                    effective_from,
                    effective_to,
                    created_at
                FROM app.grievance_assignments
                WHERE grievance_id = %s
                ORDER BY effective_from DESC, created_at DESC
                """,
                (g_row[0],),
            )
            rows = cur.fetchall()

    items = [
        GrievanceAssignmentHistoryItem(
            assignment_id=row[0],
            department_id=row[1],
            jurisdiction_id=row[2],
            assigned_officer_id=row[3],
            assigned_by_user_id=row[4],
            assignment_reason=row[5],
            effective_from=row[6],
            effective_to=row[7],
            is_current=(idx == 0 and row[7] is None),
            created_at=row[8],
        )
        for idx, row in enumerate(rows)
    ]
    return GrievanceAssignmentHistoryResponse(
        grievance_id=g_row[0],
        tracking_ref=g_row[1],
        items=items,
    )
