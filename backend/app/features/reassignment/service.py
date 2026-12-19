"""Service layer for O11 Reassignment History & Reason Capture."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from psycopg import Connection, errors

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.audit.schemas import AuditEventInput
from app.features.audit.service import (
    AuditPersistenceError,
    record_audit_event,
    staff_actor_kind,
)
from app.features.reassignment.schemas import (
    ReassignGrievanceRequest,
    ReassignGrievanceResponse,
    ReassignmentHistoryResponse,
    ReassignmentTimelineItem,
)

_ROLE_PRIORITY: dict[str, int] = {"admin": 3, "supervisor": 2, "officer": 1}


def _resolve_actor_role(conn: Connection[Any], user_id: uuid.UUID) -> str:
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


def reassign_grievance(
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    payload: ReassignGrievanceRequest,
    settings: Settings,
) -> ReassignGrievanceResponse:
    """Transfer grievance ownership to a new officer with mandatory reason logging."""
    where_sql, lookup_val = _lookup_where(ref_or_id)
    now = datetime.now(UTC)

    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        actor_role = _resolve_actor_role(conn, actor.user_id)
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT
                    g.id,
                    g.tracking_ref,
                    g.department_id,
                    g.jurisdiction_id,
                    g.assigned_officer_id,
                    g.status,
                    g.version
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
        previous_officer_id = row[4]
        current_status = str(row[5])
        current_version = int(row[6])

        if payload.expected_version is not None and payload.expected_version != current_version:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Version conflict: expected {payload.expected_version}, "
                    f"current is {current_version}."
                ),
            )

        if current_status == "CLOSED":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Closed grievances cannot be reassigned.",
            )

        if previous_officer_id == payload.new_officer_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Grievance is already assigned to this officer.",
            )

        next_status = (
            "ASSIGNED"
            if current_status in {"SUBMITTED", "TRIAGE_PENDING", "NEEDS_CLARIFICATION"}
            else current_status
        )
        stored_reason = f"REASSIGNED: {payload.reassignment_reason}"[:240]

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
                    (payload.new_officer_id, next_status, now, grievance_id),
                )

                cur.execute("SAVEPOINT o11_close_prior_assign")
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
                    cur.execute("RELEASE SAVEPOINT o11_close_prior_assign")
                except errors.InsufficientPrivilege:
                    cur.execute("ROLLBACK TO SAVEPOINT o11_close_prior_assign")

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
                        payload.new_officer_id,
                        actor.user_id,
                        stored_reason,
                        now,
                    ),
                )
                inserted = cur.fetchone()
                assignment_id = inserted[0] if inserted else uuid.uuid4()

            record_audit_event(
                conn,
                AuditEventInput(
                    grievance_id=grievance_id,
                    actor_user_id=actor.user_id,
                    actor_kind=staff_actor_kind(actor_role),
                    action="grievance.reassigned",
                    target_table="app.grievance_assignments",
                    target_id=str(assignment_id),
                    safe_metadata={
                        "previous_officer_id": (
                            str(previous_officer_id) if previous_officer_id else None
                        ),
                        "new_officer_id": str(payload.new_officer_id),
                        "reassignment_reason": payload.reassignment_reason,
                    },
                ),
                allow_unprovisioned_fallback=False,
            )
        except (errors.InsufficientPrivilege, AuditPersistenceError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database migration required for supervisor reassignment permissions.",
            ) from exc

    return ReassignGrievanceResponse(
        assignment_id=assignment_id,
        grievance_id=grievance_id,
        tracking_ref=tracking_ref,
        previous_officer_id=previous_officer_id,
        new_officer_id=payload.new_officer_id,
        reassignment_reason=payload.reassignment_reason,
        effective_from=now,
    )


def get_reassignment_history(
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    settings: Settings,
) -> ReassignmentHistoryResponse:
    """Return ordered chronological assignment and reassignment handoff timeline."""
    where_sql, lookup_val = _lookup_where(ref_or_id)
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _resolve_actor_role(conn, actor.user_id)
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT g.id, g.tracking_ref, g.assigned_officer_id
                FROM app.grievances g
                WHERE {where_sql}
                """,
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
                    assigned_officer_id,
                    assigned_by_user_id,
                    assignment_reason,
                    effective_from,
                    effective_to
                FROM app.grievance_assignments
                WHERE grievance_id = %s
                ORDER BY effective_from ASC, created_at ASC
                """,
                (g_row[0],),
            )
            rows = cur.fetchall()

    total_rows = len(rows)
    items: list[ReassignmentTimelineItem] = []
    prev_officer: uuid.UUID | None = None
    for idx, row in enumerate(rows):
        is_latest = idx == total_rows - 1
        effective_to = row[5] if row[5] is not None else (None if is_latest else rows[idx + 1][4])
        items.append(
            ReassignmentTimelineItem(
                assignment_id=row[0],
                previous_officer_id=prev_officer,
                assigned_officer_id=row[1],
                assigned_by_user_id=row[2],
                assignment_reason=row[3],
                effective_from=row[4],
                effective_to=effective_to,
                is_current=is_latest,
            )
        )
        prev_officer = row[1]

    items.reverse()
    return ReassignmentHistoryResponse(
        grievance_id=g_row[0],
        tracking_ref=g_row[1],
        current_assigned_officer_id=g_row[2],
        total_handoffs=max(0, total_rows - 1),
        items=items,
    )
