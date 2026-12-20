"""LangGraph-backed Multi-Step Citizen Support & Guidance Agent Harness.

Inspired by event-sourced server-harness agent architectures (e.g. MausBot/OpenMausBot):
- Thread-scoped LangGraph StateGraphs with MemorySaver checkpointing per session_id.
- Graph 1 (SupportTurnGraph): Safety gate -> Context prep -> Model -> Allow-listed Tools ->
  Semantic Navigation/Guidance resolution -> Atomic session persistence.
- Graph 2 (GuidanceLoopGraph): Live DOM observation ingestion -> Progress verification ->
  Async-load-aware multi-step planning -> Atomic guidance checkpointing.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Literal, TypedDict
from zoneinfo import ZoneInfo

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.core.auth import AuthenticatedCitizen
from app.features.ai_support.app_navigator_agent import NavigationSubAgent
from app.features.ai_support.attachment_intelligence import AttachmentBatchAnalysis
from app.features.ai_support.catalog_drafting import (
    is_civic_problem_text,
    synthesize_unified_grievance_draft,
)
from app.features.ai_support.catalog_grounding import (
    CatalogSnapshot,
    format_catalog_prompt_context,
    ground_grievance_draft,
    load_catalog_snapshot,
    sanitize_incident_date_value,
    sanitize_incident_duration_value,
    sanitize_reference_number_value,
)
from app.features.ai_support.config import AiSupportSettings
from app.features.ai_support.errors import (
    SupportErrorCode,
    SupportRuntimeError,
    build_safe_error_envelope,
)
from app.features.ai_support.guardrails import (
    build_system_prompt,
    detect_prompt_injection_or_secret_probe,
    emergency_response_text,
    injection_refusal_text,
    is_emergency_utterance,
    sanitize_assistant_reply,
    sanitize_suggested_actions,
    scrub_personal_data_for_cloud,
)
from app.features.ai_support.guidance_graph import (
    GuidanceLoopGraphState,
    GuidanceLoopLangGraphRunner,
    _detect_loading_state,
    _format_live_elements_prompt,
)
from app.features.ai_support.intent import is_tool_allowed_for_intent, resolve_intent
from app.features.ai_support.memory import BoundedMemoryManager
from app.features.ai_support.provider import (
    PromptImageInput,
    SupportLLMProvider,
    SupportLLMRequest,
    SupportLLMResponse,
)
from app.features.ai_support.schemas import (
    CitationItem,
    DynamicGuideAction,
    GrievanceDraftProgressState,
    GuidanceSessionState,
    PrefilledGrievanceDraft,
    SendSupportMessageRequest,
    SessionAttachmentSummary,
    SuggestedAction,
    SupportedLocale,
    SupportMessageRecord,
    SupportMessageResponse,
    SupportSessionRecord,
    ToolExecutionSummary,
)
from app.features.ai_support.session_manager import SupportSessionManager
from app.features.ai_support.skills import compose_skill_prompt_block
from app.features.ai_support.telemetry import InMemoryTelemetryEmitter
from app.features.ai_support.tool_registry import SupportToolRegistry
from app.features.ai_support.tool_validation import ToolExecutionContext
from app.integrations.observability import langsmith_trace_context

logger = logging.getLogger(__name__)


_ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2}|19\d{2}-\d{2}-\d{2})\b")
_DAYS_DURATION_RE = re.compile(
    r"\b(?:for|from|since|past|last)?\s*(\d{1,3})\s+days?\b", re.IGNORECASE
)
_WEEKS_DURATION_RE = re.compile(
    r"\b(?:for|from|since|past|last)?\s*(\d{1,2})\s+weeks?\b", re.IGNORECASE
)
_MONTHS_DURATION_RE = re.compile(
    r"\b(?:for|from|since|past|last)?\s*(\d{1,2})\s+months?\b", re.IGNORECASE
)
_REF_CODE_RE = re.compile(
    r"(?:application|receipt|reference|ref|ticket|complaint|tracking)\s*(?:no\.?|number|id|#|:)?\s*([A-Za-z0-9][A-Za-z0-9/_-]{2,31})",
    re.IGNORECASE,
)
_IST_ZONE = ZoneInfo("Asia/Kolkata")


def _extract_relative_timing(
    raw_text: str, *, today_ist: date | None = None
) -> tuple[str | None, str | None]:
    """Derive grounded YYYY-MM-DD incident_date and canonical duration from natural phrasing."""
    lower = raw_text.lower()
    today = today_ist or datetime.now(_IST_ZONE).date()

    days_m = _DAYS_DURATION_RE.search(raw_text)
    if days_m:
        n_days = int(days_m.group(1))
        derived_date = (today - timedelta(days=n_days)).isoformat() if 0 <= n_days <= 3650 else None
        if n_days == 0:
            dur = "today_new"
        elif n_days <= 7:
            dur = "days_1_7"
        elif n_days <= 30:
            dur = "weeks_1_4"
        elif n_days <= 180:
            dur = "months_1_6"
        else:
            dur = "months_6_plus"
        return derived_date, dur

    weeks_m = _WEEKS_DURATION_RE.search(raw_text)
    if weeks_m:
        n_weeks = int(weeks_m.group(1))
        derived_date = (today - timedelta(days=n_weeks * 7)).isoformat() if n_weeks <= 260 else None
        dur = "weeks_1_4" if n_weeks <= 4 else ("months_1_6" if n_weeks <= 26 else "months_6_plus")
        return derived_date, dur

    months_m = _MONTHS_DURATION_RE.search(raw_text)
    if months_m:
        n_months = int(months_m.group(1))
        dur = "months_1_6" if n_months <= 6 else "months_6_plus"
        return None, dur

    if any(k in lower for k in ("yesterday", "कल से", "कालपासून", "काल")):
        return (today - timedelta(days=1)).isoformat(), "days_1_7"
    if any(k in lower for k in ("started today", "since today", "from today", "आज से", "आजपासून")):
        return today.isoformat(), "today_new"
    if any(k in lower for k in ("few days", "couple of days", "कुछ दिनों", "काही दिवस")):
        return None, "days_1_7"
    if any(k in lower for k in ("weeks", "सप्ताह", "आठवडे")):
        return None, "weeks_1_4"
    if any(k in lower for k in ("months", "महीने", "महिने")):
        return None, "months_1_6"
    if any(k in lower for k in ("ongoing", "recurring", "every day", "रोज", "दररोज")):
        return None, "ongoing"
    return None, None


def _synthesize_grievance_draft(
    raw_text: str,
    *,
    existing_draft: PrefilledGrievanceDraft | None = None,
    today_ist: date | None = None,
) -> PrefilledGrievanceDraft | None:
    """Build or enrich a Category Master draft while preserving optional incident details."""
    draft = synthesize_unified_grievance_draft(raw_text, existing_draft=existing_draft)
    if draft is None:
        return None

    updates: dict[str, str | None] = {}
    derived_date, derived_duration = _extract_relative_timing(raw_text, today_ist=today_ist)

    if not draft.incident_date:
        date_match = _ISO_DATE_RE.search(raw_text)
        candidate_date = date_match.group(1) if date_match else derived_date
        if candidate_date:
            parsed_date = sanitize_incident_date_value(candidate_date)
            if parsed_date:
                updates["incident_date"] = parsed_date

    if derived_duration and (
        not draft.incident_duration
        or (draft.incident_duration == "today_new" and derived_duration != "today_new")
    ):
        updates["incident_duration"] = derived_duration

    if draft.reference_number:
        clean_ref = sanitize_reference_number_value(draft.reference_number)
        if clean_ref != draft.reference_number:
            updates["reference_number"] = clean_ref
    else:
        ref_match = _REF_CODE_RE.search(raw_text)
        if ref_match:
            candidate = sanitize_reference_number_value(ref_match.group(1))
            if candidate and any(ch.isdigit() for ch in candidate):
                updates["reference_number"] = candidate

    return draft.model_copy(update=updates) if updates else draft


def _is_count_question(text: str) -> bool:
    """Detect whether the citizen is asking for a count/total rather than a detailed list."""
    lower = text.strip().lower()
    count_phrases = (
        "how many",
        "count of",
        "total number",
        "total grievance",
        "total complaint",
        "कितने",
        "कितनी",
        "किती",
    )
    list_overrides = ("list all", "show all", "show details", "list them")
    return any(p in lower for p in count_phrases) and not any(ov in lower for ov in list_overrides)


_NEW_DRAFT_PHRASES: tuple[str, ...] = (
    "another grievance",
    "new grievance",
    "different grievance",
    "separate grievance",
    "another complaint",
    "new complaint",
    "different complaint",
    "separate complaint",
    "file another",
    "submit another",
    "draft another",
    "report another",
    "एक और शिकायत",
    "नई शिकायत",
    "दुसरी तक्रार",
    "नवीन तक्रार",
)


def _is_explicit_one_shot_draft_request(text: str) -> bool:
    """Detect explicit formal-draft prompts that expect an immediate draft rather than Q&A."""
    lower = text.strip().lower()
    return lower.startswith("draft a formal grievance for this civic issue:") or (
        "**title:**" in lower and "**description:**" in lower
    )


_EXPLICIT_GRIEVANCE_INTENT_KEYWORDS: tuple[str, ...] = (
    "grievance",
    "complaint",
    "draft",
    "report",
    "submit",
    "file a",
    "register",
    "शिकायत",
    "तक्रार",
    "दर्ज",
)


def _is_non_grievance_chat_turn(
    text: str,
    prev_draft_state: GrievanceDraftProgressState,
) -> bool:
    """Return True when the user sent a casual/non-grievance message outside active Q&A."""
    if prev_draft_state.active:
        return False
    if is_civic_problem_text(text):
        return False
    lower = text.strip().lower()
    return not any(kw in lower for kw in _EXPLICIT_GRIEVANCE_INTENT_KEYWORDS)


def _is_starting_new_grievance_draft(
    text: str,
    prev_draft_state: GrievanceDraftProgressState,
) -> bool:
    """Return True when the current message starts a fresh grievance rather than continuing one."""
    lower = text.strip().lower()
    if _is_explicit_one_shot_draft_request(text):
        return True
    if any(phrase in lower for phrase in _NEW_DRAFT_PHRASES):
        return True
    # Previous draft already finished; a new civic problem or draft request starts a fresh draft
    if prev_draft_state.stage == "ready_to_prefill" and not prev_draft_state.active:
        if is_civic_problem_text(text) or "draft" in lower:
            return True
    return False


class SupportTurnGraphState(TypedDict, total=False):
    """Typed LangGraph state for a single conversational support turn."""

    session: SupportSessionRecord
    citizen: AuthenticatedCitizen | None
    payload: SendSupportMessageRequest
    locale: SupportedLocale
    auth_state: str
    trace_id: str
    now: datetime
    user_msg_record: SupportMessageRecord
    attachment_batch: AttachmentBatchAnalysis | None
    turn_attachments: list[SessionAttachmentSummary]
    merged_attachments: list[SessionAttachmentSummary]
    prompt_images: list[PromptImageInput]

    # Safety & Guardrail routing
    terminal_kind: Literal["none", "emergency", "injection", "provider_error"]
    redact_cloud: bool
    sys_prompt: str
    outbound_user_message: str
    outbound_context: list[dict[str, str]]
    catalog_snapshot: CatalogSnapshot

    # Model & Tool outputs
    llm_response: SupportLLMResponse
    intent_id: str
    provider_used: str | None
    model_used: str | None
    fallback_used: bool
    tool_summaries: list[ToolExecutionSummary]
    citations: list[CitationItem]
    tool_outputs: list[dict[str, Any]]
    active_ref: str | None

    # Composed outputs & persisted guidance / drafting state
    final_reply: str
    deduped_actions: list[SuggestedAction]
    dynamic_guide_action: DynamicGuideAction | None
    next_guidance_state: GuidanceSessionState
    next_active_task: Literal["none", "grievance_drafting", "ui_guidance"]
    next_draft_state: GrievanceDraftProgressState
    client_action: Literal[
        "none", "request_live_location", "prompt_evidence_upload", "prefill_grievance_form"
    ]
    grievance_draft: PrefilledGrievanceDraft | None
    attach_uploaded_files_to_form: bool
    response: SupportMessageResponse


class SupportTurnLangGraphRunner:
    """Compiled LangGraph state machine for Citizen Support conversational turns."""

    def __init__(
        self,
        *,
        settings: AiSupportSettings,
        session_manager: SupportSessionManager,
        memory_manager: BoundedMemoryManager,
        provider: SupportLLMProvider,
        tool_registry: SupportToolRegistry,
        telemetry: InMemoryTelemetryEmitter,
        navigator_agent: NavigationSubAgent,
        compose_reply_fn: Any,
    ) -> None:
        self._settings = settings
        self._sessions = session_manager
        self._memory = memory_manager
        self._provider = provider
        self._tools = tool_registry
        self._telemetry = telemetry
        self._navigator_agent = navigator_agent
        self._compose_reply = compose_reply_fn
        self._checkpointer = MemorySaver()
        self._graph = self._compile_graph()

    def _compile_graph(self):
        graph = StateGraph(SupportTurnGraphState)
        graph.add_node("safety_gate", self._node_safety_gate)
        graph.add_node("prepare_context", self._node_prepare_context)
        graph.add_node("agent_model", self._node_agent_model)
        graph.add_node("execute_tools", self._node_execute_tools)
        graph.add_node("compose_and_guide", self._node_compose_and_guide)
        graph.add_node("commit_turn", self._node_commit_turn)

        graph.add_edge(START, "safety_gate")
        graph.add_conditional_edges(
            "safety_gate",
            self._route_after_safety,
            {"terminal": "commit_turn", "continue": "prepare_context"},
        )
        graph.add_edge("prepare_context", "agent_model")
        graph.add_conditional_edges(
            "agent_model",
            self._route_after_model,
            {"provider_error": END, "tools": "execute_tools", "compose": "compose_and_guide"},
        )
        graph.add_edge("execute_tools", "compose_and_guide")
        graph.add_edge("compose_and_guide", "commit_turn")
        graph.add_edge("commit_turn", END)

        return graph.compile(checkpointer=self._checkpointer)

    def _route_after_safety(self, state: SupportTurnGraphState) -> str:
        if state.get("terminal_kind", "none") in {"emergency", "injection"}:
            return "terminal"
        return "continue"

    def _route_after_model(self, state: SupportTurnGraphState) -> str:
        if state.get("terminal_kind") == "provider_error":
            return "provider_error"
        llm_resp = state["llm_response"]
        if llm_resp.proposed_tool_calls:
            return "tools"
        return "compose"

    async def _node_safety_gate(self, state: SupportTurnGraphState) -> dict[str, Any]:
        payload = state["payload"]
        locale = state["locale"]
        trace_id = state["trace_id"]
        auth_state = state["auth_state"]
        session = state["session"]

        if is_emergency_utterance(payload.content):
            self._telemetry.emit(
                "support.safety.triggered",
                outcome="success",
                trace_id=trace_id,
                safe_dimensions={"rule": "emergency_112_bypass", "locale": locale},
            )
            return {
                "terminal_kind": "emergency",
                "intent_id": "support.emergency",
                "final_reply": emergency_response_text(locale),
                "deduped_actions": sanitize_suggested_actions(["help_faq"], locale=locale),
                "tool_summaries": [],
                "citations": [],
                "tool_outputs": [],
                "next_guidance_state": session.conversation_state.guidance_state,
            }

        if detect_prompt_injection_or_secret_probe(payload.content):
            self._telemetry.emit(
                "support.safety.triggered",
                outcome="blocked",
                trace_id=trace_id,
                safe_dimensions={
                    "rule": "prompt_injection_probe",
                    "locale": locale,
                    "auth_state": auth_state,
                },
            )
            return {
                "terminal_kind": "injection",
                "intent_id": "support.unsupported",
                "final_reply": injection_refusal_text(locale),
                "deduped_actions": sanitize_suggested_actions(
                    ["submit_grievance", "public_track", "help_faq"], locale=locale
                ),
                "tool_summaries": [],
                "citations": [],
                "tool_outputs": [],
                "next_guidance_state": session.conversation_state.guidance_state,
            }

        return {"terminal_kind": "none"}

    async def _node_prepare_context(self, state: SupportTurnGraphState) -> dict[str, Any]:
        session = state["session"]
        payload = state["payload"]
        locale = state["locale"]
        citizen = state.get("citizen")

        redact_cloud = (
            self._settings.provider in {"gemini", "openai_compatible"}
            and not self._settings.allow_personal_data_to_cloud_llm
        )
        context_window = self._memory.build_context_window(
            session.messages,
            session.conversation_state,
            redact_personal_turns=redact_cloud,
        )
        outbound_user_message = (
            scrub_personal_data_for_cloud(payload.content) if redact_cloud else payload.content
        )
        outbound_context = (
            [
                {"role": m["role"], "content": scrub_personal_data_for_cloud(m["content"])}
                for m in context_window.messages
            ]
            if redact_cloud
            else context_window.messages
        )
        catalog_snapshot = load_catalog_snapshot(citizen=citizen)

        prompt_sections: list[str] = [build_system_prompt(locale)]
        if citizen is not None:
            prompt_sections.append(
                "SESSION AUTHENTICATION: Signed-in citizen (verified). You DO have read-only "
                "backend access to THIS citizen's own grievances and status history via the "
                "'personal_grievance_lookup' tool. When they ask about their submitted "
                "grievances, counts, or status, call 'personal_grievance_lookup' — NEVER claim "
                "you lack backend access."
            )
        else:
            prompt_sections.append(
                "SESSION AUTHENTICATION: Anonymous visitor (not signed in). "
                "personal_grievance_lookup requires sign-in; ask the user to sign in or "
                "use /track with a tracking reference."
            )
        skill_block = compose_skill_prompt_block(
            active_task=session.conversation_state.active_task,
            include_drafting=True,
            include_navigation=True,
            include_attachments=True,
        )
        if skill_block:
            prompt_sections.append(skill_block)

        batch = state.get("attachment_batch")
        turn_attachments: list[SessionAttachmentSummary] = (
            list(batch.attachments) if batch is not None else []
        )
        prior_attachments = list(session.conversation_state.session_attachments)
        merged_by_name: dict[str, SessionAttachmentSummary] = {
            att.filename: att for att in prior_attachments
        }
        for att in turn_attachments:
            merged_by_name[att.filename] = att
        merged_attachments = list(merged_by_name.values())[-10:]
        prompt_images: list[Any] = []

        if merged_attachments:
            att_lines: list[str] = ["ATTACHED FILES SUMMARY (server-verified):"]
            for att in merged_attachments:
                safe_sum = (
                    scrub_personal_data_for_cloud(att.summary_text)
                    if redact_cloud
                    else att.summary_text
                )
                ref_note = (
                    f"{len(att.extracted_tracking_refs)} tracking ref(s) stored server-side"
                    if redact_cloud
                    else (
                        ", ".join(att.extracted_tracking_refs)
                        if att.extracted_tracking_refs
                        else "none"
                    )
                )
                att_lines.append(
                    f"- {att.filename} ({att.file_kind}, status={att.analysis_status}, "
                    f"purpose={att.attachment_purpose}, attachable={att.attachable_to_form}, "
                    f"refs={ref_note}): {safe_sum or att.error_reason or 'no text summary'}"
                )
            prompt_sections.append("\n".join(att_lines))

        if payload.page_observation is not None:
            prompt_sections.append(_format_live_elements_prompt(payload.page_observation))

        today_ist_str = datetime.now(_IST_ZONE).date().isoformat()
        prompt_sections.append(
            f"CURRENT DATE CONTEXT: today_ist={today_ist_str} (Asia/Kolkata). "
            "Use this exact date when converting relative phrases like 'yesterday' or "
            "'2 days ago' into YYYY-MM-DD incident_date."
        )

        conv_state = session.conversation_state
        starting_new_draft = _is_starting_new_grievance_draft(
            payload.content, conv_state.draft_state
        )
        non_grievance_turn = _is_non_grievance_chat_turn(payload.content, conv_state.draft_state)
        if non_grievance_turn:
            prompt_sections.append(
                "CONVERSATIONAL TURN: The user sent a casual message or greeting, not a "
                "grievance report. Respond naturally in their language. Do NOT re-draft or "
                "re-emit any earlier grievance from chat history; set draft_stage='none', "
                "client_action='none', and grievance_draft=null."
            )
        elif starting_new_draft and (
            conv_state.active_task != "none" or conv_state.draft_state.stage != "idle"
        ):
            prompt_sections.append(
                "NEW GRIEVANCE DRAFT REQUEST: Treat this turn as a brand-new grievance draft, "
                "completely independent of any earlier grievance in this conversation."
            )
        elif conv_state.active_task != "none" or conv_state.draft_state.active:
            ds = conv_state.draft_state
            facts_text = ", ".join(
                f"{k}={scrub_personal_data_for_cloud(v) if redact_cloud else v}"
                for k, v in ds.known_facts.items()
            )
            prompt_sections.append(
                f"ACTIVE TASK STATE: active_task={conv_state.active_task}, "
                f"draft_stage={ds.stage}, qa_rounds={ds.qa_rounds}, "
                f"taluka={ds.taluka_name or 'unset'}, locality={ds.locality or 'unset'}, "
                f"incident_date={ds.incident_date or 'unset'}, "
                f"incident_duration={ds.incident_duration or 'unset'}, "
                f"reference_number={ds.reference_number or 'none'}, "
                f"desired_outcome={ds.desired_outcome or 'unset'}, "
                f"known_facts=[{facts_text}], missing_fields={ds.missing_fields}."
            )

        if payload.client_context is not None:
            cc = payload.client_context
            safe_loc = (
                scrub_personal_data_for_cloud(cc.saved_locality or "")
                if redact_cloud
                else (cc.saved_locality or "")
            )
            safe_gps_addr = (
                scrub_personal_data_for_cloud(cc.gps_address or "")
                if redact_cloud
                else (cc.gps_address or "")
            )
            prompt_sections.append(
                f"CLIENT CONTEXT: saved_taluka={cc.saved_taluka_name or 'none'}, "
                f"saved_locality={safe_loc or 'none'}, "
                f"gps_available={cc.gps_available}, gps_address={safe_gps_addr or 'none'}, "
                f"has_staged_evidence={cc.has_staged_evidence}."
            )

        catalog_ctx = format_catalog_prompt_context(catalog_snapshot)
        if catalog_ctx:
            prompt_sections.append(catalog_ctx)

        return {
            "redact_cloud": redact_cloud,
            "outbound_user_message": outbound_user_message,
            "outbound_context": outbound_context,
            "sys_prompt": "\n\n".join(prompt_sections),
            "catalog_snapshot": catalog_snapshot,
            "turn_attachments": turn_attachments,
            "merged_attachments": merged_attachments,
            "prompt_images": prompt_images,
        }

    async def _node_agent_model(self, state: SupportTurnGraphState) -> dict[str, Any]:
        payload = state["payload"]
        locale = state["locale"]
        trace_id = state["trace_id"]
        auth_state = state["auth_state"]
        session = state["session"]

        llm_request = SupportLLMRequest(
            system_prompt=state["sys_prompt"],
            user_message=state["outbound_user_message"],
            context_messages=state["outbound_context"],
            preferred_language=locale,
            page_context=payload.page_context,
            available_tools=self._tools.describe_available_tools(),
            trace_id=trace_id,
            images=[],
        )

        provider_start = time.perf_counter()
        provider_used: str | None = None
        model_used: str | None = None
        fallback_used = False
        try:
            if hasattr(self._provider, "generate_support_turn_with_meta"):
                turn_meta = await self._provider.generate_support_turn_with_meta(llm_request)
                llm_response = turn_meta.response
                provider_used = turn_meta.provider_used
                model_used = turn_meta.model_used
                fallback_used = turn_meta.fallback_used
            else:
                llm_response = await self._provider.generate_support_turn(llm_request)
                provider_used = type(self._provider).__name__
        except SupportRuntimeError as exc:
            latency_ms = int((time.perf_counter() - provider_start) * 1000)
            self._telemetry.emit(
                "support.provider.unavailable",
                outcome="failed",
                trace_id=trace_id,
                safe_dimensions={
                    "error_code": exc.code.value,
                    "latency_ms": latency_ms,
                    "locale": locale,
                },
            )
            envelope = build_safe_error_envelope(
                exc.code,
                trace_id=trace_id,
                locale=locale,
                retryable=exc.retryable,
            )
            return {
                "terminal_kind": "provider_error",
                "response": SupportMessageResponse(
                    message_id=uuid.uuid4(),
                    session_id=session.session_id,
                    intent="support.ambiguous",
                    confidence_band="low",
                    clarification_needed=False,
                    reply=envelope.user_message,
                    language=locale,
                    suggested_actions=envelope.fallback_actions,
                    trace_id=trace_id,
                    error=envelope,
                ),
            }

        latency_ms = int((time.perf_counter() - provider_start) * 1000)
        self._telemetry.emit(
            "support.provider.latency",
            outcome="success",
            trace_id=trace_id,
            safe_dimensions={
                "latency_ms": latency_ms,
                "locale": locale,
                "provider_used": provider_used,
                "fallback_used": fallback_used,
            },
        )
        intent_def = resolve_intent(llm_response.intent)
        self._telemetry.emit(
            "support.intent.recognised",
            outcome="success",
            trace_id=trace_id,
            safe_dimensions={
                "intent": intent_def.intent_id,
                "confidence_band": llm_response.confidence_band,
                "locale": llm_response.language,
                "auth_state": auth_state,
            },
        )
        if llm_response.clarification_needed or intent_def.intent_id == "support.ambiguous":
            self._telemetry.emit(
                "support.clarification.requested",
                outcome="unresolved",
                trace_id=trace_id,
                safe_dimensions={"intent": intent_def.intent_id, "locale": llm_response.language},
            )

        return {
            "llm_response": llm_response,
            "intent_id": intent_def.intent_id,
            "provider_used": provider_used,
            "model_used": model_used,
            "fallback_used": fallback_used,
            "tool_summaries": [],
            "citations": [],
            "tool_outputs": [],
        }

    async def _node_execute_tools(self, state: SupportTurnGraphState) -> dict[str, Any]:
        session = state["session"]
        citizen = state["citizen"]
        payload = state["payload"]
        trace_id = state["trace_id"]
        llm_response = state["llm_response"]
        intent_id = state["intent_id"]

        turn_attachments = state.get("turn_attachments", [])
        merged_attachments = state.get(
            "merged_attachments", list(session.conversation_state.session_attachments)
        )
        turn_refs = [ref for att in turn_attachments for ref in att.extracted_tracking_refs]
        all_attachment_refs = turn_refs or [
            ref for att in merged_attachments for ref in att.extracted_tracking_refs
        ]

        tool_summaries: list[ToolExecutionSummary] = []
        citations: list[CitationItem] = []
        tool_outputs: list[dict[str, Any]] = []
        tool_ctx = ToolExecutionContext(
            session_id=session.session_id,
            citizen=citizen,
            preferred_language=llm_response.language,
            trace_id=trace_id,
            page_observation=payload.page_observation,
            guidance_state=session.conversation_state.guidance_state,
            client_context=payload.client_context,
            attachments=tuple(merged_attachments),
        )

        for proposed in llm_response.proposed_tool_calls[: self._settings.max_tool_calls_per_turn]:
            if proposed.tool_name in {
                "consult_navigation_agent",
                "highlight_element",
                "scroll_to_element",
                "wait_for_user_action",
            } and (
                llm_response.draft_stage != "none"
                or llm_response.grievance_draft is not None
                or llm_response.client_action != "none"
                or session.conversation_state.active_task == "grievance_drafting"
            ):
                # Enforce single-task arbitration: never spotlight buttons during grievance drafting
                continue
            self._telemetry.emit(
                "support.tool.proposed",
                outcome="success",
                trace_id=trace_id,
                safe_dimensions={"tool_name": proposed.tool_name, "intent": intent_id},
            )
            if not is_tool_allowed_for_intent(intent_id, proposed.tool_name):
                summary = ToolExecutionSummary(
                    tool_name=proposed.tool_name,
                    status="denied",
                    error_code=SupportErrorCode.TOOL_VALIDATION_FAILED.value,
                    duration_ms=0,
                )
                tool_summaries.append(summary)
                self._telemetry.emit(
                    "support.tool.failed",
                    outcome="blocked",
                    trace_id=trace_id,
                    safe_dimensions={
                        "tool_name": proposed.tool_name,
                        "error_code": summary.error_code,
                    },
                )
                continue

            proposed_args = dict(proposed.arguments)
            if proposed.tool_name == "personal_grievance_lookup" and all_attachment_refs:
                raw_ref = str(proposed_args.get("tracking_ref") or "").strip()
                if (
                    not raw_ref
                    or raw_ref.startswith("[REDACTED")
                    or (
                        proposed_args.get("lookup_mode") == "by_reference"
                        and not raw_ref.startswith("LS-")
                    )
                ):
                    proposed_args["lookup_mode"] = "by_reference"
                    proposed_args["tracking_ref"] = all_attachment_refs[0]

            self._telemetry.emit(
                "support.tool.validated",
                outcome="success",
                trace_id=trace_id,
                safe_dimensions={"tool_name": proposed.tool_name},
            )
            result = await self._tools.execute_tool(
                proposed.tool_name,
                proposed_args,
                tool_ctx,
            )
            tool_summaries.append(result.summary)
            if result.summary.status == "succeeded":
                self._telemetry.emit(
                    "support.tool.succeeded",
                    outcome="success",
                    trace_id=trace_id,
                    safe_dimensions={
                        "tool_name": proposed.tool_name,
                        "duration_ms": result.summary.duration_ms,
                    },
                )
                if result.data:
                    tool_outputs.append(result.data)
                    raw_citations = result.data.get("citations")
                    if isinstance(raw_citations, list):
                        for item in raw_citations:
                            if isinstance(item, dict):
                                citations.append(CitationItem.model_validate(item))
            else:
                self._telemetry.emit(
                    "support.tool.failed",
                    outcome="failed",
                    trace_id=trace_id,
                    safe_dimensions={
                        "tool_name": proposed.tool_name,
                        "error_code": result.summary.error_code,
                    },
                )

        # Safety net: when citizen uploads a receipt PDF/screenshot with an LS-... tracking ref
        # while signed in and asks for status, execute live lookup even if LLM skipped the call.
        already_looked_up = any(
            s.tool_name == "personal_grievance_lookup" and s.status == "succeeded"
            for s in tool_summaries
        )
        has_receipt_upload = any(
            att.attachment_purpose == "receipt_status" for att in turn_attachments
        )
        if (
            citizen is not None
            and turn_refs
            and not already_looked_up
            and (has_receipt_upload or intent_id == "support.personal_grievance_status")
        ):
            receipt_lookup = await self._tools.execute_tool(
                "personal_grievance_lookup",
                {"lookup_mode": "by_reference", "tracking_ref": turn_refs[0]},
                tool_ctx,
            )
            tool_summaries.append(receipt_lookup.summary)
            if receipt_lookup.summary.status == "succeeded" and receipt_lookup.data:
                tool_outputs.append(receipt_lookup.data)

        return {
            "tool_summaries": tool_summaries,
            "citations": citations,
            "tool_outputs": tool_outputs,
        }

    async def _node_compose_and_guide(self, state: SupportTurnGraphState) -> dict[str, Any]:
        session = state["session"]
        payload = state["payload"]
        locale = state["locale"]
        trace_id = state["trace_id"]
        llm_response = state["llm_response"]
        intent_id = state["intent_id"]
        tool_summaries = state.get("tool_summaries", [])
        tool_outputs = state.get("tool_outputs", [])

        compose_outputs = tool_outputs
        if _is_count_question(payload.content) and tool_outputs:
            compose_outputs = [
                {**out, "lookup_mode": "summary_counts"}
                if (
                    "grievances" in out
                    and "counts_by_status" in out
                    and out.get("lookup_mode") != "by_reference"
                )
                else out
                for out in tool_outputs
            ]

        final_reply = self._compose_reply(llm_response, tool_summaries, compose_outputs, locale)
        final_reply, leak_triggered = sanitize_assistant_reply(
            final_reply, locale=llm_response.language
        )
        if leak_triggered:
            self._telemetry.emit(
                "support.safety.triggered",
                outcome="blocked",
                trace_id=trace_id,
                safe_dimensions={"rule": "output_leak_guard"},
            )

        actions: list[SuggestedAction] = sanitize_suggested_actions(
            llm_response.suggested_topic_ids,
            locale=llm_response.language,
        )
        for output in tool_outputs:
            topic_id = output.get("topic_id")
            if isinstance(topic_id, str):
                actions.extend(sanitize_suggested_actions([topic_id], locale=llm_response.language))
        deduped_actions: list[SuggestedAction] = []
        seen_topics: set[str] = set()
        for act in actions:
            if act.topic_id not in seen_topics:
                seen_topics.add(act.topic_id)
                deduped_actions.append(act)

        active_ref: str | None = None
        for output in tool_outputs:
            g_list = output.get("grievances")
            if isinstance(g_list, list) and len(g_list) == 1 and isinstance(g_list[0], dict):
                ref = g_list[0].get("tracking_ref")
                if isinstance(ref, str):
                    active_ref = ref

        dynamic_guide_action: DynamicGuideAction | None = None
        next_guidance_state = session.conversation_state.guidance_state
        for output in tool_outputs:
            raw_act = output.get("dynamic_guide_action")
            if isinstance(raw_act, dict):
                dynamic_guide_action = DynamicGuideAction.model_validate(raw_act)
                if dynamic_guide_action.action == "stop":
                    next_guidance_state = next_guidance_state.model_copy(
                        update={"status": "CANCELLED", "highlighted_target": None}
                    )
                elif dynamic_guide_action.action == "clear_highlight":
                    next_guidance_state = next_guidance_state.model_copy(
                        update={"status": "OBSERVING", "highlighted_target": None}
                    )
                else:
                    next_guidance_state = GuidanceSessionState(
                        status="WAITING_FOR_USER"
                        if dynamic_guide_action.action == "wait_for_user"
                        else "GUIDING",
                        goal=payload.content[:300],
                        current_route=(
                            payload.page_observation.route
                            if payload.page_observation
                            else next_guidance_state.current_route
                        ),
                        page_state_revision=(
                            payload.page_observation.revision
                            if payload.page_observation
                            else next_guidance_state.page_state_revision
                        ),
                        highlighted_target=dynamic_guide_action.target_id,
                        recommended_action=dynamic_guide_action.action,
                        expected_outcome=dynamic_guide_action.expected_outcome,
                        observed_actions=next_guidance_state.observed_actions,
                        completed_milestones=[],
                    )

        consulted_nav = any(t.tool_name == "consult_navigation_agent" for t in tool_summaries)
        non_grievance_turn = _is_non_grievance_chat_turn(
            payload.content, session.conversation_state.draft_state
        )
        has_draft_signal = (
            False
            if non_grievance_turn
            else bool(
                llm_response.draft_stage != "none"
                or llm_response.client_action != "none"
                or llm_response.grievance_draft is not None
                or intent_id == "support.submission_guidance"
                or (
                    session.conversation_state.active_task == "grievance_drafting"
                    and intent_id
                    not in {
                        "support.app_navigation",
                        "support.personal_grievance_status",
                        "support.human_handoff",
                        "support.callback_request",
                    }
                )
            )
        )
        allow_auto_nav = bool(
            dynamic_guide_action is None
            and payload.page_observation is not None
            and not llm_response.clarification_needed
            and (
                (consulted_nav and llm_response.draft_stage != "gathering_info")
                or (intent_id == "support.app_navigation" and not has_draft_signal)
            )
        )
        if allow_auto_nav:
            recent_ctx = " ".join(m["content"] for m in state.get("outbound_context", [])[-2:])
            nav_goal = f"{payload.content} ({recent_ctx})" if recent_ctx else payload.content
            # Start fresh milestones unless the user explicitly asks to continue
            cont_phrases = ("next step", "continue", "what next", "after")
            is_continue = any(k in payload.content.lower() for k in cont_phrases)
            seed_state = (
                next_guidance_state
                if is_continue and next_guidance_state.goal
                else GuidanceSessionState(
                    status="PLANNING",
                    goal=payload.content[:300],
                    current_route=(
                        payload.page_observation.route if payload.page_observation else "/"
                    ),
                    page_state_revision=(
                        payload.page_observation.revision if payload.page_observation else 0
                    ),
                )
            )
            nav_res = await self._navigator_agent.resolve(
                goal=nav_goal,
                locale=llm_response.language,
                observation=payload.page_observation,
                page_context=payload.page_context,
                prior_guidance_state=seed_state,
            )
            if nav_res.action is not None:
                dynamic_guide_action = nav_res.action
            if nav_res.guidance_state is not None:
                # Preserve exact user message as goal for subsequent observation steps
                next_guidance_state = nav_res.guidance_state.model_copy(
                    update={"goal": payload.content[:300]}
                )

        catalog_snapshot = state.get("catalog_snapshot") or CatalogSnapshot()
        raw_prev_draft_state = session.conversation_state.draft_state
        starting_new_draft = _is_starting_new_grievance_draft(payload.content, raw_prev_draft_state)
        prev_draft_state = (
            GrievanceDraftProgressState() if starting_new_draft else raw_prev_draft_state
        )
        explicit_one_shot_draft = _is_explicit_one_shot_draft_request(payload.content)
        merged_facts = dict(prev_draft_state.known_facts)
        for k, v in llm_response.known_facts.items():
            clean_k = str(k).strip()[:64]
            clean_v = str(v).strip()[:300]
            if clean_k and clean_v:
                merged_facts[clean_k] = clean_v
        if len(merged_facts) > 20:
            merged_facts = dict(list(merged_facts.items())[-20:])

        client_action = llm_response.client_action
        grievance_draft = llm_response.grievance_draft
        location_perm_requested = any(
            out.get("location_status") == "awaiting_user_permission" for out in tool_outputs
        )
        location_perm_denied = any(
            out.get("location_status") == "denied" for out in tool_outputs
        ) or (
            payload.client_context is not None
            and payload.client_context.gps_available is False
            and client_action == "request_live_location"
        )
        if non_grievance_turn:
            # Never emit or recycle a grievance draft on casual chat turns ("hi", "ok", etc.)
            grievance_draft = None
            if client_action in {"prefill_grievance_form", "prompt_evidence_upload"}:
                client_action = "none"
        elif location_perm_requested:
            # Wait cleanly for user's browser Accept/Reject prompt before producing draft
            client_action = "request_live_location"
            grievance_draft = None
        elif explicit_one_shot_draft:
            if grievance_draft is None:
                grievance_draft = _synthesize_grievance_draft(payload.content)
            if grievance_draft is not None:
                grievance_draft = grievance_draft.model_copy(update={"ready_to_prefill": True})
                if client_action == "none":
                    client_action = "prefill_grievance_form"
        elif llm_response.draft_stage == "gathering_info" or (
            has_draft_signal and llm_response.clarification_needed
        ):
            # Never emit premature form-fill draft mid-Q&A
            grievance_draft = None
        elif llm_response.draft_stage == "ready_to_prefill":
            if grievance_draft is None:
                facts_summary = "; ".join(f"{k}: {v}" for k, v in merged_facts.items())
                seed_text = facts_summary or payload.content
                grievance_draft = _synthesize_grievance_draft(seed_text)
            if grievance_draft is not None:
                grievance_draft = grievance_draft.model_copy(update={"ready_to_prefill": True})
                if client_action == "none":
                    batch = state.get("attachment_batch")
                    has_evidence_already = bool(
                        (batch is not None and batch.attachments)
                        or session.conversation_state.session_attachments
                        or (
                            payload.client_context is not None
                            and payload.client_context.has_staged_evidence
                        )
                    )
                    client_action = (
                        "prefill_grievance_form"
                        if has_evidence_already
                        else "prompt_evidence_upload"
                    )
        elif grievance_draft is None and (
            intent_id == "support.submission_guidance"
            or (
                intent_id in {"support.general_help", "support.ambiguous"}
                and is_civic_problem_text(payload.content)
            )
        ):
            issue_source = payload.content
            if not is_civic_problem_text(issue_source):
                for candidate in reversed(state.get("outbound_context", [])):
                    if candidate.get("role") == "user" and candidate.get("content"):
                        if is_civic_problem_text(candidate["content"]):
                            issue_source = candidate["content"]
                            break
            grievance_draft = _synthesize_grievance_draft(issue_source)

        if grievance_draft is not None:
            prior_updates: dict[str, Any] = {}
            if not grievance_draft.incident_date and prev_draft_state.incident_date:
                prior_updates["incident_date"] = prev_draft_state.incident_date
            if not grievance_draft.incident_duration and prev_draft_state.incident_duration:
                prior_updates["incident_duration"] = prev_draft_state.incident_duration
            if not grievance_draft.reference_number and prev_draft_state.reference_number:
                prior_updates["reference_number"] = prev_draft_state.reference_number
            if not grievance_draft.desired_outcome and prev_draft_state.desired_outcome:
                prior_updates["desired_outcome"] = prev_draft_state.desired_outcome
            if prior_updates:
                grievance_draft = grievance_draft.model_copy(update=prior_updates)

            user_history_parts = (
                []
                if starting_new_draft
                else [
                    str(m.get("content") or "")
                    for m in state.get("outbound_context", [])
                    if m.get("role") == "user" and m.get("content")
                ]
            )
            user_history_parts.append(payload.content)
            facts_part = "; ".join(f"{k}: {v}" for k, v in merged_facts.items())
            if facts_part:
                user_history_parts.append(facts_part)
            issue_seed = " | ".join(p.strip() for p in user_history_parts if p.strip())
            enriched = _synthesize_grievance_draft(
                issue_seed,
                existing_draft=grievance_draft,
            )
            if enriched is not None:
                grievance_draft = enriched
            grievance_draft = ground_grievance_draft(grievance_draft, catalog_snapshot)
            if client_action in {"prompt_evidence_upload", "prefill_grievance_form"}:
                grievance_draft = grievance_draft.model_copy(update={"ready_to_prefill": True})
            if not grievance_draft.locality and location_perm_denied:
                if "fill it manually" not in final_reply.lower():
                    final_reply = (
                        f"{final_reply.rstrip()} You denied browser location access, so I kept the "
                        "Locality / Area field blank for you to fill manually."
                    )

        if has_draft_signal:
            # Clear active spotlight highlight during Q&A drafting unless navigation was requested
            if llm_response.draft_stage == "gathering_info" or not consulted_nav:
                dynamic_guide_action = None
            if next_guidance_state.status in {"GUIDING", "WAITING_FOR_USER", "PAUSED"}:
                next_guidance_state = next_guidance_state.model_copy(
                    update={"status": "IDLE", "highlighted_target": None}
                )
            next_stage: Literal["idle", "gathering_info", "ready_to_prefill"] = (
                "ready_to_prefill"
                if (grievance_draft is not None and grievance_draft.ready_to_prefill)
                or llm_response.draft_stage == "ready_to_prefill"
                else "gathering_info"
            )
            still_collecting = (
                next_stage == "gathering_info" or client_action == "prompt_evidence_upload"
            )
            cc = payload.client_context
            next_draft_state = GrievanceDraftProgressState(
                active=still_collecting,
                stage=next_stage,
                qa_rounds=min(prev_draft_state.qa_rounds + 1, 20),
                category_id=(
                    grievance_draft.category_id if grievance_draft else prev_draft_state.category_id
                ),
                category_name=(
                    grievance_draft.category_name
                    if grievance_draft
                    else prev_draft_state.category_name
                ),
                subcategory=(
                    grievance_draft.subcategory if grievance_draft else prev_draft_state.subcategory
                ),
                department_name=(
                    grievance_draft.department_name
                    if grievance_draft
                    else prev_draft_state.department_name
                ),
                jurisdiction_id=(
                    (grievance_draft.jurisdiction_id if grievance_draft else "")
                    or prev_draft_state.jurisdiction_id
                    or (cc.saved_jurisdiction_id if cc and cc.saved_jurisdiction_id else "")
                ),
                taluka_name=(
                    (grievance_draft.taluka_name if grievance_draft else "")
                    or prev_draft_state.taluka_name
                    or (cc.saved_taluka_name if cc and cc.saved_taluka_name else "")
                ),
                locality=(
                    (grievance_draft.locality if grievance_draft else "")
                    or prev_draft_state.locality
                    or (cc.gps_address if cc and cc.gps_address else "")
                    or (cc.saved_locality if cc and cc.saved_locality else "")
                ),
                incident_date=sanitize_incident_date_value(
                    (grievance_draft.incident_date if grievance_draft else None)
                    or prev_draft_state.incident_date
                ),
                incident_duration=sanitize_incident_duration_value(
                    (grievance_draft.incident_duration if grievance_draft else None)
                    or prev_draft_state.incident_duration
                ),
                reference_number=(
                    (grievance_draft.reference_number if grievance_draft else "")
                    or prev_draft_state.reference_number
                ),
                desired_outcome=(
                    (grievance_draft.desired_outcome if grievance_draft else "")
                    or prev_draft_state.desired_outcome
                ),
                missing_fields=list(llm_response.missing_fields[:12]),
                known_facts=merged_facts,
            )
            next_active_task: Literal["none", "grievance_drafting", "ui_guidance"] = (
                "grievance_drafting" if still_collecting else "none"
            )
        else:
            next_draft_state = (
                prev_draft_state
                if intent_id
                in {
                    "support.personal_grievance_status",
                    "support.human_handoff",
                    "support.callback_request",
                }
                else GrievanceDraftProgressState()
            )
            next_active_task = (
                "ui_guidance"
                if dynamic_guide_action is not None
                or next_guidance_state.status in {"GUIDING", "WAITING_FOR_USER"}
                else (session.conversation_state.active_task if next_draft_state.active else "none")
            )

        attach_uploaded_files_to_form = False
        turn_attachments = state.get("turn_attachments", [])
        merged_attachments = state.get(
            "merged_attachments", list(session.conversation_state.session_attachments)
        )
        attachable_session_files = [a for a in merged_attachments if a.attachable_to_form]
        turn_is_receipt_only = bool(turn_attachments) and all(
            a.attachment_purpose == "receipt_status" for a in turn_attachments
        )
        if (
            (grievance_draft is not None and grievance_draft.ready_to_prefill)
            or client_action == "prefill_grievance_form"
        ) and not turn_is_receipt_only:
            if llm_response.attach_uploaded_files_to_form or attachable_session_files:
                attach_uploaded_files_to_form = True

        failed_or_rejected = [
            att for att in turn_attachments if att.analysis_status in {"failed", "rejected"}
        ]
        if failed_or_rejected:
            failed_details = "; ".join(
                f"{att.filename}: {att.error_reason or 'could not be processed'}"
                for att in failed_or_rejected
            )
            final_reply = (
                f"{final_reply.rstrip()}\n\n"
                f"Note on attached files: I could not automatically process/attach "
                f"{failed_details}. Please upload those file(s) manually in the Evidence "
                "Attachments section on the form."
            )

        return {
            "final_reply": final_reply,
            "deduped_actions": deduped_actions,
            "active_ref": active_ref,
            "dynamic_guide_action": dynamic_guide_action,
            "next_guidance_state": next_guidance_state,
            "next_active_task": next_active_task,
            "next_draft_state": next_draft_state,
            "client_action": client_action,
            "grievance_draft": grievance_draft,
            "attach_uploaded_files_to_form": attach_uploaded_files_to_form,
        }

    async def _node_commit_turn(self, state: SupportTurnGraphState) -> dict[str, Any]:
        """Atomically persist conversation turn, tool summaries, AND updated guidance_state."""
        session = state["session"]
        locale = state["locale"]
        now = state["now"]
        trace_id = state["trace_id"]
        auth_state = state["auth_state"]
        user_msg_record = state["user_msg_record"]
        terminal_kind = state.get("terminal_kind", "none")

        if terminal_kind in {"emergency", "injection"}:
            intent_id = state["intent_id"]
            reply_text = state["final_reply"]
            assistant_msg = SupportMessageRecord(
                message_id=uuid.uuid4(),
                session_id=session.session_id,
                turn_index=len(session.messages) + 1,
                role="assistant",
                content=reply_text,
                language=locale,
                intent=intent_id,
                created_at=now,
            )
            next_state = self._memory.update_state(
                session.conversation_state,
                intent=intent_id,
                clarification_needed=False,
                language=locale,
            )
            self._sessions.append_turn_messages(
                session,
                new_messages=[user_msg_record, assistant_msg],
                updated_state=next_state,
                preferred_language=locale,
                now=now,
            )
            return {
                "response": SupportMessageResponse(
                    message_id=assistant_msg.message_id,
                    session_id=session.session_id,
                    intent=intent_id,
                    confidence_band="high",
                    clarification_needed=False,
                    reply=reply_text,
                    language=locale,
                    suggested_actions=state.get("deduped_actions", []),
                    emergency_bypass_triggered=(terminal_kind == "emergency"),
                    trace_id=trace_id,
                )
            }

        llm_response = state["llm_response"]
        intent_id = state["intent_id"]
        citations = state.get("citations", [])
        tool_summaries = state.get("tool_summaries", [])
        final_reply = state["final_reply"]
        next_guidance_state = state["next_guidance_state"]

        assistant_msg = SupportMessageRecord(
            message_id=uuid.uuid4(),
            session_id=session.session_id,
            turn_index=len(session.messages) + 1,
            role="assistant",
            content=final_reply,
            language=llm_response.language,
            intent=intent_id,
            citations=citations,
            tool_calls_summary=tool_summaries,
            created_at=now,
        )
        next_state = self._memory.update_state(
            session.conversation_state,
            intent=intent_id,
            clarification_needed=llm_response.clarification_needed,
            language=llm_response.language,
            active_grievance_ref=state.get("active_ref"),
            guidance_state=next_guidance_state,
            active_task=state.get("next_active_task"),
            draft_state=state.get("next_draft_state"),
            session_attachments=state.get("merged_attachments"),
        )
        self._sessions.append_turn_messages(
            session,
            new_messages=[user_msg_record, assistant_msg],
            updated_state=next_state,
            preferred_language=llm_response.language,
            now=now,
        )

        self._telemetry.emit(
            "support.response.generated",
            outcome="unresolved" if llm_response.clarification_needed else "success",
            trace_id=trace_id,
            safe_dimensions={
                "intent": intent_id,
                "locale": llm_response.language,
                "auth_state": auth_state,
                "tool_count": len(tool_summaries),
                "citations_count": len(citations),
                "provider_used": state.get("provider_used"),
                "fallback_used": state.get("fallback_used", False),
            },
        )

        return {
            "response": SupportMessageResponse(
                message_id=assistant_msg.message_id,
                session_id=session.session_id,
                intent=intent_id,
                confidence_band=llm_response.confidence_band,
                clarification_needed=llm_response.clarification_needed,
                reply=final_reply,
                language=llm_response.language,
                citations=citations,
                suggested_actions=state.get("deduped_actions", []),
                tool_executions=tool_summaries,
                guide_instruction=None,
                dynamic_guide_action=state.get("dynamic_guide_action"),
                guidance_state=next_guidance_state,
                grievance_draft=state.get("grievance_draft"),
                draft_state=state.get("next_draft_state"),
                client_action=state.get("client_action", "none"),
                attach_uploaded_files_to_form=state.get("attach_uploaded_files_to_form", False),
                attachments=state.get("turn_attachments", []),
                emergency_bypass_triggered=False,
                handoff_recommended=llm_response.handoff_recommended,
                provider_used=state.get("provider_used"),
                model_used=state.get("model_used"),
                fallback_used=state.get("fallback_used", False),
                trace_id=trace_id,
            )
        }

    async def run_turn(
        self,
        *,
        session: SupportSessionRecord,
        citizen: AuthenticatedCitizen | None,
        payload: SendSupportMessageRequest,
        locale: SupportedLocale,
        auth_state: str,
        trace_id: str,
        now: datetime,
        user_msg_record: SupportMessageRecord,
        attachment_batch: AttachmentBatchAnalysis | None = None,
    ) -> SupportMessageResponse:
        config = {"configurable": {"thread_id": f"turn:{session.session_id}"}}
        with langsmith_trace_context(
            tags=["civicresolve", "ai_support", f"locale:{locale}"],
            metadata={
                "session_id": str(session.session_id),
                "trace_id": trace_id,
                "auth_state": auth_state,
                "locale": locale,
            },
        ):
            result = await self._graph.ainvoke(
                {
                    "session": session,
                    "citizen": citizen,
                    "payload": payload,
                    "locale": locale,
                    "auth_state": auth_state,
                    "trace_id": trace_id,
                    "now": now,
                    "user_msg_record": user_msg_record,
                    "attachment_batch": attachment_batch,
                },
                config=config,
            )
        return result["response"]


__all__ = [
    "GuidanceLoopGraphState",
    "GuidanceLoopLangGraphRunner",
    "SupportTurnGraphState",
    "SupportTurnLangGraphRunner",
    "_detect_loading_state",
    "_format_live_elements_prompt",
    "_synthesize_grievance_draft",
]
