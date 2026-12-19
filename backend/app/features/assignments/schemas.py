"""Pydantic schemas for O2 Single Grievance Assignment Foundation."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class DepartmentStaffCandidate(BaseModel):
    """Assignable active staff member within a department."""

    user_id: uuid.UUID
    display_name: str
    role: str
    department_id: uuid.UUID | None
    jurisdiction_id: uuid.UUID | None
    jurisdiction_name: str | None


class DepartmentStaffDirectoryResponse(BaseModel):
    """Directory of assignable officers for a department."""

    department_id: uuid.UUID
    directory_mode: Literal["department_directory", "self_only_migration_pending"]
    staff: list[DepartmentStaffCandidate]


class AssignGrievanceRequest(BaseModel):
    """Payload to assign a grievance to a department officer."""

    assigned_officer_id: uuid.UUID
    assignment_reason: str | None = Field(default=None, max_length=240)
    jurisdiction_id: uuid.UUID | None = None


class AssignGrievanceResponse(BaseModel):
    """Confirmation payload after assigning a grievance."""

    assignment_id: uuid.UUID
    grievance_id: uuid.UUID
    tracking_ref: str
    department_id: uuid.UUID | None
    jurisdiction_id: uuid.UUID | None
    assigned_officer_id: uuid.UUID
    canonical_status: str
    assignment_reason: str | None
    effective_from: datetime


class GrievanceAssignmentHistoryItem(BaseModel):
    """Single row in grievance assignment trail."""

    assignment_id: uuid.UUID
    department_id: uuid.UUID | None
    jurisdiction_id: uuid.UUID | None
    assigned_officer_id: uuid.UUID | None
    assigned_by_user_id: uuid.UUID | None
    assignment_reason: str | None
    effective_from: datetime
    effective_to: datetime | None
    is_current: bool
    created_at: datetime


class GrievanceAssignmentHistoryResponse(BaseModel):
    """Chronological assignment history for a grievance."""

    grievance_id: uuid.UUID
    tracking_ref: str
    items: list[GrievanceAssignmentHistoryItem]
