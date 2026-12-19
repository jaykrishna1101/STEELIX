"""Pydantic schemas and strict validation for C9 resolution feedback and dispute workflow."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.lifecycle_evidence import LifecycleEvidenceItem

ELIGIBLE_RESOLUTION_STATUSES: tuple[str, ...] = ("RESOLVED", "CLOSED")
MAX_FEEDBACK_COMMENT_LENGTH = 2000
MAX_DISPUTE_REASON_LENGTH = 500
MIN_DISPUTE_REASON_LENGTH = 3
MAX_DISPUTE_EXPLANATION_LENGTH = 2000

DisputeReviewStatus = Literal[
    "PENDING",
    "UNDER_REVIEW",
    "ACCEPTED_REOPENED",
    "REJECTED",
]
O3IntegrationStatus = Literal["PENDING_O3_ENGINE", "CONNECTED"]


MAX_DISPUTE_EVIDENCE_FILES = 3


def _require_trimmed_text(
    value: str,
    *,
    min_length: int,
    max_length: int,
    field_label: str,
) -> str:
    """Trim whitespace and enforce explicit non-empty length bounds."""
    trimmed = value.strip()
    if len(trimmed) < min_length:
        if min_length <= 1:
            raise ValueError(f"{field_label} cannot be empty or whitespace-only.")
        raise ValueError(f"{field_label} must be at least {min_length} characters.")
    if len(trimmed) > max_length:
        raise ValueError(f"{field_label} must not exceed {max_length} characters.")
    return trimmed


class SubmitResolutionFeedbackRequest(BaseModel):
    """Citizen satisfaction rating and confirmation payload for a resolved grievance."""

    model_config = ConfigDict(extra="forbid")

    rating: int = Field(..., ge=1, le=5)
    resolution_confirmed: bool
    feedback_comment: str = Field(..., min_length=1, max_length=2500)

    @field_validator("feedback_comment")
    @classmethod
    def validate_feedback_comment(cls, value: str) -> str:
        """Require non-empty trimmed feedback text up to 2000 characters."""
        return _require_trimmed_text(
            value,
            min_length=1,
            max_length=MAX_FEEDBACK_COMMENT_LENGTH,
            field_label="Feedback comment",
        )


class SubmitDisputeRequest(BaseModel):
    """Citizen resolution dispute submission payload (forbids status override)."""

    model_config = ConfigDict(extra="forbid")

    dispute_reason: str = Field(..., min_length=1, max_length=600)
    supporting_explanation: str | None = Field(default=None, max_length=2500)
    resolution_attempt_id: uuid.UUID | None = None
    evidence_ids: list[uuid.UUID] = Field(
        default_factory=list,
        max_length=MAX_DISPUTE_EVIDENCE_FILES,
    )

    @field_validator("dispute_reason")
    @classmethod
    def validate_dispute_reason(cls, value: str) -> str:
        """Require a meaningful dispute reason between 3 and 500 characters."""
        return _require_trimmed_text(
            value,
            min_length=MIN_DISPUTE_REASON_LENGTH,
            max_length=MAX_DISPUTE_REASON_LENGTH,
            field_label="Dispute reason",
        )

    @field_validator("supporting_explanation")
    @classmethod
    def validate_supporting_explanation(cls, value: str | None) -> str | None:
        """Normalize optional supporting explanation cleanly."""
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            return None
        if len(trimmed) > MAX_DISPUTE_EXPLANATION_LENGTH:
            raise ValueError(
                f"Supporting explanation must not exceed "
                f"{MAX_DISPUTE_EXPLANATION_LENGTH} characters."
            )
        return trimmed


class ResolutionFeedbackItem(BaseModel):
    """Immutable citizen satisfaction feedback record."""

    id: uuid.UUID
    grievance_id: uuid.UUID
    grievance_status_at_submission: str
    rating: int
    resolution_confirmed: bool
    feedback_comment: str
    created_at: datetime


class GrievanceDisputeItem(BaseModel):
    """Resolution dispute record tracking review and canonical O3 linkage."""

    id: uuid.UUID
    grievance_id: uuid.UUID
    tracking_ref: str
    dispute_reason: str
    supporting_explanation: str | None = None
    grievance_status_at_dispute: str
    review_status: DisputeReviewStatus
    related_status_history_id: uuid.UUID | None = None
    review_decision_note: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    o3_transition_applied: bool
    resolution_attempt_id: uuid.UUID | None = None
    evidence_items: list[LifecycleEvidenceItem] = Field(default_factory=list)


class ResolutionFeedbackOverviewResponse(BaseModel):
    """Complete C9 state snapshot for a citizen's grievance details screen."""

    grievance_id: uuid.UUID
    tracking_ref: str
    canonical_status: str
    eligible_for_feedback: bool
    eligible_for_dispute: bool
    feedback: ResolutionFeedbackItem | None = None
    disputes: list[GrievanceDisputeItem]
    has_active_dispute: bool
    o3_integration_status: O3IntegrationStatus
