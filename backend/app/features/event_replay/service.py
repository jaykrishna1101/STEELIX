"""Service layer for V10 Operational Event Replay and Historical State Reconstruction."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.event_replay.schemas import (
    HistoricalStateReconstruction,
    OperationalEventItem,
    OperationalReplayResponse,
)


def _load_operational_events_with_health(
    actor_id: uuid.UUID,
    grievance_id: uuid.UUID,
    settings: Settings,
) -> tuple[str, list[OperationalEventItem], bool]:
    """Aggregate operational events from authoritative history without mutating historical state."""
    raw_events: list[tuple[datetime, str, str, str, dict[str, Any]]] = []
    degraded = False

    with open_rls_transaction(actor_id, settings=settings) as conn:
        with conn.cursor() as cur:
            # 1. Fetch tracking ref & creation time without trusting mutable status/assignee
            cur.execute(
                """
                SELECT tracking_ref, created_at, status, department_id, assigned_officer_id
                FROM app.grievances
                WHERE id = %s
                """,
                (grievance_id,),
            )
            g_row = cur.fetchone()
            if not g_row:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Grievance '{grievance_id}' not found.",
                )
            tracking_ref, created_at, current_g_status, init_dept, _ = g_row

            # 2. Status transitions
            status_rows: list[tuple[Any, ...]] = []
            try:
                cur.execute("SAVEPOINT v10_status_sp;")
                cur.execute(
                    """
                    SELECT created_at, from_status, to_status, actor_kind, reason_code, safe_note
                    FROM app.grievance_status_history
                    WHERE grievance_id = %s
                    ORDER BY created_at ASC
                    """,
                    (grievance_id,),
                )
                status_rows = list(cur.fetchall())
                cur.execute("RELEASE SAVEPOINT v10_status_sp;")
            except Exception:
                cur.execute("ROLLBACK TO SAVEPOINT v10_status_sp;")
                degraded = True

            # 3. Assignments
            assign_rows: list[tuple[Any, ...]] = []
            try:
                cur.execute("SAVEPOINT v10_assign_sp;")
                cur.execute(
                    """
                    SELECT effective_from, department_id, assigned_officer_id, assignment_reason
                    FROM app.grievance_assignments
                    WHERE grievance_id = %s
                    ORDER BY effective_from ASC
                    """,
                    (grievance_id,),
                )
                assign_rows = list(cur.fetchall())
                cur.execute("RELEASE SAVEPOINT v10_assign_sp;")
            except Exception:
                cur.execute("ROLLBACK TO SAVEPOINT v10_assign_sp;")
                degraded = True

    has_creation_history = any(r[1] is None for r in status_rows)
    if not has_creation_history:
        if status_rows and status_rows[0][1]:
            inferred_initial_status = str(status_rows[0][1])
            # Early transitions may start from intermediate statuses (e.g. ASSIGNED), so default
            # registration itself to SUBMITTED unless the record is still a DRAFT.
            if inferred_initial_status not in {"DRAFT", "SUBMITTED"}:
                inferred_initial_status = "SUBMITTED"
        else:
            inferred_initial_status = (
                str(current_g_status)
                if str(current_g_status) in {"DRAFT", "SUBMITTED"}
                else "SUBMITTED"
            )
        raw_events.append(
            (
                created_at,
                "STATUS_TRANSITION",
                "CITIZEN",
                f"Grievance registered in status '{inferred_initial_status}'",
                {
                    "to_status": inferred_initial_status,
                    "department_id": None,
                    "assigned_officer_id": None,
                },
            )
        )

    for r in status_rows:
        summary = (
            f"Grievance registered in status '{r[2]}'"
            if r[1] is None
            else f"Status changed from '{r[1]}' to '{r[2]}'"
        )
        raw_events.append(
            (
                r[0],
                "STATUS_TRANSITION",
                r[3] or "OFFICER",
                summary,
                {"from_status": r[1], "to_status": r[2], "reason": r[4], "note": r[5]},
            )
        )

    for r in assign_rows:
        raw_events.append(
            (
                r[0],
                "ASSIGNMENT",
                "STAFF",
                "Case assigned to department/officer",
                {
                    "department_id": str(r[1]) if r[1] else None,
                    "assigned_officer_id": str(r[2]) if r[2] else None,
                    "reason": r[3],
                },
            )
        )

    # Sort deterministically by timestamp ascending
    raw_events.sort(key=lambda x: x[0])

    items = [
        OperationalEventItem(
            event_id=f"EVT-{grievance_id.hex[:8]}-{idx:04d}",
            timestamp=t,
            event_type=etype,  # type: ignore[arg-type]
            actor_kind=actor,
            summary=summary,
            payload=payload,
            sequence_index=idx,
        )
        for idx, (t, etype, actor, summary, payload) in enumerate(raw_events)
    ]

    return tracking_ref, items, degraded


def load_operational_events(
    actor_id: uuid.UUID,
    grievance_id: uuid.UUID,
    settings: Settings,
) -> tuple[str, list[OperationalEventItem]]:
    """Aggregate, sanitize, and deterministically sort all operational events for a grievance."""
    tracking_ref, items, _ = _load_operational_events_with_health(actor_id, grievance_id, settings)
    return tracking_ref, items


def get_operational_timeline(
    actor_id: uuid.UUID,
    grievance_id: uuid.UUID,
    settings: Settings,
) -> OperationalReplayResponse:
    """Retrieve full sorted operational event timeline."""
    tracking_ref, events, degraded = _load_operational_events_with_health(
        actor_id, grievance_id, settings
    )
    return OperationalReplayResponse(
        grievance_id=grievance_id,
        tracking_ref=tracking_ref,
        events=events,
        total_events=len(events),
        storage_mode="degraded" if degraded else "persisted",
    )


def reconstruct_historical_state(
    actor_id: uuid.UUID,
    grievance_id: uuid.UUID,
    as_of: datetime,
    settings: Settings,
) -> HistoricalStateReconstruction:
    """Simulate state replay by advancing events until reaching `as_of`."""
    _, events, degraded = _load_operational_events_with_health(actor_id, grievance_id, settings)

    current_status = "PRE_CREATION"
    assigned_officer: uuid.UUID | None = None
    department: uuid.UUID | None = None
    replayed = 0
    last_event: str | None = None

    as_of_utc = as_of if as_of.tzinfo else as_of.replace(tzinfo=UTC)

    for ev in events:
        ev_time = ev.timestamp if ev.timestamp.tzinfo else ev.timestamp.replace(tzinfo=UTC)
        if ev_time > as_of_utc:
            break

        replayed += 1
        last_event = ev.summary

        if ev.event_type == "STATUS_TRANSITION":
            if "to_status" in ev.payload and ev.payload["to_status"]:
                current_status = ev.payload["to_status"]
            if "assigned_officer_id" in ev.payload and ev.payload["assigned_officer_id"]:
                assigned_officer = uuid.UUID(ev.payload["assigned_officer_id"])
            if "department_id" in ev.payload and ev.payload["department_id"]:
                department = uuid.UUID(ev.payload["department_id"])

        elif ev.event_type == "ASSIGNMENT":
            if "assigned_officer_id" in ev.payload and ev.payload["assigned_officer_id"]:
                assigned_officer = uuid.UUID(ev.payload["assigned_officer_id"])
            if "department_id" in ev.payload and ev.payload["department_id"]:
                department = uuid.UUID(ev.payload["department_id"])

    return HistoricalStateReconstruction(
        grievance_id=grievance_id,
        as_of_timestamp=as_of,
        status_at_time=current_status,
        assigned_officer_id=assigned_officer,
        department_id=department,
        events_replayed=replayed,
        last_event_applied=last_event,
        storage_mode="degraded" if degraded else "persisted",
    )
