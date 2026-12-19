"""Phase 4 Human Approval Service for gated Department AI actions."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings, get_settings
from app.features.department_ai.action_policy_and_execution import Phase4Repository
from app.features.department_ai.phase4_repository import PostgresPhase4Repository
from app.features.department_ai.phase4_schemas import (
    AiActionApprovalRecord,
    ApprovalDecisionRequest,
    ApprovalDecisionResponse,
)


class AiApprovalService:
    """Coordinates listing and atomic single-execution approval/rejection of AI action proposals."""

    def __init__(
        self,
        repo: Phase4Repository,
        on_email_approval_executed: Callable[[AuthenticatedCitizen, UUID], None] | None = None,
    ) -> None:
        self._repo = repo
        self._on_email_approval_executed = on_email_approval_executed

    def list_approvals(
        self,
        actor: AuthenticatedCitizen,
        *,
        status_filter: str = "all",
        grievance_ref_or_id: str | None = None,
    ) -> list[AiActionApprovalRecord]:
        return self._repo.list_approvals(
            actor.user_id,
            status_filter=status_filter,
            grievance_ref_or_id=grievance_ref_or_id,
        )

    def get_approval(
        self, actor: AuthenticatedCitizen, approval_id: UUID
    ) -> AiActionApprovalRecord:
        return self._repo.get_approval(actor.user_id, approval_id)

    def decide_approval(
        self,
        actor: AuthenticatedCitizen,
        approval_id: UUID,
        payload: ApprovalDecisionRequest,
    ) -> ApprovalDecisionResponse:
        approval, executed, work_item = self._repo.decide_and_execute_approval(
            actor.user_id,
            approval_id,
            payload,
        )
        if (
            approval.action_type == "SEND_DEPARTMENT_EMAIL"
            and approval.status == "APPROVED"
            and self._on_email_approval_executed is not None
        ):
            self._on_email_approval_executed(actor, approval.id)
            approval = self._repo.get_approval(actor.user_id, approval.id)
            executed = approval.status == "EXECUTED"
            if approval.work_item_id is not None:
                work_item = self._repo.get_work_item_detail(actor.user_id, approval.work_item_id)
        events = self._repo.list_execution_events(actor.user_id, grievance_id=approval.grievance_id)
        return ApprovalDecisionResponse(
            approval=approval,
            execution_performed=executed,
            resumed_work_item=work_item,
            execution_events=events,
        )


def build_ai_approval_service(settings: Settings | None = None) -> AiApprovalService:
    cfg = settings or get_settings()

    def _dispatch_email(actor: AuthenticatedCitizen, approval_id: UUID) -> None:
        from app.features.department_ai.email_service import build_department_email_service

        build_department_email_service(cfg).execute_by_approval_id(actor, approval_id)

    return AiApprovalService(
        repo=PostgresPhase4Repository(cfg),
        on_email_approval_executed=_dispatch_email,
    )
