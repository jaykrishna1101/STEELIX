"""Shared authoritative role and staff-scope helpers for Phase 5 governance endpoints."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, status
from psycopg import Connection, errors


@dataclass(frozen=True)
class StaffAssignmentScope:
    """Minimal authoritative staff assignment tuple loaded from app.staff_assignments."""

    role: str
    department_id: uuid.UUID | None
    jurisdiction_id: uuid.UUID | None


def is_active_platform_admin(conn: Connection[Any], user_id: uuid.UUID) -> bool:
    """Return True if the authenticated user holds an active app.platform_admins record."""
    with conn.cursor() as cur:
        try:
            cur.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM app.platform_admins
                    WHERE user_id = %s AND is_active = true
                )
                """,
                (user_id,),
            )
            row = cur.fetchone()
        except errors.UndefinedTable:
            return False
    return bool(row is not None and isinstance(row[0], bool) and row[0])


def get_active_staff_assignments(
    conn: Connection[Any],
    user_id: uuid.UUID,
) -> list[StaffAssignmentScope]:
    """Load active staff assignments for `user_id` without trusting client headers."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT role, department_id, jurisdiction_id
            FROM app.staff_assignments
            WHERE user_id = %s AND is_active = true
            """,
            (user_id,),
        )
        rows = cur.fetchall()

    assignments: list[StaffAssignmentScope] = []
    for row in rows:
        if not row or not row[0]:
            continue
        role_val = str(row[0]).strip().lower()
        dept_val = row[1] if len(row) > 1 and isinstance(row[1], uuid.UUID) else None
        juris_val = row[2] if len(row) > 2 and isinstance(row[2], uuid.UUID) else None
        assignments.append(
            StaffAssignmentScope(
                role=role_val,
                department_id=dept_val,
                jurisdiction_id=juris_val,
            )
        )
    return assignments


def require_governance_admin_or_supervisor(
    conn: Connection[Any],
    user_id: uuid.UUID,
    *,
    detail: str = "Active administrator or supervisor authorization is required.",
) -> None:
    """Enforce active platform-admin or supervisor/admin staff assignment."""
    if is_active_platform_admin(conn, user_id):
        return
    assignments = get_active_staff_assignments(conn, user_id)
    if any(a.role in {"admin", "supervisor"} for a in assignments):
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def require_staff_or_platform_admin(
    conn: Connection[Any],
    user_id: uuid.UUID,
    *,
    detail: str = "Active staff or platform administrator access is required.",
) -> tuple[bool, set[uuid.UUID]]:
    """Return (is_platform_admin, active_department_ids) or raise 403."""
    if is_active_platform_admin(conn, user_id):
        return True, set()
    assignments = get_active_staff_assignments(conn, user_id)
    if not assignments:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)
    dept_ids = {a.department_id for a in assignments if a.department_id is not None}
    return False, dept_ids


def authorize_grievance_staff_scope(
    assignments: list[StaffAssignmentScope],
    *,
    department_id: uuid.UUID | None,
    jurisdiction_id: uuid.UUID | None,
    is_sensitive: bool,
) -> None:
    """Verify staff assignment permits inspecting a specific grievance's scope."""
    if not assignments:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active departmental staff assignment is required for case privacy inspection.",
        )

    for scope in assignments:
        if department_id is not None and scope.department_id is not None:
            if scope.department_id != department_id:
                continue
        if scope.role in {"supervisor", "admin"}:
            return
        if scope.role == "officer":
            if is_sensitive:
                continue
            if (
                jurisdiction_id is not None
                and scope.jurisdiction_id is not None
                and scope.jurisdiction_id != jurisdiction_id
            ):
                continue
            return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=(
            "Your active staff scope does not permit accessing this case "
            "(department, jurisdiction, or sensitivity boundary)."
        ),
    )
