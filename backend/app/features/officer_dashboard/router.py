"""API routes for O1 Officer Dashboard Foundation."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.ai_case.contracts import EvidenceAnalysisResult
from app.features.officer_dashboard import service
from app.features.officer_dashboard.schemas import (
    OfficerAssignedCasesResponse,
    OfficerContextResponse,
    OfficerGrievanceDetailResponse,
)
from app.schemas.citizen import EvidenceSignedUrlResponse, GrievanceAttachmentItem
from app.schemas.lifecycle_evidence import (
    LifecycleEvidenceItem,
    LifecycleSignedUrlResponse,
    OfficerResolutionContextResponse,
    ResolutionAttemptSummary,
)
from app.services import lifecycle_evidence_service

router = APIRouter(prefix="/officer", tags=["officer-dashboard"])


@router.get("/me", response_model=OfficerContextResponse)
def read_officer_context(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> OfficerContextResponse:
    """Return active staff assignment scopes and assigned workload summary."""
    return service.get_officer_context(actor, settings)


@router.get("/assigned-cases", response_model=OfficerAssignedCasesResponse)
def read_assigned_cases(
    status: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> OfficerAssignedCasesResponse:
    """List cases currently assigned to the authenticated officer."""
    return service.list_assigned_cases(
        actor,
        settings,
        status_filter=status,
        priority_filter=priority,
        search_query=q,
        limit=limit,
        offset=offset,
    )


@router.get("/grievances/{ref_or_id}", response_model=OfficerGrievanceDetailResponse)
def read_officer_grievance_detail(
    ref_or_id: str,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> OfficerGrievanceDetailResponse:
    """Return grievance detail scoped by active staff RLS."""
    return service.get_officer_grievance_detail(actor, ref_or_id, settings)


@router.get(
    "/grievances/{ref_or_id}/attachments",
    response_model=list[GrievanceAttachmentItem],
)
def list_officer_grievance_attachments_route(
    ref_or_id: str,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> list[GrievanceAttachmentItem]:
    """List non-redacted evidence attachment metadata for authorized staff."""
    return service.list_officer_grievance_attachments(actor, ref_or_id, settings)


@router.post(
    "/grievances/{ref_or_id}/attachments/{attachment_id}/analyse",
    response_model=EvidenceAnalysisResult,
)
def analyse_officer_grievance_attachment_route(
    ref_or_id: str,
    attachment_id: uuid.UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> EvidenceAnalysisResult:
    """Run server-side visual/document AI analysis on an uploaded evidence attachment."""
    return service.analyse_officer_grievance_attachment(actor, ref_or_id, attachment_id, settings)


@router.post(
    "/grievances/{ref_or_id}/attachments/{attachment_id}/signed-url",
    response_model=EvidenceSignedUrlResponse,
)
def sign_officer_complaint_attachment_route(
    ref_or_id: str,
    attachment_id: uuid.UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> EvidenceSignedUrlResponse:
    """Issue short-lived authorized signed URL for scoped staff viewing a complaint attachment."""
    return lifecycle_evidence_service.create_staff_attachment_signed_url(
        actor=actor,
        ref_or_id=ref_or_id,
        attachment_id=attachment_id,
        settings=settings,
    )


@router.get(
    "/grievances/{ref_or_id}/resolution-context",
    response_model=OfficerResolutionContextResponse,
)
def read_officer_resolution_context_route(
    ref_or_id: str,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> OfficerResolutionContextResponse:
    """List resolution attempts, staged evidence, capabilities, and dispute counter-evidence."""
    return lifecycle_evidence_service.get_officer_resolution_context(actor, ref_or_id, settings)


@router.post(
    "/grievances/{ref_or_id}/resolution-attempts",
    response_model=ResolutionAttemptSummary,
)
def ensure_pending_resolution_attempt_route(
    ref_or_id: str,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> ResolutionAttemptSummary:
    """Create or reuse an active PENDING resolution attempt for staging resolution evidence."""
    return lifecycle_evidence_service.create_or_get_pending_resolution_attempt(
        actor, ref_or_id, settings
    )


@router.post(
    "/grievances/{ref_or_id}/resolution-attempts/{attempt_id}/evidence",
    response_model=LifecycleEvidenceItem,
    status_code=status.HTTP_201_CREATED,
)
async def stage_officer_resolution_evidence_route(
    ref_or_id: str,
    attempt_id: uuid.UUID,
    file: UploadFile = File(...),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> LifecycleEvidenceItem:
    """Validate, sanitize EXIF, upload, and stage resolution evidence for an attempt."""
    from app.services.evidence_service import read_bounded_upload

    max_mb = (
        settings.resolution_video_max_file_size_mb
        if settings.resolution_video_evidence_enabled
        else settings.resolution_image_max_file_size_mb
    )
    raw_bytes = await read_bounded_upload(file, max_mb=max_mb)
    return lifecycle_evidence_service.stage_resolution_evidence(
        actor=actor,
        ref_or_id=ref_or_id,
        attempt_id=attempt_id,
        raw_bytes=raw_bytes,
        raw_filename=file.filename,
        declared_mime_type=file.content_type,
        settings=settings,
    )


@router.delete(
    "/grievances/{ref_or_id}/resolution-attempts/{attempt_id}/evidence/{evidence_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_staged_officer_resolution_evidence_route(
    ref_or_id: str,
    attempt_id: uuid.UUID,
    evidence_id: uuid.UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Delete un-finalized staged resolution evidence; refuses finalized history deletion."""
    lifecycle_evidence_service.delete_staged_resolution_evidence(
        actor=actor,
        ref_or_id=ref_or_id,
        attempt_id=attempt_id,
        evidence_id=evidence_id,
        settings=settings,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/grievances/{ref_or_id}/lifecycle-evidence/{evidence_id}/signed-url",
    response_model=LifecycleSignedUrlResponse,
)
def sign_staff_lifecycle_evidence_route(
    ref_or_id: str,
    evidence_id: uuid.UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> LifecycleSignedUrlResponse:
    """Issue short-lived authorized signed URL for scoped staff viewing lifecycle evidence."""
    return lifecycle_evidence_service.create_staff_lifecycle_signed_url(
        actor=actor,
        ref_or_id=ref_or_id,
        evidence_id=evidence_id,
        settings=settings,
    )
