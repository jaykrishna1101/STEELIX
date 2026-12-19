"""Officer and department C8 communication endpoints gated by staff_assignments & RLS.

Intended for consumption by Developer B's O1/O2 officer portal workflows.
Never trusts client-supplied roles; authorization is verified in PostgreSQL
against app.staff_assignments and RLS policies.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.schemas.communication import (
    ConversationPageResponse,
    DepartmentMessageRequest,
    GrievanceMessageItem,
    InternalNoteItem,
    InternalNotePageResponse,
    InternalNoteRequest,
    MarkMessageReadResponse,
)
from app.services import communication_service

router = APIRouter(prefix="/officer", tags=["officer-communication"])


@router.get("/grievances/{ref_or_id}/messages", response_model=ConversationPageResponse)
def read_officer_grievance_messages(
    ref_or_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> ConversationPageResponse:
    """List citizen-visible messages for a grievance within verified officer scope."""
    return communication_service.list_officer_messages(
        actor, ref_or_id, limit=limit, offset=offset, settings=settings
    )


@router.post(
    "/grievances/{ref_or_id}/messages",
    response_model=GrievanceMessageItem,
    status_code=status.HTTP_201_CREATED,
)
def post_officer_grievance_message(
    ref_or_id: str,
    payload: DepartmentMessageRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> GrievanceMessageItem:
    """Post an official department reply or info request to the citizen thread."""
    return communication_service.send_officer_message(actor, ref_or_id, payload, settings=settings)


@router.post(
    "/grievances/{ref_or_id}/messages/{message_id}/read",
    response_model=MarkMessageReadResponse,
)
def mark_citizen_message_read_by_department(
    ref_or_id: str,
    message_id: uuid.UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> MarkMessageReadResponse:
    """Mark an incoming citizen thread message as read by the department officer."""
    return communication_service.mark_message_read_by_department(
        actor, ref_or_id, message_id, settings=settings
    )


@router.get(
    "/grievances/{ref_or_id}/communication-internal-notes",
    response_model=InternalNotePageResponse,
)
def read_officer_internal_notes(
    ref_or_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> InternalNotePageResponse:
    """List private internal staff notes (strictly inaccessible to citizen accounts)."""
    return communication_service.list_officer_internal_notes(
        actor, ref_or_id, limit=limit, offset=offset, settings=settings
    )


@router.post(
    "/grievances/{ref_or_id}/communication-internal-notes",
    response_model=InternalNoteItem,
    status_code=status.HTTP_201_CREATED,
)
def post_officer_internal_note(
    ref_or_id: str,
    payload: InternalNoteRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> InternalNoteItem:
    """Append a private internal staff note isolated from the citizen portal."""
    return communication_service.create_officer_internal_note(
        actor, ref_or_id, payload, settings=settings
    )
