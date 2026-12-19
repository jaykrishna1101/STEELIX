"""Protected FastAPI routes for Platform Admin user & officer management."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.schemas.admin import (
    AdminAppointOfficerRequest,
    AdminInviteOfficerRequest,
    AdminOfficerActionResponse,
    AdminOptionsResponse,
    AdminSessionStatusResponse,
    AdminSummaryResponse,
    AdminUserListResponse,
)
from app.services.admin_service import (
    appoint_existing_officer,
    get_admin_options,
    get_admin_summary,
    invite_and_appoint_officer,
    list_admin_users,
    verify_admin_session,
)

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/me", response_model=AdminSessionStatusResponse)
def get_admin_me(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AdminSessionStatusResponse:
    """Confirm the authenticated caller is an active platform administrator."""
    return verify_admin_session(actor, settings)


@router.get("/summary", response_model=AdminSummaryResponse)
def get_summary(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AdminSummaryResponse:
    """Return total users, total officers, and active officers."""
    return get_admin_summary(actor, settings)


@router.get("/users", response_model=AdminUserListResponse)
def list_users(
    user_type: Literal["all", "citizen", "officer", "admin"] = Query(default="all"),
    officer_status: Literal["all", "active", "inactive"] = Query(default="all"),
    department_id: UUID | None = Query(default=None),
    jurisdiction_id: UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AdminUserListResponse:
    """List and filter registered users and officers."""
    return list_admin_users(
        actor,
        settings,
        user_type=user_type,
        officer_status=officer_status,
        department_id=department_id,
        jurisdiction_id=jurisdiction_id,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get("/options", response_model=AdminOptionsResponse)
def list_options(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AdminOptionsResponse:
    """Return department and jurisdiction dropdown options."""
    return get_admin_options(actor, settings)


@router.post("/officers/appoint", response_model=AdminOfficerActionResponse)
def appoint_officer(
    payload: AdminAppointOfficerRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AdminOfficerActionResponse:
    """Appoint an existing registered user as an officer."""
    return appoint_existing_officer(actor, payload, settings)


@router.post("/officers/invite", response_model=AdminOfficerActionResponse)
def invite_officer(
    payload: AdminInviteOfficerRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AdminOfficerActionResponse:
    """Invite a new user by email via Supabase Auth Admin API and appoint as officer."""
    return invite_and_appoint_officer(actor, payload, settings)
