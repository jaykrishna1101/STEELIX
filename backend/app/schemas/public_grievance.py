"""Pydantic v2 schemas for I6 Public Grievance Data API (strictly allowlisted)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PublicSortOrder = Literal["newest", "oldest"]


class PublicGrievanceProjection(BaseModel):
    """Strictly allowlisted public grievance record projection.

    Never includes internal UUID PKs, citizen PII, contact info, exact GPS, private
    locality addresses, full descriptions, attachments, internal notes, or staff IDs.
    """

    model_config = ConfigDict(extra="forbid")

    public_reference: str
    public_title: str
    category_id: str
    category_name: str
    subcategory: str
    department_code: str
    department_name: str
    broad_taluka: str
    canonical_status: str
    status_label: str
    priority: str
    filed_month: str
    resolved_at: datetime | None = None


class PublicGrievanceListResponse(BaseModel):
    """Paginated response for I6 public grievance listing."""

    page: int
    page_size: int
    total_count: int
    has_more: bool
    p4_provider_id: str
    p6_policy_id: str
    items: list[PublicGrievanceProjection] = Field(default_factory=list)


class PublicGrievanceMetadataResponse(BaseModel):
    """Self-describing metadata and disclosure policy status for I6."""

    api_version: str = "v1"
    p4_available: bool
    p6_record_release_available: bool
    rate_limiter_backend: str
    max_page_size: int
    max_page: int
    allowed_fields: list[str]
    excluded_fields: list[str]
    allowed_filters: list[str]
    allowed_sorts: list[str]
