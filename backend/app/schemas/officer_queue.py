"""Pydantic v2 DTOs and validated query contracts for O7 officer department work queue."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.citizen import (
    CategoryMasterItem,
    JurisdictionItem,
)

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
PriorityLevel = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
QueueSortOption = Literal[
    "newest",
    "oldest",
    "recently_updated",
    "priority_oldest",
    "priority_newest",
    "priority_recently_updated",
    "priority_sla_due",
]
AssignmentFilterScope = Literal["all", "assigned_to_me", "unassigned"]


class PriorityCountsSummary(BaseModel):
    """Exact priority tier counts computed under identical queue RLS and filters."""

    critical: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0
    unspecified: int = 0
    total: int = 0


class StaffScopeDepartment(BaseModel):
    """Authorized department and optional jurisdiction assignment for current staff actor."""

    department_id: uuid.UUID
    department_code: str
    department_name: str
    role: str
    jurisdiction_id: uuid.UUID | None = None
    jurisdiction_name: str | None = None


class OfficerQueueFilterOptions(BaseModel):
    """Permitted filter metadata for rendering queue filter controls."""

    statuses: list[str]
    priorities: list[PriorityLevel]
    departments: list[StaffScopeDepartment]
    categories: list[CategoryMasterItem]
    jurisdictions: list[JurisdictionItem]


class OfficerQueueAppliedFilters(BaseModel):
    """Echo of validated filters applied to the current work queue page."""

    department_id: uuid.UUID | None = None
    status: CanonicalStatus | None = None
    category: str | None = None
    subcategory: str | None = None
    jurisdiction_id: uuid.UUID | None = None
    assigned_officer_id: uuid.UUID | None = None
    unassigned: bool = False
    assigned_scope: AssignmentFilterScope = "all"
    priority: PriorityLevel | None = None
    date_from: date | None = None
    date_to: date | None = None
    search: str | None = None
    sort: QueueSortOption = "newest"


class OfficerQueueCaseCard(BaseModel):
    """Authorized non-PII grievance summary card for the officer department queue."""

    id: uuid.UUID
    tracking_ref: str
    title: str
    public_summary: str
    category_id: str
    category_name: str
    subcategory: str
    department_id: uuid.UUID
    department_name: str
    jurisdiction_id: uuid.UUID | None = None
    taluka_name: str
    locality: str
    canonical_status: CanonicalStatus
    status_label: str
    priority: PriorityLevel | None = None
    sla_due_at: datetime | None = None
    assigned_officer_id: uuid.UUID | None = None
    is_assigned_to_me: bool
    is_sensitive: bool
    created_at: datetime
    updated_at: datetime


class OfficerWorkQueueResponse(BaseModel):
    """Paginated officer department work queue response backed by DB RLS."""

    actor_user_id: uuid.UUID
    staff_roles: list[str]
    permitted_departments: list[StaffScopeDepartment]
    total_count: int
    priority_counts: PriorityCountsSummary = PriorityCountsSummary()
    limit: int
    offset: int
    has_more: bool
    applied_filters: OfficerQueueAppliedFilters
    filter_options: OfficerQueueFilterOptions
    items: list[OfficerQueueCaseCard]
