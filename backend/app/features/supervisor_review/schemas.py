"""Pydantic schemas for O14 Supervisor Review Queue & Decision Controls."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.lifecycle_evidence import LifecycleEvidenceItem

SupervisorDecisionKind = Literal["APPROVE_RESOLUTION", "RETURN_TO_OFFICER", "CLOSE_CASE"]
ReviewQueueFilterMode = Literal["pending_review", "reopened", "escalated", "all"]
SupervisorDisputeDecisionKind = Literal["ACCEPT_REOPEN", "REJECT"]
DisputeQueueFilterMode = Literal["pending", "reviewed", "all"]


class SupervisorReviewQueueItem(BaseModel):
    """Non-sensitive grievance queued for supervisor sign-off or intervention."""

    id: uuid.UUID
    tracking_ref: str
    title: str
    canonical_status: str
    status_label: str
    priority: str
    version: int
    department_id: uuid.UUID | None
    department_name: str | None
    taluka_name: str | None
    assigned_officer_id: uuid.UUID | None
    sla_due_at: datetime | None
    updated_at: datetime
    latest_resolution_note: str | None = None
    resolution_evidence_count: int = 0


class SupervisorReviewQueueResponse(BaseModel):
    """Supervisor review queue payload."""

    filter_mode: ReviewQueueFilterMode
    total: int
    items: list[SupervisorReviewQueueItem]


class SupervisorDecisionRequest(BaseModel):
    """Formal supervisor review action with mandatory rationale."""

    decision: SupervisorDecisionKind
    decision_note: str = Field(min_length=5, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("decision_note")
    @classmethod
    def _clean_note(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 5:
            raise ValueError("decision_note must contain at least 5 characters")
        return trimmed


class SupervisorDecisionResponse(BaseModel):
    """Confirmation payload after committing a supervisor review decision."""

    grievance_id: uuid.UUID
    tracking_ref: str
    decision: SupervisorDecisionKind
    from_status: str
    to_status: str
    status_label: str
    status_history_id: uuid.UUID
    resolved_at: datetime | None
    closed_at: datetime | None
    updated_at: datetime


class SupervisorDisputeQueueItem(BaseModel):
    """Citizen dispute awaiting or processed by authorized department supervisor review."""

    dispute_id: uuid.UUID
    grievance_id: uuid.UUID
    tracking_ref: str
    title: str
    grievance_status: str
    grievance_status_at_dispute: str
    dispute_reason: str
    supporting_explanation: str | None
    review_status: str
    department_id: uuid.UUID | None
    department_name: str | None
    taluka_name: str | None
    review_decision_note: str | None
    related_status_history_id: uuid.UUID | None
    reviewed_at: datetime | None
    created_at: datetime
    resolution_attempt_id: uuid.UUID | None = None
    dispute_evidence: list[LifecycleEvidenceItem] = Field(default_factory=list)
    resolution_evidence: list[LifecycleEvidenceItem] = Field(default_factory=list)


class SupervisorDisputeQueueResponse(BaseModel):
    """Supervisor dispute review queue payload."""

    filter_mode: DisputeQueueFilterMode
    total: int
    items: list[SupervisorDisputeQueueItem]


class SupervisorDisputeDecisionRequest(BaseModel):
    """Formal supervisor decision on a pending citizen resolution dispute."""

    decision: SupervisorDisputeDecisionKind
    decision_note: str = Field(min_length=5, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("decision_note")
    @classmethod
    def _clean_dispute_note(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 5:
            raise ValueError("decision_note must contain at least 5 characters")
        return trimmed


class SupervisorDisputeDecisionResponse(BaseModel):
    """Confirmation payload after committing a supervisor dispute review decision."""

    dispute_id: uuid.UUID
    grievance_id: uuid.UUID
    tracking_ref: str
    decision: SupervisorDisputeDecisionKind
    review_status: str
    from_status: str
    to_status: str
    status_label: str
    status_history_id: uuid.UUID | None
    reviewed_at: datetime
    updated_at: datetime
