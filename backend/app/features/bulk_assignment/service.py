"""Service layer for O9 Bulk Assignment with savepoint isolation."""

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
from app.features.bulk_assignment.schemas import (
    BulkAssignRequest,
    BulkExecuteItemResult,
    BulkExecuteResponse,
    BulkPreviewItemResult,
    BulkPreviewResponse,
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
            detail="Active officer or supervisor role required for bulk assignment.",
        )
    return max((str(row[0]) for row in rows), key=lambda role: _ROLE_PRIORITY.get(role, 0))


def preview_bulk_assignment(
    actor: AuthenticatedCitizen,
    payload: BulkAssignRequest,
    settings: Settings,
) -> BulkPreviewResponse:
    """Dry-run eligibility validation across all requested grievances."""
    results: list[BulkPreviewItemResult] = []
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _resolve_actor_role(conn, actor.user_id)
        with conn.cursor() as cur:
            for gid in payload.grievance_ids:
                cur.execute(
                    """
                    SELECT tracking_ref, status, assigned_officer_id
                    FROM app.grievances
                    WHERE id = %s
                    """,
                    (gid,),
                )
                row = cur.fetchone()
                if row is None:
                    results.append(
                        BulkPreviewItemResult(
                            grievance_id=gid,
                            tracking_ref=None,
                            eligible=False,
                            reason="Not found or outside operational scope",
                        )
                    )
                elif row[1] == "CLOSED":
                    results.append(
                        BulkPreviewItemResult(
                            grievance_id=gid,
                            tracking_ref=row[0],
                            eligible=False,
                            reason="Closed grievance cannot be assigned",
                        )
                    )
                elif row[2] == payload.assigned_officer_id:
                    results.append(
                        BulkPreviewItemResult(
                            grievance_id=gid,
                            tracking_ref=row[0],
                            eligible=False,
                            reason="Already assigned to target officer",
                        )
                    )
                else:
                    results.append(
                        BulkPreviewItemResult(
                            grievance_id=gid,
                            tracking_ref=row[0],
                            eligible=True,
                            reason=f"Ready to assign from {row[1]}",
                        )
                    )

    eligible_count = sum(1 for item in results if item.eligible)
    return BulkPreviewResponse(
        assigned_officer_id=payload.assigned_officer_id,
        total_requested=len(results),
        eligible_count=eligible_count,
        ineligible_count=len(results) - eligible_count,
        items=results,
    )


def execute_bulk_assignment(
    actor: AuthenticatedCitizen,
    payload: BulkAssignRequest,
    settings: Settings,
) -> BulkExecuteResponse:
    """Execute per-item savepoint-isolated bulk assignment."""
    now = datetime.now(UTC)
    items: list[BulkExecuteItemResult] = []
    assigned_ids: list[str] = []

    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        actor_role = _resolve_actor_role(conn, actor.user_id)
        actor_kind = "supervisor" if actor_role in {"supervisor", "admin"} else "officer"

        for idx, gid in enumerate(payload.grievance_ids):
            sp_name = f"o9_item_{idx}"
            try:
                with conn.cursor() as cur:
                    cur.execute(f"SAVEPOINT {sp_name}")
                    cur.execute(
                        """
                        SELECT
                            tracking_ref,
                            department_id,
                            jurisdiction_id,
                            status,
                            assigned_officer_id
                        FROM app.grievances
                        WHERE id = %s
                        FOR UPDATE
                        """,
                        (gid,),
                    )
                    row = cur.fetchone()
                    if row is None:
                        cur.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
                        items.append(
                            BulkExecuteItemResult(
                                grievance_id=gid,
                                tracking_ref=None,
                                outcome="failed",
                                message="Not found or outside operational scope",
                            )
                        )
                        continue

                    tracking_ref = str(row[0])
                    dept_id = row[1]
                    juris_id = row[2]
                    curr_status = str(row[3])
                    curr_assignee = row[4]

                    if curr_status == "CLOSED":
                        cur.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
                        items.append(
                            BulkExecuteItemResult(
                                grievance_id=gid,
                                tracking_ref=tracking_ref,
                                outcome="skipped",
                                message="Skipped: grievance is closed",
                            )
                        )
                        continue

                    if curr_assignee == payload.assigned_officer_id:
                        cur.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
                        items.append(
                            BulkExecuteItemResult(
                                grievance_id=gid,
                                tracking_ref=tracking_ref,
                                outcome="skipped",
                                message="Skipped: already assigned to target officer",
                            )
                        )
                        continue

                    next_status = (
                        "ASSIGNED"
                        if curr_status in {"SUBMITTED", "TRIAGE_PENDING", "NEEDS_CLARIFICATION"}
                        else curr_status
                    )

                    cur.execute(
                        """
                        UPDATE app.grievances
                        SET assigned_officer_id = %s,
                            status = %s,
                            updated_at = %s
                        WHERE id = %s
                        """,
                        (payload.assigned_officer_id, next_status, now, gid),
                    )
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
                            gid,
                            dept_id,
                            juris_id,
                            payload.assigned_officer_id,
                            actor.user_id,
                            f"BULK: {payload.assignment_reason}"[:240],
                            now,
                        ),
                    )
                    inserted = cur.fetchone()
                    assignment_id = inserted[0] if inserted else uuid.uuid4()

                    if next_status != curr_status:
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
                                gid,
                                curr_status,
                                next_status,
                                actor.user_id,
                                actor_kind,
                                "BULK_ASSIGNED",
                                payload.assignment_reason,
                            ),
                        )

                    record_audit_event(
                        conn,
                        AuditEventInput(
                            grievance_id=gid,
                            actor_user_id=actor.user_id,
                            actor_kind=staff_actor_kind(actor_role),
                            action="grievance.bulk_assigned",
                            target_table="app.grievances",
                            target_id=str(gid),
                            safe_metadata={
                                "assigned_officer_id": str(payload.assigned_officer_id),
                                "assignment_id": str(assignment_id),
                                "reason": payload.assignment_reason,
                            },
                        ),
                        allow_unprovisioned_fallback=False,
                    )
                    cur.execute(f"RELEASE SAVEPOINT {sp_name}")
                    assigned_ids.append(str(gid))
                    items.append(
                        BulkExecuteItemResult(
                            grievance_id=gid,
                            tracking_ref=tracking_ref,
                            outcome="assigned",
                            assignment_id=assignment_id,
                            message=f"Assigned ({next_status})",
                        )
                    )
            except (errors.InsufficientPrivilege, AuditPersistenceError):
                with conn.cursor() as cur:
                    cur.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
                items.append(
                    BulkExecuteItemResult(
                        grievance_id=gid,
                        tracking_ref=None,
                        outcome="failed",
                        message="Supervisor update migration pending",
                    )
                )

    assigned_count = sum(1 for item in items if item.outcome == "assigned")
    skipped_count = sum(1 for item in items if item.outcome == "skipped")
    failed_count = sum(1 for item in items if item.outcome == "failed")
    return BulkExecuteResponse(
        assigned_officer_id=payload.assigned_officer_id,
        total_requested=len(items),
        assigned_count=assigned_count,
        skipped_count=skipped_count,
        failed_count=failed_count,
        items=items,
    )
