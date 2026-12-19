"""Pydantic schemas for O5 Canonical SLA Calculation Engine."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field


class SlaBreakdownResponse(BaseModel):
    """Computed SLA policy and countdown status for a grievance or preview."""

    grievance_id: uuid.UUID | None = None
    tracking_ref: str | None = None
    canonical_status: str
    priority: str
    sla_days: int
    timezone: str
    calendar_version: str
    is_24x7_exempt: bool
    working_days: list[int]
    holidays_skipped: list[date]
    non_working_days_skipped: int
    sla_due_at: datetime
    critical_ack_due_at: datetime | None
    sla_health: str
    remaining_hours: float


class SlaPreviewRequest(BaseModel):
    """Simulation request to preview SLA deadline rules."""

    department_id: uuid.UUID
    sla_days: int = Field(ge=1, le=90)
    priority: str = Field(default="MEDIUM")
    submitted_at: datetime | None = None
