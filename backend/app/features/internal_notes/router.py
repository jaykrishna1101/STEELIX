"""API routes for O12 Private Internal Officer Notes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.internal_notes import service
from app.features.internal_notes.schemas import (
    InternalNoteCreateRequest,
    InternalNoteItem,
    InternalNotesListResponse,
)

router = APIRouter(prefix="/officer/grievances", tags=["internal-notes"])


@router.get("/{ref_or_id}/internal-notes", response_model=InternalNotesListResponse)
def read_internal_notes(
    ref_or_id: str,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> InternalNotesListResponse:
    """List internal staff-only notes for a grievance."""
    return service.list_internal_notes(actor, ref_or_id, settings)


@router.post(
    "/{ref_or_id}/internal-notes",
    response_model=InternalNoteItem,
    status_code=status.HTTP_201_CREATED,
)
def append_internal_note(
    ref_or_id: str,
    payload: InternalNoteCreateRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> InternalNoteItem:
    """Create a staff-only note hidden from citizens."""
    return service.create_internal_note(actor, ref_or_id, payload, settings)
