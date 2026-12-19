"""Application service layer for Phase 7 Operational Controls, Rollback & Department Changes."""

from __future__ import annotations

from uuid import UUID

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings, get_settings
from app.features.department_ai.operations_repository import (
    OperationsRepository,
    PostgresOperationsRepository,
)
from app.features.department_ai.operations_schemas import (
    ActiveRunOperationsView,
    ApplyDepartmentSplitRequest,
    CancelRunRequest,
    CreateDepartmentRequest,
    CreateDepartmentResponse,
    DepartmentSplitPlanView,
    EmployeeLifecycleActionRequest,
    OperationsDashboardResponse,
    PreviewDepartmentSplitRequest,
    RetryJobRequest,
    RollbackRevisionRequest,
    WorkflowJobView,
)
from app.features.department_ai.schemas import DepartmentAgentRecord


class DepartmentOperationsService:
    """Coordinates employee pause/resume, immutable rollback, queue recovery, and department
    splits.
    """

    def __init__(self, repo: OperationsRepository) -> None:
        self._repo = repo

    def set_employee_lifecycle(
        self,
        actor: AuthenticatedCitizen,
        department_id: UUID,
        payload: EmployeeLifecycleActionRequest,
    ) -> DepartmentAgentRecord:
        target = "paused" if payload.action == "pause" else "active"
        return self._repo.set_employee_status(
            actor.user_id,
            department_id,
            target_status=target,
            reason=payload.reason,
            expected_draft_version=payload.expected_draft_version,
        )

    def rollback_revision(
        self,
        actor: AuthenticatedCitizen,
        department_id: UUID,
        payload: RollbackRevisionRequest,
    ) -> DepartmentAgentRecord:
        return self._repo.rollback_employee_revision(
            actor.user_id,
            department_id,
            target_revision_id=payload.target_revision_id,
            note=payload.note,
            expected_draft_version=payload.expected_draft_version,
        )

    def cancel_run(
        self, actor: AuthenticatedCitizen, run_id: UUID, payload: CancelRunRequest
    ) -> ActiveRunOperationsView:
        return self._repo.cancel_run(actor.user_id, run_id, reason=payload.reason)

    def retry_job(
        self, actor: AuthenticatedCitizen, job_id: UUID, payload: RetryJobRequest
    ) -> WorkflowJobView:
        return self._repo.retry_workflow_job(
            actor.user_id, job_id, force=payload.force, reason=payload.reason
        )

    def dead_letter_job(
        self, actor: AuthenticatedCitizen, job_id: UUID, reason: str
    ) -> WorkflowJobView:
        return self._repo.move_job_to_dead_letter(actor.user_id, job_id, reason=reason)

    def get_dashboard(
        self, actor: AuthenticatedCitizen, *, department_id: UUID | None = None
    ) -> OperationsDashboardResponse:
        return self._repo.get_operations_dashboard(actor.user_id, department_id=department_id)

    def create_department(
        self, actor: AuthenticatedCitizen, payload: CreateDepartmentRequest
    ) -> CreateDepartmentResponse:
        return self._repo.create_department_and_provision(actor.user_id, actor.email, payload)

    def preview_split(
        self, actor: AuthenticatedCitizen, payload: PreviewDepartmentSplitRequest
    ) -> DepartmentSplitPlanView:
        return self._repo.preview_department_split(actor.user_id, payload)

    def list_splits(
        self, actor: AuthenticatedCitizen, *, source_department_id: UUID | None = None
    ) -> list[DepartmentSplitPlanView]:
        return self._repo.list_split_plans(actor.user_id, source_department_id=source_department_id)

    def apply_split(
        self,
        actor: AuthenticatedCitizen,
        split_plan_id: UUID,
        payload: ApplyDepartmentSplitRequest,
    ) -> DepartmentSplitPlanView:
        return self._repo.apply_department_split(actor.user_id, actor.email, split_plan_id, payload)


def build_department_operations_service(
    settings: Settings | None = None,
) -> DepartmentOperationsService:
    cfg = settings or get_settings()
    return DepartmentOperationsService(repo=PostgresOperationsRepository(cfg))
