"""Pydantic schemas for P6 Configurable Access Hierarchy."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

UserTier = Literal["citizen", "officer", "supervisor", "admin"]
ProvisionAction = Literal["ASSIGN", "REVOKE", "PROMOTE", "DEMOTE"]


class RolePermissionEntry(BaseModel):
    """Specification of a permission token mapped to a role tier."""

    permission_code: str
    description: str
    category: str


class TierDefinition(BaseModel):
    """Details and capabilities of a given user role tier."""

    role: UserTier
    tier_level: int
    display_title: str
    permissions: list[RolePermissionEntry]


class RolePermissionMatrixResponse(BaseModel):
    """Global role hierarchy and permission matrix."""

    tiers: list[TierDefinition]
    total_permissions: int


class AccessCheckRequest(BaseModel):
    """Check if caller or target has a specified permission token."""

    permission_code: str = Field(..., min_length=3, max_length=100)


class AccessCheckResponse(BaseModel):
    """Permission evaluation result."""

    permission_code: str
    is_allowed: bool
    effective_role: UserTier
    reason: str


class StaffProvisioningRequest(BaseModel):
    """Admin request to grant, update, or scoped-revoke a staff role."""

    target_user_id: uuid.UUID
    assigned_role: Literal["officer", "supervisor", "admin"]
    department_id: uuid.UUID | None = None
    jurisdiction_id: uuid.UUID | None = None
    action: ProvisionAction = "ASSIGN"
    reason: str = Field(..., min_length=3, max_length=500)


class StaffProvisioningResponse(BaseModel):
    """Result of staff role change and audit entry."""

    provisioning_id: uuid.UUID
    target_user_id: uuid.UUID
    new_role: UserTier
    action: ProvisionAction
    audit_storage_mode: Literal["persisted", "migration_pending"]
