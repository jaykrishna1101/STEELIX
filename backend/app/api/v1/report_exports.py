"""I5 Authorised PDF, XLSX, and CSV Report Export API routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Response, status

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.schemas.report_export import CreateReportExportRequest, ReportExportMetadataResponse
from app.services import report_export_service

router = APIRouter(prefix="/reports/exports", tags=["report-exports"])


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    val = authorization.strip()
    if val.lower().startswith("bearer "):
        tok = val[7:].strip()
        return tok or None
    return None


@router.post(
    "",
    response_model=ReportExportMetadataResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_report_export(
    payload: CreateReportExportRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
    authorization: str | None = Header(default=None),
) -> ReportExportMetadataResponse:
    """Create, P1-audit, and stage an authorised CSV, XLSX, or PDF report export."""
    return report_export_service.create_authorised_export(
        actor,
        payload,
        settings,
        access_token=_extract_bearer(authorization),
    )


@router.get("/{export_id}", response_model=ReportExportMetadataResponse)
def read_report_export_metadata(
    export_id: uuid.UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
    authorization: str | None = Header(default=None),
) -> ReportExportMetadataResponse:
    """Inspect metadata of an owned, non-expired report export."""
    return report_export_service.get_export_metadata(
        actor,
        export_id,
        settings,
        access_token=_extract_bearer(authorization),
    )


@router.get("/{export_id}/download")
def download_report_export(
    export_id: uuid.UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
    authorization: str | None = Header(default=None),
) -> Response:
    """Stream an owned, non-expired export file with strict security headers."""
    artifact = report_export_service.download_export_artifact(
        actor,
        export_id,
        settings,
        access_token=_extract_bearer(authorization),
    )
    return Response(
        content=artifact.content,
        media_type=artifact.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{artifact.filename}"',
            "Cache-Control": "no-store, private",
            "X-Content-Type-Options": "nosniff",
        },
    )
