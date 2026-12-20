"""B00: Canonical domain contracts for Developer B (Grievance Intelligence AI).

Defines DTOs, enums, permission boundaries, review rules, and shared telemetry
formats used across B01-B10 without importing Developer A's support domain.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.citizen import (
    IncidentDurationCode,
    normalize_optional_text,
    validate_incident_date,
)

HUMAN_REVIEW_CONFIDENCE_THRESHOLD = 0.70


class CaseDomainToolName(StrEnum):
    """Allow-listed tools owned by Developer B's Case Intelligence Orchestrator."""

    ANALYSE_EVIDENCE = "analyse_evidence"
    TRANSCRIBE_INTAKE_VOICE = "transcribe_intake_voice"
    PREPARE_GRIEVANCE_DRAFT = "prepare_grievance_draft"
    RECOMMEND_TRIAGE = "recommend_triage"
    DETECT_RELATED_INCIDENTS = "detect_related_incidents"
    COPILOT_SUMMARISE_CASE = "copilot_summarise_case"
    COPILOT_RETRIEVE_SOP = "copilot_retrieve_sop"
    COPILOT_DRAFT_REPLY = "copilot_draft_reply"
    EVALUATE_SLA_FOLLOWUP = "evaluate_sla_followup"
    VERIFY_RESOLUTION = "verify_resolution"


class ConfidenceBand(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class DraftFieldState(StrEnum):
    SUGGESTED = "suggested"
    ACCEPTED = "accepted"
    EDITED = "edited"
    REJECTED = "rejected"


class RelatedIncidentMatchType(StrEnum):
    SAME_CITIZEN_DUPLICATE = "same_citizen_duplicate"
    MULTI_CITIZEN_SAME_INCIDENT = "multi_citizen_same_incident"
    SIMILAR_DIFFERENT_LOCATION = "similar_different_location"
    RECURRING_ROOT_CAUSE = "recurring_root_cause"


class SlaCoordinationTrigger(StrEnum):
    NEW_GRIEVANCE = "new_grievance"
    ASSIGNMENT_CHANGED = "assignment_changed"
    SLA_APPROACHING = "sla_approaching"
    SLA_OVERDUE = "sla_overdue"
    CLARIFICATION_REQUESTED = "clarification_requested"
    CITIZEN_RESPONSE_RECEIVED = "citizen_response_received"
    OFFICER_ACTION_PENDING = "officer_action_pending"
    RESOLUTION_AWAITING_FEEDBACK = "resolution_awaiting_feedback"


class CaseEventOutcome(StrEnum):
    SUCCESS = "success"
    NEEDS_REVIEW = "needs_review"
    FALLBACK = "fallback"
    DENIED = "denied"
    ERROR = "error"


def classify_confidence_band(confidence: float | None) -> ConfidenceBand:
    """Map a 0.0-1.0 confidence score into a qualitative band."""
    if confidence is None:
        return ConfidenceBand.LOW
    if confidence >= 0.85:
        return ConfidenceBand.HIGH
    if confidence >= HUMAN_REVIEW_CONFIDENCE_THRESHOLD:
        return ConfidenceBand.MEDIUM
    return ConfidenceBand.LOW


def requires_human_review(confidence: float | None, is_sensitive: bool = False) -> bool:
    """Determine whether an AI recommendation must be flagged for human review."""
    return is_sensitive or confidence is None or confidence < HUMAN_REVIEW_CONFIDENCE_THRESHOLD


# ---------------------------------------------------------------------------
# B02: Multimodal Evidence Understanding Contract
# ---------------------------------------------------------------------------


class EvidenceObservation(BaseModel):
    """Single cautious observation from a piece of citizen evidence."""

    label: str = Field(..., min_length=1, max_length=120)
    detail: str = Field(..., min_length=1, max_length=500)
    confidence: float = Field(..., ge=0.0, le=1.0)


class EvidenceAnalysisResult(BaseModel):
    """Structured output returned by B02 for B03 and B06 consumption."""

    evidence_id: str = Field(..., min_length=1, max_length=128)
    mime_type: str = Field(..., min_length=3, max_length=100)
    visible_observations: list[EvidenceObservation] = Field(default_factory=list)
    issue_characteristics: list[str] = Field(default_factory=list)
    relevance_hint: str = Field(..., min_length=1, max_length=600)
    quality_feedback: str | None = Field(default=None, max_length=400)
    confidence: float = Field(..., ge=0.0, le=1.0)
    confidence_band: ConfidenceBand
    uncertainty_notes: list[str] = Field(default_factory=list)
    is_official_verification: Literal[False] = False


# ---------------------------------------------------------------------------
# B03: Conversational & Voice Grievance Drafting Contract
# ---------------------------------------------------------------------------


class VoiceIntakeTranscript(BaseModel):
    """B-owned voice intake transcription result (independent of A04)."""

    language_code: str = Field(default="en", min_length=2, max_length=16)
    transcript_text: str = Field(..., min_length=1, max_length=5000)
    provider: str = Field(..., min_length=1, max_length=64)
    confidence: float = Field(..., ge=0.0, le=1.0)


class DraftLocationConfirmation(BaseModel):
    """Citizen-confirmed location metadata for an AI grievance draft."""

    address_text: str | None = Field(default=None, max_length=500)
    broad_locality: str | None = Field(default=None, max_length=120)
    broad_taluka: str | None = Field(default=None, max_length=120)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    citizen_confirmed: bool = False


class CaseGrievanceDraftDTO(BaseModel):
    """Editable AI-prepared grievance draft awaiting explicit citizen confirmation."""

    draft_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    citizen_user_id: str = Field(..., min_length=1, max_length=128)
    language_code: str = Field(default="en", min_length=2, max_length=16)
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=10, max_length=5000)
    suggested_category_id: str | None = Field(default=None, max_length=64)
    suggested_subcategory: str | None = Field(default=None, max_length=120)
    suggested_department_code: str | None = Field(default=None, max_length=64)
    suggested_priority: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"] = "MEDIUM"
    location: DraftLocationConfirmation = Field(default_factory=DraftLocationConfirmation)
    evidence_ids: list[str] = Field(default_factory=list)
    evidence_summaries: list[EvidenceAnalysisResult] = Field(default_factory=list)
    missing_info_prompts: list[str] = Field(default_factory=list)
    field_states: dict[str, DraftFieldState] = Field(default_factory=dict)
    incident_date: date | None = None
    incident_duration: IncidentDurationCode | None = None
    reference_number: str | None = Field(default=None, max_length=100)
    desired_outcome: str | None = Field(default=None, max_length=500)
    requires_explicit_submission: Literal[True] = True
    is_submitted: bool = False


class ExplicitSubmissionConfirmation(BaseModel):
    """Explicit UI confirmation required before a draft can be submitted."""

    draft_id: str = Field(..., min_length=1, max_length=128)
    explicit_user_confirmed: bool
    confirmed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    category_id: str | None = Field(default=None, max_length=64)
    subcategory: str | None = Field(default=None, max_length=160)
    jurisdiction_id: uuid.UUID | None = None
    jurisdiction_code: str | None = Field(default=None, max_length=64)
    locality: str | None = Field(default=None, max_length=200)
    incident_date: date | None = None
    incident_duration: IncidentDurationCode | None = None
    reference_number: str | None = None
    desired_outcome: str | None = None

    @field_validator("incident_date")
    @classmethod
    def _check_incident_date(cls, value: date | None) -> date | None:
        return validate_incident_date(value)

    @field_validator("reference_number", mode="before")
    @classmethod
    def _clean_reference_number(cls, value: str | None) -> str | None:
        return normalize_optional_text(value, max_length=100, field_label="Reference number")

    @field_validator("desired_outcome", mode="before")
    @classmethod
    def _clean_desired_outcome(cls, value: str | None) -> str | None:
        return normalize_optional_text(value, max_length=500, field_label="Desired outcome")

    @field_validator("explicit_user_confirmed")
    @classmethod
    def _must_be_explicitly_confirmed(cls, value: bool) -> bool:
        if not value:
            raise ValueError(
                "Explicit citizen confirmation control must be activated before submission."
            )
        return value


# ---------------------------------------------------------------------------
# B04: AI Classification & Triage Recommendation Contract
# ---------------------------------------------------------------------------


class TriageRecommendationResult(BaseModel):
    """Validated classification, priority, and routing recommendation."""

    draft_or_grievance_id: str = Field(..., min_length=1, max_length=128)
    recommended_category_id: str | None = Field(default=None, max_length=64)
    recommended_subcategory: str | None = Field(default=None, max_length=120)
    recommended_department_code: str | None = Field(default=None, max_length=64)
    recommended_jurisdiction_code: str | None = Field(default=None, max_length=64)
    recommended_priority: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"] = "MEDIUM"
    urgency_rationale: str = Field(..., min_length=1, max_length=600)
    missing_details: list[str] = Field(default_factory=list)
    service_guidelines: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_band: ConfidenceBand
    catalogue_validated: bool = False
    requires_human_review: bool = True
    is_autonomous_assignment: Literal[False] = False


# ---------------------------------------------------------------------------
# B05: Duplicate & Related-Incident Detection Contract
# ---------------------------------------------------------------------------


class RelatedIncidentSuggestion(BaseModel):
    """Single candidate duplicate or related incident for officer review."""

    target_grievance_id: str = Field(..., min_length=1, max_length=128)
    target_reference: str = Field(..., min_length=1, max_length=64)
    match_type: RelatedIncidentMatchType
    similarity_score: float = Field(..., ge=0.0, le=1.0)
    matched_signals: list[str] = Field(default_factory=list)
    explanation: str = Field(..., min_length=1, max_length=600)


class RelatedIncidentDetectionResult(BaseModel):
    """Collection of related-incident candidates preserving individual records."""

    source_grievance_id: str = Field(..., min_length=1, max_length=128)
    suggestions: list[RelatedIncidentSuggestion] = Field(default_factory=list)
    preserve_individual_references: Literal[True] = True
    auto_merged: Literal[False] = False


# ---------------------------------------------------------------------------
# B06: Officer Investigation Copilot Contract
# ---------------------------------------------------------------------------


class OfficerCopilotToolPermission(BaseModel):
    """Server-verified permission scope for officer copilot execution."""

    officer_user_id: str = Field(..., min_length=1, max_length=128)
    grievance_id: str = Field(..., min_length=1, max_length=128)
    allowed_tools: list[CaseDomainToolName] = Field(default_factory=list)
    can_view_internal_notes: bool = True
    can_write_official_status: Literal[False] = False


class OfficerCopilotBrief(BaseModel):
    """AI-assisted investigation brief restricted to authorised officers."""

    grievance_id: str = Field(..., min_length=1, max_length=128)
    case_summary: str = Field(..., min_length=1, max_length=2000)
    timeline_summary: str = Field(..., min_length=1, max_length=1500)
    key_facts: list[str] = Field(default_factory=list)
    unanswered_questions: list[str] = Field(default_factory=list)
    investigation_checklist: list[str] = Field(default_factory=list)
    sop_references: list[str] = Field(default_factory=list)
    draft_citizen_reply: str | None = Field(default=None, max_length=2000)
    is_draft_only: Literal[True] = True


# ---------------------------------------------------------------------------
# B07 & B08: SLA Coordination & Resolution Verification Contracts
# ---------------------------------------------------------------------------


class SlaFollowUpRecommendation(BaseModel):
    """Event-driven follow-up recommendation grounded in authoritative O5/O10 SLA."""

    grievance_id: str = Field(..., min_length=1, max_length=128)
    trigger: SlaCoordinationTrigger
    authoritative_sla_due_at: datetime | None = None
    recommended_action: str = Field(..., min_length=1, max_length=500)
    escalation_context_summary: str = Field(..., min_length=1, max_length=1000)
    idempotency_key: str = Field(..., min_length=1, max_length=128)
    mutated_case_status: Literal[False] = False


class ResolutionVerificationResult(BaseModel):
    """Comparison of proposed officer resolution against original grievance & evidence."""

    grievance_id: str = Field(..., min_length=1, max_length=128)
    resolution_summary: str = Field(..., min_length=1, max_length=1500)
    addressed_points: list[str] = Field(default_factory=list)
    unresolved_points: list[str] = Field(default_factory=list)
    citizen_explanation: str = Field(..., min_length=1, max_length=1500)
    recommends_reopen_or_dispute: bool = False
    confidence: float = Field(..., ge=0.0, le=1.0)
    visual_comparison_performed: bool = False
    visual_verdict: Literal[
        "not_inspected",
        "resolved_match",
        "partial_or_mismatch",
        "inconclusive",
    ] = "not_inspected"
    spatial_scope_mismatch_detected: bool = False
    visual_comparison_summary: str | None = Field(default=None, max_length=1000)
    model_generated_disclaimer: str = Field(
        default=(
            "AI-assisted comparison is supporting evidence only; an authorised official "
            "retains final decision authority."
        ),
        max_length=300,
    )
    official_status_changed: Literal[False] = False


# ---------------------------------------------------------------------------
# B09 / INT-AI-01: Shared Case Metrics & Audit Event Contracts
# ---------------------------------------------------------------------------


class CaseMetricsEvent(BaseModel):
    """Neutral telemetry event format defined in Playbook Section 8.3."""

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    domain: Literal["case_operations"] = "case_operations"
    event_type: str = Field(..., min_length=1, max_length=100)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    outcome: CaseEventOutcome
    trace_id: str = Field(..., min_length=1, max_length=128)
    model_version: str = Field(default="gemini-2.5-flash", max_length=100)
    latency_ms: int = Field(..., ge=0)
    safe_dimensions: dict[str, str | int | float | bool] = Field(default_factory=dict)


class CaseAuditEvent(BaseModel):
    """Auditable record of a B-domain AI tool invocation or guardrail block."""

    audit_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    trace_id: str = Field(..., min_length=1, max_length=128)
    actor_user_id: str = Field(..., min_length=1, max_length=128)
    tool_name: CaseDomainToolName
    outcome: CaseEventOutcome
    blocked_reason: str | None = Field(default=None, max_length=300)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
