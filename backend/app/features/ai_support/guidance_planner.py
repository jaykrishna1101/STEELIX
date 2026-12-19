"""Dynamic Application Intelligence, Element Discovery, and Goal-Oriented Guidance Planner (A08)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.features.ai_support.schemas import (
    DynamicGuideAction,
    GuidanceSessionState,
    ObservedElementPayload,
    SafePageObservationPayload,
    SupportedLocale,
)

# Structured application feature facts (NOT predefined ordered walkthroughs).
APP_FEATURE_FACTS: list[dict[str, Any]] = [
    {
        "feature_id": "grievance_submission",
        "title": "Submit a New Grievance",
        "route": "/portal?view=new_grievance",
        "entry_target_id": "citizen.nav.new_grievance",
        "requires_auth": True,
        "prerequisites": ["Signed-in citizen account"],
        "controls": [
            "citizen.grievance_title",
            "citizen.grievance_category",
            "citizen.grievance_description",
            "citizen.grievance_saved_location",
            "citizen.grievance_details_optional",
            "citizen.upload_evidence",
            "citizen.grievance.submit",
        ],
        "expected_outcome": (
            "Four-step grievance submission (issue, incident location with optional saved "
            "suggestion, optional date/duration/reference/outcome & evidence, and review/confirm) "
            "creates a tracked complaint with PDF receipt."
        ),
    },
    {
        "feature_id": "public_tracking",
        "title": "Public Grievance Tracking",
        "route": "/track",
        "entry_target_id": "citizen.track_reference_input",
        "requires_auth": False,
        "prerequisites": ["Grievance tracking reference"],
        "controls": ["citizen.track_reference_input", "citizen.track_submit"],
        "expected_outcome": "Non-sensitive grievance status summary displayed.",
    },
    {
        "feature_id": "my_grievances_and_receipt",
        "title": "My Grievances, Filtering, Details & PDF Receipt",
        "route": "/portal?view=my_grievances",
        "entry_target_id": "citizen.nav.my_grievances",
        "requires_auth": True,
        "prerequisites": ["Signed-in citizen account"],
        "controls": ["citizen.download_receipt"],
        "expected_outcome": "Grievance list, detail timeline, or PDF receipt download.",
    },
    {
        "feature_id": "language_switching",
        "title": "Portal Language Selector",
        "route": "/",
        "entry_target_id": "citizen.language_selector",
        "requires_auth": False,
        "prerequisites": [],
        "controls": ["citizen.language_selector"],
        "expected_outcome": "Portal interface switches between English, Hindi, and Marathi.",
    },
    {
        "feature_id": "citizen_profile",
        "title": "Citizen Profile",
        "route": "/portal?view=profile",
        "entry_target_id": "citizen.nav.profile",
        "requires_auth": True,
        "prerequisites": ["Signed-in citizen account"],
        "controls": ["citizen.nav.profile"],
        "expected_outcome": (
            "Citizen profile form opens for updating display name, preferred language, and "
            "optional contact phone or default home taluka/locality/PIN."
        ),
    },
    {
        "feature_id": "settings_and_privacy",
        "title": "Citizen Settings, Notifications & Privacy",
        "route": "/citizen/settings",
        "entry_target_id": "citizen.nav.settings",
        "requires_auth": False,
        "prerequisites": [],
        "controls": ["citizen.nav.settings"],
        "expected_outcome": "Notification, privacy, and accessibility controls open.",
    },
    {
        "feature_id": "citizen_map",
        "title": "Citizen Civic Map View",
        "route": "/citizen/map",
        "entry_target_id": "citizen.nav.citizen_map",
        "requires_auth": True,
        "prerequisites": ["Signed-in citizen account"],
        "controls": ["citizen.nav.citizen_map"],
        "expected_outcome": "Interactive municipal map layers open.",
    },
    {
        "feature_id": "emergency_112",
        "title": "Emergency Call 112",
        "route": "*",
        "entry_target_id": "citizen.emergency_112",
        "requires_auth": False,
        "prerequisites": [],
        "controls": ["citizen.emergency_112"],
        "expected_outcome": "Device dialler opens tel:112 directly.",
    },
]

_REGION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "top-right": ("top-right", "top right", "upper right"),
    "top-left": ("top-left", "top left", "upper left"),
    "bottom-right": ("bottom-right", "bottom right", "lower right"),
    "bottom-left": ("bottom-left", "bottom left", "lower left"),
    "sidebar": ("sidebar", "left menu", "navigation", "nav", "menu"),
}

_TONE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "red": ("red", "crimson", "maroon", "लाल"),
    "green": ("green", "emerald", "हरा", "हिरवा"),
    "amber": ("amber", "yellow", "orange"),
}

_ORDINAL_WORDS: dict[str, int] = {
    "first": 0,
    "1st": 0,
    "second": 1,
    "2nd": 1,
    "third": 2,
    "3rd": 2,
}

_QUERY_STOPWORDS: frozenset[str] = frozenset(
    {
        "how",
        "can",
        "you",
        "me",
        "my",
        "the",
        "for",
        "to",
        "do",
        "on",
        "in",
        "is",
        "are",
        "where",
        "what",
        "which",
        "guide",
        "show",
        "help",
        "please",
        "want",
        "need",
        "click",
        "here",
        "continue",
        "website",
        "page",
        "step",
        "steps",
        "portal",
        "citizen",
        "button",
        "link",
        "option",
        "section",
        "view",
        "loksuno",
        "this",
        "that",
        "with",
        "from",
        "and",
        "or",
        "could",
        "would",
        "find",
        "locate",
    }
)
_GENERIC_ID_TOKENS: frozenset[str] = frozenset(
    {"citizen", "dom", "nav", "button", "link", "input", "select", "status", "heading"}
)


@dataclass(frozen=True)
class ElementMatchResult:
    matches: list[ObservedElementPayload]
    ambiguous: bool


def score_and_find_elements(
    observation: SafePageObservationPayload | None,
    query: str,
    *,
    element_type: str | None = None,
    position_region: str | None = None,
    tone_hint: str | None = None,
    enabled_only: bool = False,
) -> ElementMatchResult:
    """Dynamically rank live observed elements using semantics, geometry, tone, and state."""
    if observation is None or not observation.elements:
        return ElementMatchResult(matches=[], ambiguous=False)

    q_lower = query.lower().strip()
    raw_q_tokens = {t for t in re.findall(r"[\w\u0900-\u097F]+", q_lower) if len(t) > 1}
    filtered_q_tokens = raw_q_tokens - _QUERY_STOPWORDS
    q_tokens = filtered_q_tokens if filtered_q_tokens else raw_q_tokens

    inferred_region = position_region
    if not inferred_region:
        for reg, hints in _REGION_KEYWORDS.items():
            if any(h in q_lower for h in hints):
                inferred_region = reg
                break

    inferred_tone = tone_hint
    if not inferred_tone:
        for tone, hints in _TONE_KEYWORDS.items():
            if any(h in q_lower for h in hints):
                inferred_tone = tone
                break

    wants_disabled = "disabled" in q_lower
    ordinal_idx: int | None = None
    for word, idx in _ORDINAL_WORDS.items():
        if re.search(rf"\b{word}\b", q_lower):
            ordinal_idx = idx
            break

    scored: list[tuple[float, ObservedElementPayload]] = []
    for el in observation.elements:
        if enabled_only and not el.enabled:
            continue
        if element_type and el.element_type != element_type:
            continue

        score = 0.0
        id_parts = {
            t
            for t in re.findall(r"[\w\u0900-\u097F]+", el.element_id.lower())
            if len(t) > 1 and t not in _GENERIC_ID_TOKENS
        }
        haystack = f"{el.label} {el.purpose} {el.nearby_heading}".lower()
        hay_tokens = (
            set(re.findall(r"[\w\u0900-\u097F]+", haystack)) | id_parts
        ) - _GENERIC_ID_TOKENS
        overlap = len(q_tokens & hay_tokens)
        score += overlap * 2.0

        # Prefix/stem matching handles singular/plural & inflected variants
        stem_hits = sum(
            1
            for qt in q_tokens
            if len(qt) >= 4
            and qt not in hay_tokens
            and any(
                ht.startswith(qt[:4]) or qt.startswith(ht[:4]) for ht in hay_tokens if len(ht) >= 4
            )
        )
        score += stem_hits * 1.25

        if el.element_id.lower() == q_lower or el.label.lower() == q_lower:
            score += 8.0
        interactive = {"button", "link", "input", "select", "tab", "checkbox"}
        if el.element_type in interactive and score > 0:
            score += 1.0
        if el.element_type in {"heading", "text", "status"} and score > 0:
            score -= 1.0
        if inferred_region and el.position_region == inferred_region:
            score += 3.5
        if inferred_tone and el.tone_hint == inferred_tone:
            score += 3.5
        if wants_disabled and not el.enabled:
            score += 3.0
        if el.element_type in raw_q_tokens:
            score += 1.5

        if score >= 2.0:
            scored.append((score, el))

    if not scored:
        return ElementMatchResult(matches=[], ambiguous=False)

    scored.sort(key=lambda item: (item[0], -item[1].rect.y, -item[1].rect.x), reverse=True)

    # Support ordinal positional selection (e.g. "second button under my grievance")
    if ordinal_idx is not None and ordinal_idx < len(scored):
        top_score = scored[0][0]
        peer_pool = [el for s, el in scored if s >= top_score - 2.0]
        peer_pool.sort(key=lambda e: (e.rect.y, e.rect.x))
        if ordinal_idx < len(peer_pool):
            return ElementMatchResult(matches=[peer_pool[ordinal_idx]], ambiguous=False)

    top_score = scored[0][0]
    close_matches = [el for s, el in scored if s >= top_score - 0.5]
    ambiguous = len(close_matches) > 1
    return ElementMatchResult(matches=[el for _, el in scored[:5]], ambiguous=ambiguous)


def search_application_features(query: str) -> list[dict[str, Any]]:
    """Search structured application feature facts dynamically by tokens & stems."""
    q_tokens = {t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 1}
    results: list[tuple[int, dict[str, Any]]] = []
    for feat in APP_FEATURE_FACTS:
        text = (
            f"{feat['feature_id']} {feat['title']} {feat['route']} "
            f"{' '.join(feat['controls'])} {feat['expected_outcome']}"
        ).lower()
        hits = sum(1 for tok in q_tokens if tok in text or (len(tok) >= 4 and tok[:4] in text))
        if hits > 0:
            results.append((hits, feat))
    results.sort(key=lambda x: x[0], reverse=True)
    return [f for _, f in results[:5]]


def resolve_bridging_element(
    observation: SafePageObservationPayload,
    goal: str,
    completed_milestones: set[str],
) -> ObservedElementPayload | None:
    """When a multi-step goal starts on another screen, resolve the visible entry/next control."""
    feats = search_application_features(goal)
    by_id = {el.element_id: el for el in observation.elements}
    for feat in feats:
        for ctrl_id in feat.get("controls", []):
            if ctrl_id in by_id and ctrl_id not in completed_milestones:
                return by_id[ctrl_id]
        entry_id = str(feat.get("entry_target_id") or "")
        if entry_id and entry_id in by_id and entry_id not in completed_milestones:
            return by_id[entry_id]
    return None


def evaluate_guidance_progress(
    state: GuidanceSessionState,
    observation: SafePageObservationPayload,
    *,
    locale: SupportedLocale = "en",
) -> tuple[GuidanceSessionState, DynamicGuideAction | None, bool]:
    """Verify whether the current expected milestone succeeded or if replanning is needed."""
    if state.status in {"IDLE", "PAUSED", "COMPLETED", "CANCELLED"}:
        return state, None, False

    next_state = state.model_copy(
        update={
            "current_route": observation.route,
            "page_state_revision": observation.revision,
        }
    )

    # Check if expected route/outcome was achieved
    expected = (state.expected_outcome or "").lower()
    route_changed = observation.route != state.current_route
    target_present = any(el.element_id == state.highlighted_target for el in observation.elements)

    if expected and (
        ("route" in expected and route_changed)
        or ("dialog" in expected and bool(observation.open_dialogs))
        or ("valid" in expected and not observation.validation_messages)
    ):
        milestones = list(state.completed_milestones)
        if state.recommended_action and state.recommended_action not in milestones:
            milestones.append(state.recommended_action)
        next_state = next_state.model_copy(
            update={
                "status": "VERIFYING",
                "completed_milestones": milestones[-20:],
                "retry_count": 0,
            }
        )
        return next_state, None, True

    # Target disappeared unexpectedly -> replan with bounded retries
    if state.highlighted_target and not target_present:
        retries = state.retry_count + 1
        if retries >= 3:
            next_state = next_state.model_copy(update={"status": "BLOCKED", "retry_count": retries})
            return (
                next_state,
                DynamicGuideAction(
                    action="stop",
                    explanation=(
                        f"Target '{state.highlighted_target}' is no longer visible after "
                        "multiple attempts. Please navigate or clarify your goal."
                    ),
                    language=locale,
                ),
                False,
            )
        next_state = next_state.model_copy(update={"status": "REPLANNING", "retry_count": retries})
        return next_state, None, True

    return next_state, None, False
