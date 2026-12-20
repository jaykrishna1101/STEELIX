"""Intake & drafting agent facade delegating to ai_support and ai_case."""

from app.features.ai_case.drafting_service import (
    DraftSubmitResponse,
    PrepareDraftRequest,
    UpdateDraftFieldRequest,
    VoiceTranscribeRequest,
    prepare_draft_for_citizen,
    submit_draft_with_explicit_confirmation,
    transcribe_voice_for_citizen,
    update_draft_field_for_citizen,
)
from app.features.ai_support.catalog_drafting import (
    detect_taluka_hint,
    is_civic_problem_text,
    lookup_grievance_categories,
    match_category_for_issue,
    strip_conversational_meta,
    synthesize_unified_grievance_draft,
)
from app.features.ai_support.langgraph_agent import (
    SupportTurnGraphState,
    SupportTurnLangGraphRunner,
)

__all__ = [
    "DraftSubmitResponse",
    "PrepareDraftRequest",
    "SupportTurnGraphState",
    "SupportTurnLangGraphRunner",
    "UpdateDraftFieldRequest",
    "VoiceTranscribeRequest",
    "detect_taluka_hint",
    "is_civic_problem_text",
    "lookup_grievance_categories",
    "match_category_for_issue",
    "prepare_draft_for_citizen",
    "strip_conversational_meta",
    "submit_draft_with_explicit_confirmation",
    "synthesize_unified_grievance_draft",
    "transcribe_voice_for_citizen",
    "update_draft_field_for_citizen",
]
