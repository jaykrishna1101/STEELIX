"""Tests for A08 Dynamic Application Intelligence, general tools, and held-out unseen tasks."""

from __future__ import annotations

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.features.ai_support.config import AiSupportSettings
from app.features.ai_support.dependencies import (
    get_optional_citizen,
    get_support_orchestrator,
    get_support_provider,
    get_support_session_manager,
    get_support_session_repository,
    get_support_telemetry,
    get_support_tool_registry,
)
from app.features.ai_support.guidance_planner import score_and_find_elements
from app.features.ai_support.memory import BoundedMemoryManager
from app.features.ai_support.orchestrator import CitizenSupportOrchestrator, SupportRateLimiter
from app.features.ai_support.provider import (
    FakeSupportProvider,
    ProposedToolCall,
    SupportLLMResponse,
)
from app.features.ai_support.router import router as ai_support_router
from app.features.ai_support.schemas import (
    ObservedElementPayload,
    ObservedElementRect,
    PrefilledGrievanceDraft,
    SafePageObservationPayload,
    SafeViewportPayload,
)
from app.features.ai_support.session_manager import (
    InMemorySupportSessionRepository,
    SupportSessionManager,
)
from app.features.ai_support.telemetry import InMemoryTelemetryEmitter
from app.features.ai_support.tool_registry import SupportToolRegistry
from app.features.ai_support.tool_validation import ToolExecutionContext


def _sample_observation(
    *, route: str = "/", changed_label: bool = False
) -> SafePageObservationPayload:
    return SafePageObservationPayload(
        revision=2,
        route=route,
        page_title="LokSuno Citizen Portal",
        viewport=SafeViewportPayload(width=1280, height=800, is_mobile=False),
        workflow_stage="grievance_submission_form"
        if "new_grievance" in route
        else "citizen_dashboard",
        elements=[
            ObservedElementPayload(
                element_id="citizen.emergency_112",
                label="Call 112",
                element_type="link",
                enabled=True,
                position_region="top-right",
                rect=ObservedElementRect(x=1140, y=16, width=100, height=36),
                tone_hint="red",
                purpose="Dial national emergency services 112 directly.",
            ),
            ObservedElementPayload(
                element_id="citizen.language_selector",
                label="Portal Language" if changed_label else "Language",
                element_type="select",
                enabled=True,
                position_region="top-right",
                rect=ObservedElementRect(x=980, y=16, width=140, height=36),
                tone_hint="neutral",
                purpose="Switch English, Hindi, or Marathi.",
            ),
            ObservedElementPayload(
                element_id="citizen.submit_grievance",
                label="Submit Grievance",
                element_type="button",
                enabled=False,
                position_region="center",
                rect=ObservedElementRect(x=420, y=620, width=160, height=40),
                tone_hint="green",
                nearby_heading="New Grievance",
                purpose="Submit completed grievance form.",
            ),
            ObservedElementPayload(
                element_id="citizen.custom_new_feature",
                label="Export Ward Summary",
                element_type="button",
                enabled=True,
                position_region="bottom-left",
                rect=ObservedElementRect(x=300, y=680, width=180, height=36),
                tone_hint="neutral",
                nearby_heading="My Grievance",
                purpose="Newly registered feature control.",
            ),
        ],
    )


def test_dynamic_element_discovery_positional_tone_state_and_ambiguity() -> None:
    obs = _sample_observation()

    # Positional + colour reference ("red button in the top-right corner")
    red_top_right = score_and_find_elements(obs, "the red button in the top-right corner")
    assert red_top_right.matches[0].element_id == "citizen.emergency_112"

    # Disabled state reference ("that disabled submit button")
    disabled_btn = score_and_find_elements(obs, "that disabled submit button")
    assert disabled_btn.matches[0].element_id == "citizen.submit_grievance"

    # Ambiguous reference clarifies rather than picking randomly
    amb_obs = SafePageObservationPayload(
        route="/",
        elements=[
            ObservedElementPayload(
                element_id="btn.a",
                label="Details",
                element_type="button",
                position_region="center",
            ),
            ObservedElementPayload(
                element_id="btn.b",
                label="Details",
                element_type="button",
                position_region="center",
            ),
        ],
    )
    amb_res = score_and_find_elements(amb_obs, "Details")
    assert amb_res.ambiguous is True
    assert len(amb_res.matches) == 2

    # Natural-language stopwords must NOT falsely match unrelated sidebar/header links
    noise_obs = SafePageObservationPayload(
        route="/",
        elements=[
            ObservedElementPayload(
                element_id="citizen.language_selector",
                label="Select portal language",
                element_type="select",
                position_region="top-right",
                purpose="Switch the LokSuno portal interface language.",
            ),
            ObservedElementPayload(
                element_id="citizen.nav.profile",
                label="Profile",
                element_type="link",
                position_region="sidebar",
                purpose="Open and edit your citizen profile details.",
            ),
            ObservedElementPayload(
                element_id="citizen.nav.citizen_map",
                label="Map View",
                element_type="link",
                position_region="sidebar",
                purpose="Explore civic map layers.",
            ),
        ],
    )
    unrelated = score_and_find_elements(
        noise_obs, "Can you guide me how I can download my grievance receipt?"
    )
    assert unrelated.matches == []


@pytest.mark.anyio
async def test_held_out_unseen_feature_and_changed_labels_work_with_generic_tools() -> None:
    """Held-out evaluation: unseen feature + changed label works without predefined tour IDs."""
    obs = _sample_observation(changed_label=True)
    registry = SupportToolRegistry()
    ctx = ToolExecutionContext(
        session_id=uuid.uuid4(),
        citizen=None,
        preferred_language="en",
        trace_id="tr_heldout",
        page_observation=obs,
    )

    # 1. Newly registered element discovered dynamically
    found_new = await registry.execute_tool("find_element", {"query": "Export Ward Summary"}, ctx)
    assert found_new.summary.status == "succeeded"
    assert found_new.data["matches"][0]["element_id"] == "citizen.custom_new_feature"

    # 2. Changed label ("Portal Language" instead of "Language") still discovered & highlighted
    found_lang = await registry.execute_tool("find_element", {"query": "language selector"}, ctx)
    assert found_lang.data["matches"][0]["element_id"] == "citizen.language_selector"

    hl = await registry.execute_tool(
        "highlight_element",
        {
            "element_id": "citizen.custom_new_feature",
            "explanation": "Click Export Ward Summary to download the summary.",
            "expected_outcome": "Summary file downloads.",
            "locale": "en",
        },
        ctx,
    )
    assert hl.summary.status == "succeeded"
    assert hl.data["highlighted"] is True
    assert hl.data["dynamic_guide_action"]["target_id"] == "citizen.custom_new_feature"

    # 3. Missing target recovery
    hl_missing = await registry.execute_tool(
        "highlight_element",
        {"element_id": "nonexistent.control", "explanation": "Missing"},
        ctx,
    )
    assert hl_missing.data["highlighted"] is False


def test_stateful_guidance_loop_observe_pause_resume_and_replan() -> None:
    app = FastAPI()
    app.include_router(ai_support_router, prefix="/api/v1")
    settings = AiSupportSettings(_env_file=None, provider="fake", model="fake-a08")
    repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(repo, settings)
    telemetry = InMemoryTelemetryEmitter()
    tools = SupportToolRegistry()

    def _dynamic_agent(req):
        return SupportLLMResponse(
            intent="support.app_navigation",
            confidence_band="high",
            reply="Use the highlighted control.",
            language=req.preferred_language,
            proposed_tool_calls=[
                ProposedToolCall(
                    call_id="c1",
                    tool_name="highlight_element",
                    arguments={
                        "element_id": "citizen.language_selector",
                        "explanation": "Select English, Hindi, or Marathi here.",
                        "expected_outcome": "Route /?view=my_grievances opens.",
                        "locale": req.preferred_language,
                    },
                )
            ],
        )

    provider = FakeSupportProvider(_dynamic_agent)
    orch = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(),
        provider=provider,
        tool_registry=tools,
        telemetry=telemetry,
        rate_limiter=SupportRateLimiter(max_requests=30, window_seconds=60),
    )

    app.dependency_overrides[get_optional_citizen] = lambda: None
    app.dependency_overrides[get_support_session_repository] = lambda: repo
    app.dependency_overrides[get_support_session_manager] = lambda: sessions
    app.dependency_overrides[get_support_telemetry] = lambda: telemetry
    app.dependency_overrides[get_support_tool_registry] = lambda: tools
    app.dependency_overrides[get_support_provider] = lambda: provider
    app.dependency_overrides[get_support_orchestrator] = lambda: orch

    client = TestClient(app)
    sess = client.post("/api/v1/ai/support/sessions", json={}).json()
    sid = sess["session_id"]
    hdrs = {"X-Support-Session-Token": sess["anonymous_session_token"]}

    obs1 = _sample_observation(route="/").model_dump(mode="json")
    msg = client.post(
        f"/api/v1/ai/support/sessions/{sid}/messages",
        json={"content": "Show me the language selector", "page_observation": obs1},
        headers=hdrs,
    )
    assert msg.status_code == 200
    body = msg.json()
    assert body["dynamic_guide_action"]["target_id"] == "citizen.language_selector"
    assert body["guidance_state"]["status"] == "GUIDING"

    # Pause & Resume
    p_res = client.post(
        f"/api/v1/ai/support/sessions/{sid}/guidance/control",
        json={"action": "pause"},
        headers=hdrs,
    )
    assert p_res.json()["status"] == "PAUSED"
    r_res = client.post(
        f"/api/v1/ai/support/sessions/{sid}/guidance/control",
        json={"action": "resume"},
        headers=hdrs,
    )
    assert r_res.json()["status"] == "GUIDING"

    # Unexpected route change triggers VERIFYING / replan_needed
    obs2 = _sample_observation(route="/?view=my_grievances").model_dump(mode="json")
    ob_res = client.post(
        f"/api/v1/ai/support/sessions/{sid}/guidance/observe",
        json={"page_observation": obs2, "user_action_hint": "navigated"},
        headers=hdrs,
    )
    assert ob_res.status_code == 200
    assert ob_res.json()["replan_needed"] is True
    assert ob_res.json()["guidance_state"]["status"] == "VERIFYING"


def test_submission_guidance_drafting_does_not_collide_with_ui_spotlight() -> None:
    app = FastAPI()
    app.include_router(ai_support_router, prefix="/api/v1")
    settings = AiSupportSettings(_env_file=None, provider="fake", model="fake-a08")
    repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(repo, settings)
    telemetry = InMemoryTelemetryEmitter()
    tools = SupportToolRegistry()

    def _responder(req):
        if "Since 10 days" in req.user_message or "Nanded" in req.user_message:
            return SupportLLMResponse(
                intent="support.submission_guidance",
                confidence_band="high",
                clarification_needed=False,
                reply="Prepared your water supply grievance draft.",
                language="en",
                draft_stage="ready_to_prefill",
                client_action="prefill_grievance_form",
                known_facts={
                    "issue": "Limited water supply",
                    "duration": "10 days",
                    "locality": "Vazirabad, Nanded",
                },
                grievance_draft=PrefilledGrievanceDraft(
                    title="Severe limited water supply in Vazirabad residential lane",
                    description=(
                        "Residents in Vazirabad, Nanded have experienced severely restricted water "
                        "supply (only 15 minutes at low pressure) for the past 10 days. Immediate "
                        "restoration of normal municipal water pressure is requested."
                    ),
                    category_hint="Water Supply",
                    category_name="Water Supply",
                    department_name="Water Supply Department",
                    taluka_name="Nanded",
                    locality="Vazirabad, Nanded",
                    ready_to_prefill=True,
                ),
            )
        return SupportLLMResponse(
            intent="support.submission_guidance",
            confidence_band="high",
            clarification_needed=True,
            reply=(
                "I can help draft that. Could you share: (1) Since when is water supply "
                "limited and how severe is it? (2) Should I check your live location, or "
                "which Taluka and street/landmark is this?"
            ),
            language="en",
            draft_stage="gathering_info",
            missing_fields=["duration", "severity", "taluka", "locality"],
            known_facts={"issue": "Limited water supply at house"},
            # Even if a model proposes UI spotlight tools mid-draft, backend locks them out
            proposed_tool_calls=[
                ProposedToolCall(
                    call_id="nav_collision",
                    tool_name="consult_navigation_agent",
                    arguments={"goal": "open grievance form"},
                )
            ],
        )

    provider = FakeSupportProvider(_responder)
    orch = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(),
        provider=provider,
        tool_registry=tools,
        telemetry=telemetry,
        rate_limiter=SupportRateLimiter(max_requests=30, window_seconds=60),
    )

    app.dependency_overrides[get_optional_citizen] = lambda: None
    app.dependency_overrides[get_support_session_repository] = lambda: repo
    app.dependency_overrides[get_support_session_manager] = lambda: sessions
    app.dependency_overrides[get_support_telemetry] = lambda: telemetry
    app.dependency_overrides[get_support_tool_registry] = lambda: tools
    app.dependency_overrides[get_support_provider] = lambda: provider
    app.dependency_overrides[get_support_orchestrator] = lambda: orch

    client = TestClient(app)
    sess = client.post("/api/v1/ai/support/sessions", json={}).json()
    sid = sess["session_id"]
    hdrs = {"X-Support-Session-Token": sess["anonymous_session_token"]}

    obs = _sample_observation(route="/portal").model_dump(mode="json")
    obs["elements"].append(
        ObservedElementPayload(
            element_id="citizen.nav.new_grievance",
            label="Submit Grievance",
            element_type="link",
            purpose="Open the new grievance submission form.",
        ).model_dump(mode="json")
    )
    msg1 = client.post(
        f"/api/v1/ai/support/sessions/{sid}/messages",
        json={
            "content": (
                "Can you help me drafting a grievance form since my house has limited water supply?"
            ),
            "page_observation": obs,
        },
        headers=hdrs,
    )
    assert msg1.status_code == 200
    body1 = msg1.json()
    # Skills must be loaded into system prompt
    assert "[SKILL: grievance_intake_drafting]" in provider.calls[0].system_prompt
    assert "[SKILL: task_arbitration_and_guidance]" in provider.calls[0].system_prompt
    # No collision: UI button spotlight MUST stay suppressed during Q&A drafting
    assert body1["guide_instruction"] is None
    assert body1["dynamic_guide_action"] is None
    assert body1["draft_state"]["active"] is True
    assert body1["draft_state"]["stage"] == "gathering_info"
    assert body1["grievance_draft"] is None

    # Turn 2: Citizen answers grouped questions -> ready_to_prefill without spotlight collision
    msg2 = client.post(
        f"/api/v1/ai/support/sessions/{sid}/messages",
        json={
            "content": "Since 10 days, whole lane in Vazirabad, Nanded",
            "page_observation": obs,
        },
        headers=hdrs,
    )
    assert msg2.status_code == 200
    body2 = msg2.json()
    assert body2["dynamic_guide_action"] is None
    assert body2["client_action"] == "prefill_grievance_form"
    assert body2["draft_state"]["stage"] == "ready_to_prefill"
    assert body2["grievance_draft"]["ready_to_prefill"] is True
    assert body2["grievance_draft"]["department_name"] == "Water Supply Department"


def test_main_agent_queries_navigation_sub_agent_for_semantic_ui_guidance() -> None:
    app = FastAPI()
    app.include_router(ai_support_router, prefix="/api/v1")
    settings = AiSupportSettings(_env_file=None, provider="fake", model="fake-a08")
    repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(repo, settings)
    telemetry = InMemoryTelemetryEmitter()
    tools = SupportToolRegistry()

    def _dual_agent_responder(req):
        if "UI Navigation Sub-Agent" in req.system_prompt:
            return SupportLLMResponse(
                intent="support.app_navigation",
                confidence_band="high",
                clarification_needed=False,
                reply="Click Sign Out at the top right to log out.",
                language="en",
                proposed_tool_calls=[
                    ProposedToolCall(
                        call_id="nav1",
                        tool_name="highlight_element",
                        arguments={
                            "element_id": "dom.button.sign_out",
                            "explanation": "Click Sign Out to log out safely.",
                            "expected_outcome": "You are signed out of LokSuno.",
                        },
                    )
                ],
            )
        return SupportLLMResponse(
            intent="support.general_help",
            confidence_band="high",
            clarification_needed=False,
            reply="Let me highlight the Sign Out button for you.",
            language="en",
            proposed_tool_calls=[
                ProposedToolCall(
                    call_id="c1",
                    tool_name="consult_navigation_agent",
                    arguments={"goal": "log out of the website"},
                )
            ],
        )

    provider = FakeSupportProvider(_dual_agent_responder)
    orch = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(),
        provider=provider,
        tool_registry=tools,
        telemetry=telemetry,
        rate_limiter=SupportRateLimiter(max_requests=30, window_seconds=60),
    )

    app.dependency_overrides[get_optional_citizen] = lambda: None
    app.dependency_overrides[get_support_session_repository] = lambda: repo
    app.dependency_overrides[get_support_session_manager] = lambda: sessions
    app.dependency_overrides[get_support_telemetry] = lambda: telemetry
    app.dependency_overrides[get_support_tool_registry] = lambda: tools
    app.dependency_overrides[get_support_provider] = lambda: provider
    app.dependency_overrides[get_support_orchestrator] = lambda: orch

    client = TestClient(app)
    sess = client.post("/api/v1/ai/support/sessions", json={}).json()
    sid = sess["session_id"]
    hdrs = {"X-Support-Session-Token": sess["anonymous_session_token"]}

    obs = _sample_observation(route="/portal").model_dump(mode="json")
    obs["elements"].append(
        ObservedElementPayload(
            element_id="dom.button.sign_out",
            label="Sign Out",
            element_type="button",
            position_region="top-right",
        ).model_dump(mode="json")
    )
    msg = client.post(
        f"/api/v1/ai/support/sessions/{sid}/messages",
        json={"content": "Hey can you help me log out the website.", "page_observation": obs},
        headers=hdrs,
    )
    assert msg.status_code == 200
    body = msg.json()
    assert body["dynamic_guide_action"]["action"] == "highlight_element"
    assert body["dynamic_guide_action"]["target_id"] == "dom.button.sign_out"


def test_langgraph_two_step_receipt_workflow_persists_and_survives_async_load() -> None:
    app = FastAPI()
    app.include_router(ai_support_router, prefix="/api/v1")
    settings = AiSupportSettings(_env_file=None, provider="fake", model="fake-a08")
    repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(repo, settings)
    telemetry = InMemoryTelemetryEmitter()
    tools = SupportToolRegistry()

    def _langgraph_responder(req):
        if "UI Navigation Sub-Agent" in req.system_prompt:
            completed_line = (
                req.system_prompt.split("Completed element IDs so far:", 1)[1].splitlines()[0]
                if "Completed element IDs so far:" in req.system_prompt
                else ""
            )
            if "citizen.nav.my_grievances" in completed_line:
                if "citizen.download_receipt" in req.system_prompt and (
                    "id=citizen.download_receipt" in req.system_prompt
                    and "ALREADY_COMPLETED"
                    not in req.system_prompt.split("id=citizen.download_receipt")[1].splitlines()[0]
                ):
                    return SupportLLMResponse(
                        intent="support.app_navigation",
                        confidence_band="high",
                        reply="Click Download PDF Receipt to save your receipt.",
                        language=req.preferred_language,
                        proposed_tool_calls=[
                            ProposedToolCall(
                                call_id="nav2",
                                tool_name="highlight_element",
                                arguments={
                                    "element_id": "citizen.download_receipt",
                                    "explanation": "Click Download PDF Receipt.",
                                    "expected_outcome": "PDF receipt downloads.",
                                },
                            )
                        ],
                    )
                if "id=citizen.download_receipt" in req.system_prompt:
                    return SupportLLMResponse(
                        intent="support.app_navigation",
                        confidence_band="high",
                        reply="GOAL_COMPLETED",
                        language=req.preferred_language,
                        proposed_tool_calls=[],
                    )
                return SupportLLMResponse(
                    intent="support.app_navigation",
                    confidence_band="medium",
                    reply="Waiting for grievances list.",
                    language=req.preferred_language,
                    proposed_tool_calls=[],
                )
            return SupportLLMResponse(
                intent="support.app_navigation",
                confidence_band="high",
                reply="Click My Grievances in the sidebar first.",
                language=req.preferred_language,
                proposed_tool_calls=[
                    ProposedToolCall(
                        call_id="nav1",
                        tool_name="highlight_element",
                        arguments={
                            "element_id": "citizen.nav.my_grievances",
                            "explanation": "Click My Grievances in the sidebar.",
                            "expected_outcome": "My Grievances opens.",
                        },
                    )
                ],
            )
        return SupportLLMResponse(
            intent="support.app_navigation",
            confidence_band="high",
            reply="Let me guide you step by step.",
            language=req.preferred_language,
            proposed_tool_calls=[
                ProposedToolCall(
                    call_id="c1",
                    tool_name="consult_navigation_agent",
                    arguments={"goal": req.user_message},
                )
            ],
        )

    provider = FakeSupportProvider(_langgraph_responder)
    orch = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(),
        provider=provider,
        tool_registry=tools,
        telemetry=telemetry,
        rate_limiter=SupportRateLimiter(max_requests=30, window_seconds=60),
    )
    app.dependency_overrides[get_optional_citizen] = lambda: None
    app.dependency_overrides[get_support_session_repository] = lambda: repo
    app.dependency_overrides[get_support_session_manager] = lambda: sessions
    app.dependency_overrides[get_support_telemetry] = lambda: telemetry
    app.dependency_overrides[get_support_tool_registry] = lambda: tools
    app.dependency_overrides[get_support_provider] = lambda: provider
    app.dependency_overrides[get_support_orchestrator] = lambda: orch

    client = TestClient(app)
    sess = client.post("/api/v1/ai/support/sessions", json={}).json()
    sid = sess["session_id"]
    hdrs = {"X-Support-Session-Token": sess["anonymous_session_token"]}

    # Step 1: Turn 1 must persist guidance goal & target atomically in session
    obs_dash = _sample_observation(route="/portal").model_dump(mode="json")
    obs_dash["elements"].append(
        ObservedElementPayload(
            element_id="citizen.nav.my_grievances",
            label="My Grievances",
            element_type="link",
            position_region="sidebar",
        ).model_dump(mode="json")
    )
    m_res = client.post(
        f"/api/v1/ai/support/sessions/{sid}/messages",
        json={
            "content": "Guide me through how to download my grievance receipt",
            "page_observation": obs_dash,
        },
        headers=hdrs,
    )
    assert m_res.status_code == 200
    assert m_res.json()["dynamic_guide_action"]["target_id"] == "citizen.nav.my_grievances"

    # Step 2a: User clicks My Grievances while list is still loading -> stays REPLANNING
    obs_loading = _sample_observation(route="/portal?view=my_grievances").model_dump(mode="json")
    obs_loading["elements"] = [
        ObservedElementPayload(
            element_id="citizen.nav.my_grievances",
            label="My Grievances",
            element_type="link",
            position_region="sidebar",
        ).model_dump(mode="json"),
        ObservedElementPayload(
            element_id="dom.status.loading",
            label="Loading grievances...",
            element_type="status",
            position_region="center",
        ).model_dump(mode="json"),
    ]
    ob1 = client.post(
        f"/api/v1/ai/support/sessions/{sid}/guidance/observe",
        json={
            "page_observation": obs_loading,
            "user_action_hint": "clicked:citizen.nav.my_grievances",
        },
        headers=hdrs,
    )
    assert ob1.status_code == 200
    assert ob1.json()["guidance_state"]["status"] == "REPLANNING"

    # Step 2b: Grievances finish loading -> automatically highlights citizen.download_receipt
    obs_loaded = _sample_observation(route="/portal?view=my_grievances").model_dump(mode="json")
    obs_loaded["elements"] = [
        ObservedElementPayload(
            element_id="citizen.nav.my_grievances",
            label="My Grievances",
            element_type="link",
            position_region="sidebar",
        ).model_dump(mode="json"),
        ObservedElementPayload(
            element_id="citizen.download_receipt",
            label="Download PDF Receipt",
            element_type="button",
            position_region="center",
        ).model_dump(mode="json"),
    ]
    ob2 = client.post(
        f"/api/v1/ai/support/sessions/{sid}/guidance/observe",
        json={"page_observation": obs_loaded},
        headers=hdrs,
    )
    assert ob2.status_code == 200
    assert ob2.json()["guidance_state"]["status"] == "WAITING_FOR_USER"
    assert ob2.json()["dynamic_guide_action"]["target_id"] == "citizen.download_receipt"

    # Step 3: User clicks citizen.download_receipt -> MUST complete cleanly, NOT hijack sidebar!
    obs_loaded["elements"].extend(
        [
            ObservedElementPayload(
                element_id="citizen.language_selector",
                label="Select portal language",
                element_type="select",
                position_region="top-right",
                purpose="Switch the LokSuno portal interface language.",
            ).model_dump(mode="json"),
            ObservedElementPayload(
                element_id="citizen.nav.profile",
                label="Profile",
                element_type="link",
                position_region="sidebar",
                purpose="Open and edit your citizen profile details.",
            ).model_dump(mode="json"),
        ]
    )
    ob3 = client.post(
        f"/api/v1/ai/support/sessions/{sid}/guidance/observe",
        json={
            "page_observation": obs_loaded,
            "user_action_hint": "clicked:citizen.download_receipt",
        },
        headers=hdrs,
    )
    assert ob3.status_code == 200
    assert ob3.json()["guidance_state"]["status"] == "COMPLETED"
    assert ob3.json()["dynamic_guide_action"]["action"] == "complete"


def test_unified_langgraph_agent_drafts_catalog_grounded_grievance_and_navigates() -> None:
    """Unified LangGraph agent combines catalog lookup, interactive DOM highlight, and drafting."""
    app = FastAPI()
    app.include_router(ai_support_router, prefix="/api/v1")
    settings = AiSupportSettings(_env_file=None, provider="fake", model="fake-a08")
    repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(repo, settings)
    telemetry = InMemoryTelemetryEmitter()
    tools = SupportToolRegistry()

    def unified_responder(req):
        if "ALL APPLICATION PAGES:" in req.system_prompt:
            return SupportLLMResponse(
                intent="support.submission_guidance",
                confidence_band="high",
                reply="Click New Grievance in the sidebar to submit.",
                language=req.preferred_language,
                proposed_tool_calls=[
                    ProposedToolCall(
                        call_id="nav_hl",
                        tool_name="highlight_element",
                        arguments={
                            "element_id": "citizen.nav.new_grievance",
                            "explanation": "Click New Grievance to open your pre-filled form.",
                            "expected_outcome": "Grievance submission form opens.",
                        },
                    )
                ],
            )
        lower = req.user_message.lower()
        if "lookup" in lower or "category" in lower:
            return SupportLLMResponse(
                intent="support.department_service_info",
                confidence_band="high",
                reply=(
                    "Street Lighting & Electricity falls under the "
                    "Electricity Distribution Department."
                ),
                language=req.preferred_language,
                proposed_tool_calls=[
                    ProposedToolCall(
                        call_id="cat1",
                        tool_name="lookup_grievance_categories",
                        arguments={"query": "fallen electric pole"},
                    )
                ],
                suggested_topic_ids=["departments_catalog"],
            )
        return SupportLLMResponse(
            intent="support.submission_guidance",
            confidence_band="high",
            reply=(
                "I am sorry about the fallen electric pole hazard. I have prepared a draft "
                "and highlighted New Grievance so you can review and submit it right away."
            ),
            language=req.preferred_language,
            proposed_tool_calls=[
                ProposedToolCall(
                    call_id="nav1",
                    tool_name="consult_navigation_agent",
                    arguments={"goal": "submit new grievance"},
                )
            ],
            suggested_topic_ids=["submit_grievance"],
        )

    provider = FakeSupportProvider(unified_responder)
    orch = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(),
        provider=provider,
        tool_registry=tools,
        telemetry=telemetry,
        rate_limiter=SupportRateLimiter(max_requests=30, window_seconds=60),
    )
    app.dependency_overrides[get_optional_citizen] = lambda: None
    app.dependency_overrides[get_support_session_repository] = lambda: repo
    app.dependency_overrides[get_support_session_manager] = lambda: sessions
    app.dependency_overrides[get_support_telemetry] = lambda: telemetry
    app.dependency_overrides[get_support_tool_registry] = lambda: tools
    app.dependency_overrides[get_support_provider] = lambda: provider
    app.dependency_overrides[get_support_orchestrator] = lambda: orch

    client = TestClient(app)
    ses = client.post("/api/v1/ai/support/sessions", json={})
    sid = ses.json()["session_id"]
    hdrs = {"X-Support-Session-Token": ses.json()["anonymous_session_token"]}

    # 1. Database/catalog lookup tool works inside LangGraph
    cat_res = client.post(
        f"/api/v1/ai/support/sessions/{sid}/messages",
        json={"content": "Which category covers a fallen electric pole?"},
        headers=hdrs,
    )
    assert cat_res.status_code == 200
    cat_tools = [t["tool_name"] for t in cat_res.json()["tool_executions"]]
    assert "lookup_grievance_categories" in cat_tools

    # 2. Civic hardship report produces BOTH catalog-grounded grievance_draft AND live spotlight
    obs = _sample_observation(route="/portal").model_dump(mode="json")
    obs["elements"].append(
        ObservedElementPayload(
            element_id="citizen.nav.new_grievance",
            label="New Grievance",
            element_type="link",
            position_region="sidebar",
            purpose="Open the form to file a new grievance.",
        ).model_dump(mode="json")
    )
    draft_res = client.post(
        f"/api/v1/ai/support/sessions/{sid}/messages",
        json={
            "content": "An electric pole has fallen in my street near Biloli",
            "page_observation": obs,
        },
        headers=hdrs,
    )
    assert draft_res.status_code == 200
    body = draft_res.json()
    draft = body["grievance_draft"]
    assert draft is not None
    assert draft["category_id"] == "C010"
    assert draft["category_name"] == "Street Lighting and Electricity"
    assert draft["department_name"] == "Electricity Distribution Department"
    assert draft["taluka_hint"] == "Biloli"
    assert len(draft["description"]) > 50
    assert body["dynamic_guide_action"]["target_id"] == "citizen.nav.new_grievance"

    # 3. Session fetch exposes persisted conversation_state cleanly
    get_ses = client.get(f"/api/v1/ai/support/sessions/{sid}", headers=hdrs)
    assert get_ses.status_code == 200
    assert get_ses.json()["conversation_state"] is not None


def test_deterministic_catalog_grounding_resolves_department_and_jurisdiction() -> None:
    from app.features.ai_support.catalog_grounding import (
        CatalogCategoryEntry,
        CatalogJurisdictionEntry,
        CatalogSnapshot,
        ground_grievance_draft,
    )

    snapshot = CatalogSnapshot(
        categories=(
            CatalogCategoryEntry(
                category_id="C003",
                category_name="Water Supply",
                subcategory="Irregular water supply",
                department_code="D002",
                department_name="Water Supply Department",
                sla_days=3,
                default_priority="HIGH",
            ),
        ),
        jurisdictions=(
            CatalogJurisdictionEntry(
                id="00000000-0000-4000-8000-000000000101",
                jurisdiction_code="NANDED_TALUKA",
                name="Nanded",
                jurisdiction_level="TALUKA",
            ),
        ),
    )
    raw = PrefilledGrievanceDraft(
        title="Limited residential water supply for 10 days",
        description="Low pressure water supply in Vazirabad residential lane.",
        category_hint="Water Supply irregular water supply",
        locality="Vazirabad, Nanded",
        ready_to_prefill=True,
    )
    grounded = ground_grievance_draft(raw, snapshot)
    assert grounded.category_id == "C003"
    assert grounded.category_name == "Water Supply"
    assert grounded.subcategory == "Irregular water supply"
    assert grounded.department_name == "Water Supply Department"
    assert grounded.jurisdiction_id == "00000000-0000-4000-8000-000000000101"
    assert grounded.taluka_name == "Nanded"

    # Placeholder localities like "Current GPS Location" MUST be scrubbed blank
    placeholder_raw = raw.model_copy(update={"locality": "Current GPS Location"})
    scrubbed = ground_grievance_draft(placeholder_raw, snapshot)
    assert scrubbed.locality == ""


@pytest.mark.anyio
async def test_request_user_location_tool_waits_for_permission_and_handles_denial() -> None:
    from app.features.ai_support.schemas import ClientSupportContext

    registry = SupportToolRegistry()
    # 1. Not yet queried -> asks client browser permission first
    res_ask = await registry.execute_tool(
        "request_user_location",
        {"reason": "Locate grievance address"},
        ToolExecutionContext(
            session_id=uuid.uuid4(),
            citizen=None,
            preferred_language="en",
            trace_id="tr_loc_ask",
        ),
    )
    assert res_ask.summary.status == "succeeded"
    assert res_ask.data["location_status"] == "awaiting_user_permission"

    # 2. Rejected by citizen -> returns denial + instruction to keep blank & fill manually
    res_denied = await registry.execute_tool(
        "request_user_location",
        {"reason": "Locate grievance address"},
        ToolExecutionContext(
            session_id=uuid.uuid4(),
            citizen=None,
            preferred_language="en",
            trace_id="tr_loc_deny",
            client_context=ClientSupportContext(gps_available=False),
        ),
    )
    assert res_denied.summary.status == "succeeded"
    assert res_denied.data["location_status"] == "denied"
    assert res_denied.data["locality"] == ""
    assert "fill it manually" in res_denied.data["instruction"].lower()


@pytest.mark.anyio
async def test_lookup_landmark_address_preserves_local_alias_alongside_official_road(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.features.ai_support.catalog_grounding import format_dual_landmark_locality
    from app.schemas.citizen import ForwardGeocodeResponse, GeocodingResultItem

    assert (
        format_dual_landmark_locality("Chota Bazaar", "Pelwara Road, National Highway 57")
        == "Chota Bazaar (Map: Pelwara Road, National Highway 57)"
    )

    def _fake_forward_geocode(query, settings, *, limit=5, language="en"):
        return ForwardGeocodeResponse(
            provider="nominatim",
            query=query,
            cached=False,
            results=[
                GeocodingResultItem(
                    provider="nominatim",
                    display_address="Pelwara Road, National Highway 57, Nanded, Maharashtra",
                    locality_hint="Pelwara Road, National Highway 57",
                    latitude=19.155,
                    longitude=77.311,
                    place_type="highway/primary",
                    importance=0.6,
                )
            ],
        )

    monkeypatch.setattr(
        "app.services.geocoding_service.forward_geocode_address",
        _fake_forward_geocode,
    )
    registry = SupportToolRegistry()
    res = await registry.execute_tool(
        "lookup_landmark_address",
        {"query": "Chota Bazaar Nanded", "local_name": "Chota Bazaar", "taluka_hint": "Nanded"},
        ToolExecutionContext(
            session_id=uuid.uuid4(),
            citizen=None,
            preferred_language="en",
            trace_id="tr_lm_1",
        ),
    )
    assert res.summary.status == "succeeded"
    assert res.data["found"] is True
    assert res.data["local_name"] == "Chota Bazaar"
    assert (
        res.data["combined_locality_suggestion"]
        == "Chota Bazaar (Map: Pelwara Road, National Highway 57)"
    )
