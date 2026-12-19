"""Central Citizen Support Orchestrator backed by LangGraph StateGraph (A01)."""

from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque
from datetime import UTC, datetime
from typing import Any

from app.core.auth import AuthenticatedCitizen
from app.features.ai_support.app_navigator_agent import NavigationSubAgent
from app.features.ai_support.attachment_intelligence import (
    AttachmentAnalysisSubAgent,
    RawAttachmentUpload,
)
from app.features.ai_support.config import AiSupportSettings
from app.features.ai_support.errors import (
    SupportErrorCode,
    SupportRuntimeError,
    build_safe_error_envelope,
)
from app.features.ai_support.langgraph_agent import (
    SupportTurnLangGraphRunner,
    _synthesize_grievance_draft,
)
from app.features.ai_support.language import detect_utterance_language
from app.features.ai_support.memory import BoundedMemoryManager
from app.features.ai_support.personal_tools import format_personal_grievance_card
from app.features.ai_support.provider import (
    SupportLLMProvider,
    SupportLLMResponse,
)
from app.features.ai_support.schemas import (
    SendSupportMessageRequest,
    SupportedLocale,
    SupportMessageRecord,
    SupportMessageResponse,
    ToolExecutionSummary,
)
from app.features.ai_support.session_manager import SupportSessionManager
from app.features.ai_support.telemetry import SupportTelemetryEmitter
from app.features.ai_support.tool_registry import SupportToolRegistry

__all__ = [
    "CitizenSupportOrchestrator",
    "SupportRateLimiter",
    "_synthesize_grievance_draft",
]


class SupportRateLimiter:
    """In-memory per-actor/per-session sliding-window rate limiter."""

    def __init__(self, *, max_requests: int = 20, window_seconds: int = 60) -> None:
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check_and_record(self, key: str, *, now: float | None = None) -> None:
        ts = now if now is not None else time.monotonic()
        bucket = self._hits[key]
        cutoff = ts - self._window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self._max_requests:
            raise SupportRuntimeError(SupportErrorCode.RATE_LIMITED, retryable=True)
        bucket.append(ts)


class CitizenSupportOrchestrator:
    """Citizen Support orchestrator executing turns via a LangGraph StateGraph runner."""

    def __init__(
        self,
        *,
        settings: AiSupportSettings,
        session_manager: SupportSessionManager,
        memory_manager: BoundedMemoryManager,
        provider: SupportLLMProvider,
        tool_registry: SupportToolRegistry,
        telemetry: SupportTelemetryEmitter,
        rate_limiter: SupportRateLimiter,
    ) -> None:
        self._settings = settings
        self._sessions = session_manager
        self._memory = memory_manager
        self._provider = provider
        self._tools = tool_registry
        self._telemetry = telemetry
        self._rate_limiter = rate_limiter
        self._navigator_agent = NavigationSubAgent(provider)
        self._turn_graph = SupportTurnLangGraphRunner(
            settings=settings,
            session_manager=session_manager,
            memory_manager=memory_manager,
            provider=provider,
            tool_registry=tool_registry,
            telemetry=telemetry,
            navigator_agent=self._navigator_agent,
            compose_reply_fn=self._compose_reply,
        )
        self._attachment_agent = AttachmentAnalysisSubAgent(provider)

    async def handle_message(
        self,
        session_id: uuid.UUID,
        payload: SendSupportMessageRequest,
        *,
        citizen: AuthenticatedCitizen | None,
        anon_token: str | None,
        raw_attachments: list[RawAttachmentUpload] | None = None,
    ) -> SupportMessageResponse:
        trace_id = f"tr_{uuid.uuid4().hex[:16]}"
        now = datetime.now(UTC)

        # Load and verify owned active session + sliding-window rate limit
        session = self._sessions.load_owned_session(
            session_id,
            citizen=citizen,
            anon_token=anon_token,
            now=now,
        )
        base_locale: SupportedLocale = payload.language_hint or session.preferred_language
        locale: SupportedLocale = (
            payload.language_hint
            if payload.language_hint is not None
            else detect_utterance_language(payload.content, fallback=base_locale)
        )
        auth_state = "authenticated" if citizen is not None else "anonymous"
        actor_key = str(citizen.user_id) if citizen is not None else f"anon:{session.session_id}"
        self._rate_limiter.check_and_record(actor_key)

        attachment_batch = None
        if raw_attachments:
            attachment_batch = await self._attachment_agent.analyze_uploads(
                uploads=raw_attachments,
                citizen_note=payload.content,
                preferred_language=locale,
                trace_id=trace_id,
            )

        user_msg_record = SupportMessageRecord(
            message_id=uuid.uuid4(),
            session_id=session.session_id,
            turn_index=len(session.messages),
            role="citizen",
            content=payload.content,
            language=locale,
            attachments=list(attachment_batch.attachments) if attachment_batch else [],
            created_at=now,
        )

        return await self._turn_graph.run_turn(
            session=session,
            citizen=citizen,
            payload=payload,
            locale=locale,
            auth_state=auth_state,
            trace_id=trace_id,
            now=now,
            user_msg_record=user_msg_record,
            attachment_batch=attachment_batch,
        )

    def _compose_reply(
        self,
        llm_response: SupportLLMResponse,
        tool_summaries: list[ToolExecutionSummary],
        tool_outputs: list[dict[str, Any]],
        locale: SupportedLocale,
    ) -> str:
        if llm_response.clarification_needed and llm_response.clarifying_question:
            return llm_response.clarifying_question

        for summary in tool_summaries:
            if summary.status == "denied" and summary.error_code == SupportErrorCode.AUTH_REQUIRED:
                return build_safe_error_envelope(
                    SupportErrorCode.AUTH_REQUIRED,
                    trace_id="tool_auth",
                    locale=locale,
                ).user_message
            if summary.status == "unavailable":
                return build_safe_error_envelope(
                    SupportErrorCode.TOOL_UNAVAILABLE,
                    trace_id="tool_unavail",
                    locale=locale,
                ).user_message

        for output in tool_outputs:
            if "grievances" in output and "total_matching" in output:
                return format_personal_grievance_card(output, locale=locale)

        if tool_outputs and "steps" in tool_outputs[0]:
            steps = tool_outputs[0]["steps"]
            if isinstance(steps, list) and steps:
                return f"{llm_response.reply}\n" + "\n".join(f"- {s}" for s in steps)

        return llm_response.reply
