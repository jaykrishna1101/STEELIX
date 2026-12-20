"""Citizen-authenticated API routes for LokSuno Phase 1."""

from __future__ import annotations

import uuid
from typing import Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Header,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)

from app.core.auth import AuthenticatedCitizen, get_citizen_bearer_token, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.audit.schemas import AuditEventInput
from app.features.audit.service import record_citizen_audit_event
from app.features.department_ai.classification_service import (
    GrievanceClassificationService,
    build_grievance_classification_service,
)
from app.schemas.citizen import (
    ALLOWED_RADIUS_SEARCH_PRESETS,
    AreaSearchRequest,
    AreaSearchResponse,
    CategoryMasterItem,
    CitizenHeatmapResponse,
    CitizenMapLayersResponse,
    CitizenOutstandingWorkResponse,
    CitizenProfileResponse,
    CreateGrievanceRequest,
    EvidenceSignedUrlResponse,
    ForwardGeocodeResponse,
    GrievanceAttachmentItem,
    GrievanceDetailResponse,
    GrievanceFilterGroup,
    GrievanceListResponse,
    JurisdictionItem,
    RadiusSearchResponse,
    ReverseGeocodeResponse,
    UpdateCitizenProfileRequest,
)
from app.schemas.communication import (
    CitizenReplyRequest,
    ConversationPageResponse,
    GrievanceMessageItem,
    MarkMessageReadResponse,
)
from app.schemas.feedback_dispute import (
    GrievanceDisputeItem,
    ResolutionFeedbackItem,
    ResolutionFeedbackOverviewResponse,
    SubmitDisputeRequest,
    SubmitResolutionFeedbackRequest,
)
from app.schemas.lifecycle_evidence import (
    CitizenResolutionViewResponse,
    LifecycleEvidenceItem,
    LifecycleSignedUrlResponse,
)
from app.schemas.service_area import DepartmentCatalogItem, DepartmentServiceAreasResponse
from app.services import (
    citizen_service,
    communication_service,
    evidence_service,
    feedback_dispute_service,
    geocoding_service,
    grievance_intake_service,
    receipt_service,
)
from app.services.autonomous_intake_pipeline import run_autonomous_post_intake_agents
from app.services.evidence_service import StorageGateway, get_storage_gateway
from app.services.service_area_service import ServiceAreaProvider, get_service_area_provider

router = APIRouter(tags=["citizen"])


def _storage_gateway_dep(settings: Settings = Depends(get_settings)) -> StorageGateway:
    return get_storage_gateway(settings)


@router.get("/me/profile", response_model=CitizenProfileResponse)
def read_my_profile(
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> CitizenProfileResponse:
    """Return the authenticated citizen's profile."""
    return citizen_service.get_citizen_profile(citizen, settings)


@router.put("/me/profile", response_model=CitizenProfileResponse)
def update_my_profile(
    payload: UpdateCitizenProfileRequest,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> CitizenProfileResponse:
    """Create or update permitted profile fields for the authenticated citizen."""
    return citizen_service.upsert_citizen_profile(citizen, payload, settings)


@router.get("/catalog/categories", response_model=list[CategoryMasterItem])
def read_category_master(
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> list[CategoryMasterItem]:
    """Return approved category master rows with read-only department and SLA policy."""
    return citizen_service.list_categories(citizen, settings)


@router.get("/catalog/jurisdictions", response_model=list[JurisdictionItem])
def read_jurisdictions(
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> list[JurisdictionItem]:
    """Return approved taluka jurisdictions for grievance intake."""
    return citizen_service.list_taluka_jurisdictions(citizen, settings)


def get_intake_classifier(
    settings: Settings = Depends(get_settings),
) -> GrievanceClassificationService:
    """Provide the Phase 3 database-backed classifier for post-intake triage."""
    return build_grievance_classification_service(settings)


@router.post(
    "/grievances",
    response_model=GrievanceDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_grievance(
    payload: CreateGrievanceRequest,
    background_tasks: BackgroundTasks,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
    classifier: GrievanceClassificationService = Depends(get_intake_classifier),
) -> GrievanceDetailResponse:
    """Submit a validated manual citizen grievance with database-enforced policy & queued AI
    triage.
    """
    if idempotency_key:
        detail, was_created = grievance_intake_service.create_manual_grievance_idempotent(
            citizen,
            payload,
            settings,
            idempotency_key=idempotency_key,
        )
    else:
        detail = citizen_service.create_manual_grievance(citizen, payload, settings)
        was_created = True

    if was_created:
        background_tasks.add_task(
            run_autonomous_post_intake_agents,
            settings=settings,
            classifier=classifier,
            actor=citizen,
            grievance_id=detail.id,
            tracking_ref=detail.tracking_ref,
            title=detail.title,
            description=payload.description,
            broad_taluka=detail.taluka_name,
            broad_locality=payload.locality,
            submitted_category_id=detail.category_id,
            submitted_department_id=detail.department_id,
            submitted_jurisdiction_id=payload.jurisdiction_id,
            is_sensitive=detail.is_sensitive,
            identity_hiding=detail.identity_hiding,
            preferred_language="en",
        )
    return detail


@router.get("/grievances", response_model=GrievanceListResponse)
def list_my_grievances(
    status_filter: GrievanceFilterGroup = Query(default="all"),
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> GrievanceListResponse:
    """List only grievances owned by the authenticated citizen."""
    return citizen_service.list_citizen_grievances(citizen, status_filter, settings)


@router.get("/grievances/{ref_or_id}", response_model=GrievanceDetailResponse)
def read_my_grievance_detail(
    ref_or_id: str,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> GrievanceDetailResponse:
    """Return full details and status history for a citizen-owned grievance."""
    return citizen_service.get_citizen_grievance_detail(citizen, ref_or_id, settings)


@router.get(
    "/grievances/{ref_or_id}/outstanding-work",
    response_model=CitizenOutstandingWorkResponse,
)
def read_my_grievance_outstanding_work(
    ref_or_id: str,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> CitizenOutstandingWorkResponse:
    """Return citizen-safe department ownership, outstanding work items, and closure readiness."""
    return citizen_service.get_my_grievance_outstanding_work(citizen, ref_or_id, settings)


@router.get("/grievances/{ref_or_id}/receipt.pdf")
def download_my_grievance_receipt(
    ref_or_id: str,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Generate and stream an acknowledgement PDF receipt for a citizen-owned grievance."""
    detail = citizen_service.get_citizen_grievance_detail(citizen, ref_or_id, settings)
    profile = citizen_service.get_citizen_profile(citizen, settings)
    try:
        pdf_bytes = receipt_service.build_grievance_receipt_pdf(
            detail=detail,
            profile=profile,
            language=profile.preferred_language,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to generate grievance submission receipt right now.",
        ) from exc

    safe_name = receipt_service.safe_receipt_filename(detail.tracking_ref)
    if settings.database_url:
        record_citizen_audit_event(
            citizen,
            AuditEventInput(
                grievance_id=detail.id,
                actor_user_id=citizen.user_id,
                actor_kind="citizen",
                action="RECEIPT_DOWNLOADED",
                target_table="app.grievances",
                target_id=str(detail.id),
                outcome="SUCCEEDED",
                safe_metadata={
                    "tracking_ref": detail.tracking_ref,
                    "language": profile.preferred_language,
                },
            ),
            settings,
            allow_unprovisioned_fallback=True,
        )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/grievances/{grievance_id}/evidence", response_model=list[GrievanceAttachmentItem])
def list_my_grievance_evidence(
    grievance_id: uuid.UUID,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> list[GrievanceAttachmentItem]:
    """List verified evidence attachment metadata for a citizen-owned grievance."""
    return evidence_service.list_grievance_evidence(
        citizen=citizen,
        grievance_id=grievance_id,
        settings=settings,
    )


@router.get("/grievances/{ref_or_id}/messages", response_model=ConversationPageResponse)
def read_my_grievance_messages(
    ref_or_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> ConversationPageResponse:
    """List paginated chronological messages for a citizen-owned grievance."""
    return communication_service.list_citizen_messages(
        citizen, ref_or_id, limit=limit, offset=offset, settings=settings
    )


@router.get(
    "/grievances/{ref_or_id}/resolution-feedback",
    response_model=ResolutionFeedbackOverviewResponse,
)
def read_my_grievance_resolution_feedback(
    ref_or_id: str,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> ResolutionFeedbackOverviewResponse:
    """Return feedback eligibility, submitted satisfaction rating, and disputes."""
    return feedback_dispute_service.get_resolution_feedback_overview(
        citizen, ref_or_id, settings=settings
    )


@router.post(
    "/grievances/{grievance_id}/evidence",
    response_model=GrievanceAttachmentItem,
    status_code=status.HTTP_201_CREATED,
)
async def upload_my_grievance_evidence(
    grievance_id: uuid.UUID,
    file: UploadFile = File(...),
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    citizen_token: str = Depends(get_citizen_bearer_token),
    settings: Settings = Depends(get_settings),
    gateway: StorageGateway = Depends(_storage_gateway_dep),
) -> GrievanceAttachmentItem:
    """Validate content, strip EXIF, upload to private Storage, and record metadata."""
    max_bytes = settings.evidence_max_file_size_mb * 1024 * 1024
    raw_bytes = await file.read(max_bytes + 1)
    await file.close()
    if len(raw_bytes) > max_bytes:
        max_mb = settings.evidence_max_file_size_mb
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"File exceeds the maximum allowed size of {max_mb} MB.",
        )

    return evidence_service.upload_grievance_evidence(
        citizen=citizen,
        citizen_token=citizen_token,
        grievance_id=grievance_id,
        raw_bytes=raw_bytes,
        raw_filename=file.filename,
        declared_mime_type=file.content_type,
        settings=settings,
        gateway=gateway,
    )


@router.post(
    "/grievances/{ref_or_id}/resolution-feedback",
    response_model=ResolutionFeedbackItem,
    status_code=status.HTTP_201_CREATED,
)
def submit_my_grievance_resolution_feedback(
    ref_or_id: str,
    payload: SubmitResolutionFeedbackRequest,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> ResolutionFeedbackItem:
    """Submit immutable 1-5 citizen rating and resolution confirmation."""
    return feedback_dispute_service.submit_resolution_feedback(
        citizen, ref_or_id, payload, settings=settings
    )


@router.post(
    "/grievances/{grievance_id}/evidence/{attachment_id}/signed-url",
    response_model=EvidenceSignedUrlResponse,
)
def authorize_my_evidence_download(
    grievance_id: uuid.UUID,
    attachment_id: uuid.UUID,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    citizen_token: str = Depends(get_citizen_bearer_token),
    settings: Settings = Depends(get_settings),
    gateway: StorageGateway = Depends(_storage_gateway_dep),
) -> EvidenceSignedUrlResponse:
    """Issue a short-lived authorized signed URL for a citizen-owned attachment."""
    return evidence_service.create_signed_evidence_url(
        citizen=citizen,
        citizen_token=citizen_token,
        grievance_id=grievance_id,
        attachment_id=attachment_id,
        settings=settings,
        gateway=gateway,
    )


@router.delete(
    "/grievances/{grievance_id}/evidence/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_my_grievance_evidence(
    grievance_id: uuid.UUID,
    attachment_id: uuid.UUID,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    citizen_token: str = Depends(get_citizen_bearer_token),
    settings: Settings = Depends(get_settings),
    gateway: StorageGateway = Depends(_storage_gateway_dep),
) -> Response:
    """Delete a citizen-owned evidence attachment from private Storage and metadata."""
    evidence_service.delete_grievance_evidence(
        citizen=citizen,
        citizen_token=citizen_token,
        grievance_id=grievance_id,
        attachment_id=attachment_id,
        settings=settings,
        gateway=gateway,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/grievances/{ref_or_id}/messages",
    response_model=GrievanceMessageItem,
    status_code=status.HTTP_201_CREATED,
)
def send_my_grievance_message(
    ref_or_id: str,
    payload: CitizenReplyRequest,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> GrievanceMessageItem:
    """Post a citizen reply or clarification on an owned grievance."""
    return communication_service.send_citizen_reply(citizen, ref_or_id, payload, settings=settings)


@router.post(
    "/grievances/{ref_or_id}/messages/{message_id}/read",
    response_model=MarkMessageReadResponse,
)
def mark_my_grievance_message_read(
    ref_or_id: str,
    message_id: uuid.UUID,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> MarkMessageReadResponse:
    """Mark an incoming department or system message as read by the citizen."""
    return communication_service.mark_message_read_by_citizen(
        citizen, ref_or_id, message_id, settings=settings
    )


@router.post(
    "/grievances/{ref_or_id}/disputes",
    response_model=GrievanceDisputeItem,
    status_code=status.HTTP_201_CREATED,
)
def submit_my_grievance_dispute(
    ref_or_id: str,
    payload: SubmitDisputeRequest,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> GrievanceDisputeItem:
    """Submit a resolution dispute review request (does not directly change status)."""
    return feedback_dispute_service.submit_resolution_dispute(
        citizen, ref_or_id, payload, settings=settings
    )


@router.get(
    "/grievances/{ref_or_id}/resolution-evidence",
    response_model=CitizenResolutionViewResponse,
)
def read_my_grievance_resolution_evidence(
    ref_or_id: str,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> CitizenResolutionViewResponse:
    """Return citizen-visible resolution evidence and staged/submitted dispute proof."""
    from app.services import lifecycle_evidence_service

    return lifecycle_evidence_service.get_citizen_resolution_view(citizen, ref_or_id, settings)


@router.post(
    "/grievances/{ref_or_id}/disputes/evidence",
    response_model=LifecycleEvidenceItem,
    status_code=status.HTTP_201_CREATED,
)
async def stage_my_dispute_evidence(
    ref_or_id: str,
    file: UploadFile = File(...),
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> LifecycleEvidenceItem:
    """Stage citizen-owned dispute counter-evidence prior to formal dispute submission."""
    from app.services import lifecycle_evidence_service
    from app.services.evidence_service import read_bounded_upload

    raw_bytes = await read_bounded_upload(file, max_mb=settings.resolution_image_max_file_size_mb)
    return lifecycle_evidence_service.stage_dispute_evidence(
        citizen=citizen,
        ref_or_id=ref_or_id,
        raw_bytes=raw_bytes,
        raw_filename=file.filename,
        declared_mime_type=file.content_type,
        settings=settings,
    )


@router.delete(
    "/grievances/{ref_or_id}/disputes/evidence/{evidence_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_my_staged_dispute_evidence(
    ref_or_id: str,
    evidence_id: uuid.UUID,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Delete citizen-staged dispute counter-evidence before formal submission."""
    from app.services import lifecycle_evidence_service

    lifecycle_evidence_service.delete_staged_dispute_evidence(
        citizen=citizen,
        ref_or_id=ref_or_id,
        evidence_id=evidence_id,
        settings=settings,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/grievances/{ref_or_id}/lifecycle-evidence/{evidence_id}/signed-url",
    response_model=LifecycleSignedUrlResponse,
)
def sign_my_lifecycle_evidence(
    ref_or_id: str,
    evidence_id: uuid.UUID,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> LifecycleSignedUrlResponse:
    """Issue a short-lived signed URL for dispute or approved resolution evidence."""
    from app.services import lifecycle_evidence_service

    return lifecycle_evidence_service.create_citizen_lifecycle_signed_url(
        citizen=citizen,
        ref_or_id=ref_or_id,
        evidence_id=evidence_id,
        settings=settings,
    )


@router.get("/map/layers", response_model=CitizenMapLayersResponse)
def read_citizen_map_layers(
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> CitizenMapLayersResponse:
    """Return privacy-scoped grievance markers and verified administrative layers."""
    return citizen_service.get_citizen_map_layers(citizen, settings)


@router.get("/map/heatmap", response_model=CitizenHeatmapResponse)
def read_citizen_heatmap(
    category_id: str | None = Query(default=None, max_length=32),
    zoom: int | None = Query(default=None, ge=1, le=20),
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> CitizenHeatmapResponse:
    """Return server-aggregated density cells for citizen-owned non-sensitive cases."""
    return citizen_service.get_citizen_heatmap(
        citizen,
        settings,
        category_id=category_id,
        zoom=zoom,
    )


@router.get("/map/radius-search", response_model=RadiusSearchResponse)
def search_citizen_grievances_by_radius(
    latitude: float = Query(..., ge=-90.0, le=90.0, allow_inf_nan=False),
    longitude: float = Query(..., ge=-180.0, le=180.0, allow_inf_nan=False),
    radius_metres: int = Query(default=1000, ge=250, le=5000),
    page: int = Query(default=1, ge=1, le=100),
    page_size: int = Query(default=20, ge=1, le=50),
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> RadiusSearchResponse:
    """Search only the authenticated citizen's own GPS-confirmed grievances within radius."""
    if radius_metres not in ALLOWED_RADIUS_SEARCH_PRESETS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Search radius must be one of the approved presets: "
                "250, 500, 1000, 2000, or 5000 metres."
            ),
        )
    return citizen_service.search_citizen_grievances_within_radius(
        citizen,
        settings,
        latitude=latitude,
        longitude=longitude,
        radius_metres=radius_metres,
        page=page,
        page_size=page_size,
    )


@router.post("/map/area-search", response_model=AreaSearchResponse)
def search_citizen_grievances_by_area(
    payload: AreaSearchRequest,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AreaSearchResponse:
    """Search only the authenticated citizen's own GPS-confirmed grievances inside a drawn area."""
    return citizen_service.search_citizen_grievances_within_area(
        citizen,
        payload,
        settings,
    )


@router.get("/geocoding/search", response_model=ForwardGeocodeResponse)
def forward_geocode_location(
    q: str = Query(..., min_length=3, max_length=160),
    limit: int = Query(default=5, ge=1, le=8),
    language: Literal["en", "hi", "mr"] = Query(default="en"),
    _citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> ForwardGeocodeResponse:
    """Resolve an explicitly submitted street, locality, or landmark query to normalized coords."""
    return geocoding_service.forward_geocode_address(
        q,
        settings,
        limit=limit,
        language=language,
    )


@router.get("/geocoding/reverse", response_model=ReverseGeocodeResponse)
def reverse_geocode_location(
    latitude: float = Query(..., ge=-90.0, le=90.0, allow_inf_nan=False),
    longitude: float = Query(..., ge=-180.0, le=180.0, allow_inf_nan=False),
    language: Literal["en", "hi", "mr"] = Query(default="en"),
    _citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> ReverseGeocodeResponse:
    """Resolve a confirmed coordinate pair to an approximate readable address suggestion."""
    return geocoding_service.reverse_geocode_coordinates(
        latitude,
        longitude,
        settings,
        language=language,
    )


@router.get("/catalog/departments", response_model=list[DepartmentCatalogItem])
def read_departments_catalog(
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
    provider: ServiceAreaProvider = Depends(get_service_area_provider),
) -> list[DepartmentCatalogItem]:
    """Return departments available for G9 service-area inspection."""
    return provider.list_departments(actor_user_id=citizen.user_id, settings=settings)


@router.get("/map/service-areas", response_model=DepartmentServiceAreasResponse)
def read_department_service_areas(
    department_id: UUID = Query(..., description="Target department UUID"),
    jurisdiction_id: UUID | None = Query(
        default=None, description="Optional jurisdiction UUID filter"
    ),
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
    provider: ServiceAreaProvider = Depends(get_service_area_provider),
) -> DepartmentServiceAreasResponse:
    """Return verified service-area polygons or an explicit unavailable state for a department."""
    return provider.get_department_service_areas(
        actor_user_id=citizen.user_id,
        settings=settings,
        department_id=department_id,
        jurisdiction_id=jurisdiction_id,
    )


@router.get("/role")
def read_citizen_role_flags(
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> dict[str, bool]:
    """Return non-error role check for the authenticated user without 403 log noise."""
    from app.features.officer_dashboard import service as officer_dashboard_service

    try:
        officer_dashboard_service.get_officer_context(citizen, settings)
        return {"is_officer": True}
    except HTTPException as exc:
        if exc.status_code == status.HTTP_403_FORBIDDEN:
            return {"is_officer": False}
        raise
