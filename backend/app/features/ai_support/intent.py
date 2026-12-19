"""Extensible Citizen Support intent registry and dynamic validation (A00/A01)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IntentDefinition:
    """Declarative specification for a citizen-support intent."""

    intent_id: str
    description: str
    requires_auth: bool
    allowed_tools: tuple[str, ...]
    allow_clarification: bool = True


_DYNAMIC_UI_TOOLS: tuple[str, ...] = (
    "consult_navigation_agent",
    "get_current_page",
    "get_page_elements",
    "search_application",
    "find_element",
    "inspect_element",
    "highlight_element",
    "scroll_to_element",
    "get_workflow_state",
    "wait_for_user_action",
    "clear_highlight",
    "stop_guidance",
)

INTENT_REGISTRY: dict[str, IntentDefinition] = {
    "support.general_help": IntentDefinition(
        intent_id="support.general_help",
        description="General questions about LokSuno capabilities and civic grievance support.",
        requires_auth=False,
        allowed_tools=(
            "knowledge_search",
            "application_help",
            "lookup_grievance_catalog",
            "lookup_grievance_categories",
            "request_user_location",
            "lookup_landmark_address",
            "inspect_session_attachments",
            *_DYNAMIC_UI_TOOLS,
        ),
    ),
    "support.app_navigation": IntentDefinition(
        intent_id="support.app_navigation",
        description="Application usage, page navigation, receipts, and portal settings.",
        requires_auth=False,
        allowed_tools=("application_help", "knowledge_search", *_DYNAMIC_UI_TOOLS),
    ),
    "support.submission_guidance": IntentDefinition(
        intent_id="support.submission_guidance",
        description="Guidance and multi-turn intake drafting for grievance filing.",
        requires_auth=False,
        allowed_tools=(
            "lookup_grievance_catalog",
            "lookup_grievance_categories",
            "request_user_location",
            "lookup_landmark_address",
            "inspect_session_attachments",
            "application_help",
            "knowledge_search",
            *_DYNAMIC_UI_TOOLS,
        ),
    ),
    "support.personal_grievance_status": IntentDefinition(
        intent_id="support.personal_grievance_status",
        description="Signed-in citizen enquiry about their own submitted grievances or status.",
        requires_auth=True,
        allowed_tools=(
            "personal_grievance_lookup",
            "grievance_status_explanation",
            "inspect_session_attachments",
        ),
    ),
    "support.department_service_info": IntentDefinition(
        intent_id="support.department_service_info",
        description="Department responsibilities, service categories, and target SLA standards.",
        requires_auth=False,
        allowed_tools=(
            "lookup_grievance_catalog",
            "lookup_grievance_categories",
            "knowledge_search",
            "application_help",
        ),
    ),
    "support.policy_procedure": IntentDefinition(
        intent_id="support.policy_procedure",
        description="DPDP privacy policy, consent, anonymisation, retention, and portal terms.",
        requires_auth=False,
        allowed_tools=("knowledge_search",),
    ),
    "support.notification_explanation": IntentDefinition(
        intent_id="support.notification_explanation",
        description="Explanation of grievance status labels, alerts, and notifications.",
        requires_auth=False,
        allowed_tools=(
            "grievance_status_explanation",
            "personal_grievance_lookup",
            "inspect_session_attachments",
            "knowledge_search",
        ),
    ),
    "support.multilingual_assistance": IntentDefinition(
        intent_id="support.multilingual_assistance",
        description="Switching language or requesting assistance in English, Hindi, or Marathi.",
        requires_auth=False,
        allowed_tools=("language_selection", *_DYNAMIC_UI_TOOLS),
    ),
    "support.voice_assistance": IntentDefinition(
        intent_id="support.voice_assistance",
        description="Voice-mode support interaction and concise audio-friendly responses.",
        requires_auth=False,
        allowed_tools=(
            "lookup_grievance_catalog",
            "request_user_location",
            "lookup_landmark_address",
            "inspect_session_attachments",
            "knowledge_search",
            "application_help",
            *_DYNAMIC_UI_TOOLS,
        ),
    ),
    "support.human_handoff": IntentDefinition(
        intent_id="support.human_handoff",
        description="Request to speak with a human support representative.",
        requires_auth=False,
        allowed_tools=("human_handoff_request",),
    ),
    "support.callback_request": IntentDefinition(
        intent_id="support.callback_request",
        description="Request an asynchronous support callback.",
        requires_auth=False,
        allowed_tools=("callback_request",),
    ),
    "support.emergency": IntentDefinition(
        intent_id="support.emergency",
        description="Immediate life-safety, medical, fire, or police emergency requiring 112.",
        requires_auth=False,
        allowed_tools=(),
        allow_clarification=False,
    ),
    "support.unsupported": IntentDefinition(
        intent_id="support.unsupported",
        description="Requests outside Citizen Support AI boundaries (e.g., officer actions).",
        requires_auth=False,
        allowed_tools=(),
        allow_clarification=False,
    ),
    "support.ambiguous": IntentDefinition(
        intent_id="support.ambiguous",
        description="Underspecified or ambiguous utterance requiring a clarifying question.",
        requires_auth=False,
        allowed_tools=(),
    ),
}


def resolve_intent(raw_intent: str | None) -> IntentDefinition:
    """Validate model-proposed intent against INTENT_REGISTRY, falling back to ambiguous."""
    if raw_intent and raw_intent in INTENT_REGISTRY:
        return INTENT_REGISTRY[raw_intent]
    return INTENT_REGISTRY["support.ambiguous"]


def is_tool_allowed_for_intent(intent_id: str, tool_name: str) -> bool:
    """Return True if the allowlisted tool is permitted for the resolved intent."""
    definition = INTENT_REGISTRY.get(intent_id)
    if definition is None:
        return False
    return tool_name in definition.allowed_tools
