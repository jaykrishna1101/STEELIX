"""FastAPI router for Admin Department AI Employee configuration and Staff Capability Views."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.features.department_ai.approval_service import AiApprovalService
from app.features.department_ai.classification_schemas import (
    ConfirmOrCorrectRoutingRequest,
    ConfirmOrCorrectRoutingResponse,
    StaffTriageDetailResponse,
    StaffTriageQueueResponse,
    TriggerClassificationRequest,
)
from app.features.department_ai.classification_service import GrievanceClassificationService
from app.features.department_ai.conversation_service import DepartmentAiConversationService
from app.features.department_ai.dependencies import (
    get_ai_approval_service,
    get_department_ai_conversation_service,
    get_department_ai_service,
    get_department_email_service,
    get_department_incident_service,
    get_department_knowledge_service,
    get_department_operations_service,
    get_grievance_classification_service,
    get_supervisor_coordination_service,
    get_work_execution_service,
)
from app.features.department_ai.email_routes import email_router
from app.features.department_ai.knowledge_incident_routes import ki_router
from app.features.department_ai.operations_routes import ops_router
from app.features.department_ai.phase4_schemas import (
    AiActionApprovalRecord,
    AiTaskAssignmentRecord,
    ApprovalDecisionRequest,
    ApprovalDecisionResponse,
    DepartmentWorkExecutionRecord,
    ExecuteWorkItemRequest,
    StaffSupervisorOverviewResponse,
    SupervisorCoordinateRequest,
    SupervisorCoordinateResponse,
)
from app.features.department_ai.schemas import (
    AdminAiCatalogResponse,
    AgentTemplateCreateInput,
    AgentTemplateSummary,
    AgentTemplateVersionCreateInput,
    AgentTemplateVersionRecord,
    CreateOfficerThreadRequest,
    DepartmentAgentRecord,
    DepartmentAgentRevisionRecord,
    DepartmentAiThreadDetailResponse,
    DepartmentAiThreadSummary,
    DepartmentEmployeeDraftInput,
    DraftValidationPreviewResponse,
    OfficerAiCapabilitiesResponse,
    OfficerChatTurnResponse,
    PublishEmployeeRequest,
    PublishEmployeeResponse,
    SendOfficerMessageRequest,
)
from app.features.department_ai.service import DepartmentAiService
from app.features.department_ai.supervisor_coordination_service import SupervisorCoordinationService
from app.features.department_ai.work_execution_service import DepartmentWorkExecutionService

router = APIRouter(tags=["department-ai"])
router.include_router(email_router)
router.include_router(ki_router)
router.include_router(ops_router)

__all__ = [
    "router",
    "get_department_ai_service",
    "get_department_ai_conversation_service",
    "get_grievance_classification_service",
    "get_work_execution_service",
    "get_supervisor_coordination_service",
    "get_ai_approval_service",
    "get_department_email_service",
    "get_department_knowledge_service",
    "get_department_incident_service",
    "get_department_operations_service",
]


@router.get("/admin/ai/catalog", response_model=AdminAiCatalogResponse)
def get_admin_ai_catalog(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiService = Depends(get_department_ai_service),
) -> AdminAiCatalogResponse:
    return service.get_admin_catalog(actor)


@router.get("/admin/ai/templates", response_model=list[AgentTemplateSummary])
def list_ai_templates(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiService = Depends(get_department_ai_service),
) -> list[AgentTemplateSummary]:
    return service.list_templates(actor)


@router.post(
    "/admin/ai/templates",
    response_model=AgentTemplateSummary,
    status_code=status.HTTP_201_CREATED,
)
def create_ai_template(
    payload: AgentTemplateCreateInput,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiService = Depends(get_department_ai_service),
) -> AgentTemplateSummary:
    return service.create_template(actor, payload)


@router.post(
    "/admin/ai/templates/{template_id}/versions",
    response_model=AgentTemplateVersionRecord,
    status_code=status.HTTP_201_CREATED,
)
def create_ai_template_version(
    template_id: UUID,
    payload: AgentTemplateVersionCreateInput,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiService = Depends(get_department_ai_service),
) -> AgentTemplateVersionRecord:
    return service.create_template_version(actor, template_id, payload)


@router.get("/admin/ai/employees", response_model=list[DepartmentAgentRecord])
def list_department_ai_employees(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiService = Depends(get_department_ai_service),
) -> list[DepartmentAgentRecord]:
    return service.list_employees(actor)


@router.get(
    "/admin/ai/employees/{department_id}",
    response_model=DepartmentAgentRecord,
)
def get_department_ai_employee(
    department_id: UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiService = Depends(get_department_ai_service),
) -> DepartmentAgentRecord:
    return service.get_employee_by_department(actor, department_id)


@router.put(
    "/admin/ai/employees/{department_id}",
    response_model=DepartmentAgentRecord,
)
def upsert_department_ai_employee(
    department_id: UUID,
    payload: DepartmentEmployeeDraftInput,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiService = Depends(get_department_ai_service),
) -> DepartmentAgentRecord:
    return service.save_employee_draft(actor, department_id, payload)


@router.post(
    "/admin/ai/employees/validate",
    response_model=DraftValidationPreviewResponse,
)
def validate_department_ai_employee(
    payload: DepartmentEmployeeDraftInput,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiService = Depends(get_department_ai_service),
) -> DraftValidationPreviewResponse:
    return service.validate_draft(actor, payload)


@router.post(
    "/admin/ai/employees/{department_id}/publish",
    response_model=PublishEmployeeResponse,
)
def publish_department_ai_employee(
    department_id: UUID,
    payload: PublishEmployeeRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiService = Depends(get_department_ai_service),
) -> PublishEmployeeResponse:
    return service.publish_employee(actor, department_id, payload)


@router.get(
    "/admin/ai/employees/{department_id}/revisions",
    response_model=list[DepartmentAgentRevisionRecord],
)
def list_department_ai_revisions(
    department_id: UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiService = Depends(get_department_ai_service),
) -> list[DepartmentAgentRevisionRecord]:
    return service.list_revisions(actor, department_id)


@router.get(
    "/officer/ai/capabilities",
    response_model=OfficerAiCapabilitiesResponse,
)
def get_officer_ai_capabilities(
    department_id: UUID | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiService = Depends(get_department_ai_service),
) -> OfficerAiCapabilitiesResponse:
    return service.get_officer_capabilities(actor, department_id=department_id)


@router.get(
    "/officer/ai/threads",
    response_model=list[DepartmentAiThreadSummary],
)
def list_officer_ai_threads(
    department_id: UUID | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiConversationService = Depends(get_department_ai_conversation_service),
) -> list[DepartmentAiThreadSummary]:
    return service.list_threads(actor, department_id=department_id)


@router.post(
    "/officer/ai/threads",
    response_model=DepartmentAiThreadSummary,
    status_code=status.HTTP_201_CREATED,
)
def create_officer_ai_thread(
    payload: CreateOfficerThreadRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiConversationService = Depends(get_department_ai_conversation_service),
) -> DepartmentAiThreadSummary:
    return service.create_thread(actor, payload)


@router.get(
    "/officer/ai/threads/{thread_id}",
    response_model=DepartmentAiThreadDetailResponse,
)
def get_officer_ai_thread_detail(
    thread_id: UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiConversationService = Depends(get_department_ai_conversation_service),
) -> DepartmentAiThreadDetailResponse:
    return service.get_thread_detail(actor, thread_id)


@router.post(
    "/officer/ai/threads/{thread_id}/messages",
    response_model=OfficerChatTurnResponse,
)
def send_officer_ai_message(
    thread_id: UUID,
    payload: SendOfficerMessageRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiConversationService = Depends(get_department_ai_conversation_service),
) -> OfficerChatTurnResponse:
    return service.send_message(actor, thread_id, payload)


@router.post(
    "/officer/ai/runs/{run_id}/resume",
    response_model=OfficerChatTurnResponse,
)
def resume_officer_ai_run(
    run_id: UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentAiConversationService = Depends(get_department_ai_conversation_service),
) -> OfficerChatTurnResponse:
    return service.resume_run(actor, run_id)


@router.get(
    "/officer/triage/queue",
    response_model=StaffTriageQueueResponse,
)
def list_staff_triage_queue(
    filter_mode: str = Query(default="all"),
    department_id: UUID | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: GrievanceClassificationService = Depends(get_grievance_classification_service),
) -> StaffTriageQueueResponse:
    return service.list_triage_queue(
        actor,
        filter_mode=filter_mode,
        department_id=department_id,
    )


@router.get(
    "/officer/triage/grievances/{ref_or_id}",
    response_model=StaffTriageDetailResponse,
)
def get_staff_triage_detail(
    ref_or_id: str,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: GrievanceClassificationService = Depends(get_grievance_classification_service),
) -> StaffTriageDetailResponse:
    return service.get_triage_detail(actor, ref_or_id)


@router.post(
    "/officer/triage/grievances/{ref_or_id}/classify",
    response_model=StaffTriageDetailResponse,
)
def trigger_grievance_classification(
    ref_or_id: str,
    payload: TriggerClassificationRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: GrievanceClassificationService = Depends(get_grievance_classification_service),
) -> StaffTriageDetailResponse:
    return service.classify_grievance_for_staff(
        actor,
        ref_or_id,
        idempotency_key=payload.idempotency_key,
        force_reclassify=payload.force_reclassify,
    )


@router.post(
    "/officer/triage/grievances/{ref_or_id}/review",
    response_model=ConfirmOrCorrectRoutingResponse,
)
def confirm_or_correct_routing(
    ref_or_id: str,
    payload: ConfirmOrCorrectRoutingRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: GrievanceClassificationService = Depends(get_grievance_classification_service),
) -> ConfirmOrCorrectRoutingResponse:
    return service.review_routing(actor, ref_or_id, payload)


@router.post(
    "/officer/triage/grievances/{ref_or_id}/retry-dispatch",
    response_model=StaffTriageDetailResponse,
)
def retry_grievance_employee_dispatch(
    ref_or_id: str,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: GrievanceClassificationService = Depends(get_grievance_classification_service),
) -> StaffTriageDetailResponse:
    return service.retry_dispatch(actor, ref_or_id)


@router.get(
    "/officer/ai/overview",
    response_model=StaffSupervisorOverviewResponse,
)
def get_staff_ai_operations_overview(
    grievance_ref_or_id: str | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: SupervisorCoordinationService = Depends(get_supervisor_coordination_service),
) -> StaffSupervisorOverviewResponse:
    return service.get_overview(actor, grievance_ref_or_id=grievance_ref_or_id)


@router.get(
    "/officer/ai/work-items",
    response_model=list[DepartmentWorkExecutionRecord],
)
def list_department_work_items(
    department_id: UUID | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentWorkExecutionService = Depends(get_work_execution_service),
) -> list[DepartmentWorkExecutionRecord]:
    return service.list_work_items(actor, department_id=department_id)


@router.post(
    "/officer/ai/work-items/{work_item_id}/execute",
    response_model=DepartmentWorkExecutionRecord,
)
def execute_department_work_item(
    work_item_id: UUID,
    payload: ExecuteWorkItemRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentWorkExecutionService = Depends(get_work_execution_service),
) -> DepartmentWorkExecutionRecord:
    return service.execute_work_item(
        actor,
        work_item_id,
        idempotency_key=payload.idempotency_key,
        force_retry=payload.force_retry,
        resume_from_checkpoint=payload.resume_from_checkpoint,
    )


@router.get(
    "/officer/ai/supervisor/assignments",
    response_model=list[AiTaskAssignmentRecord],
)
def list_supervisor_assignments(
    root_id: UUID | None = Query(default=None),
    grievance_ref_or_id: str | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: SupervisorCoordinationService = Depends(get_supervisor_coordination_service),
) -> list[AiTaskAssignmentRecord]:
    return service.list_assignments(actor, root_id=root_id, grievance_ref_or_id=grievance_ref_or_id)


@router.post(
    "/officer/ai/supervisor/coordinate",
    response_model=SupervisorCoordinateResponse,
)
def coordinate_supervisor_task(
    payload: SupervisorCoordinateRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: SupervisorCoordinationService = Depends(get_supervisor_coordination_service),
) -> SupervisorCoordinateResponse:
    return service.coordinate_task(actor, payload)


@router.get(
    "/officer/ai/approvals",
    response_model=list[AiActionApprovalRecord],
)
def list_ai_action_approvals(
    status_filter: str = Query(default="all"),
    grievance_ref_or_id: str | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: AiApprovalService = Depends(get_ai_approval_service),
) -> list[AiActionApprovalRecord]:
    return service.list_approvals(
        actor, status_filter=status_filter, grievance_ref_or_id=grievance_ref_or_id
    )


@router.post(
    "/officer/ai/approvals/{approval_id}/decide",
    response_model=ApprovalDecisionResponse,
)
def decide_ai_action_approval(
    approval_id: UUID,
    payload: ApprovalDecisionRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: AiApprovalService = Depends(get_ai_approval_service),
) -> ApprovalDecisionResponse:
    return service.decide_approval(actor, approval_id, payload)
