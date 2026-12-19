"""Pydantic schemas for P4 Identity Anonymisation and Safe Projections."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

DisclosureAudience = Literal["PUBLIC", "OFFICER_EXTERNAL", "OPEN_DATA", "TRANSPARENCY_REPORT"]


class AnonymisedGrievanceProjection(BaseModel):
    """Privacy-guarded public projection of a citizen grievance."""

    id: uuid.UUID
    tracking_ref: str
    title: str
    canonical_status: str
    priority: str
    category_name: str
    broad_locality: str
    broad_taluka: str
    pseudonym_reporter: str
    masked_contact: str | None = None
    exact_coordinates_withheld: bool = True
    is_sensitive: bool = False
    redacted_fields: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class BatchSafeExportRequest(BaseModel):
    """Batch projection request for open data or transparency reports."""

    grievance_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=100)
    audience: DisclosureAudience = "PUBLIC"


class BatchSafeExportResponse(BaseModel):
    """Result of batch safe anonymisation with audit confirmation."""

    items: list[AnonymisedGrievanceProjection]
    total_processed: int
    audience: DisclosureAudience
    audit_storage_mode: Literal["persisted", "migration_pending"]
