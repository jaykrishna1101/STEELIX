"""End-to-end A05 Citizen Support Agent conversation, follow-up, and dev_app tests."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen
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
from app.features.ai_support.dev_app import app as dev_app
from app.features.ai_support.memory import BoundedMemoryManager
from app.features.ai_support.orchestrator import CitizenSupportOrchestrator, SupportRateLimiter
from app.features.ai_support.provider import (
    FakeSupportProvider,
    ProposedToolCall,
    SupportLLMResponse,
)
from app.features.ai_support.session_manager import (
    InMemorySupportSessionRepository,
    SupportSessionManager,
)
from app.features.ai_support.telemetry import InMemoryTelemetryEmitter
from app.features.ai_support.tool_registry import SupportToolRegistry


class _AgentTestGateway:
    def __init__(self, owner_id: uuid.UUID) -> None:
        self._owner = owner_id
        self._items = [
            {
                "tracking_ref": "LS-2026-0201",
                "title": "Broken main water pipe",
                "category_name": "Water Supply",
                "department_name": "Water Works",
                "canonical_status": "IN_PROGRESS",
                "status_label": "In Progress",
                "status_group": "in_progress",
                "sla_due_at": "2026-12-09T10:00:00Z",
                "created_at": "2026-12-01T10:00:00Z",
                "status_history": [
                    {
                        "to_status": "IN_PROGRESS",
                        "changed_at": "2026-12-01T12:00:00Z",
                        "citizen_note": "Engineer assigned",
                    }
                ],
            }
        ]

    def list_grievances(self, citizen, *, status_filter="all"):
        return self._items if citizen.user_id == self._owner else []

    def get_grievance_detail(self, citizen, tracking_ref):
        if citizen.user_id != self._owner:
            return None
        return next((i for i in self._items if i["tracking_ref"] == tracking_ref), None)

    def list_notifications(self, citizen, *, limit=10):
        return []


def test_a05_dev_app_health_and_multi_turn_agent_conversation() -> None:
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.com")
    settings = AiSupportSettings(_env_file=None, provider="fake", model="fake-a05")
    repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(repo, settings)
    telemetry = InMemoryTelemetryEmitter()
    tools = SupportToolRegistry(personal_gateway=_AgentTestGateway(citizen.user_id))

    def _agent_responder(req):
        q = req.user_message.lower()
        if "currently have in progress" in q:
            return SupportLLMResponse(
                intent="support.personal_grievance_status",
                confidence_band="high",
                reply="Checking your grievances.",
                language="en",
                proposed_tool_calls=[
                    ProposedToolCall(
                        call_id="c1b",
                        tool_name="personal_grievance_lookup",
                        arguments={},
                    )
                ],
            )
        if "how many" in q:
            return SupportLLMResponse(
                intent="support.personal_grievance_status",
                confidence_band="high",
                reply="Checking your complaint counts.",
                language="en",
                proposed_tool_calls=[
                    ProposedToolCall(
                        call_id="c1",
                        tool_name="personal_grievance_lookup",
                        arguments={"lookup_mode": "summary_counts"},
                    )
                ],
            )
        if "latest" in q or "department" in q or "marathi" in q:
            lang = "mr" if "marathi" in q else req.preferred_language
            return SupportLLMResponse(
                intent="support.personal_grievance_status",
                confidence_band="high",
                reply="Fetching latest grievance.",
                language=lang,
                proposed_tool_calls=[
                    ProposedToolCall(
                        call_id="c2",
                        tool_name="personal_grievance_lookup",
                        arguments={"lookup_mode": "latest"},
                    )
                ],
            )
        if "agent" in q or "human" in q:
            return SupportLLMResponse(
                intent="support.human_handoff",
                confidence_band="high",
                reply="Requesting human handoff.",
                language="en",
                proposed_tool_calls=[
                    ProposedToolCall(
                        call_id="c3",
                        tool_name="human_handoff_request",
                        arguments={
                            "session_id": str(uuid.uuid4()),
                            "consent_to_share_summary": True,
                            "summary": "Citizen wants to speak with a support agent.",
                            "preferred_language": "en",
                            "idempotency_key": "idem-a05-001",
                        },
                    )
                ],
                handoff_recommended=True,
            )
        return SupportLLMResponse(
            intent="support.policy_procedure",
            confidence_band="high",
            reply="Searching LokSuno guides.",
            language="en",
            proposed_tool_calls=[
                ProposedToolCall(
                    call_id="c4",
                    tool_name="knowledge_search",
                    arguments={"query": req.user_message},
                )
            ],
        )

    provider = FakeSupportProvider(_agent_responder)
    orch = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(),
        provider=provider,
        tool_registry=tools,
        telemetry=telemetry,
        rate_limiter=SupportRateLimiter(max_requests=30, window_seconds=60),
    )

    dev_app.dependency_overrides[get_optional_citizen] = lambda: citizen
    dev_app.dependency_overrides[get_support_session_repository] = lambda: repo
    dev_app.dependency_overrides[get_support_session_manager] = lambda: sessions
    dev_app.dependency_overrides[get_support_telemetry] = lambda: telemetry
    dev_app.dependency_overrides[get_support_tool_registry] = lambda: tools
    dev_app.dependency_overrides[get_support_provider] = lambda: provider
    dev_app.dependency_overrides[get_support_orchestrator] = lambda: orch

    try:
        client = TestClient(dev_app)

        # Health endpoint check
        h = client.get("/api/v1/ai/support/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"
        assert h.json()["persistence_backend"] == "degraded_in_memory_dev_only"

        sess = client.post("/api/v1/ai/support/sessions", json={}).json()
        sid = sess["session_id"]

        # Turn 1: Total complaints
        r1 = client.post(
            f"/api/v1/ai/support/sessions/{sid}/messages",
            json={"content": "How many complaints have I submitted?"},
        )
        assert r1.status_code == 200
        assert "1 grievance(s)" in r1.json()["reply"]

        # Turn 1b: Even when LLM omits lookup_mode="summary_counts", count question returns summary
        r1b = client.post(
            f"/api/v1/ai/support/sessions/{sid}/messages",
            json={"content": "How many grievances do I currently have in progress?"},
        )
        assert r1b.status_code == 200
        assert "1 grievance(s)" in r1b.json()["reply"]
        assert "LS-2026-0201" not in r1b.json()["reply"]

        # Turn 2: Follow-up on latest + department
        r2 = client.post(
            f"/api/v1/ai/support/sessions/{sid}/messages",
            json={
                "content": "Tell me more about the latest one and which department is handling it?"
            },
        )
        assert r2.status_code == 200
        assert "LS-2026-0201" in r2.json()["reply"]
        assert "Water Works" in r2.json()["reply"]

        # Turn 3: Language switch follow-up
        r3 = client.post(
            f"/api/v1/ai/support/sessions/{sid}/messages",
            json={"content": "Explain that in Marathi"},
        )
        assert r3.status_code == 200
        assert r3.json()["language"] == "mr"
        assert "LS-2026-0201" in r3.json()["reply"]

        # Turn 4: RAG knowledge search with real citations
        r4 = client.post(
            f"/api/v1/ai/support/sessions/{sid}/messages",
            json={"content": "How do I download my PDF receipt?"},
        )
        assert r4.status_code == 200
        assert len(r4.json()["citations"]) >= 1

        # Turn 5: A06 handoff creates QUEUED ticket with consent
        r5 = client.post(
            f"/api/v1/ai/support/sessions/{sid}/messages",
            json={"content": "Connect me to a human support agent"},
        )
        assert r5.status_code == 200
        assert r5.json()["tool_executions"][0]["status"] == "succeeded"
    finally:
        dev_app.dependency_overrides.clear()


def test_sahayak_section3_timing_reference_and_outcome_awareness() -> None:
    from datetime import date

    from app.features.ai_support.catalog_grounding import sanitize_reference_number_value
    from app.features.ai_support.guardrails import build_system_prompt
    from app.features.ai_support.langgraph_agent import _synthesize_grievance_draft
    from app.features.ai_support.schemas import PrefilledGrievanceDraft
    from app.features.ai_support.skills import compose_skill_prompt_block

    prompt = build_system_prompt("en")
    skill = compose_skill_prompt_block(
        active_task="grievance_drafting",
        include_drafting=True,
        include_navigation=False,
        include_attachments=False,
    )
    assert "Section 3 details" in prompt
    assert "NEVER default to 'today_new'" in prompt
    assert "Incident Date" in skill and "What Would Help Resolve This?" in skill

    ref_today = date(2026, 12, 10)
    # Even if LLM mis-tags duration as today_new, multi-day text corrects it & computes date
    draft = PrefilledGrievanceDraft(
        title="Water pipe leaking",
        description="Water supply pipe leaking in Vazirabad for 2 days.",
        category_id="C003",
        category_name="Water Supply",
        subcategory="Pipeline leakage",
        department_name="Water Supply Department",
        category_hint="Water Supply",
        locality="Vazirabad, Nanded",
        incident_duration="today_new",
        reference_number="none",
        desired_outcome="Repair damaged pipe urgently",
        ready_to_prefill=True,
    )
    enriched = _synthesize_grievance_draft(
        "The water supply pipe is leaking in my area from 2 days",
        existing_draft=draft,
        today_ist=ref_today,
    )
    assert enriched is not None
    assert enriched.incident_date == "2026-12-08"
    assert enriched.incident_duration == "days_1_7"
    assert enriched.reference_number == ""
    assert enriched.desired_outcome == "Repair damaged pipe urgently"
    assert sanitize_reference_number_value("APP-2026-901") == "APP-2026-901"
