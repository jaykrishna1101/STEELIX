"""Strict tool input/output validation and approved navigation registry (A00/A01)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.auth import AuthenticatedCitizen
from app.features.ai_support.errors import SupportErrorCode, SupportRuntimeError
from app.features.ai_support.schemas import (
    ClientSupportContext,
    GuidanceSessionState,
    SafePageObservationPayload,
    SessionAttachmentSummary,
    SuggestedAction,
    SupportedLocale,
)

# Server-side allowlisted navigation registry (A00 Section 3 / Correction 4).
# Models may only select a topic_id; target_route is resolved deterministically here.
APPROVED_NAVIGATION_REGISTRY: dict[str, dict[str, Any]] = {
    "citizen_dashboard": {
        "title": "Citizen Dashboard",
        "route": "/portal",
        "requires_sign_in": True,
    },
    "submit_grievance": {
        "title": "Submit a New Grievance",
        "route": "/portal?view=new_grievance",
        "requires_sign_in": True,
    },
    "my_grievances": {
        "title": "My Grievances",
        "route": "/portal?view=my_grievances",
        "requires_sign_in": True,
    },
    "download_receipt": {
        "title": "Download Grievance PDF Receipt",
        "route": "/portal?view=my_grievances",
        "requires_sign_in": True,
    },
    "citizen_profile": {
        "title": "Citizen Profile & Preferences",
        "route": "/portal?view=profile",
        "requires_sign_in": True,
    },
    "citizen_map": {
        "title": "Citizen Map",
        "route": "/citizen/map",
        "requires_sign_in": True,
    },
    "citizen_settings": {
        "title": "Settings & Privacy Preferences",
        "route": "/citizen/settings",
        "requires_sign_in": True,
    },
    "ai_assistant_voice": {
        "title": "LokSuno Voice Assistant",
        "route": "/assistant/voice",
        "requires_sign_in": True,
    },
    "public_track": {
        "title": "Public Grievance Lookup",
        "route": "/track",
        "requires_sign_in": False,
    },
    "services_directory": {
        "title": "Civic Services Directory",
        "route": "/services",
        "requires_sign_in": False,
    },
    "help_faq": {
        "title": "Help & Support FAQ",
        "route": "/help",
        "requires_sign_in": False,
    },
    "privacy_policy": {
        "title": "Privacy & DPDP Policy",
        "route": "/policies/privacy",
        "requires_sign_in": False,
    },
    "terms_of_use": {
        "title": "Terms of Use",
        "route": "/policies/terms",
        "requires_sign_in": False,
    },
    "accessibility_settings": {
        "title": "Accessibility Statement & Display Controls",
        "route": "/accessibility",
        "requires_sign_in": False,
    },
}

APPROVED_TOUR_IDS: frozenset[str] = frozenset(
    {
        "login_register",
        "create_grievance",
        "upload_evidence",
        "provide_location",
        "track_grievance",
        "filter_grievances",
        "grievance_details",
        "download_receipt",
        "view_notifications",
        "resolution_feedback",
        "change_language",
        "edit_profile",
        "privacy_controls",
        "citizen_map",
    }
)

TOPIC_TO_TOUR_MAP: dict[str, str] = {
    "login": "login_register",
    "register": "login_register",
    "submit_grievance": "create_grievance",
    "public_track": "track_grievance",
    "my_grievances": "filter_grievances",
    "download_receipt": "download_receipt",
    "profile": "edit_profile",
    "privacy_policy": "privacy_controls",
    "citizen_map": "citizen_map",
}

_FORBIDDEN_AUTH_OVERRIDE_KEYS = frozenset(
    {
        "is_authenticated",
        "user_id",
        "citizen_user_id",
        "session_owner_id",
        "owner_user_id",
        "role",
        "auth_state",
    }
)


@dataclass(frozen=True)
class ToolExecutionContext:
    """Verified server-derived execution context passed to every tool."""

    session_id: uuid.UUID
    citizen: AuthenticatedCitizen | None
    preferred_language: SupportedLocale
    trace_id: str
    page_observation: SafePageObservationPayload | None = None
    guidance_state: GuidanceSessionState | None = None
    client_context: ClientSupportContext | None = None
    attachments: tuple[SessionAttachmentSummary, ...] = ()

    @property
    def is_authenticated(self) -> bool:
        return self.citizen is not None


class StrictToolModel(BaseModel):
    """Base tool argument schema forbidding extra/unexpected model-supplied fields."""

    model_config = ConfigDict(extra="forbid")


class GetCurrentPageInput(StrictToolModel):
    pass


class GetPageElementsInput(StrictToolModel):
    element_type: str | None = Field(default=None, max_length=32)
    enabled_only: bool = False


class SearchApplicationInput(StrictToolModel):
    query: str = Field(..., min_length=2, max_length=200)


class FindElementInput(StrictToolModel):
    query: str = Field(..., min_length=2, max_length=200)
    element_type: str | None = Field(default=None, max_length=32)
    position_region: str | None = Field(default=None, max_length=32)
    tone_hint: str | None = Field(default=None, max_length=16)
    enabled_only: bool = False


class InspectElementInput(StrictToolModel):
    element_id: str = Field(..., min_length=1, max_length=100)


class HighlightElementInput(StrictToolModel):
    element_id: str = Field(..., min_length=1, max_length=100)
    explanation: str = Field(..., min_length=3, max_length=500)
    expected_outcome: str | None = Field(default=None, max_length=240)
    locale: SupportedLocale = "en"


class ScrollToElementInput(StrictToolModel):
    element_id: str = Field(..., min_length=1, max_length=100)


class GetWorkflowStateInput(StrictToolModel):
    pass


class WaitForUserActionInput(StrictToolModel):
    element_id: str = Field(..., min_length=1, max_length=100)
    expected_outcome: str = Field(..., min_length=3, max_length=240)
    explanation: str = Field(..., min_length=3, max_length=500)
    locale: SupportedLocale = "en"


class ClearHighlightInput(StrictToolModel):
    pass


class ConsultNavigationAgentInput(StrictToolModel):
    goal: str = Field(..., min_length=2, max_length=400)


class StopGuidanceInput(StrictToolModel):
    reason: str | None = Field(default=None, max_length=200)


class KnowledgeSearchInput(StrictToolModel):
    query: str = Field(..., min_length=3, max_length=300)
    locale: SupportedLocale = "en"
    categories: list[str] = Field(default_factory=list, max_length=11)
    limit: int = Field(default=4, ge=1, le=8)


class CatalogLookupInput(StrictToolModel):
    query: str = Field(default="", max_length=200)
    limit: int = Field(default=5, ge=1, le=12)


class PersonalGrievanceLookupInput(StrictToolModel):
    lookup_mode: str = Field(
        default="list_recent",
        pattern=r"^(summary_counts|list_recent|latest|by_reference|filtered)$",
    )
    tracking_ref: str | None = Field(default=None, pattern=r"^[A-Z0-9-]{4,32}$")
    status_filter: str = Field(
        default="all",
        pattern=r"^(all|under_review|in_progress|resolved|closed)$",
    )
    canonical_status: str | None = Field(
        default=None,
        pattern=(
            r"^(DRAFT|SUBMITTED|TRIAGE_PENDING|NEEDS_CLARIFICATION|ASSIGNED|"
            r"IN_PROGRESS|RESOLUTION_PENDING_REVIEW|RESOLVED|REOPENED|CLOSED)$"
        ),
    )
    category_name: str | None = Field(default=None, min_length=2, max_length=100)
    department_name: str | None = Field(default=None, min_length=2, max_length=120)
    date_from: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    date_to: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    include_notifications: bool = True
    include_status_history: bool = True
    limit: int = Field(default=5, ge=1, le=10)


class GrievanceStatusExplanationInput(StrictToolModel):
    canonical_status: str = Field(
        ...,
        pattern=(
            r"^(DRAFT|SUBMITTED|TRIAGE_PENDING|NEEDS_CLARIFICATION|ASSIGNED|"
            r"IN_PROGRESS|RESOLUTION_PENDING_REVIEW|RESOLVED|REOPENED|CLOSED)$"
        ),
    )
    tracking_ref: str | None = Field(default=None, pattern=r"^[A-Z0-9-]{4,32}$")
    locale: SupportedLocale = "en"


class ApplicationHelpInput(StrictToolModel):
    topic_id: str = Field(..., min_length=2, max_length=64)
    locale: SupportedLocale = "en"


class LanguageSelectionInput(StrictToolModel):
    language_code: str = Field(..., min_length=2, max_length=10)
    persist_to_profile: bool = False


class LookupGrievanceCatalogInput(StrictToolModel):
    query: str = Field(default="", max_length=200)
    include_jurisdictions: bool = True


class RequestUserLocationInput(StrictToolModel):
    reason: str = Field(
        default="Identify grievance street locality and Taluka jurisdiction",
        max_length=200,
    )


class LookupLandmarkAddressInput(StrictToolModel):
    query: str = Field(..., min_length=2, max_length=160)
    local_name: str = Field(default="", max_length=120)
    taluka_hint: str = Field(default="", max_length=80)


class InspectSessionAttachmentsInput(StrictToolModel):
    target_filename: str | None = Field(default=None, max_length=180)
    include_text_excerpt: bool = True


class HumanHandoffInput(StrictToolModel):
    session_id: uuid.UUID
    consent_to_share_summary: bool
    summary: str = Field(..., min_length=10, max_length=1000)
    preferred_language: SupportedLocale = "en"
    reason_code: str = Field(
        default="USER_REQUESTED",
        pattern=r"^(USER_REQUESTED|AI_LOW_CONFIDENCE|REPEATED_CLARIFICATION_FAILURE|COMPLEX_POLICY_QUERY)$",
    )
    idempotency_key: str = Field(..., min_length=8, max_length=64)


class CallbackRequestInput(StrictToolModel):
    session_id: uuid.UUID
    consent_to_share_summary: bool
    contact_phone_or_hint: str = Field(..., min_length=7, max_length=20)
    preferred_time_window: str = Field(
        default="ANYTIME",
        pattern=r"^(MORNING_9_12|AFTERNOON_12_16|EVENING_16_19|ANYTIME)$",
    )
    preferred_language: SupportedLocale = "en"
    topic_summary: str = Field(..., min_length=10, max_length=500)
    idempotency_key: str = Field(..., min_length=8, max_length=64)


def reject_model_auth_overrides(arguments: dict[str, Any], *, locale: str = "en") -> None:
    """Reject any attempt by model or payload to inject auth/identity fields."""
    injected = _FORBIDDEN_AUTH_OVERRIDE_KEYS.intersection(arguments.keys())
    if injected:
        raise SupportRuntimeError(
            SupportErrorCode.UNEXPECTED_AUTH_PARAMETER,
            "Authentication and identity parameters cannot be supplied by tool arguments.",
            locale=locale,
        )


def resolve_approved_navigation_action(
    topic_id: str,
    *,
    locale: str = "en",
) -> SuggestedAction:
    """Resolve an approved topic_id deterministically to its canonical LokSuno route."""
    entry = APPROVED_NAVIGATION_REGISTRY.get(topic_id)
    if entry is None:
        raise SupportRuntimeError(
            SupportErrorCode.INVALID_NAVIGATION_TOPIC,
            f"Navigation topic '{topic_id}' is not in the approved navigation registry.",
            locale=locale,
        )
    return SuggestedAction(
        topic_id=topic_id,
        label=str(entry["title"]),
        route=str(entry["route"]),
    )


def validate_tool_arguments(
    schema_cls: type[StrictToolModel],
    arguments: dict[str, Any],
    *,
    locale: str = "en",
) -> StrictToolModel:
    """Validate raw tool arguments against a strict schema after auth-override checks."""
    reject_model_auth_overrides(arguments, locale=locale)
    try:
        return schema_cls.model_validate(arguments)
    except ValidationError as exc:
        raise SupportRuntimeError(
            SupportErrorCode.TOOL_VALIDATION_FAILED,
            "Tool arguments failed strict schema validation.",
            locale=locale,
        ) from exc
