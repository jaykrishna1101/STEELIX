"""Router for P4 Identity Anonymisation and Safe Public Projections."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.identity_anonymisation.schemas import (
    AnonymisedGrievanceProjection,
    BatchSafeExportRequest,
    BatchSafeExportResponse,
    DisclosureAudience,
)
from app.features.identity_anonymisation.service import (
    batch_safe_export,
    get_anonymised_grievance,
)

router = APIRouter(prefix="/privacy", tags=["Identity Anonymisation"])


@router.get("/anonymised-grievance/{ref_or_id}", response_model=AnonymisedGrievanceProjection)
def get_anonymised_case(
    ref_or_id: str,
    audience: DisclosureAudience = Query("PUBLIC"),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AnonymisedGrievanceProjection:
    """Return grievance projection with citizen identity and coordinates stripped."""
    return get_anonymised_grievance(
        ref_or_id=ref_or_id,
        actor_id=actor.user_id,
        audience=audience,
        settings=settings,
    )


@router.post("/project-safe-export", response_model=BatchSafeExportResponse)
def export_safe_projections(
    payload: BatchSafeExportRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> BatchSafeExportResponse:
    """Export batch of grievance records with deterministic pseudonymisation."""
    return batch_safe_export(
        actor_id=actor.user_id,
        payload=payload,
        settings=settings,
    )
