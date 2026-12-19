"""Service layer for O12 Private Internal Officer Notes."""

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
from app.features.internal_notes.schemas import (
    InternalNoteCreateRequest,
    InternalNoteItem,
    InternalNotesListResponse,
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
            detail="Active officer or supervisor role required for internal notes.",
        )
    return max((str(row[0]) for row in rows), key=lambda role: _ROLE_PRIORITY.get(role, 0))


def _lookup_grievance(conn: Connection[Any], ref_or_id: str) -> tuple[uuid.UUID, str]:
    cleaned = ref_or_id.strip()
    try:
        where_sql, lookup_val = "g.id = %s", uuid.UUID(cleaned)
    except ValueError:
        where_sql, lookup_val = "UPPER(g.tracking_ref) = UPPER(%s)", cleaned

    with conn.cursor() as cur:
        cur.execute(
            f"SELECT g.id, g.tracking_ref FROM app.grievances g WHERE {where_sql}", (lookup_val,)
        )
        row = cur.fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grievance not found or outside your operational scope.",
        )
    return row[0], str(row[1])


def list_internal_notes(
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    settings: Settings,
) -> InternalNotesListResponse:
    """Return staff-only internal notes for an accessible grievance."""
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _resolve_staff_role(conn, actor.user_id)
        grievance_id, tracking_ref = _lookup_grievance(conn, ref_or_id)

        try:
            with conn.cursor() as cur:
                cur.execute("SAVEPOINT o12_notes_read")
                cur.execute(
                    """
                    SELECT id, grievance_id, author_user_id, note_type, note_body, created_at
                    FROM app.grievance_internal_notes
                    WHERE grievance_id = %s
                    ORDER BY created_at DESC
                    """,
                    (grievance_id,),
                )
                rows = cur.fetchall()
                cur.execute("RELEASE SAVEPOINT o12_notes_read")
        except (errors.UndefinedTable, errors.InsufficientPrivilege):
            with conn.cursor() as cur:
                cur.execute("ROLLBACK TO SAVEPOINT o12_notes_read")
            return InternalNotesListResponse(
                grievance_id=grievance_id,
                tracking_ref=tracking_ref,
                storage_mode="migration_pending",
                items=[],
            )

    items = [
        InternalNoteItem(
            id=row[0],
            grievance_id=row[1],
            author_user_id=row[2],
            note_type=row[3],
            note_body=row[4],
            created_at=row[5],
        )
        for row in rows
    ]
    return InternalNotesListResponse(
        grievance_id=grievance_id,
        tracking_ref=tracking_ref,
        storage_mode="database",
        items=items,
    )


def create_internal_note(
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    payload: InternalNoteCreateRequest,
    settings: Settings,
) -> InternalNoteItem:
    """Create a staff-only note hidden completely from citizen APIs."""
    now = datetime.now(UTC)
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        actor_role = _resolve_staff_role(conn, actor.user_id)
        grievance_id, _tracking_ref = _lookup_grievance(conn, ref_or_id)

        try:
            with conn.cursor() as cur:
                cur.execute("SAVEPOINT o12_notes_write")
                cur.execute(
                    """
                    INSERT INTO app.grievance_internal_notes (
                        grievance_id,
                        author_user_id,
                        note_type,
                        note_body,
                        created_at
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING id, created_at
                    """,
                    (grievance_id, actor.user_id, payload.note_type, payload.note_body, now),
                )
                inserted = cur.fetchone()
                note_id = inserted[0] if inserted else uuid.uuid4()
                created_at = inserted[1] if inserted else now
                cur.execute("RELEASE SAVEPOINT o12_notes_write")
        except (errors.UndefinedTable, errors.InsufficientPrivilege) as exc:
            with conn.cursor() as cur:
                cur.execute("ROLLBACK TO SAVEPOINT o12_notes_write")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Database migration O12_internal_notes.sql is required to save internal notes."
                ),
            ) from exc

        try:
            record_audit_event(
                conn,
                AuditEventInput(
                    grievance_id=grievance_id,
                    actor_user_id=actor.user_id,
                    actor_kind=staff_actor_kind(actor_role),
                    action="grievance.internal_note_added",
                    target_table="app.grievance_internal_notes",
                    target_id=str(note_id),
                    safe_metadata={"note_type": payload.note_type},
                ),
                allow_unprovisioned_fallback=False,
            )
        except AuditPersistenceError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Database audit function is unavailable; internal note transaction rolled back."
                ),
            ) from exc

    return InternalNoteItem(
        id=note_id,
        grievance_id=grievance_id,
        author_user_id=actor.user_id,
        note_type=payload.note_type,
        note_body=payload.note_body,
        created_at=created_at,
    )
