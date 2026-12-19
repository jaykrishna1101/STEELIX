"""Router for C2 Evidence Validation and Safe Derivatives."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.evidence_derivatives.schemas import (
    AttachmentDerivativesResponse,
    EvidenceValidationRequest,
    EvidenceValidationResponse,
)
from app.features.evidence_derivatives.service import (
    list_attachment_derivatives,
    validate_and_generate_derivatives,
)

router = APIRouter(prefix="/evidence", tags=["Evidence Derivatives"])


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
        return parts[1].strip()
    return None


@router.post("/validate-and-derive", response_model=EvidenceValidationResponse)
def validate_evidence(
    payload: EvidenceValidationRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> EvidenceValidationResponse:
    """Validate uploaded media file, strip EXIF metadata, and produce safe derivatives."""
    return validate_and_generate_derivatives(
        user_id=actor.user_id,
        filename=payload.filename,
        declared_mime=payload.declared_mime_type,
        content_base64=payload.content_base64,
        attachment_id=payload.attachment_id,
        settings=settings,
        actor_token=_extract_bearer(authorization),
    )


@router.get("/{attachment_id}/derivatives", response_model=AttachmentDerivativesResponse)
def get_derivatives(
    attachment_id: uuid.UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AttachmentDerivativesResponse:
    """Return available safe derivatives for a grievance attachment."""
    return list_attachment_derivatives(
        user_id=actor.user_id,
        attachment_id=attachment_id,
        settings=settings,
    )
