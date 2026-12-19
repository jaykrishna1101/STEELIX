"""API routes for G10 Time-based Geographic Views."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.schemas.temporal_geo import DataSourceKind, TemporalGeoViewResponse, TimeGrain
from app.services import temporal_geo_service

router = APIRouter(tags=["temporal-geo"])


@router.get("/map/temporal-views", response_model=TemporalGeoViewResponse)
def read_temporal_geo_views(
    grain: TimeGrain = Query(default="monthly"),
    data_source: DataSourceKind = Query(default="LIVE_OPERATIONAL"),
    date_from: date = Query(...),
    date_to: date = Query(...),
    department_id: UUID | None = Query(default=None),
    jurisdiction_id: UUID | None = Query(default=None),
    active_period: date | None = Query(default=None),
    compare_period: date | None = Query(default=None),
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> TemporalGeoViewResponse:
    """Return privacy-safe spatial-temporal jurisdiction aggregates in Asia/Kolkata."""
    return temporal_geo_service.get_temporal_geo_views(
        actor_user_id=citizen.user_id,
        settings=settings,
        grain=grain,
        data_source=data_source,
        date_from=date_from,
        date_to=date_to,
        department_id=department_id,
        jurisdiction_id=jurisdiction_id,
        active_period=active_period,
        compare_period=compare_period,
    )
