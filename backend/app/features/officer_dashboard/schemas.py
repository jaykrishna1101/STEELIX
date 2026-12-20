"""Pydantic schemas for O1 Officer Dashboard Foundation."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

StaffRole = Literal["officer", "supervisor", "admin"]


class StaffScopeItem(BaseModel):
    """Active department and optional jurisdiction assignment for a staff member."""

    assignment_id: uuid.UUID
    role: StaffRole
    department_id: uuid.UUID | None
    department_code: str | None
    department_name: str | None
    jurisdiction_id: uuid.UUID | None
    jurisdiction_name: str | None
    is_active: bool


class OfficerContextResponse(BaseModel):
    """Authenticated staff workspace context and workload counters."""

    user_id: uuid.UUID
    display_name: str | None
    email: str | None
    primary_role: StaffRole
    assignments: list[StaffScopeItem]
    assigned_open_count: int
    assigned_overdue_count: int
    duplicate_coordinate_count: int = 0


class OfficerCaseSummary(BaseModel):
    """Safe assigned grievance card item without citizen PII."""

    id: uuid.UUID
    tracking_ref: str
    title: str
    canonical_status: str
    status_label: str
    priority: str
    category_name: str
    department_id: uuid.UUID | None
    department_name: str | None
    jurisdiction_id: uuid.UUID | None
    taluka_name: str | None
    locality: str
    is_sensitive: bool
    identity_hiding: bool
    sla_due_at: datetime | None
    critical_ack_due_at: datetime | None
    updated_at: datetime


class OfficerAssignedCasesResponse(BaseModel):
    """Paginated list of cases assigned to the current officer."""

    items: list[OfficerCaseSummary]
    total: int
    limit: int
    offset: int


class OfficerPrivateDetailsProjection(BaseModel):
    """Restricted fields returned only to the assigned officer when permitted."""

    raw_complaint_text: str | None
    reporter_display_name: str | None
    reporter_contact_hint: str | None


class OfficerGrievanceDetailResponse(BaseModel):
    """Detail projection for officer/supervisor case review."""

    id: uuid.UUID
    tracking_ref: str
    title: str
    description: str
    canonical_status: str
    status_label: str
    priority: str
    version: int
    category_id: str
    category_name: str
    subcategory: str | None
    department_id: uuid.UUID | None
    department_name: str | None
    jurisdiction_id: uuid.UUID | None
    taluka_name: str | None
    locality: str
    assigned_officer_id: uuid.UUID | None
    is_sensitive: bool
    identity_hiding: bool
    sla_due_at: datetime | None
    critical_ack_due_at: datetime | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None
    incident_date: str | None = None
    incident_duration: str | None = None
    reference_number: str | None = None
    desired_outcome: str | None = None
    private_details: OfficerPrivateDetailsProjection | None = None
