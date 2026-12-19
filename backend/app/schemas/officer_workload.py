"""Pydantic v2 DTOs for O8 officer workload distribution and analytics."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.schemas.officer_queue import (
    CanonicalStatus,
    OfficerQueueFilterOptions,
    PriorityCountsSummary,
    PriorityLevel,
    StaffScopeDepartment,
)

WorkloadSortOption = Literal[
    "highest_workload",
    "lowest_workload",
    "most_critical",
    "most_overdue",
    "officer_label",
]
SlaStateFilter = Literal["all", "overdue", "on_track", "no_sla"]


class DepartmentWorkloadSummary(BaseModel):
    """Aggregate reconciled department workload counts within actor scope."""

    total_grievances: int = 0
    assigned_grievances: int = 0
    unassigned_grievances: int = 0
    active_grievances: int = 0
    resolved_grievances: int = 0
    overdue_grievances: int = 0
    on_track_grievances: int = 0
    missing_sla_grievances: int = 0


class OfficerWorkloadBucket(BaseModel):
    """Deterministic per-officer workload counts without exposing raw UUIDs or PII."""

    officer_key: str
    display_label: str
    is_current_actor: bool
    directory_available: bool = False
    assigned_total: int = 0
    active_assigned: int = 0
    resolved_assigned: int = 0
    critical_count: int = 0
    high_count: int = 0
    medium_count: int = 0
    low_count: int = 0
    unspecified_priority_count: int = 0
    overdue_count: int = 0
    share_of_total_percent: float = 0.0


class UnassignedWorkloadSummary(BaseModel):
    """Summary of authorized department grievances with no active officer assignment."""

    total_unassigned: int = 0
    active_unassigned: int = 0
    resolved_unassigned: int = 0
    priority_breakdown: PriorityCountsSummary = PriorityCountsSummary()
    status_breakdown: dict[str, int] = {}


class SlaBreakdownSummary(BaseModel):
    """Verified SLA state breakdown keeping overdue distinct from terminal or missing SLA."""

    overdue_active: int = 0
    on_track_active: int = 0
    missing_sla_active: int = 0
    resolved_or_closed: int = 0


class OfficerFilterOption(BaseModel):
    """Privacy-safe officer selector option mapped to a scoped officer_key."""

    officer_key: str
    display_label: str
    is_current_actor: bool


class OfficerWorkloadAppliedFilters(BaseModel):
    """Echo of validated filters applied to workload analytics."""

    department_id: uuid.UUID | None = None
    officer_id: uuid.UUID | None = None
    officer_key: str | None = None
    priority: PriorityLevel | None = None
    status: CanonicalStatus | None = None
    jurisdiction_id: uuid.UUID | None = None
    sla_state: SlaStateFilter = "all"
    date_from: date | None = None
    date_to: date | None = None
    sort: WorkloadSortOption = "highest_workload"


class WorkloadDataAvailability(BaseModel):
    """Honest disclosure of staff-directory and SLA telemetry availability."""

    has_active_staff_assignments: bool
    staff_directory_available: bool = False
    sla_data_present: bool
    note: str


class OfficerWorkloadResponse(BaseModel):
    """Structured department workload distribution analytics response."""

    actor_user_id: uuid.UUID
    staff_roles: list[str]
    permitted_departments: list[StaffScopeDepartment]
    department_summary: DepartmentWorkloadSummary
    officer_workloads: list[OfficerWorkloadBucket]
    unassigned_workload: UnassignedWorkloadSummary
    priority_breakdown: PriorityCountsSummary
    status_breakdown: dict[str, int]
    sla_breakdown: SlaBreakdownSummary
    applied_filters: OfficerWorkloadAppliedFilters
    filter_options: OfficerQueueFilterOptions
    officer_filter_options: list[OfficerFilterOption]
    metric_definitions: dict[str, str]
    data_availability: WorkloadDataAvailability
