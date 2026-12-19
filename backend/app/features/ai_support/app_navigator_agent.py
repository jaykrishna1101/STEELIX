"""Dedicated UI Navigation Sub-Agent for dynamic, page-aware LokSuno guidance.

Knows the complete page-indexed application structure and every live observed DOM
element on the citizen's current screen, enabling semantic resolution of any user
request (e.g. "log out" -> "Sign Out") without brittle hardcoded keyword tables.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Literal

from app.features.ai_support.guidance_planner import (
    resolve_bridging_element,
    score_and_find_elements,
)
from app.features.ai_support.provider import (
    SupportLLMProvider,
    SupportLLMRequest,
    SupportLLMResponse,
)
from app.features.ai_support.schemas import (
    DynamicGuideAction,
    GuidanceSessionState,
    PageContext,
    SafePageObservationPayload,
    SupportedLocale,
)
from app.features.ai_support.tool_validation import APPROVED_NAVIGATION_REGISTRY

logger = logging.getLogger(__name__)

# Complete page-indexed directory of LokSuno citizen-facing routes & capabilities.
APP_PAGE_DIRECTORY: tuple[dict[str, Any], ...] = (
    {
        "route": "/",
        "title": "LokSuno Landing Page",
        "purpose": "Public entry page with Sign In, Submit Grievance, and Track links.",
    },
    {
        "route": "/login",
        "title": "Sign In / Create Account",
        "purpose": "Citizen & Officer/Admin Email+Password sign-in and Google sign-in.",
    },
    {
        "route": "/register",
        "title": "Create Citizen Account",
        "purpose": "Register a new citizen account with Email & Password.",
    },
    {
        "route": "/portal",
        "title": "Citizen Dashboard",
        "purpose": "Citizen home with overview stats, recent grievances, and Sign Out.",
    },
    {
        "route": "/portal?view=new_grievance",
        "title": "Submit New Grievance",
        "purpose": "Form to report a civic issue (title, category, description, Submit).",
    },
    {
        "route": "/portal?view=my_grievances",
        "title": "My Grievances",
        "purpose": "Submitted grievances list with status filters and PDF receipt.",
    },
    {
        "route": "/portal?view=profile",
        "title": "Citizen Profile & Preferences",
        "purpose": "Update display name, preferred language, and account settings.",
    },
    {
        "route": "/track",
        "title": "Public Grievance Lookup",
        "purpose": "Track any grievance anonymously using its tracking reference number.",
    },
    {
        "route": "/services",
        "title": "Services Directory",
        "purpose": "Browse municipal departments and service categories.",
    },
    {
        "route": "/citizen/map",
        "title": "Citizen Grievance Map",
        "purpose": (
            "Interactive map of grievances with layer toggles, heatmap, and radius search "
            "(250m, 500m, 1000m, 2500m, 5000m presets)."
        ),
    },
    {
        "route": "/citizen/settings",
        "title": "Settings & Privacy",
        "purpose": "Consent preferences, accessibility, and privacy controls.",
    },
    {
        "route": "/accessibility",
        "title": "Accessibility Statement & Display Controls",
        "purpose": "High contrast, font size, reduced motion, and accessibility statement.",
    },
    {
        "route": "/help",
        "title": "Help & Support",
        "purpose": "Citizen help guide and FAQs.",
    },
)


def _build_navigator_system_prompt(
    locale: SupportedLocale,
    observation: SafePageObservationPayload | None,
    completed_milestones: list[str] | None = None,
) -> str:
    pages_block = "\n".join(
        f"- {p['route']} ({p['title']}): {p['purpose']}" for p in APP_PAGE_DIRECTORY
    )
    done_set = set(completed_milestones or [])
    if observation and observation.elements:
        main_els = [el for el in observation.elements if el.position_region != "sidebar"]
        nav_els = [el for el in observation.elements if el.position_region == "sidebar"]
        ordered_els = (main_els + nav_els)[:60]
        els_block = "\n".join(
            f"- id={el.element_id} | label={el.label!r} | type={el.element_type} | "
            f"region={el.position_region} | enabled={el.enabled} | heading={el.nearby_heading!r}"
            f"{' | ALREADY_COMPLETED' if el.element_id in done_set else ''}"
            for el in ordered_els
        )
        current_route = observation.route
    else:
        els_block = "(No live DOM elements observed.)"
        current_route = "/"

    done_block = ", ".join(completed_milestones) if completed_milestones else "none"
    return (
        "You are the LokSuno UI Navigation Sub-Agent. Your ONLY job is to map the citizen's goal "
        "to the NEXT uncompleted UI element on the current page OR the exact target page route.\n"
        f"Current route: {current_route}\n"
        f"Completed element IDs so far: {done_block}\n"
        f"Citizen language: {locale}\n\n"
        f"ALL APPLICATION PAGES:\n{pages_block}\n\n"
        f"LIVE OBSERVED ELEMENTS ON CURRENT PAGE:\n{els_block}\n\n"
        "Instructions:\n"
        "1. NEVER pick an element marked ALREADY_COMPLETED.\n"
        "2. Multi-step progression vs. completion rule:\n"
        "   - If ALREADY_COMPLETED only has navigation steps (e.g. 'citizen.nav.my_grievances') "
        "and the destination control needed for the user's goal (e.g. 'Download PDF Receipt', "
        "'Submit Grievance', 'Track Status', or radius control) is visible in LIVE OBSERVED "
        "ELEMENTS, DO NOT return GOAL_COMPLETED — highlight that target control.\n"
        "   - Once the user has clicked the terminal control that fulfills what they asked for "
        "(e.g. 'citizen.download_receipt' for receipt download, 'citizen.grievance.submit' for "
        "submission, 'dom.button.sign_out' for logout) and they did NOT ask for extra steps "
        "(like adding a follow-up comment), you MUST STOP: set proposed_tool_calls=[] and set "
        'reply to "GOAL_COMPLETED: <brief helpful summary>". Never suggest unrelated controls '
        "such as Language Selector, Profile, Map View, or Open Details.\n"
        "3. If the destination screen appears to be loading async data (e.g. 'Loading...'), set "
        'proposed_tool_calls=[] and set reply to "WAITING_FOR_PAGE: Waiting for content.".\n'
        "4. Otherwise propose ONE tool call on the next uncompleted element:\n"
        '{"call_id": "nav1", "tool_name": "highlight_element", "arguments": '
        '{"element_id": "<exact id>", "explanation": "<1 short sentence>", '
        '"expected_outcome": "<what happens next>"}}.\n'
        "5. If the goal requires going to another page in ALL APPLICATION PAGES and no nav "
        "link on screen leads there, set proposed_tool_calls=[] and include the exact target "
        "route (e.g. /portal?view=new_grievance) in reply.\n"
        "Output ONLY a single JSON object with EXACTLY these keys: "
        '{"intent": "support.app_navigation", "confidence_band": "high", '
        '"clarification_needed": false, "clarifying_question": null, '
        '"reply": "<1 concise guidance sentence or GOAL_COMPLETED / WAITING_FOR_PAGE>", '
        f'"language": "{locale}", '
        '"proposed_tool_calls": [{"call_id": "nav1", "tool_name": "highlight_element", '
        '"arguments": {"element_id": "<exact id>", "explanation": "<why>", '
        '"expected_outcome": "<next>"}}], '
        '"suggested_topic_ids": [], "handoff_recommended": false, "grievance_draft": null}.'
    )


def _has_loading_indicator(observation: SafePageObservationPayload | None) -> bool:
    if observation is None:
        return False
    if any("loading" in (dlg or "").lower() for dlg in observation.open_dialogs):
        return True
    return any(
        "loading" in el.label.lower()
        or "fetching" in el.label.lower()
        or el.element_id.endswith("_loading")
        for el in observation.elements
    )


@dataclass(frozen=True)
class NavigationResolution:
    action: DynamicGuideAction | None
    guidance_state: GuidanceSessionState | None
    explanation: str | None = None
    status_hint: Literal["step", "completed", "waiting_for_page", "no_match", "error"] = "step"


class NavigationSubAgent:
    """Queries the LLM provider with full page-indexed + live DOM context."""

    def __init__(self, provider: SupportLLMProvider) -> None:
        self._provider = provider

    async def resolve(
        self,
        *,
        goal: str,
        locale: SupportedLocale,
        observation: SafePageObservationPayload | None,
        page_context: PageContext | None = None,
        prior_guidance_state: GuidanceSessionState | None = None,
    ) -> NavigationResolution:
        observed_ids = {el.element_id for el in observation.elements} if observation else set()
        completed_set = set(
            prior_guidance_state.completed_milestones if prior_guidance_state else []
        )

        # Ask LLM sub-agent first for true semantic element resolution
        llm_succeeded = False
        llm_reply: str | None = None
        try:
            llm_resp: SupportLLMResponse = await self._provider.generate_support_turn(
                SupportLLMRequest(
                    system_prompt=_build_navigator_system_prompt(
                        locale,
                        observation,
                        prior_guidance_state.completed_milestones if prior_guidance_state else [],
                    ),
                    user_message=f"Citizen goal: {goal}",
                    context_messages=[],
                    preferred_language=locale,
                    page_context=page_context,
                    available_tools=[],
                )
            )
            llm_succeeded = True
            llm_reply = llm_resp.reply
            if "GOAL_COMPLETED" in llm_resp.reply:
                clean_msg = (
                    llm_resp.reply.replace("GOAL_COMPLETED:", "")
                    .replace("GOAL_COMPLETED", "")
                    .strip()
                )
                return NavigationResolution(
                    action=None,
                    guidance_state=prior_guidance_state,
                    explanation=clean_msg or "All requested guided steps are complete.",
                    status_hint="completed",
                )
            if "WAITING_FOR_PAGE" in llm_resp.reply:
                return NavigationResolution(
                    action=None,
                    guidance_state=prior_guidance_state,
                    explanation=llm_resp.reply,
                    status_hint="waiting_for_page",
                )
            for call in llm_resp.proposed_tool_calls:
                if call.tool_name in {"highlight_element", "scroll_to_element"}:
                    el_id = str(call.arguments.get("element_id", "")).strip()
                    if (
                        el_id
                        and el_id not in completed_set
                        and (not observed_ids or el_id in observed_ids)
                    ):
                        explanation = str(
                            call.arguments.get("explanation") or llm_resp.reply
                        ).strip()[:600]
                        expected = str(
                            call.arguments.get("expected_outcome")
                            or "The highlighted element responds."
                        ).strip()[:240]
                        action_type = (
                            "scroll_to_element"
                            if call.tool_name == "scroll_to_element"
                            else "highlight_element"
                        )
                        route = observation.route if observation else "/"
                        action = DynamicGuideAction(
                            action=action_type,
                            target_id=el_id,
                            route=route,
                            explanation=explanation,
                            expected_outcome=expected,
                            language=locale,
                        )
                        state = GuidanceSessionState(
                            status="WAITING_FOR_USER",
                            goal=goal[:300],
                            current_route=route,
                            page_state_revision=observation.revision if observation else 0,
                            highlighted_target=el_id,
                            recommended_action=explanation[:240],
                            expected_outcome=expected,
                            completed_milestones=list(
                                prior_guidance_state.completed_milestones
                                if prior_guidance_state
                                else []
                            ),
                        )
                        return NavigationResolution(
                            action=action,
                            guidance_state=state,
                            explanation=llm_resp.reply,
                            status_hint="step",
                        )

            # Check if sub-agent recommended a different approved route
            approved_routes = {p["route"] for p in APP_PAGE_DIRECTORY} | {
                str(entry["route"]) for entry in APPROVED_NAVIGATION_REGISTRY.values()
            }
            for route in sorted(approved_routes, key=len, reverse=True):
                if route != "/" and route in llm_resp.reply:
                    if not observation or observation.route != route:
                        action = DynamicGuideAction(
                            action="navigate",
                            route=route,
                            explanation=llm_resp.reply[:600],
                            expected_outcome=f"Navigates to {route}.",
                            language=locale,
                        )
                        state = GuidanceSessionState(
                            status="GUIDING",
                            goal=goal[:300],
                            current_route=route,
                            page_state_revision=observation.revision if observation else 0,
                            recommended_action=f"Open {route}",
                            expected_outcome=f"Navigates to {route}.",
                        )
                        return NavigationResolution(
                            action=action,
                            guidance_state=state,
                            explanation=llm_resp.reply,
                            status_hint="step",
                        )

            # If loading indicator is active, wait instead of falling back to random buttons
            if _has_loading_indicator(observation):
                return NavigationResolution(
                    action=None,
                    guidance_state=prior_guidance_state,
                    explanation=llm_resp.reply,
                    status_hint="waiting_for_page",
                )

            # If we already completed milestones and LLM returned no next tool call,
            # try feature bridging once (only if a bridging target isn't completed yet);
            # otherwise treat the workflow as completed rather than hijacking the sidebar.
            if completed_set and not llm_resp.proposed_tool_calls:
                bridge = (
                    resolve_bridging_element(observation, goal, completed_set)
                    if observation is not None
                    else None
                )
                if bridge is None:
                    return NavigationResolution(
                        action=None,
                        guidance_state=prior_guidance_state,
                        explanation=llm_resp.reply or "Guided steps completed.",
                        status_hint="completed",
                    )
        except Exception as exc:
            logger.warning("NavigationSubAgent LLM call failed (%s): %s", type(exc).__name__, exc)

        # High-precision semantic fallback ONLY when LLM is unavailable or initial turn needs bridge
        if observation is not None and not _has_loading_indicator(observation):
            match_res = score_and_find_elements(observation, goal)
            interactive_types = {"button", "link", "input", "select", "tab", "checkbox"}
            remaining = [
                m
                for m in match_res.matches
                if m.element_id not in completed_set
                and m.element_type in interactive_types
                and m.enabled
                and "loading" not in m.label.lower()
            ]
            top = (
                remaining[0]
                if remaining
                else resolve_bridging_element(observation, goal, completed_set)
            )
            if top is not None:
                purpose_text = top.purpose.strip().rstrip(".") if top.purpose else ""
                explanation = (
                    f"Select '{top.label}' ({purpose_text})."
                    if purpose_text and purpose_text.lower() != top.label.lower()
                    else f"Select '{top.label}' to proceed with your request."
                )
                action = DynamicGuideAction(
                    action="highlight_element",
                    target_id=top.element_id,
                    route=observation.route,
                    explanation=explanation[:600],
                    expected_outcome=top.expected_outcome or "Opens the next step.",
                    language=locale,
                )
                state = GuidanceSessionState(
                    status="WAITING_FOR_USER",
                    goal=goal[:300],
                    current_route=observation.route,
                    page_state_revision=observation.revision,
                    highlighted_target=top.element_id,
                    recommended_action=f"Interact with {top.label}",
                    expected_outcome=action.expected_outcome,
                    completed_milestones=list(
                        prior_guidance_state.completed_milestones if prior_guidance_state else []
                    ),
                )
                return NavigationResolution(action=action, guidance_state=state, status_hint="step")

        if _has_loading_indicator(observation):
            return NavigationResolution(
                action=None,
                guidance_state=prior_guidance_state,
                explanation="Waiting for the page content to finish loading.",
                status_hint="waiting_for_page",
            )

        return NavigationResolution(
            action=None,
            guidance_state=prior_guidance_state,
            explanation=llm_reply if llm_succeeded else "Unable to locate a matching control yet.",
            status_hint="no_match" if llm_succeeded else "error",
        )
