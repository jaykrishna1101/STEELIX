"""Pydantic v2 DTOs for O16 Officer Workload Calendar."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.officer_queue import (
    AssignmentFilterScope,
    CanonicalStatus,
    OfficerQueueFilterOptions,
    PriorityLevel,
)
from app.schemas.officer_workload import OfficerFilterOption

CalendarViewMode = Literal["month", "week", "day"]
CalendarEventType = Literal["SUBMISSION", "SLA_DUE"]
CalendarAssignmentState = Literal["assigned_to_me", "assigned_other", "unassigned"]
CalendarSlaStatus = Literal["verified", "overdue", "unavailable"]


class OfficerCalendarEvent(BaseModel):
    """Distinct, non-duplicate calendar event derived from verified grievance timestamps."""

    event_id: str
    event_type: CalendarEventType
    event_date: date
    event_timestamp: datetime
    grievance_id: uuid.UUID
    tracking_ref: str
    title: str
    category_id: str
    category_name: str
    department_id: uuid.UUID
    department_name: str
    jurisdiction_id: uuid.UUID | None = None
    jurisdiction_name: str | None = None
    priority: PriorityLevel | None = None
    canonical_status: CanonicalStatus
    status_label: str
    assignment_state: CalendarAssignmentState
    assigned_officer_key: str | None = None
    assigned_officer_label: str
    sla_due_at: datetime | None = None
    sla_status: CalendarSlaStatus
    is_overdue: bool = False
    is_sensitive: bool = False


class OfficerCalendarDaySummary(BaseModel):
    """Per-day counts for calendar grid badges and accessible summaries."""

    date: date
    total_events: int = 0
    submission_count: int = 0
    sla_due_count: int = 0
    overdue_count: int = 0
    critical_high_count: int = 0
    unassigned_count: int = 0


class OfficerCalendarSummary(BaseModel):
    """Workload and deadline indicators for the selected calendar window."""

    total_grievances_in_period: int = 0
    total_events: int = 0
    assigned_count: int = 0
    unassigned_count: int = 0
    critical_high_count: int = 0
    upcoming_verified_deadlines: int = 0
    overdue_verified_deadlines: int = 0
    missing_sla_count: int = 0


class OfficerCalendarAppliedFilters(BaseModel):
    """Echo of validated calendar query filters."""

    start_date: date
    end_date: date
    view: CalendarViewMode = "month"
    department_id: uuid.UUID | None = None
    officer_id: uuid.UUID | None = None
    officer_key: str | None = None
    priority: PriorityLevel | None = None
    status: CanonicalStatus | None = None
    jurisdiction_id: uuid.UUID | None = None
    assigned_scope: AssignmentFilterScope = "all"


class CalendarDataAvailability(BaseModel):
    """Explicit O2/O5 dependency & timezone metadata."""

    timezone: str = "Asia/Kolkata"
    sla_engine_integrated: bool = False
    assignment_timestamps_available: bool = False
    sla_unavailable_reason: str


class OfficerWorkloadCalendarResponse(BaseModel):
    """Bounded, RLS-scoped officer workload calendar response."""

    actor_user_id: uuid.UUID
    view: CalendarViewMode
    start_date: date
    end_date: date
    summary: OfficerCalendarSummary
    daily_summaries: list[OfficerCalendarDaySummary]
    events: list[OfficerCalendarEvent]
    officer_filter_options: list[OfficerFilterOption]
    filter_options: OfficerQueueFilterOptions
    applied_filters: OfficerCalendarAppliedFilters
    data_availability: CalendarDataAvailability
    is_empty: bool = False
