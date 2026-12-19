"""Sub-router for Phase 7 Operational Controls, Rollback, Job Recovery & Department Splits."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.features.department_ai.dependencies import get_department_operations_service
from app.features.department_ai.operations_schemas import (
    ActiveRunOperationsView,
    ApplyDepartmentSplitRequest,
    CancelRunRequest,
    CreateDepartmentRequest,
    CreateDepartmentResponse,
    DeadLetterJobRequest,
    DepartmentSplitPlanView,
    EmployeeLifecycleActionRequest,
    OperationsDashboardResponse,
    PreviewDepartmentSplitRequest,
    RetryJobRequest,
    RollbackRevisionRequest,
    WorkflowJobView,
)
from app.features.department_ai.operations_service import DepartmentOperationsService
from app.features.department_ai.schemas import DepartmentAgentRecord

ops_router = APIRouter()


@ops_router.post(
    "/admin/ai/employees/{department_id}/lifecycle",
    response_model=DepartmentAgentRecord,
)
def set_department_employee_lifecycle(
    department_id: UUID,
    payload: EmployeeLifecycleActionRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentOperationsService = Depends(get_department_operations_service),
) -> DepartmentAgentRecord:
    return service.set_employee_lifecycle(actor, department_id, payload)


@ops_router.post(
    "/admin/ai/employees/{department_id}/rollback",
    response_model=DepartmentAgentRecord,
)
def rollback_department_employee_revision(
    department_id: UUID,
    payload: RollbackRevisionRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentOperationsService = Depends(get_department_operations_service),
) -> DepartmentAgentRecord:
    return service.rollback_revision(actor, department_id, payload)


@ops_router.get(
    "/admin/ai/operations",
    response_model=OperationsDashboardResponse,
)
def get_admin_operations_dashboard(
    department_id: UUID | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentOperationsService = Depends(get_department_operations_service),
) -> OperationsDashboardResponse:
    return service.get_dashboard(actor, department_id=department_id)


@ops_router.get(
    "/officer/ai/operations",
    response_model=OperationsDashboardResponse,
)
def get_staff_operations_dashboard(
    department_id: UUID | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentOperationsService = Depends(get_department_operations_service),
) -> OperationsDashboardResponse:
    return service.get_dashboard(actor, department_id=department_id)


@ops_router.post(
    "/officer/ai/runs/{run_id}/cancel",
    response_model=ActiveRunOperationsView,
)
def cancel_department_ai_run(
    run_id: UUID,
    payload: CancelRunRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentOperationsService = Depends(get_department_operations_service),
) -> ActiveRunOperationsView:
    return service.cancel_run(actor, run_id, payload)


@ops_router.post(
    "/officer/ai/jobs/{job_id}/retry",
    response_model=WorkflowJobView,
)
def retry_department_workflow_job(
    job_id: UUID,
    payload: RetryJobRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentOperationsService = Depends(get_department_operations_service),
) -> WorkflowJobView:
    return service.retry_job(actor, job_id, payload)


@ops_router.post(
    "/officer/ai/jobs/{job_id}/dead-letter",
    response_model=WorkflowJobView,
)
def dead_letter_department_workflow_job(
    job_id: UUID,
    payload: DeadLetterJobRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentOperationsService = Depends(get_department_operations_service),
) -> WorkflowJobView:
    return service.dead_letter_job(actor, job_id, payload.reason)


@ops_router.post(
    "/admin/ai/departments",
    response_model=CreateDepartmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_department_without_code(
    payload: CreateDepartmentRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentOperationsService = Depends(get_department_operations_service),
) -> CreateDepartmentResponse:
    return service.create_department(actor, payload)


@ops_router.get(
    "/admin/ai/departments/splits",
    response_model=list[DepartmentSplitPlanView],
)
def list_department_split_plans(
    source_department_id: UUID | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentOperationsService = Depends(get_department_operations_service),
) -> list[DepartmentSplitPlanView]:
    return service.list_splits(actor, source_department_id=source_department_id)


@ops_router.post(
    "/admin/ai/departments/splits/preview",
    response_model=DepartmentSplitPlanView,
)
def preview_department_split_plan(
    payload: PreviewDepartmentSplitRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentOperationsService = Depends(get_department_operations_service),
) -> DepartmentSplitPlanView:
    return service.preview_split(actor, payload)


@ops_router.post(
    "/admin/ai/departments/splits/{split_plan_id}/apply",
    response_model=DepartmentSplitPlanView,
)
def apply_department_split_plan(
    split_plan_id: UUID,
    payload: ApplyDepartmentSplitRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentOperationsService = Depends(get_department_operations_service),
) -> DepartmentSplitPlanView:
    return service.apply_split(actor, split_plan_id, payload)
