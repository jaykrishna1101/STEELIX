"""I6 Public Grievance Data API routes (allowlisted, rate-limited, fail-closed)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from app.core.config import Settings, get_settings
from app.schemas.public_grievance import (
    PublicGrievanceListResponse,
    PublicGrievanceMetadataResponse,
    PublicGrievanceProjection,
    PublicSortOrder,
)
from app.services import public_grievance_service
from app.services.public_grievance_service import PublicGrievanceSearchQuery

router = APIRouter(prefix="/public/grievances", tags=["public-grievances"])


@router.get("/metadata", response_model=PublicGrievanceMetadataResponse)
def read_public_grievance_metadata(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> PublicGrievanceMetadataResponse:
    """Return I6 policy status, allowlisted public fields, and excluded fields."""
    return public_grievance_service.get_public_grievance_metadata(
        request=request,
        settings=settings,
    )


@router.get("", response_model=PublicGrievanceListResponse)
def list_public_grievances(
    request: Request,
    category_id: str | None = Query(default=None, max_length=32),
    department_code: str | None = Query(default=None, max_length=32),
    broad_taluka: str | None = Query(default=None, max_length=64),
    canonical_status: str | None = Query(default=None, max_length=32),
    q: str | None = Query(default=None, min_length=2, max_length=80),
    sort: PublicSortOrder = Query(default="newest"),
    page: int = Query(default=1),
    page_size: int = Query(default=20),
    settings: Settings = Depends(get_settings),
) -> PublicGrievanceListResponse:
    """Return bounded, allowlisted public grievance projections."""
    return public_grievance_service.list_public_grievances(
        PublicGrievanceSearchQuery(
            category_id=category_id,
            department_code=department_code,
            broad_taluka=broad_taluka,
            canonical_status=canonical_status,
            q=q,
            sort=sort,
            page=page,
            page_size=page_size,
        ),
        request=request,
        settings=settings,
    )


@router.get("/{public_reference}", response_model=PublicGrievanceProjection)
def read_public_grievance_detail(
    public_reference: str,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> PublicGrievanceProjection:
    """Return a single allowlisted public grievance projection by tracking_ref."""
    return public_grievance_service.get_public_grievance_by_reference(
        public_reference,
        request=request,
        settings=settings,
    )
