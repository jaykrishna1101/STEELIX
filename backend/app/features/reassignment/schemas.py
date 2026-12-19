"""Pydantic schemas for O11 Reassignment History & Reason Capture."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class ReassignGrievanceRequest(BaseModel):
    """Request payload requiring an explicit reason to transfer grievance ownership."""

    new_officer_id: uuid.UUID
    reassignment_reason: str = Field(min_length=5, max_length=240)
    jurisdiction_id: uuid.UUID | None = None
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("reassignment_reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 5:
            raise ValueError("reassignment_reason must contain at least 5 non-space characters")
        return trimmed


class ReassignGrievanceResponse(BaseModel):
    """Confirmation returned after completing a grievance handoff."""

    assignment_id: uuid.UUID
    grievance_id: uuid.UUID
    tracking_ref: str
    previous_officer_id: uuid.UUID | None
    new_officer_id: uuid.UUID
    reassignment_reason: str
    effective_from: datetime


class ReassignmentTimelineItem(BaseModel):
    """Chronological handoff entry reconstructed from app.grievance_assignments."""

    assignment_id: uuid.UUID
    previous_officer_id: uuid.UUID | None
    assigned_officer_id: uuid.UUID | None
    assigned_by_user_id: uuid.UUID | None
    assignment_reason: str | None
    effective_from: datetime
    effective_to: datetime | None
    is_current: bool


class ReassignmentHistoryResponse(BaseModel):
    """Complete chronological assignment and reassignment history."""

    grievance_id: uuid.UUID
    tracking_ref: str
    current_assigned_officer_id: uuid.UUID | None
    total_handoffs: int
    items: list[ReassignmentTimelineItem]
