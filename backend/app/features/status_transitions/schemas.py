"""Schemas and canonical state transition graph for O3."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

CanonicalStatus = Literal[
    "DRAFT",
    "SUBMITTED",
    "TRIAGE_PENDING",
    "NEEDS_CLARIFICATION",
    "ASSIGNED",
    "IN_PROGRESS",
    "RESOLUTION_PENDING_REVIEW",
    "RESOLVED",
    "REOPENED",
    "CLOSED",
]

ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "DRAFT": ("SUBMITTED",),
    "SUBMITTED": ("TRIAGE_PENDING", "ASSIGNED"),
    "TRIAGE_PENDING": ("NEEDS_CLARIFICATION", "ASSIGNED"),
    "NEEDS_CLARIFICATION": ("TRIAGE_PENDING", "ASSIGNED", "CLOSED"),
    "ASSIGNED": ("IN_PROGRESS", "NEEDS_CLARIFICATION"),
    "IN_PROGRESS": ("NEEDS_CLARIFICATION", "RESOLUTION_PENDING_REVIEW", "RESOLVED"),
    "RESOLUTION_PENDING_REVIEW": ("IN_PROGRESS", "RESOLVED", "CLOSED"),
    "RESOLVED": ("REOPENED", "CLOSED"),
    "REOPENED": ("IN_PROGRESS", "RESOLUTION_PENDING_REVIEW", "RESOLVED"),
    "CLOSED": (),
}

REASON_REQUIRED_TARGETS: frozenset[str] = frozenset(
    {
        "NEEDS_CLARIFICATION",
        "RESOLUTION_PENDING_REVIEW",
        "RESOLVED",
        "REOPENED",
        "CLOSED",
    }
)


class AllowedTransitionOption(BaseModel):
    """Permitted next canonical status option."""

    to_status: CanonicalStatus
    label: str
    requires_reason: bool
    supervisor_only: bool


class AllowedTransitionsResponse(BaseModel):
    """Current workflow state and available next transitions."""

    grievance_id: uuid.UUID
    tracking_ref: str
    current_status: CanonicalStatus
    current_label: str
    version: int
    auto_resolution_allowed: bool
    allowed_transitions: list[AllowedTransitionOption]


class TransitionRequest(BaseModel):
    """Request payload to transition a grievance status."""

    to_status: CanonicalStatus
    reason_code: str | None = Field(default=None, max_length=64)
    safe_note: str | None = Field(default=None, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)
    resolution_attempt_id: uuid.UUID | None = None
    staged_evidence_ids: list[uuid.UUID] | None = None


class TransitionResponse(BaseModel):
    """Result returned after committing a grievance status transition."""

    grievance_id: uuid.UUID
    tracking_ref: str
    from_status: CanonicalStatus
    to_status: CanonicalStatus
    status_label: str
    version: int
    status_history_id: uuid.UUID
    resolution_attempt_id: uuid.UUID | None = None
    resolved_at: datetime | None
    closed_at: datetime | None
    updated_at: datetime
