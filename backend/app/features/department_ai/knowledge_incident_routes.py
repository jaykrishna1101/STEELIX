"""Sub-router for Phase 6 Department Knowledge RAG & Related-Incident Review."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.auth import AuthenticatedCitizen, get_current_citizen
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
