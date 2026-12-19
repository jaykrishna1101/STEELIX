"""Append-only audit persistence and RLS-scoped audit retrieval (LS-204 P1)."""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

import psycopg
from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.audit.schemas import (
    AuditActorKind,
    AuditEventInput,
    AuditEventItem,
    AuditEventListResponse,
    sanitize_audit_metadata,
)

logger = logging.getLogger(__name__)


def staff_actor_kind(actor_role: str) -> AuditActorKind:
    """Map database staff role ('officer'|'supervisor'|'admin') to audit actor_kind."""
    return "supervisor" if actor_role in {"supervisor", "admin"} else "officer"


class AuditPersistenceError(RuntimeError):
    """Raised when an immutable audit record cannot be persisted."""


def record_audit_event(
    conn: psycopg.Connection[Any],
    event: AuditEventInput,
    *,
    allow_unprovisioned_fallback: bool = False,
) -> uuid.UUID | None:
    """Append an immutable audit record inside the caller's active RLS transaction.

    Uses app.append_audit_event(...) (SECURITY DEFINER) so authenticated runtime
    connections never require direct INSERT/UPDATE/DELETE grants on app.audit_events.
    """
    metadata_json = json.dumps(sanitize_audit_metadata(event.safe_metadata))
    try:
        with conn.transaction():
            row = conn.execute(
                """
                SELECT app.append_audit_event(
                    %s::uuid,
                    %s::text,
                    %s::text,
                    %s::text,
                    %s::text,
                    %s::text,
                    %s::text,
                    %s::jsonb
                );
                """,
                (
                    event.grievance_id,
                    event.actor_kind,
                    event.action,
                    event.target_table,
                    event.target_id,
                    event.policy_version,
                    event.outcome,
                    metadata_json,
                ),
            ).fetchone()
            if not row:
                if allow_unprovisioned_fallback:
                    return None
                raise AuditPersistenceError(
                    "Unable to record immutable audit event; "
                    "database audit function returned no id."
                )
            return row[0]
    except (psycopg.errors.UndefinedFunction, psycopg.errors.InsufficientPrivilege) as exc:
        if allow_unprovisioned_fallback:
            logger.warning(
                "Audit append function unavailable on DB (%s); "
                "awaiting DB steward migration P1_audit_immutability.sql.",
                type(exc).__name__,
            )
            return None
        raise AuditPersistenceError(
            "Unable to record immutable audit event; database audit function is not provisioned."
        ) from exc


def record_citizen_audit_event(
    citizen: AuthenticatedCitizen,
    event: AuditEventInput,
    settings: Settings,
    *,
    allow_unprovisioned_fallback: bool = True,
) -> uuid.UUID | None:
    """Open a scoped RLS transaction for the citizen and record an immutable audit event."""
    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        return record_audit_event(
            conn,
            event,
            allow_unprovisioned_fallback=allow_unprovisioned_fallback,
        )


def list_grievance_audit_events(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    settings: Settings,
) -> AuditEventListResponse:
    """Return chronological read-only audit events for a citizen-owned grievance."""
    lookup = ref_or_id.strip()
    try:
        parsed_uuid: uuid.UUID | None = uuid.UUID(lookup)
    except ValueError:
        parsed_uuid = None

    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        if parsed_uuid is not None:
            g_row = conn.execute(
                """
                SELECT id, tracking_ref
                FROM app.grievances
                WHERE id = %s AND citizen_user_id = %s;
                """,
                (parsed_uuid, citizen.user_id),
            ).fetchone()
        else:
            g_row = conn.execute(
                """
                SELECT id, tracking_ref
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

        grievance_id, tracking_ref = g_row
        rows = conn.execute(
            """
            SELECT
                id,
                grievance_id,
                actor_user_id,
                actor_kind,
                action,
                target_table,
                target_id,
                policy_version,
                outcome,
                safe_metadata,
                occurred_at
            FROM app.audit_events
            WHERE grievance_id = %s
            ORDER BY occurred_at ASC, id ASC;
            """,
            (grievance_id,),
        ).fetchall()

    items = [
        AuditEventItem(
            id=r[0],
            grievance_id=r[1],
            actor_user_id=r[2],
            actor_kind=r[3],
            action=r[4],
            target_table=r[5],
            target_id=r[6],
            policy_version=r[7],
            outcome=r[8],
            safe_metadata=sanitize_audit_metadata(r[9] if isinstance(r[9], dict) else {}),
            occurred_at=r[10],
        )
        for r in rows
    ]

    return AuditEventListResponse(
        grievance_id=grievance_id,
        tracking_ref=tracking_ref,
        items=items,
    )
