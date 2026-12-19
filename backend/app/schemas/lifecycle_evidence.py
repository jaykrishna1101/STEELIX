"""Pydantic schemas for Phase 4R resolution attempts, resolution evidence, and dispute evidence."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

EvidencePurpose = Literal["RESOLUTION_EVIDENCE", "DISPUTE_EVIDENCE"]
LifecycleMediaKind = Literal["image", "document", "video"]
LifecycleUploadState = Literal["STAGED", "FINALIZED", "ABANDONED", "CLEANED_UP"]
LifecycleVisibility = Literal[
    "STAFF_ONLY_STAGED",
    "STAFF_REVIEW_ONLY",
    "CITIZEN_OWNER_STAGED",
    "CASE_PARTICIPANTS",
]
ResolutionReviewOutcome = Literal[
    "PENDING",
    "SUBMITTED",
    "APPROVED",
    "RETURNED",
    "CLOSED",
    "DISPUTED",
    "REOPENED",
    "SUPERSEDED",
    "ABANDONED",
]


class VideoCapabilityStatus(BaseModel):
    """Explicit video capability state so clients never claim unavailable support."""

    enabled: bool = False
    max_file_size_mb: int = 25
    max_duration_seconds: int = 60
    allowed_mime_types: list[str] = Field(default_factory=list)
    gated_reason: str | None = None


class LifecycleEvidenceCapabilities(BaseModel):
    """Supported file limits and gating status exposed for honest client validation."""

    max_resolution_files_per_attempt: int
    max_dispute_files_per_dispute: int
    max_image_file_size_mb: int
    max_image_dimension_px: int
    allowed_resolution_mime_types: list[str]
    allowed_dispute_mime_types: list[str]
    video: VideoCapabilityStatus


class LifecycleEvidenceItem(BaseModel):
    """Server-verified resolution or dispute evidence item."""

    id: uuid.UUID
    grievance_id: uuid.UUID
    evidence_purpose: EvidencePurpose
    resolution_attempt_id: uuid.UUID | None = None
    dispute_id: uuid.UUID | None = None
    uploaded_by: uuid.UUID
    actor_role: Literal["officer", "supervisor", "admin", "citizen"]
    original_filename: str
    verified_mime_type: str
    media_kind: LifecycleMediaKind
    file_size_bytes: int
    sha256: str
    exif_stripped: bool
    metadata_sanitized: bool
    image_width: int | None = None
    image_height: int | None = None
    visibility: LifecycleVisibility
    upload_state: LifecycleUploadState
    created_at: datetime
    finalized_at: datetime | None = None


class ResolutionAttemptSummary(BaseModel):
    """Immutable resolution attempt snapshot linking explanation, status, and evidence."""

    id: uuid.UUID
    grievance_id: uuid.UUID
    attempt_number: int
    submitted_by_user_id: uuid.UUID
    resolution_note: str
    target_status: Literal["RESOLUTION_PENDING_REVIEW", "RESOLVED"] | None = None
    status_history_id: uuid.UUID | None = None
    review_outcome: ResolutionReviewOutcome
    is_citizen_visible: bool
    review_note: str | None = None
    created_at: datetime
    finalized_at: datetime | None = None
    reviewed_at: datetime | None = None
    evidence: list[LifecycleEvidenceItem] = Field(default_factory=list)


class OfficerResolutionContextResponse(BaseModel):
    """Authorized staff view of resolution attempts, active staged draft, and dispute proof."""

    grievance_id: uuid.UUID
    tracking_ref: str
    canonical_status: str
    version: int
    capabilities: LifecycleEvidenceCapabilities
    active_attempt: ResolutionAttemptSummary | None = None
    attempts: list[ResolutionAttemptSummary] = Field(default_factory=list)
    dispute_evidence: list[LifecycleEvidenceItem] = Field(default_factory=list)


class CitizenResolutionViewResponse(BaseModel):
    """Citizen-safe approved resolution history, authorized evidence, and dispute proof."""

    grievance_id: uuid.UUID
    tracking_ref: str
    canonical_status: str
    capabilities: LifecycleEvidenceCapabilities
    attempts: list[ResolutionAttemptSummary] = Field(default_factory=list)
    staged_dispute_evidence: list[LifecycleEvidenceItem] = Field(default_factory=list)
    finalized_dispute_evidence: list[LifecycleEvidenceItem] = Field(default_factory=list)


class LifecycleSignedUrlResponse(BaseModel):
    """Short-lived signed playback/download URL strictly authorized on the server."""

    evidence_id: uuid.UUID
    signed_url: str
    expires_in_seconds: int
    filename: str
    verified_mime_type: str


class StagedCleanupResponse(BaseModel):
    """Result of cleaning expired un-finalized staging artifacts without touching held records."""

    cleaned_count: int
    skipped_hold_count: int
    storage_errors: int
