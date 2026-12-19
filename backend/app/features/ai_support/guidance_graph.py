"""GuidanceLoop LangGraph runner and DOM observation helpers for AI Support."""

from __future__ import annotations

import logging
from typing import Any, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.features.ai_support.app_navigator_agent import NavigationResolution, NavigationSubAgent
from app.features.ai_support.guidance_planner import evaluate_guidance_progress
from app.features.ai_support.provider import (
    SupportLLMProvider,
)
from app.features.ai_support.schemas import (
    DynamicGuideAction,
    GuidanceObserveResponse,
    GuidanceSessionState,
    SafePageObservationPayload,
    SupportedLocale,
    SupportSessionRecord,
)
from app.features.ai_support.session_manager import SupportSessionManager

logger = logging.getLogger(__name__)


def _format_live_elements_prompt(obs: SafePageObservationPayload) -> str:
    """Format up to 60 live DOM elements, putting main-content actions first so none get lost."""
    main_els = [e for e in obs.elements if e.position_region != "sidebar"]
    nav_els = [e for e in obs.elements if e.position_region == "sidebar"]
    ordered = (main_els + nav_els)[:60]
    el_summary = "; ".join(
        f"{e.element_id}({e.element_type},{e.position_region},{e.tone_hint},"
        f"{'enabled' if e.enabled else 'disabled'}):{e.label}"
        for e in ordered
    )
    return (
        f"Live page: route={obs.route}, stage={obs.workflow_stage}, "
        f"dialogs={obs.open_dialogs}, visible_elements=[{el_summary}]."
    )


def _detect_loading_state(obs: SafePageObservationPayload) -> bool:
    """Detect active async loading indicators in the observed page DOM."""
    if any("loading" in (dlg or "").lower() for dlg in obs.open_dialogs):
        return True
    for el in obs.elements:
        lbl = el.label.lower()
        if "loading" in lbl or "fetching" in lbl or el.element_id.endswith("_loading"):
            return True
    return False


class GuidanceLoopGraphState(TypedDict, total=False):
    """Typed LangGraph state for multi-step live DOM guidance observation & replanning."""

    session: SupportSessionRecord
    observation: SafePageObservationPayload
    user_action_hint: str | None
    locale: SupportedLocale

    cur_state: GuidanceSessionState
    clicked_id: str | None
    loading_detected: bool
    route_changed: bool
    next_state: GuidanceSessionState
    action: DynamicGuideAction | None
    replan_needed: bool
    needs_next_step: bool
    response: GuidanceObserveResponse


class GuidanceLoopLangGraphRunner:
    """Compiled LangGraph state machine for multi-step UI guidance observation & replanning."""

    def __init__(
        self,
        *,
        session_manager: SupportSessionManager,
        provider: SupportLLMProvider,
    ) -> None:
        self._sessions = session_manager
        self._navigator = NavigationSubAgent(provider)
        self._checkpointer = MemorySaver()
        self._graph = self._compile_graph()

    def _compile_graph(self):
        graph = StateGraph(GuidanceLoopGraphState)
        graph.add_node("ingest_observation", self._node_ingest_observation)
        graph.add_node("evaluate_progress", self._node_evaluate_progress)
        graph.add_node("plan_next_step", self._node_plan_next_step)
        graph.add_node("commit_guidance", self._node_commit_guidance)

        graph.add_edge(START, "ingest_observation")
        graph.add_edge("ingest_observation", "evaluate_progress")
        graph.add_conditional_edges(
            "evaluate_progress",
            self._route_after_evaluate,
            {"plan": "plan_next_step", "commit": "commit_guidance"},
        )
        graph.add_edge("plan_next_step", "commit_guidance")
        graph.add_edge("commit_guidance", END)

        return graph.compile(checkpointer=self._checkpointer)

    def _route_after_evaluate(self, state: GuidanceLoopGraphState) -> str:
        if state.get("needs_next_step") and state.get("action") is None:
            cur_state = state["cur_state"]
            if cur_state.goal:
                return "plan"
        return "commit"

    async def _node_ingest_observation(self, state: GuidanceLoopGraphState) -> dict[str, Any]:
        session = state["session"]
        observation = state["observation"]
        hint = state.get("user_action_hint")
        cur_state = session.conversation_state.guidance_state

        clicked_id: str | None = None
        if hint:
            actions = [*cur_state.observed_actions, hint][-20:]
            milestones = list(cur_state.completed_milestones)
            if hint.startswith("clicked:"):
                clicked_id = hint.split(":", 1)[1].strip()
                if clicked_id and clicked_id not in milestones:
                    milestones.append(clicked_id)
            cur_state = cur_state.model_copy(
                update={"observed_actions": actions, "completed_milestones": milestones[-20:]}
            )

        loading_detected = _detect_loading_state(observation)
        route_changed = observation.route != cur_state.current_route
        return {
            "cur_state": cur_state,
            "clicked_id": clicked_id,
            "loading_detected": loading_detected,
            "route_changed": route_changed,
        }

    async def _node_evaluate_progress(self, state: GuidanceLoopGraphState) -> dict[str, Any]:
        cur_state = state["cur_state"]
        observation = state["observation"]
        locale = state["locale"]
        clicked_id = state.get("clicked_id")
        route_changed = state.get("route_changed", False)

        next_state, action, replan = evaluate_guidance_progress(
            cur_state,
            observation,
            locale=locale,
        )
        needs_next_step = bool(
            clicked_id
            or (replan and route_changed)
            or (
                cur_state.status in {"GUIDING", "REPLANNING", "VERIFYING"}
                and cur_state.highlighted_target is None
            )
        )
        return {
            "next_state": next_state,
            "action": action,
            "replan_needed": replan,
            "needs_next_step": needs_next_step,
        }

    async def _node_plan_next_step(self, state: GuidanceLoopGraphState) -> dict[str, Any]:
        cur_state = state["cur_state"]
        next_state = state["next_state"]
        observation = state["observation"]
        locale = state["locale"]
        clicked_id = state.get("clicked_id")
        loading_detected = state.get("loading_detected", False)

        nav_res: NavigationResolution = await self._navigator.resolve(
            goal=cur_state.goal or "",
            locale=locale,
            observation=observation,
            prior_guidance_state=next_state,
        )
        if (
            nav_res.action is not None
            and nav_res.action.target_id not in cur_state.completed_milestones
        ):
            # Preserve VERIFYING on unexpected route change without an explicit target click
            next_status = (
                "WAITING_FOR_USER"
                if (clicked_id or cur_state.status in {"REPLANNING", "VERIFYING"})
                else next_state.status
            )
            updated_state = next_state.model_copy(
                update={
                    "status": next_status,
                    "highlighted_target": nav_res.action.target_id,
                    "recommended_action": nav_res.action.explanation[:240],
                    "expected_outcome": nav_res.action.expected_outcome,
                    "retry_count": 0,
                }
            )
            return {"action": nav_res.action, "next_state": updated_state}

        if nav_res.status_hint == "completed":
            updated_state = next_state.model_copy(
                update={"status": "COMPLETED", "highlighted_target": None, "retry_count": 0}
            )
            return {
                "next_state": updated_state,
                "action": DynamicGuideAction(
                    action="complete",
                    explanation=(nav_res.explanation or "Guided steps completed.")[:600],
                    language=locale,
                ),
            }

        if clicked_id or cur_state.status in {"REPLANNING", "VERIFYING"}:
            # Wait patiently while the destination view is loading over the network
            if loading_detected or nav_res.status_hint == "waiting_for_page":
                updated_state = next_state.model_copy(
                    update={
                        "status": "REPLANNING",
                        "highlighted_target": None,
                        "retry_count": min(cur_state.retry_count + 1, 4),
                    }
                )
                return {"next_state": updated_state}

            retries = cur_state.retry_count + 1
            if retries >= 8:
                if cur_state.completed_milestones:
                    updated_state = next_state.model_copy(
                        update={"status": "COMPLETED", "highlighted_target": None, "retry_count": 0}
                    )
                    return {
                        "next_state": updated_state,
                        "action": DynamicGuideAction(
                            action="complete",
                            explanation="Guided workflow completed on the current screen.",
                            language=locale,
                        ),
                    }
                updated_state = next_state.model_copy(
                    update={"status": "BLOCKED", "highlighted_target": None, "retry_count": 0}
                )
                return {
                    "next_state": updated_state,
                    "action": DynamicGuideAction(
                        action="stop",
                        explanation=(
                            nav_res.explanation
                            or "Could not locate the next control for your request on this page."
                        )[:600],
                        language=locale,
                    ),
                }

            updated_state = next_state.model_copy(
                update={
                    "status": "REPLANNING",
                    "highlighted_target": None,
                    "retry_count": retries,
                }
            )
            return {"next_state": updated_state}

        return {}

    async def _node_commit_guidance(self, state: GuidanceLoopGraphState) -> dict[str, Any]:
        session = state["session"]
        next_state = state["next_state"]
        action = state.get("action")
        replan = state.get("replan_needed", False)

        updated_conv = session.conversation_state.model_copy(update={"guidance_state": next_state})
        self._sessions.append_turn_messages(
            session,
            new_messages=[],
            updated_state=updated_conv,
            preferred_language=session.preferred_language,
        )
        return {
            "response": GuidanceObserveResponse(
                guidance_state=next_state,
                dynamic_guide_action=action,
                replan_needed=replan,
            )
        }

    async def observe(
        self,
        *,
        session: SupportSessionRecord,
        observation: SafePageObservationPayload,
        user_action_hint: str | None,
    ) -> GuidanceObserveResponse:
        config = {"configurable": {"thread_id": f"guide:{session.session_id}"}}
        result = await self._graph.ainvoke(
            {
                "session": session,
                "observation": observation,
                "user_action_hint": user_action_hint,
                "locale": session.preferred_language,
            },
            config=config,
        )
        return result["response"]
