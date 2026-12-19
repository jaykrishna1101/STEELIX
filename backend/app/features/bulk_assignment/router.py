"""API routes for O9 Bulk Assignment."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.bulk_assignment import service
from app.features.bulk_assignment.schemas import (
    BulkAssignRequest,
    BulkExecuteResponse,
    BulkPreviewResponse,
)

router = APIRouter(prefix="/officer/grievances/bulk-assign", tags=["bulk-assignment"])


@router.post("/preview", response_model=BulkPreviewResponse)
def preview_bulk_assign(
    payload: BulkAssignRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> BulkPreviewResponse:
    """Validate eligibility across selected grievances prior to bulk assignment."""
    return service.preview_bulk_assignment(actor, payload, settings)


@router.post("/execute", response_model=BulkExecuteResponse)
def execute_bulk_assign(
    payload: BulkAssignRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> BulkExecuteResponse:
    """Execute bulk assignment with savepoint-isolated per-item results."""
    return service.execute_bulk_assignment(actor, payload, settings)
