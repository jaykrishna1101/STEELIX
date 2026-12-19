"""Pydantic schemas for LokSuno Platform Admin user & officer management."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class AdminSessionStatusResponse(BaseModel):
    is_admin: bool = True
    user_id: UUID
    email: str | None = None


class AdminSummaryResponse(BaseModel):
    total_users: int
    total_officers: int
    active_officers: int


class AdminUserListItem(BaseModel):
    user_id: UUID
    display_name: str
    email: str
    user_type: Literal["Admin", "Citizen", "Officer"]
    department_id: UUID | None = None
    department_name: str | None = None
    jurisdiction_id: UUID | None = None
    jurisdiction_name: str | None = None
    status: Literal["Active", "Inactive", "Pending"]
    assignment_id: UUID | None = None
    created_at: datetime


class AdminUserListResponse(BaseModel):
    items: list[AdminUserListItem]
    total: int
    limit: int
    offset: int


class AdminDepartmentOption(BaseModel):
    id: UUID
    source_department_id: str
    department_name: str


class AdminJurisdictionOption(BaseModel):
    id: UUID
    jurisdiction_code: str
    name: str
    jurisdiction_level: str


class AdminOptionsResponse(BaseModel):
    departments: list[AdminDepartmentOption]
    jurisdictions: list[AdminJurisdictionOption]


class AdminAppointOfficerRequest(BaseModel):
    user_id: UUID
    source_department_id: str = Field(..., min_length=1, max_length=64)
    jurisdiction_code: str = Field(..., min_length=1, max_length=64)


class AdminInviteOfficerRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    display_name: str | None = Field(default=None, max_length=120)
    source_department_id: str = Field(..., min_length=1, max_length=64)
    jurisdiction_code: str = Field(..., min_length=1, max_length=64)


class AdminOfficerActionResponse(BaseModel):
    assignment_id: UUID
    user_id: UUID
    email: str | None = None
    role: Literal["officer"] = "officer"
    status: Literal["APPOINTED", "INVITED_AND_APPOINTED"]
    message: str
