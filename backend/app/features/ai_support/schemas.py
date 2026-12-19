"""Strict Pydantic v2 schemas for LokSuno Citizen Support AI (A00/A01)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SupportedLocale = Literal["en", "hi", "mr"]
ConfidenceBand = Literal["high", "medium", "low"]
SessionOwnerType = Literal["citizen", "anonymous"]
SessionStatus = Literal["ACTIVE", "WAITING_HUMAN", "IDLE_EXPIRED", "CLOSED"]
MessageRole = Literal["citizen", "assistant", "system_notice", "human_agent"]


class StrictSupportModel(BaseModel):
    """Base schema forbidding extra/unexpected model- or client-injected fields."""

    model_config = ConfigDict(extra="forbid")


class PageContext(StrictSupportModel):
    """Safe allowlisted page metadata sent from the frontend widget."""

    route: str = Field(default="/", min_length=1, max_length=120)
    page_title: str = Field(default="LokSuno", min_length=1, max_length=120)
    help_topic: str | None = Field(default=None, max_length=64)


class CitationItem(StrictSupportModel):
    """Provenance citation attached to grounded support answers."""

    document_id: str = Field(..., min_length=1, max_length=100)
    title: str = Field(..., min_length=1, max_length=200)
    citation_label: str = Field(..., min_length=1, max_length=200)
    source_origin: Literal["loksuno_application", "external_government_procedure"]
    source_url_or_route: str = Field(..., min_length=1, max_length=200)


class SuggestedAction(StrictSupportModel):
    """Server-resolved navigation action from APPROVED_NAVIGATION_REGISTRY."""

    topic_id: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=120)
    route: str = Field(..., min_length=1, max_length=120)


class SupportErrorEnvelope(StrictSupportModel):
    """Standard A00 error envelope safe for citizen display."""

    error_code: str
    http_status: int
    retryable: bool
    user_message: str
    fallback_actions: list[SuggestedAction] = Field(default_factory=list)
    trace_id: str


class ToolExecutionSummary(StrictSupportModel):
    """Safe audit summary of a single tool invocation."""

    tool_name: str
    status: Literal[
        "succeeded", "unavailable", "validation_failed", "denied", "timed_out", "failed"
    ]
    error_code: str | None = None
    duration_ms: int = Field(default=0, ge=0)


class CreateSupportSessionRequest(StrictSupportModel):
    """Payload to start a new citizen or anonymous support session."""

    preferred_language: SupportedLocale = "en"
    voice_mode: bool = False
    page_context: PageContext | None = None


GuidanceStatus = Literal[
    "IDLE",
    "OBSERVING",
    "PLANNING",
    "GUIDING",
    "WAITING_FOR_USER",
    "VERIFYING",
    "REPLANNING",
    "PAUSED",
    "COMPLETED",
    "BLOCKED",
    "CANCELLED",
]


class DynamicGuideAction(StrictSupportModel):
    """Typed, validated dynamic UI guidance action (never arbitrary CSS/JS)."""

    action: Literal[
        "highlight_element",
        "scroll_to_element",
        "navigate",
        "wait_for_user",
        "clarify",
        "clear_highlight",
        "stop",
        "complete",
    ]
    target_id: str | None = Field(default=None, max_length=100)
    route: str | None = Field(default=None, max_length=160)
    explanation: str = Field(..., min_length=1, max_length=600)
    expected_outcome: str | None = Field(default=None, max_length=240)
    language: SupportedLocale = "en"
    candidate_targets: list[str] = Field(default_factory=list, max_length=6)


class GuidanceSessionState(StrictSupportModel):
    """Stateful multi-turn guidance session persisted on ConversationState."""

    status: GuidanceStatus = "IDLE"
    goal: str | None = Field(default=None, max_length=300)
    current_route: str = Field(default="/", max_length=160)
    page_state_revision: int = Field(default=0, ge=0)
    highlighted_target: str | None = Field(default=None, max_length=100)
    recommended_action: str | None = Field(default=None, max_length=240)
    expected_outcome: str | None = Field(default=None, max_length=240)
    observed_actions: list[str] = Field(default_factory=list, max_length=20)
    completed_milestones: list[str] = Field(default_factory=list, max_length=20)
    retry_count: int = Field(default=0, ge=0, le=12)


class GrievanceDraftProgressState(StrictSupportModel):
    """Multi-turn drafting progress tracked cleanly on ConversationState."""

    active: bool = False
    stage: Literal["idle", "gathering_info", "ready_to_prefill"] = "idle"
    qa_rounds: int = Field(default=0, ge=0, le=20)
    category_id: str = Field(default="", max_length=64)
    category_name: str = Field(default="", max_length=120)
    subcategory: str = Field(default="", max_length=160)
    department_name: str = Field(default="", max_length=160)
    jurisdiction_id: str = Field(default="", max_length=64)
    taluka_name: str = Field(default="", max_length=120)
    locality: str = Field(default="", max_length=200)
    incident_date: str | None = Field(default=None, max_length=16)
    incident_duration: str | None = Field(default=None, max_length=32)
    reference_number: str = Field(default="", max_length=100)
    desired_outcome: str = Field(default="", max_length=500)
    missing_fields: list[str] = Field(default_factory=list, max_length=12)
    known_facts: dict[str, str] = Field(default_factory=dict)


class ClientSupportContext(StrictSupportModel):
    """Optional non-secret device/saved context passed by the companion UI."""

    saved_jurisdiction_id: str | None = Field(default=None, max_length=64)
    saved_taluka_name: str | None = Field(default=None, max_length=120)
    saved_locality: str | None = Field(default=None, max_length=200)
    gps_available: bool | None = None
    gps_latitude: float | None = None
    gps_longitude: float | None = None
    gps_address: str | None = Field(default=None, max_length=300)
    has_staged_evidence: bool = False


class SessionAttachmentSummary(StrictSupportModel):
    """Safe server-side summary of an uploaded citizen attachment (image or PDF)."""

    attachment_id: str = Field(..., min_length=1, max_length=64)
    filename: str = Field(..., min_length=1, max_length=180)
    mime_type: str = Field(..., min_length=1, max_length=64)
    size_bytes: int = Field(default=0, ge=0)
    file_kind: Literal["image", "pdf"]
    analysis_status: Literal["analyzed", "partial", "failed", "rejected"]
    attachment_purpose: Literal["receipt_status", "complaint_evidence", "document", "unknown"] = (
        "unknown"
    )
    attachable_to_form: bool = True
    extracted_tracking_refs: list[str] = Field(default_factory=list, max_length=10)
    summary_text: str = Field(default="", max_length=1200)
    extracted_text_excerpt: str = Field(default="", max_length=2000)
    suspected_category: str | None = Field(default=None, max_length=120)
    suspected_severity: str | None = Field(default=None, max_length=40)
    error_reason: str | None = Field(default=None, max_length=300)


class ConversationState(StrictSupportModel):
    """Bounded, non-PII structured state retained across session turns."""

    active_intent: str | None = None
    active_task: Literal["none", "grievance_drafting", "ui_guidance"] = "none"
    clarification_pending: bool = False
    clarification_attempts: int = Field(default=0, ge=0, le=5)
    preferred_language: SupportedLocale = "en"
    active_grievance_ref: str | None = Field(default=None, max_length=32)
    guidance_state: GuidanceSessionState = Field(default_factory=GuidanceSessionState)
    draft_state: GrievanceDraftProgressState = Field(default_factory=GrievanceDraftProgressState)
    session_attachments: list[SessionAttachmentSummary] = Field(default_factory=list, max_length=10)


class SupportSessionResponse(StrictSupportModel):
    """Public session descriptor returned on creation or resume."""

    session_id: uuid.UUID
    owner_type: SessionOwnerType
    status: SessionStatus
    preferred_language: SupportedLocale
    expires_at: datetime
    anonymous_session_token: str | None = None
    conversation_state: ConversationState | None = None
    messages: list[SupportMessageRecord] = Field(default_factory=list)


class ObservedElementRect(StrictSupportModel):
    x: int = 0
    y: int = 0
    width: int = 0
    height: int = 0


class ObservedElementPayload(StrictSupportModel):
    """Privacy-safe semantic & geometric summary of a visible UI element."""

    element_id: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=100)
    element_type: str = Field(..., min_length=1, max_length=32)
    enabled: bool = True
    visible: bool = True
    position_region: str = Field(default="center", max_length=32)
    rect: ObservedElementRect = Field(default_factory=ObservedElementRect)
    tone_hint: str = Field(default="neutral", max_length=16)
    validation_state: Literal["empty", "valid", "invalid", "none"] = "none"
    nearby_heading: str = Field(default="", max_length=100)
    purpose: str = Field(default="", max_length=240)
    expected_outcome: str = Field(default="", max_length=240)


class SafeViewportPayload(StrictSupportModel):
    width: int = Field(default=1280, ge=200, le=6000)
    height: int = Field(default=800, ge=200, le=6000)
    is_mobile: bool = False


class SafePageObservationPayload(StrictSupportModel):
    """Privacy-safe live page state captured by the browser observer."""

    revision: int = Field(default=1, ge=0)
    route: str = Field(default="/", min_length=1, max_length=160)
    page_title: str = Field(default="LokSuno", min_length=1, max_length=120)
    viewport: SafeViewportPayload = Field(default_factory=SafeViewportPayload)
    open_dialogs: list[str] = Field(default_factory=list, max_length=10)
    open_menus: list[str] = Field(default_factory=list, max_length=10)
    workflow_stage: str = Field(default="citizen_dashboard", max_length=64)
    validation_messages: list[str] = Field(default_factory=list, max_length=10)
    elements: list[ObservedElementPayload] = Field(default_factory=list, max_length=60)


class SendSupportMessageRequest(StrictSupportModel):
    """Citizen message payload (bounded at 4,000 characters)."""

    content: str = Field(..., min_length=1, max_length=4000)
    language_hint: SupportedLocale | None = None
    page_context: PageContext | None = None
    page_observation: SafePageObservationPayload | None = None
    client_context: ClientSupportContext | None = None

    @field_validator("content")
    @classmethod
    def _reject_blank_content(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Message content cannot be blank.")
        return stripped


class SupportMessageRecord(StrictSupportModel):
    """Stored bounded message turn."""

    message_id: uuid.UUID
    session_id: uuid.UUID
    turn_index: int = Field(..., ge=0)
    role: MessageRole
    content: str
    language: SupportedLocale
    intent: str | None = None
    citations: list[CitationItem] = Field(default_factory=list)
    tool_calls_summary: list[ToolExecutionSummary] = Field(default_factory=list)
    attachments: list[SessionAttachmentSummary] = Field(default_factory=list, max_length=10)
    created_at: datetime


class GuideInstruction(StrictSupportModel):
    """Typed, validated A08 interactive tour instruction (no arbitrary JS/CSS)."""

    action: Literal["start_tour"] = "start_tour"
    tour_id: str = Field(..., min_length=1, max_length=64)
    language: SupportedLocale = "en"


class PrefilledGrievanceDraft(StrictSupportModel):
    """Agentic prefilled grievance draft ready for citizen review and single-click submit."""

    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1, max_length=5000)
    category_hint: str = Field(default="", max_length=80)
    category_id: str = Field(default="", max_length=64)
    category_name: str = Field(default="", max_length=120)
    subcategory: str = Field(default="", max_length=160)
    department_name: str = Field(default="", max_length=160)
    jurisdiction_id: str = Field(default="", max_length=64)
    taluka_name: str = Field(default="", max_length=120)
    taluka_hint: str = Field(default="", max_length=80)
    locality: str = Field(default="", max_length=200)
    incident_date: str | None = Field(default=None, max_length=16)
    incident_duration: str | None = Field(default=None, max_length=32)
    reference_number: str = Field(default="", max_length=100)
    desired_outcome: str = Field(default="", max_length=500)
    ready_to_prefill: bool = False


class GuidanceObserveRequest(StrictSupportModel):
    page_observation: SafePageObservationPayload
    user_action_hint: str | None = Field(default=None, max_length=120)


class GuidanceObserveResponse(StrictSupportModel):
    guidance_state: GuidanceSessionState
    dynamic_guide_action: DynamicGuideAction | None = None
    replan_needed: bool = False


class GuidanceControlRequest(StrictSupportModel):
    action: Literal["pause", "resume", "cancel", "clear"]


class SupportMessageResponse(StrictSupportModel):
    """Structured response returned by POST /ai/support/sessions/{session_id}/messages."""

    message_id: uuid.UUID
    session_id: uuid.UUID
    intent: str
    confidence_band: ConfidenceBand
    clarification_needed: bool
    reply: str
    language: SupportedLocale
    citations: list[CitationItem] = Field(default_factory=list)
    suggested_actions: list[SuggestedAction] = Field(default_factory=list)
    tool_executions: list[ToolExecutionSummary] = Field(default_factory=list)
    guide_instruction: GuideInstruction | None = None
    dynamic_guide_action: DynamicGuideAction | None = None
    guidance_state: GuidanceSessionState | None = None
    grievance_draft: PrefilledGrievanceDraft | None = None
    draft_state: GrievanceDraftProgressState | None = None
    client_action: Literal[
        "none", "request_live_location", "prompt_evidence_upload", "prefill_grievance_form"
    ] = "none"
    attach_uploaded_files_to_form: bool = False
    attachments: list[SessionAttachmentSummary] = Field(default_factory=list, max_length=10)
    emergency_bypass_triggered: bool = False
    handoff_recommended: bool = False
    provider_used: str | None = None
    model_used: str | None = None
    fallback_used: bool = False
    trace_id: str
    error: SupportErrorEnvelope | None = None


class SupportFeedbackRequest(StrictSupportModel):
    """Citizen helpfulness feedback payload (A09)."""

    session_id: uuid.UUID
    message_id: uuid.UUID | None = None
    helpful: bool
    reason_code: str | None = Field(default=None, max_length=64)


class SupportFeedbackResponse(StrictSupportModel):
    """Confirmation of recorded support feedback."""

    recorded: bool
    event_id: uuid.UUID
    trace_id: str


class ConversationContextWindow(StrictSupportModel):
    """Bounded context passed to SupportLLMProvider."""

    messages: list[dict[str, str]]
    estimated_tokens: int
    truncated_turns: int
    state: ConversationState


class SupportSessionRecord(StrictSupportModel):
    """Internal server representation of a support session."""

    session_id: uuid.UUID
    owner_user_id: uuid.UUID | None = None
    anon_token_hash: str | None = None
    owner_type: SessionOwnerType
    status: SessionStatus = "ACTIVE"
    preferred_language: SupportedLocale = "en"
    conversation_state: ConversationState = Field(default_factory=ConversationState)
    messages: list[SupportMessageRecord] = Field(default_factory=list)
    last_activity_at: datetime
    expires_at: datetime
    created_at: datetime
    updated_at: datetime


class TelemetryEvent(StrictSupportModel):
    """A00/A09 non-PII telemetry event envelope (domain standardized to citizen_support)."""

    event_id: uuid.UUID
    domain: Literal["citizen_support"] = "citizen_support"
    event_type: str
    timestamp: datetime
    outcome: Literal["success", "unresolved", "failed", "cancelled", "blocked"]
    trace_id: str
    safe_dimensions: dict[str, Any] = Field(default_factory=dict)
