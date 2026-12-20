"""Sub-router for Phase 6 Department Knowledge RAG & Related-Incident Review."""

from __future__ import annotations

import re
from urllib.parse import urlparse
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.department_ai.cnn_image_evaluator import CnnEvaluationReport
from app.features.department_ai.dependencies import (
    get_department_incident_service,
    get_department_knowledge_service,
)
from app.features.department_ai.incident_service import DepartmentIncidentMatchingService
from app.features.department_ai.knowledge_and_incident_schemas import (
    DepartmentKnowledgeCreateInput,
    DepartmentKnowledgeSearchRequest,
    DepartmentKnowledgeSearchResult,
    DepartmentKnowledgeSourceRecord,
    DepartmentKnowledgeUpdateInput,
    IncidentLinkDecisionRequest,
    IncidentLinkProposalRequest,
    IncidentLinkRecordView,
    ReindexKnowledgeResponse,
    ServerRelatedIncidentSearchRequest,
    ServerRelatedIncidentSearchResult,
    StaffIncidentsOverviewResponse,
)
from app.features.department_ai.knowledge_service import DepartmentKnowledgeService
from app.integrations.olostep_client import OlostepClient, OlostepError

ki_router = APIRouter()


@ki_router.get(
    "/admin/ai/knowledge",
    response_model=list[DepartmentKnowledgeSourceRecord],
)
def list_admin_department_knowledge(
    department_id: UUID | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentKnowledgeService = Depends(get_department_knowledge_service),
) -> list[DepartmentKnowledgeSourceRecord]:
    return service.list_admin_sources(actor, department_id=department_id)


@ki_router.post(
    "/admin/ai/knowledge",
    response_model=DepartmentKnowledgeSourceRecord,
    status_code=status.HTTP_201_CREATED,
)
def create_admin_department_knowledge(
    payload: DepartmentKnowledgeCreateInput,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentKnowledgeService = Depends(get_department_knowledge_service),
) -> DepartmentKnowledgeSourceRecord:
    return service.create_and_index_source(actor, payload)


class ImportKnowledgeUrlRequest(BaseModel):
    department_id: UUID
    url: str = Field(min_length=10, max_length=1000)
    source_key: str | None = Field(default=None, min_length=2, max_length=80)
    title: str | None = Field(default=None, min_length=2, max_length=240)
    source_type: str = "procedure"
    access_classification: str = "department_private"


@ki_router.post(
    "/admin/ai/knowledge/import-url",
    response_model=DepartmentKnowledgeSourceRecord,
    status_code=status.HTTP_201_CREATED,
)
def import_admin_department_knowledge_from_url(
    payload: ImportKnowledgeUrlRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentKnowledgeService = Depends(get_department_knowledge_service),
    settings: Settings = Depends(get_settings),
) -> DepartmentKnowledgeSourceRecord:
    """Scrape a public municipal/policy webpage via Olostep and index it into department RAG."""
    client = OlostepClient.from_settings(settings)
    try:
        scraped = client.scrape_url(payload.url, formats=["markdown"])
    except OlostepError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    body = (scraped.markdown_content or scraped.text_content).strip()
    if len(body) < 10:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Olostep returned insufficient readable content from the provided URL.",
        )
    parsed = urlparse(scraped.url)
    raw_slug = payload.source_key or f"{parsed.netloc}-{parsed.path}".lower()
    clean_slug = re.sub(r"[^a-z0-9_-]+", "-", raw_slug).strip("-_")[:80]
    if len(clean_slug) < 2 or not clean_slug[0].isalnum():
        clean_slug = f"web-{clean_slug}"[:80]
    resolved_title = (payload.title or scraped.title or f"Official source: {parsed.netloc}")[:240]
    create_input = DepartmentKnowledgeCreateInput(
        department_id=payload.department_id,
        source_key=clean_slug,
        title=resolved_title,
        source_type=payload.source_type,  # type: ignore[arg-type]
        content_body=f"Source URL: {scraped.url}\n\n{body}"[:40000],
        access_classification=payload.access_classification,  # type: ignore[arg-type]
    )
    return service.create_and_index_source(actor, create_input)


@ki_router.put(
    "/admin/ai/knowledge/{source_id}",
    response_model=DepartmentKnowledgeSourceRecord,
)
def update_admin_department_knowledge(
    source_id: UUID,
    payload: DepartmentKnowledgeUpdateInput,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentKnowledgeService = Depends(get_department_knowledge_service),
) -> DepartmentKnowledgeSourceRecord:
    return service.update_and_reindex_source(actor, source_id, payload)


@ki_router.post(
    "/admin/ai/knowledge/{source_id}/revoke",
    response_model=DepartmentKnowledgeSourceRecord,
)
def revoke_admin_department_knowledge(
    source_id: UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentKnowledgeService = Depends(get_department_knowledge_service),
) -> DepartmentKnowledgeSourceRecord:
    return service.revoke_source(actor, source_id)


@ki_router.delete(
    "/admin/ai/knowledge/{source_id}",
    response_model=DepartmentKnowledgeSourceRecord,
)
def delete_admin_department_knowledge(
    source_id: UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentKnowledgeService = Depends(get_department_knowledge_service),
) -> DepartmentKnowledgeSourceRecord:
    return service.delete_source(actor, source_id)


@ki_router.post(
    "/admin/ai/knowledge/reindex",
    response_model=ReindexKnowledgeResponse,
)
def reindex_admin_department_knowledge(
    department_id: UUID | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentKnowledgeService = Depends(get_department_knowledge_service),
) -> ReindexKnowledgeResponse:
    return service.reindex_department_sources(actor, department_id=department_id)


@ki_router.get(
    "/officer/ai/knowledge/sources",
    response_model=list[DepartmentKnowledgeSourceRecord],
)
def list_staff_department_knowledge(
    department_id: UUID = Query(...),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentKnowledgeService = Depends(get_department_knowledge_service),
) -> list[DepartmentKnowledgeSourceRecord]:
    return service.list_staff_sources(actor, department_id=department_id)


@ki_router.post(
    "/officer/ai/knowledge/retrieve",
    response_model=DepartmentKnowledgeSearchResult,
)
def retrieve_staff_department_knowledge(
    payload: DepartmentKnowledgeSearchRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentKnowledgeService = Depends(get_department_knowledge_service),
) -> DepartmentKnowledgeSearchResult:
    if payload.department_id is None:
        raise HTTPException(
            status_code=400, detail="department_id is required for knowledge retrieval."
        )
    return service.retrieve_for_department(
        actor.user_id,
        department_id=payload.department_id,
        query=payload.query,
        top_k=payload.top_k,
    )


@ki_router.post(
    "/officer/ai/incidents/detect",
    response_model=ServerRelatedIncidentSearchResult,
)
def detect_staff_related_incidents(
    payload: ServerRelatedIncidentSearchRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentIncidentMatchingService = Depends(get_department_incident_service),
) -> ServerRelatedIncidentSearchResult:
    return service.find_related_incidents(
        actor,
        grievance_ref_or_id=payload.grievance_ref_or_id,
        limit=payload.limit,
    )


@ki_router.get(
    "/officer/ai/incidents/overview",
    response_model=StaffIncidentsOverviewResponse,
)
def get_staff_incidents_overview(
    grievance_id: UUID | None = Query(default=None),
    department_id: UUID | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentIncidentMatchingService = Depends(get_department_incident_service),
) -> StaffIncidentsOverviewResponse:
    return service.get_overview(
        actor,
        grievance_id=grievance_id,
        department_id=department_id,
    )


@ki_router.post(
    "/officer/ai/incidents/propose",
    response_model=IncidentLinkRecordView,
)
def propose_staff_incident_link(
    payload: IncidentLinkProposalRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentIncidentMatchingService = Depends(get_department_incident_service),
) -> IncidentLinkRecordView:
    return service.propose_link(actor, payload)


@ki_router.post(
    "/officer/ai/incidents/links/{link_id}/decide",
    response_model=IncidentLinkRecordView,
)
def decide_staff_incident_link(
    link_id: UUID,
    payload: IncidentLinkDecisionRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentIncidentMatchingService = Depends(get_department_incident_service),
) -> IncidentLinkRecordView:
    return service.decide_link(actor, link_id, payload)


@ki_router.get(
    "/officer/ai/incidents/cnn-evaluation",
    response_model=CnnEvaluationReport,
)
def get_cnn_image_evaluation_report(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentIncidentMatchingService = Depends(get_department_incident_service),
) -> CnnEvaluationReport:
    _ = actor
    return service.get_cnn_evaluation()
