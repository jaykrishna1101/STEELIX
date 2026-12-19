"""Database-backed C8 communication service for citizen and authorized staff workflows."""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from psycopg import Connection
from psycopg import Error as PsycopgError

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.schemas.communication import (
    CitizenReplyRequest,
    ConversationPageResponse,
    DepartmentMessageRequest,
    GrievanceMessageItem,
    InternalNoteItem,
    InternalNotePageResponse,
    InternalNoteRequest,
    MarkMessageReadResponse,
    MessageSenderType,
)


def _parse_lookup_ref(ref_or_id: str) -> tuple[uuid.UUID | None, str]:
    """Parse path identifier cleanly as either a grievance UUID or tracking_ref."""
    lookup = ref_or_id.strip()
    if not lookup:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grievance not found.",
        )
    try:
        return uuid.UUID(lookup), lookup
    except ValueError:
        return None, lookup


def _sender_display_label(sender_type: MessageSenderType, department_name: str) -> str:
    """Return safe, non-PII sender label suitable for portal rendering."""
    if sender_type == "CITIZEN":
        return "Citizen"
    if sender_type == "DEPARTMENT_OFFICER":
        return department_name or "Responsible Department"
    return "LokSuno System"


def _resolve_citizen_grievance(
    conn: Connection,
    citizen_user_id: uuid.UUID,
    ref_or_id: str,
) -> tuple[uuid.UUID, str, str]:
    """Resolve and verify ownership of a grievance for an authenticated citizen."""
    parsed_uuid, lookup = _parse_lookup_ref(ref_or_id)
    if parsed_uuid is not None:
        row = conn.execute(
            """
            SELECT g.id, g.tracking_ref, d.department_name
            FROM app.grievances g
            JOIN app.departments d ON d.id = g.department_id
            WHERE g.id = %s AND g.citizen_user_id = %s;
            """,
            (parsed_uuid, citizen_user_id),
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT g.id, g.tracking_ref, d.department_name
            FROM app.grievances g
            JOIN app.departments d ON d.id = g.department_id
            WHERE g.tracking_ref = %s AND g.citizen_user_id = %s;
            """,
            (lookup, citizen_user_id),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grievance not found.",
        )
    return row[0], row[1], row[2]


def _resolve_authorized_staff_grievance(
    conn: Connection,
    actor_user_id: uuid.UUID,
    ref_or_id: str,
    *,
    require_officer_reply: bool = False,
) -> tuple[uuid.UUID, str, uuid.UUID, str, str]:
    """Verify server-side staff assignment scope in DB without trusting client roles."""
    parsed_uuid, lookup = _parse_lookup_ref(ref_or_id)

    staff_rows = conn.execute(
        """
        SELECT role, department_id, jurisdiction_id
        FROM app.staff_assignments
        WHERE user_id = %s AND is_active = true;
        """,
        (actor_user_id,),
    ).fetchall()

    if not staff_rows:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active department staff assignment is required.",
        )

    where_clause = "g.id = %s" if parsed_uuid is not None else "g.tracking_ref = %s"
    where_param = parsed_uuid if parsed_uuid is not None else lookup
    g_row = conn.execute(
        f"""
        SELECT
            g.id,
            g.tracking_ref,
            g.department_id,
            d.department_name,
            g.jurisdiction_id,
            g.assigned_officer_id,
            g.is_sensitive
        FROM app.grievances g
        JOIN app.departments d ON d.id = g.department_id
        WHERE {where_clause};
        """,
        (where_param,),
    ).fetchone()

    if g_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grievance not found.",
        )

    (
        grievance_id,
        tracking_ref,
        department_id,
        department_name,
        jurisdiction_id,
        assigned_officer_id,
        is_sensitive,
    ) = g_row

    matched_role: str | None = None
    for role, sa_dept_id, sa_jur_id in staff_rows:
        if sa_dept_id is None or sa_dept_id != department_id:
            continue
        if role == "officer":
            if assigned_officer_id == actor_user_id or (
                not is_sensitive and sa_jur_id is not None and sa_jur_id == jurisdiction_id
            ):
                matched_role = "officer"
                break
        elif role == "supervisor" and not require_officer_reply:
            if not is_sensitive and (sa_jur_id is None or sa_jur_id == jurisdiction_id):
                matched_role = "supervisor"

    if matched_role is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access communication for this grievance.",
        )

    return grievance_id, tracking_ref, department_id, department_name, matched_role


def _fetch_conversation_page(
    conn: Connection,
    grievance_id: uuid.UUID,
    tracking_ref: str,
    department_name: str,
    limit: int,
    offset: int,
) -> ConversationPageResponse:
    """Read paginated citizen-visible thread entries ordered chronologically."""
    counts_row = conn.execute(
        """
        SELECT
            COUNT(*)::int,
            COUNT(*) FILTER (
                WHERE read_by_citizen_at IS NULL AND sender_type <> 'CITIZEN'
            )::int,
            COUNT(*) FILTER (
                WHERE read_by_department_at IS NULL AND sender_type = 'CITIZEN'
            )::int
        FROM app.grievance_messages
        WHERE grievance_id = %s;
        """,
        (grievance_id,),
    ).fetchone()

    total_count = int(counts_row[0]) if counts_row else 0
    unread_citizen = int(counts_row[1]) if counts_row else 0
    unread_department = int(counts_row[2]) if counts_row else 0

    rows = conn.execute(
        """
        SELECT
            m.id,
            m.grievance_id,
            m.sender_type,
            m.message_kind,
            m.message_body,
            m.read_by_citizen_at,
            m.read_by_department_at,
            m.created_at
        FROM app.grievance_messages m
        WHERE m.grievance_id = %s
        ORDER BY m.created_at ASC, m.id ASC
        LIMIT %s OFFSET %s;
        """,
        (grievance_id, limit, offset),
    ).fetchall()

    items = [
        GrievanceMessageItem(
            id=row[0],
            grievance_id=row[1],
            sender_type=row[2],
            message_kind=row[3],
            sender_label=_sender_display_label(row[2], department_name),
            message_body=row[4],
            read_by_citizen_at=row[5],
            read_by_department_at=row[6],
            created_at=row[7],
        )
        for row in rows
    ]

    return ConversationPageResponse(
        grievance_id=grievance_id,
        tracking_ref=tracking_ref,
        total_count=total_count,
        unread_for_citizen_count=unread_citizen,
        unread_for_department_count=unread_department,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items) < total_count),
        items=items,
    )


def list_citizen_messages(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    limit: int = 20,
    offset: int = 0,
    settings: Settings | None = None,
) -> ConversationPageResponse:
    """List citizen-visible messages for an authenticated citizen's own grievance."""
    with open_rls_transaction(citizen.user_id, settings) as conn:
        grievance_id, tracking_ref, department_name = _resolve_citizen_grievance(
            conn, citizen.user_id, ref_or_id
        )
        return _fetch_conversation_page(
            conn, grievance_id, tracking_ref, department_name, limit, offset
        )


def send_citizen_reply(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    payload: CitizenReplyRequest,
    settings: Settings | None = None,
) -> GrievanceMessageItem:
    """Append a citizen reply/clarification to an owned grievance thread."""
    with open_rls_transaction(citizen.user_id, settings) as conn:
        grievance_id, _tracking_ref, department_name = _resolve_citizen_grievance(
            conn, citizen.user_id, ref_or_id
        )
        try:
            row = conn.execute(
                """
                INSERT INTO app.grievance_messages (
                    grievance_id,
                    sender_user_id,
                    sender_type,
                    message_kind,
                    department_id,
                    message_body
                )
                VALUES (%s, %s, 'CITIZEN', %s, NULL, %s)
                RETURNING
                    id,
                    grievance_id,
                    sender_type,
                    message_kind,
                    message_body,
                    read_by_citizen_at,
                    read_by_department_at,
                    created_at;
                """,
                (
                    grievance_id,
                    citizen.user_id,
                    payload.message_kind,
                    payload.message_body,
                ),
            ).fetchone()
        except PsycopgError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not permitted to post a message on this grievance.",
            ) from exc

    assert row is not None
    return GrievanceMessageItem(
        id=row[0],
        grievance_id=row[1],
        sender_type=row[2],
        message_kind=row[3],
        sender_label=_sender_display_label(row[2], department_name),
        message_body=row[4],
        read_by_citizen_at=row[5],
        read_by_department_at=row[6],
        created_at=row[7],
    )


def mark_message_read_by_citizen(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    message_id: uuid.UUID,
    settings: Settings | None = None,
) -> MarkMessageReadResponse:
    """Record citizen read timestamp on an incoming department or system message."""
    with open_rls_transaction(citizen.user_id, settings) as conn:
        grievance_id, _tracking_ref, _dept_name = _resolve_citizen_grievance(
            conn, citizen.user_id, ref_or_id
        )
        row = conn.execute(
            """
            UPDATE app.grievance_messages
            SET read_by_citizen_at = COALESCE(read_by_citizen_at, now())
            WHERE id = %s
              AND grievance_id = %s
              AND sender_type <> 'CITIZEN'
            RETURNING id, grievance_id, read_by_citizen_at, read_by_department_at;
            """,
            (message_id, grievance_id),
        ).fetchone()

        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Message not found or does not accept citizen read acknowledgement.",
            )

    return MarkMessageReadResponse(
        message_id=row[0],
        grievance_id=row[1],
        read_by_citizen_at=row[2],
        read_by_department_at=row[3],
    )


def list_officer_messages(
    staff_actor: AuthenticatedCitizen,
    ref_or_id: str,
    limit: int = 20,
    offset: int = 0,
    settings: Settings | None = None,
) -> ConversationPageResponse:
    """List citizen-visible thread messages for an authorized department officer/supervisor."""
    with open_rls_transaction(staff_actor.user_id, settings) as conn:
        grievance_id, tracking_ref, _dept_id, dept_name, _role = (
            _resolve_authorized_staff_grievance(
                conn, staff_actor.user_id, ref_or_id, require_officer_reply=False
            )
        )
        return _fetch_conversation_page(conn, grievance_id, tracking_ref, dept_name, limit, offset)


def send_officer_message(
    staff_actor: AuthenticatedCitizen,
    ref_or_id: str,
    payload: DepartmentMessageRequest,
    settings: Settings | None = None,
) -> GrievanceMessageItem:
    """Append an authorized department officer response or info request."""
    with open_rls_transaction(staff_actor.user_id, settings) as conn:
        grievance_id, _tracking_ref, dept_id, dept_name, _role = (
            _resolve_authorized_staff_grievance(
                conn, staff_actor.user_id, ref_or_id, require_officer_reply=True
            )
        )
        try:
            row = conn.execute(
                """
                INSERT INTO app.grievance_messages (
                    grievance_id,
                    sender_user_id,
                    sender_type,
                    message_kind,
                    department_id,
                    message_body
                )
                VALUES (%s, %s, 'DEPARTMENT_OFFICER', %s, %s, %s)
                RETURNING
                    id,
                    grievance_id,
                    sender_type,
                    message_kind,
                    message_body,
                    read_by_citizen_at,
                    read_by_department_at,
                    created_at;
                """,
                (
                    grievance_id,
                    staff_actor.user_id,
                    payload.message_kind,
                    dept_id,
                    payload.message_body,
                ),
            ).fetchone()
        except PsycopgError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not permitted to send a department message for this grievance.",
            ) from exc

    assert row is not None
    return GrievanceMessageItem(
        id=row[0],
        grievance_id=row[1],
        sender_type=row[2],
        message_kind=row[3],
        sender_label=_sender_display_label(row[2], dept_name),
        message_body=row[4],
        read_by_citizen_at=row[5],
        read_by_department_at=row[6],
        created_at=row[7],
    )


def mark_message_read_by_department(
    staff_actor: AuthenticatedCitizen,
    ref_or_id: str,
    message_id: uuid.UUID,
    settings: Settings | None = None,
) -> MarkMessageReadResponse:
    """Record department read timestamp on an incoming citizen message."""
    with open_rls_transaction(staff_actor.user_id, settings) as conn:
        grievance_id, _tracking_ref, _dept_id, _dept_name, _role = (
            _resolve_authorized_staff_grievance(
                conn, staff_actor.user_id, ref_or_id, require_officer_reply=True
            )
        )
        row = conn.execute(
            """
            UPDATE app.grievance_messages
            SET read_by_department_at = COALESCE(read_by_department_at, now())
            WHERE id = %s
              AND grievance_id = %s
              AND sender_type = 'CITIZEN'
            RETURNING id, grievance_id, read_by_citizen_at, read_by_department_at;
            """,
            (message_id, grievance_id),
        ).fetchone()

        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Citizen message not found or not eligible for department acknowledgement.",
            )

    return MarkMessageReadResponse(
        message_id=row[0],
        grievance_id=row[1],
        read_by_citizen_at=row[2],
        read_by_department_at=row[3],
    )


def list_officer_internal_notes(
    staff_actor: AuthenticatedCitizen,
    ref_or_id: str,
    limit: int = 20,
    offset: int = 0,
    settings: Settings | None = None,
) -> InternalNotePageResponse:
    """List private internal staff notes (strictly excluded from citizen access)."""
    with open_rls_transaction(staff_actor.user_id, settings) as conn:
        grievance_id, tracking_ref, _dept_id, _dept_name, _role = (
            _resolve_authorized_staff_grievance(
                conn, staff_actor.user_id, ref_or_id, require_officer_reply=False
            )
        )
        count_row = conn.execute(
            """
            SELECT COUNT(*)::int
            FROM app.grievance_internal_notes
            WHERE grievance_id = %s;
            """,
            (grievance_id,),
        ).fetchone()
        total_count = int(count_row[0]) if count_row else 0

        rows = conn.execute(
            """
            SELECT id, grievance_id, author_user_id, author_role, note_body, created_at
            FROM app.grievance_internal_notes
            WHERE grievance_id = %s
            ORDER BY created_at ASC, id ASC
            LIMIT %s OFFSET %s;
            """,
            (grievance_id, limit, offset),
        ).fetchall()

    items = [
        InternalNoteItem(
            id=row[0],
            grievance_id=row[1],
            author_user_id=row[2],
            author_role=row[3],
            note_body=row[4],
            created_at=row[5],
        )
        for row in rows
    ]

    return InternalNotePageResponse(
        grievance_id=grievance_id,
        tracking_ref=tracking_ref,
        total_count=total_count,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items) < total_count),
        items=items,
    )


def create_officer_internal_note(
    staff_actor: AuthenticatedCitizen,
    ref_or_id: str,
    payload: InternalNoteRequest,
    settings: Settings | None = None,
) -> InternalNoteItem:
    """Append a private internal note restricted to authorized department staff."""
    with open_rls_transaction(staff_actor.user_id, settings) as conn:
        grievance_id, _tracking_ref, _dept_id, _dept_name, staff_role = (
            _resolve_authorized_staff_grievance(
                conn, staff_actor.user_id, ref_or_id, require_officer_reply=False
            )
        )
        try:
            row = conn.execute(
                """
                INSERT INTO app.grievance_internal_notes (
                    grievance_id,
                    author_user_id,
                    author_role,
                    note_body
                )
                VALUES (%s, %s, %s, %s)
                RETURNING id, grievance_id, author_user_id, author_role, note_body, created_at;
                """,
                (
                    grievance_id,
                    staff_actor.user_id,
                    staff_role,
                    payload.note_body,
                ),
            ).fetchone()
        except PsycopgError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not permitted to create internal note for this grievance.",
            ) from exc

    assert row is not None
    return InternalNoteItem(
        id=row[0],
        grievance_id=row[1],
        author_user_id=row[2],
        author_role=row[3],
        note_body=row[4],
        created_at=row[5],
    )
