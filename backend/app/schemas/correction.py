"""Pydantic v2 DTOs and field allowlist for P9 Complaint Correction History."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CorrectionRequestStatus = Literal["PENDING", "APPROVED", "REJECTED", "CANCELLED"]

ALLOWED_CORRECTION_FIELDS: dict[str, str] = {
    "title": "Title",
    "public_summary": "Complaint Summary",
    "category_id": "Category",
    "jurisdiction_id": "Jurisdiction",
    "broad_taluka": "Taluka",
    "broad_locality": "Locality",
}


class CreateCorrectionRequestPayload(BaseModel):
    """Citizen request to propose corrections to allowlisted grievance fields."""

    model_config = ConfigDict(extra="forbid")

    requested_changes: dict[str, str | None] = Field(..., min_length=1)
    correction_reason: str = Field(..., min_length=5, max_length=1000)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("correction_reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        cleaned = " ".join(value.split()).strip()
        if len(cleaned) < 5:
            raise ValueError("Correction reason must contain at least 5 characters.")
        return cleaned

    @field_validator("requested_changes")
    @classmethod
    def _validate_fields(cls, value: dict[str, str | None]) -> dict[str, str | None]:
        if not value:
            raise ValueError("At least one field change is required.")
        cleaned: dict[str, str | None] = {}
        for key, raw_val in value.items():
            if key not in ALLOWED_CORRECTION_FIELDS:
                raise ValueError(f"Field '{key}' is not eligible for correction.")
            if raw_val is None:
                raise ValueError(f"Field '{key}' cannot be cleared to null.")
            text = " ".join(raw_val.split()).strip()
            if key == "title" and not (5 <= len(text) <= 200):
                raise ValueError("Title must be between 5 and 200 characters.")
            if key == "public_summary" and not (15 <= len(text) <= 5000):
                raise ValueError("Complaint summary must be between 15 and 5000 characters.")
            if key == "broad_taluka" and not (2 <= len(text) <= 120):
                raise ValueError("Taluka must be between 2 and 120 characters.")
            if key == "broad_locality" and not (2 <= len(text) <= 200):
                raise ValueError("Locality must be between 2 and 200 characters.")
            if key == "jurisdiction_id":
                uuid.UUID(text)
            if key == "category_id" and not (2 <= len(text) <= 32):
                raise ValueError("Invalid category_id.")
            cleaned[key] = text
        return cleaned


class CorrectionDecisionPayload(BaseModel):
    """Officer/supervisor approval or rejection decision payload."""

    model_config = ConfigDict(extra="forbid")

    decision_reason: str = Field(..., min_length=5, max_length=1000)

    @field_validator("decision_reason")
    @classmethod
    def _clean_decision(cls, value: str) -> str:
        cleaned = " ".join(value.split()).strip()
        if len(cleaned) < 5:
            raise ValueError("Decision reason must contain at least 5 characters.")
        return cleaned


class OriginalSubmissionSnapshot(BaseModel):
    """Immutable original citizen submission values."""

    grievance_id: uuid.UUID
    original_title: str
    original_public_summary: str
    original_category_id: str
    original_jurisdiction_id: uuid.UUID | None = None
    original_broad_taluka: str | None = None
    original_broad_locality: str | None = None
    original_submitted_at: datetime


class CorrectionFieldChange(BaseModel):
    """Allowlisted before/after field proposal or applied change."""

    field_name: str
    field_label: str
    previous_value: str | None = None
    requested_value: str | None = None


class CorrectionRequestItem(BaseModel):
    """Correction request summary and lifecycle state."""

    id: uuid.UUID
    grievance_id: uuid.UUID
    tracking_ref: str
    status: CorrectionRequestStatus
    correction_reason: str
    changes: list[CorrectionFieldChange]
    grievance_version_at_request: int
    reviewer_label: str | None = None
    reviewed_at: datetime | None = None
    decision_reason: str | None = None
    applied_at: datetime | None = None
    p1_audit_event_id: str | None = None
    created_at: datetime
    updated_at: datetime


class CitizenCorrectionHistoryResponse(BaseModel):
    """Citizen view showing original submission, current accepted values, and history."""

    grievance_id: uuid.UUID
    tracking_ref: str
    current_version: int
    original_submission: OriginalSubmissionSnapshot
    current_values: dict[str, str | None]
    requests: list[CorrectionRequestItem]
    p1_audit_writer_available: bool
    p1_unavailable_reason: str | None = None


class OfficerCorrectionQueueResponse(BaseModel):
    """Officer/supervisor scoped queue of citizen correction requests."""

    requests: list[CorrectionRequestItem]
    total: int
    p1_audit_writer_available: bool
    p1_unavailable_reason: str | None = None
