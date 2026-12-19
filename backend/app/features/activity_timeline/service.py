"""RLS-scoped citizen activity timeline aggregator (LS-206 C10)."""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.activity_timeline.schemas import (
    ALLOWED_CITIZEN_AUDIT_ACTIONS,
    CitizenActivityEventItem,
    CitizenActivityTimelineResponse,
    TimelineActorRole,
    sanitize_timeline_details,
)
from app.schemas.citizen import status_to_label


def _normalize_actor_role(raw: str) -> TimelineActorRole:
    if raw in ("citizen", "officer", "supervisor", "agent", "system"):
        return raw  # type: ignore[return-value]
    return "system"


def get_citizen_activity_timeline(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    settings: Settings,
) -> CitizenActivityTimelineResponse:
    """Build a strictly citizen-safe timeline from status history and allowlisted audit events."""
    lookup = ref_or_id.strip()
    try:
        parsed_uuid: uuid.UUID | None = uuid.UUID(lookup)
    except ValueError:
        parsed_uuid = None

    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        if parsed_uuid is not None:
            g_row = conn.execute(
                """
                SELECT id, tracking_ref, status
                FROM app.grievances
                WHERE id = %s AND citizen_user_id = %s;
                """,
                (parsed_uuid, citizen.user_id),
            ).fetchone()
        else:
            g_row = conn.execute(
                """
                SELECT id, tracking_ref, status
                FROM app.grievances
                WHERE tracking_ref = %s AND citizen_user_id = %s;
                """,
                (lookup, citizen.user_id),
            ).fetchone()

        if g_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found.",
            )

        grievance_id, tracking_ref, current_status = g_row

        hist_rows = conn.execute(
            """
            SELECT id, to_status, actor_kind, reason_code, safe_note, created_at
            FROM app.grievance_status_history
            WHERE grievance_id = %s
            ORDER BY created_at ASC, id ASC;
            """,
            (grievance_id,),
        ).fetchall()

        audit_rows = conn.execute(
            """
            SELECT id, actor_kind, action, outcome, safe_metadata, occurred_at
            FROM app.audit_events
            WHERE grievance_id = %s
            ORDER BY occurred_at ASC, id ASC;
            """,
            (grievance_id,),
        ).fetchall()

    items: list[CitizenActivityEventItem] = []
    has_citizen_submitted_history = False

    for row in hist_rows:
        hist_id, to_status, actor_kind, reason_code, safe_note, created_at = row
        if reason_code == "CITIZEN_SUBMITTED":
            has_citizen_submitted_history = True
        items.append(
            CitizenActivityEventItem(
                id=f"status:{hist_id}",
                source="status_history",
                occurred_at=created_at,
                event_type="STATUS_TRANSITION",
                status_code=str(to_status),
                status_label=status_to_label(str(to_status)),
                actor_role=_normalize_actor_role(str(actor_kind)),
                reason_code=str(reason_code),
                safe_note=str(safe_note) if safe_note else None,
                safe_details={},
            )
        )

    for row in audit_rows:
        audit_id, actor_kind, action, outcome, safe_metadata, occurred_at = row
        action_str = str(action)
        if str(outcome) != "SUCCEEDED":
            continue
        if action_str not in ALLOWED_CITIZEN_AUDIT_ACTIONS:
            continue
        if has_citizen_submitted_history and action_str in {
            "CITIZEN_SUBMITTED",
            "GRIEVANCE_SUBMITTED",
        }:
            continue
        items.append(
            CitizenActivityEventItem(
                id=f"audit:{audit_id}",
                source="audit_event",
                occurred_at=occurred_at,
                event_type="AUDIT_MILESTONE",
                status_code=None,
                status_label=None,
                actor_role=_normalize_actor_role(str(actor_kind)),
                reason_code=action_str,
                safe_note=None,
                safe_details=sanitize_timeline_details(
                    safe_metadata if isinstance(safe_metadata, dict) else None
                ),
            )
        )

    items.sort(key=lambda item: (item.occurred_at, 0 if item.source == "status_history" else 1))

    return CitizenActivityTimelineResponse(
        grievance_id=grievance_id,
        tracking_ref=str(tracking_ref),
        current_status=str(current_status),
        current_status_label=status_to_label(str(current_status)),
        items=items,
    )
