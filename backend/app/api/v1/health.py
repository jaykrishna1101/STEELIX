"""Health check endpoint for local development and readiness probes."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import Settings, get_settings

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Typed response payload for service availability checks."""

    status: str
    service: str
    environment: str
    version: str


@router.get("/health", response_model=HealthResponse, summary="Service health check")
def read_health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return current API availability and environment metadata."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.app_env,
        version=settings.app_version,
    )
