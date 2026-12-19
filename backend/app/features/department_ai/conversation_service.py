"""Application service coordinating Phase 2 officer AI employee conversations."""

from __future__ import annotations

from uuid import UUID

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings, get_settings
from app.features.department_ai.agent_runtime import DepartmentEmployeeGraphRunner
from app.features.department_ai.conversation_repository import (
    DepartmentAiConversationRepository,
    PostgresDepartmentAiConversationRepository,
)
from app.features.department_ai.model_client import (
    DepartmentModelTransport,
    HttpxDepartmentModelTransport,
)
from app.features.department_ai.schemas import (
    CreateOfficerThreadRequest,
    DepartmentAiThreadDetailResponse,
    DepartmentAiThreadSummary,
    OfficerChatTurnResponse,
    SendOfficerMessageRequest,
)
from app.features.department_ai.tools import (
    DepartmentCaseDataReader,
    Phase2ToolExecutor,
    PostgresDepartmentCaseDataReader,
)


class DepartmentAiConversationService:
    """Orchestrates authorized multi-turn officer conversations using pinned revisions."""

    def __init__(
        self,
        repo: DepartmentAiConversationRepository,
        runner: DepartmentEmployeeGraphRunner,
    ) -> None:
        self._repo = repo
        self._runner = runner

    def list_threads(
        self, actor: AuthenticatedCitizen, department_id: UUID | None = None
    ) -> list[DepartmentAiThreadSummary]:
        return self._repo.list_threads(actor.user_id, department_id=department_id)

    def create_thread(
        self, actor: AuthenticatedCitizen, payload: CreateOfficerThreadRequest
    ) -> DepartmentAiThreadSummary:
        return self._repo.create_thread(
            actor.user_id,
            payload.department_id,
            payload.title,
            grievance_ref_or_id=payload.grievance_ref_or_id,
        )

    def get_thread_detail(
        self, actor: AuthenticatedCitizen, thread_id: UUID
    ) -> DepartmentAiThreadDetailResponse:
        return self._repo.get_thread_detail(actor.user_id, thread_id)

    def send_message(
        self,
        actor: AuthenticatedCitizen,
        thread_id: UUID,
        payload: SendOfficerMessageRequest,
    ) -> OfficerChatTurnResponse:
        started = self._repo.start_turn_run(
            actor.user_id,
            thread_id,
            payload.content,
            grievance_ref_or_id=payload.grievance_ref_or_id,
            idempotency_key=payload.idempotency_key,
        )
        if started.deduplicated and started.existing_response is not None:
            return started.existing_response

        assert (
            started.run_id is not None
            and started.published_revision_id is not None
            and started.config_snapshot is not None
            and started.tool_context is not None
            and started.prior_messages is not None
        )

        run_id = started.run_id
        result = self._runner.run_turn(
            thread_id=thread_id,
            run_id=run_id,
            published_revision_id=started.published_revision_id,
            published_revision_number=started.published_revision_number,
            config_snapshot=started.config_snapshot,
            tool_context=started.tool_context,
            prior_messages=started.prior_messages,
            user_message=payload.content.strip(),
            attached_grievance_ref=started.attached_grievance_ref,
            checkpoint_store=started.checkpoint_store,
            authorize_scope=started.authorize_scope,
            on_event=lambda ev_type, ev_payload, ckpt, steps, tools: self._repo.append_run_event(
                actor.user_id,
                run_id,
                ev_type,
                ev_payload,
                checkpoint_state=ckpt or None,
                steps_used=steps,
                tool_calls_used=tools,
            ),
        )
        return self._repo.complete_turn_run(actor.user_id, run_id, result)

    def resume_run(
        self,
        actor: AuthenticatedCitizen,
        run_id: UUID,
    ) -> OfficerChatTurnResponse:
        resumed = self._repo.resume_turn_run(actor.user_id, run_id)
        result = self._runner.resume_run(
            thread_id=resumed.thread_id,
            run_id=resumed.run_id,
            published_revision_id=resumed.published_revision_id,
            published_revision_number=resumed.published_revision_number,
            config_snapshot=resumed.config_snapshot,
            tool_context=resumed.tool_context,
            checkpoint_store=resumed.checkpoint_store,
            elapsed_active_ms=resumed.elapsed_active_ms,
            authorize_scope=resumed.authorize_scope,
            on_event=lambda ev_type, ev_payload, ckpt, steps, tools: self._repo.append_run_event(
                actor.user_id,
                run_id,
                ev_type,
                ev_payload,
                checkpoint_state=ckpt or None,
                steps_used=steps,
                tool_calls_used=tools,
            ),
        )
        return self._repo.complete_turn_run(actor.user_id, run_id, result)


def build_department_ai_conversation_service(
    settings: Settings | None = None,
    transport: DepartmentModelTransport | None = None,
    data_reader: DepartmentCaseDataReader | None = None,
) -> DepartmentAiConversationService:
    cfg = settings or get_settings()
    repo = PostgresDepartmentAiConversationRepository(cfg)
    runner = DepartmentEmployeeGraphRunner(
        transport=transport or HttpxDepartmentModelTransport(cfg),
        tool_executor=Phase2ToolExecutor(data_reader or PostgresDepartmentCaseDataReader(cfg)),
    )
    return DepartmentAiConversationService(repo=repo, runner=runner)
