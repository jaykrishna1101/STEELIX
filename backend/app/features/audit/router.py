"""Read-only API routes for immutable grievance audit trails (LS-204 P1).

Explicitly exposes GET only; client-initiated POST/PUT/PATCH/DELETE on audit events
are prohibited so audit records remain append-only and server-attributed.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.audit import service as audit_service
from app.features.audit.schemas import AuditEventListResponse

router = APIRouter(tags=["audit"])


@router.get(
    "/grievances/{ref_or_id}/audit",
    response_model=AuditEventListResponse,
    summary="List immutable audit events for a citizen-owned grievance",
)
def read_my_grievance_audit_trail(
    ref_or_id: str,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AuditEventListResponse:
    """Return read-only, sanitized audit history for a citizen-owned grievance."""
    return audit_service.list_grievance_audit_events(citizen, ref_or_id, settings)
