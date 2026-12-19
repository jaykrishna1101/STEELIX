"""Read-only P2 Before/After Audit Comparison API route for LokSuno."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.schemas.officer_audit import AuditActorType, AuditComparisonResponse
from app.services import officer_audit_service
from app.services.officer_audit_service import AuditComparisonQuery

router = APIRouter(prefix="/officer", tags=["officer-audit"])


@router.get(
    "/grievances/{ref_or_id}/audit-comparison",
    response_model=AuditComparisonResponse,
)
def read_grievance_audit_comparison(
    ref_or_id: str,
    event_type: str | None = Query(default=None, max_length=80),
    actor_type: AuditActorType | None = None,
    field_name: str | None = Query(default=None, max_length=64),
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AuditComparisonResponse:
    """Return read-only, allowlisted before/after audit diffs for an authorized grievance."""
    query = AuditComparisonQuery(
        event_type=event_type,
        actor_type=actor_type,
        field_name=field_name,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return officer_audit_service.get_grievance_audit_comparison(
        actor, ref_or_id, query, settings=settings
    )
