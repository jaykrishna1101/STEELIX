"""P7 Public Transparency Aggregate API routes (unauthenticated, privacy-guarded)."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query

from app.core.config import Settings, get_settings
from app.schemas.officer_pivot import PivotDataSource
from app.schemas.public_transparency import (
    PublicCategoriesResponse,
    PublicDepartmentsResponse,
    PublicTransparencySummaryResponse,
    PublicTrendGrain,
    PublicTrendsResponse,
)
from app.services import public_transparency_service
from app.services.disclosure_contracts import (
    PublicAnonymisationProvider,
    get_p4_anonymisation_provider,
)
from app.services.public_transparency_service import PublicTransparencyQuery

router = APIRouter(prefix="/public/transparency", tags=["public-transparency"])


def _p4_provider_dep(
    settings: Settings = Depends(get_settings),
) -> PublicAnonymisationProvider:
    return get_p4_anonymisation_provider(settings)


@router.get("/summary", response_model=PublicTransparencySummaryResponse)
def read_public_transparency_summary(
    data_source: PivotDataSource = Query(default="LIVE_OPERATIONAL"),
    department_id: uuid.UUID | None = Query(default=None),
    jurisdiction_id: uuid.UUID | None = Query(default=None),
    category_id: str | None = Query(default=None, max_length=32),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    settings: Settings = Depends(get_settings),
    provider: PublicAnonymisationProvider = Depends(_p4_provider_dep),
) -> PublicTransparencySummaryResponse:
    """Return P7 public transparency summary using O15 metrics and P4 suppression."""
    return public_transparency_service.get_public_summary(
        PublicTransparencyQuery(
            data_source=data_source,
            department_id=department_id,
            jurisdiction_id=jurisdiction_id,
            category_id=category_id,
            date_from=date_from,
            date_to=date_to,
        ),
        settings=settings,
        provider=provider,
    )


@router.get("/departments", response_model=PublicDepartmentsResponse)
def read_public_transparency_departments(
    data_source: PivotDataSource = Query(default="LIVE_OPERATIONAL"),
    jurisdiction_id: uuid.UUID | None = Query(default=None),
    category_id: str | None = Query(default=None, max_length=32),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    settings: Settings = Depends(get_settings),
    provider: PublicAnonymisationProvider = Depends(_p4_provider_dep),
) -> PublicDepartmentsResponse:
    """Return department-wise public aggregate counts and resolution metrics."""
    return public_transparency_service.get_public_departments(
        PublicTransparencyQuery(
            data_source=data_source,
            jurisdiction_id=jurisdiction_id,
            category_id=category_id,
            date_from=date_from,
            date_to=date_to,
        ),
        settings=settings,
        provider=provider,
    )


@router.get("/categories", response_model=PublicCategoriesResponse)
def read_public_transparency_categories(
    data_source: PivotDataSource = Query(default="LIVE_OPERATIONAL"),
    department_id: uuid.UUID | None = Query(default=None),
    jurisdiction_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    settings: Settings = Depends(get_settings),
    provider: PublicAnonymisationProvider = Depends(_p4_provider_dep),
) -> PublicCategoriesResponse:
    """Return category-wise public aggregate counts and resolution metrics."""
    return public_transparency_service.get_public_categories(
        PublicTransparencyQuery(
            data_source=data_source,
            department_id=department_id,
            jurisdiction_id=jurisdiction_id,
            date_from=date_from,
            date_to=date_to,
        ),
        settings=settings,
        provider=provider,
    )


@router.get("/trends", response_model=PublicTrendsResponse)
def read_public_transparency_trends(
    grain: PublicTrendGrain = Query(default="month"),
    data_source: PivotDataSource = Query(default="LIVE_OPERATIONAL"),
    department_id: uuid.UUID | None = Query(default=None),
    jurisdiction_id: uuid.UUID | None = Query(default=None),
    category_id: str | None = Query(default=None, max_length=32),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    settings: Settings = Depends(get_settings),
    provider: PublicAnonymisationProvider = Depends(_p4_provider_dep),
) -> PublicTrendsResponse:
    """Return coarse weekly or monthly public transparency trends."""
    return public_transparency_service.get_public_trends(
        PublicTransparencyQuery(
            data_source=data_source,
            department_id=department_id,
            jurisdiction_id=jurisdiction_id,
            category_id=category_id,
            date_from=date_from,
            date_to=date_to,
        ),
        grain=grain,
        settings=settings,
        provider=provider,
    )
