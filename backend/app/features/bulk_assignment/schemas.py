"""Pydantic schemas for O9 Bulk Assignment."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class BulkAssignRequest(BaseModel):
    """Batch request to preview or execute grievance assignment."""

    grievance_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    assigned_officer_id: uuid.UUID
    assignment_reason: str = Field(min_length=3, max_length=240)

    @field_validator("grievance_ids")
    @classmethod
    def _dedupe_ids(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        seen: set[uuid.UUID] = set()
        unique: list[uuid.UUID] = []
        for item in value:
            if item not in seen:
                seen.add(item)
                unique.append(item)
        return unique

    @field_validator("assignment_reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 3:
            raise ValueError("assignment_reason must contain at least 3 characters")
        return trimmed


class BulkPreviewItemResult(BaseModel):
    """Dry-run eligibility result for one grievance."""

    grievance_id: uuid.UUID
    tracking_ref: str | None
    eligible: bool
    reason: str


class BulkPreviewResponse(BaseModel):
    """Summary of dry-run bulk assignment check."""

    assigned_officer_id: uuid.UUID
    total_requested: int
    eligible_count: int
    ineligible_count: int
    items: list[BulkPreviewItemResult]


class BulkExecuteItemResult(BaseModel):
    """Per-item outcome from savepoint-isolated bulk assignment."""

    grievance_id: uuid.UUID
    tracking_ref: str | None
    outcome: Literal["assigned", "skipped", "failed"]
    assignment_id: uuid.UUID | None = None
    message: str


class BulkExecuteResponse(BaseModel):
    """Batch execution summary across all requested grievances."""

    assigned_officer_id: uuid.UUID
    total_requested: int
    assigned_count: int
    skipped_count: int
    failed_count: int
    items: list[BulkExecuteItemResult]
