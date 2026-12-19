"""Router for P6 Access Hierarchy and Role Permissions."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.access_hierarchy.schemas import (
    AccessCheckRequest,
    AccessCheckResponse,
    RolePermissionMatrixResponse,
    StaffProvisioningRequest,
    StaffProvisioningResponse,
)
from app.features.access_hierarchy.service import (
    evaluate_access,
    get_permission_matrix,
    provision_staff_role,
)

router = APIRouter(prefix="/access", tags=["Access Hierarchy"])


@router.get("/matrix", response_model=RolePermissionMatrixResponse)
def get_matrix() -> RolePermissionMatrixResponse:
    """Return the complete role hierarchy and permission capabilities."""
    return get_permission_matrix()


@router.post("/check", response_model=AccessCheckResponse)
def check_permission(
    payload: AccessCheckRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AccessCheckResponse:
    """Evaluate whether the authenticated caller has a specific permission token."""
    return evaluate_access(
        user_id=actor.user_id,
        permission_code=payload.permission_code,
        settings=settings,
    )


@router.post("/provision-staff", response_model=StaffProvisioningResponse)
def provision_staff(
    payload: StaffProvisioningRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> StaffProvisioningResponse:
    """Admin-only endpoint to assign, promote, or revoke staff operational roles."""
    return provision_staff_role(
        admin_id=actor.user_id,
        payload=payload,
        settings=settings,
    )
