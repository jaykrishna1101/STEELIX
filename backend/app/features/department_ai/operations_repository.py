"""PostgreSQL repository and Protocol for Phase 7 Operational Controls & Department Splits."""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from app.core.config import Settings, get_settings
from app.core.database import open_backend_service_transaction, open_rls_transaction
from app.features.department_ai.operations_lifecycle_repository import (
    _compute_provider_health,
    _OperationsLifecycleMixin,
)
from app.features.department_ai.operations_schemas import (
    ActiveRunOperationsView,
    ApplyDepartmentSplitRequest,
    CreateDepartmentRequest,
    CreateDepartmentResponse,
    DepartmentSplitPlanView,
    OperationsDashboardResponse,
    PreviewDepartmentSplitRequest,
    WorkflowJobView,
)
from app.features.department_ai.operations_split_repository import (
    _OperationsSplitMixin,
)
from app.features.department_ai.repository import PostgresDepartmentAiRepository
from app.features.department_ai.schemas import (
    DepartmentAgentRecord,
)


class OperationsRepository(Protocol):
    """Protocol for Phase 7 operational controls, health aggregation, & department splits."""

    def set_employee_status(
        self,
        actor_user_id: UUID,
        department_id: UUID,
        *,
        target_status: str,
        reason: str,
        expected_draft_version: int | None,
    ) -> DepartmentAgentRecord: ...

    def rollback_employee_revision(
        self,
        actor_user_id: UUID,
        department_id: UUID,
        *,
        target_revision_id: UUID,
        note: str,
        expected_draft_version: int | None,
    ) -> DepartmentAgentRecord: ...

    def cancel_run(
        self, actor_user_id: UUID, run_id: UUID, *, reason: str
    ) -> ActiveRunOperationsView: ...

    def retry_workflow_job(
        self, actor_user_id: UUID, job_id: UUID, *, force: bool, reason: str
    ) -> WorkflowJobView: ...

    def move_job_to_dead_letter(
        self, actor_user_id: UUID, job_id: UUID, *, reason: str
    ) -> WorkflowJobView: ...

    def get_operations_dashboard(
        self, actor_user_id: UUID, *, department_id: UUID | None = None
    ) -> OperationsDashboardResponse: ...

    def create_department_and_provision(
        self, actor_user_id: UUID, actor_email: str | None, payload: CreateDepartmentRequest
    ) -> CreateDepartmentResponse: ...

    def preview_department_split(
        self, actor_user_id: UUID, payload: PreviewDepartmentSplitRequest
    ) -> DepartmentSplitPlanView: ...

    def list_split_plans(
        self, actor_user_id: UUID, *, source_department_id: UUID | None = None
    ) -> list[DepartmentSplitPlanView]: ...

    def apply_department_split(
        self,
        actor_user_id: UUID,
        actor_email: str | None,
        split_plan_id: UUID,
        payload: ApplyDepartmentSplitRequest,
    ) -> DepartmentSplitPlanView: ...


class PostgresOperationsRepository(
    _OperationsLifecycleMixin,
    _OperationsSplitMixin,
):
    """PostgreSQL implementation reusing existing immutable revision and audit foundations."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._ai_repo = PostgresDepartmentAiRepository(self._settings)

    def _open_rls(self, actor_user_id: UUID, settings: Settings | None = None) -> Any:
        return open_rls_transaction(actor_user_id, settings or self._settings)

    def _open_svc(
        self, settings: Settings | None = None, *, actor_user_id: UUID | None = None
    ) -> Any:
        return open_backend_service_transaction(
            settings or self._settings, actor_user_id=actor_user_id
        )


__all__ = [
    "OperationsRepository",
    "PostgresOperationsRepository",
    "_compute_provider_health",
]
