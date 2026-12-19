"""Tests for A03 Personal Grievance Tools: RLS/owner isolation, filters, and privacy."""

from __future__ import annotations

import uuid

import pytest

from app.core.auth import AuthenticatedCitizen
from app.features.ai_support.config import AiSupportSettings
from app.features.ai_support.memory import BoundedMemoryManager
from app.features.ai_support.orchestrator import CitizenSupportOrchestrator, SupportRateLimiter
from app.features.ai_support.personal_tools import format_personal_grievance_card
from app.features.ai_support.provider import (
    FakeSupportProvider,
    ProposedToolCall,
    SupportLLMResponse,
)
from app.features.ai_support.schemas import (
    CreateSupportSessionRequest,
    SendSupportMessageRequest,
)
from app.features.ai_support.session_manager import (
    InMemorySupportSessionRepository,
    SupportSessionManager,
)
from app.features.ai_support.telemetry import InMemoryTelemetryEmitter
from app.features.ai_support.tool_registry import SupportToolRegistry
from app.features.ai_support.tool_validation import ToolExecutionContext


class _SyntheticPersonalGateway:
    """Owner-isolated synthetic gateway mimicking RLS + private-field exclusion."""

    def __init__(self, owner_a: uuid.UUID, owner_b: uuid.UUID) -> None:
        self._records: dict[uuid.UUID, list[dict]] = {
            owner_a: [
                {
                    "tracking_ref": "LS-2026-0101",
                    "title": "Water pipeline leakage",
                    "category_name": "Water Supply",
                    "subcategory": "Pipe Leak",
                    "department_name": "Water Works",
                    "taluka_name": "Nanded",
                    "locality": "Vazirabad",
                    "canonical_status": "IN_PROGRESS",
                    "status_label": "In Progress",
                    "status_group": "in_progress",
                    "sla_days": 7,
                    "sla_due_at": "2026-12-10T10:00:00Z",
                    "created_at": "2026-12-01T09:00:00Z",
                    "updated_at": "2026-12-01T12:00:00Z",
                    # Simulated sensitive fields that MUST be stripped:
                    "internal_notes": "OFFICER_ONLY_SECRET_NOTE",
                    "location": {"latitude": 19.15, "longitude": 77.31},
                    "attachments": [{"signed_url": "https://private.example/secret.jpg"}],
                    "status_history": [
                        {
                            "to_status": "SUBMITTED",
                            "changed_at": "2026-12-01T09:00:00Z",
                            "citizen_note": "Submitted online",
                        },
                        {
                            "to_status": "NEEDS_CLARIFICATION",
                            "changed_at": "2026-12-01T11:00:00Z",
                            "citizen_note": "Please confirm nearest landmark",
                        },
                    ],
                },
                {
                    "tracking_ref": "LS-2026-0088",
                    "title": "Streetlight out",
                    "category_name": "Street Lighting",
                    "subcategory": "Bulb",
                    "department_name": "Electrical",
                    "taluka_name": "Nanded",
                    "locality": "Cidco",
                    "canonical_status": "RESOLVED",
                    "status_label": "Resolved",
                    "status_group": "resolved",
                    "sla_days": None,
                    "sla_due_at": None,
                    "created_at": "2026-11-15T09:00:00Z",
                    "updated_at": "2026-11-20T12:00:00Z",
                    "status_history": [],
                },
            ],
            owner_b: [
                {
                    "tracking_ref": "LS-2026-9999",
                    "title": "Citizen B Private Complaint",
                    "category_name": "Sanitation",
                    "department_name": "Health",
                    "canonical_status": "SUBMITTED",
                    "status_label": "Submitted",
                    "created_at": "2026-12-01T08:00:00Z",
                }
            ],
        }

    def list_grievances(self, citizen: AuthenticatedCitizen, *, status_filter: str = "all"):
        items = list(self._records.get(citizen.user_id, []))
        if status_filter != "all":
            items = [i for i in items if i.get("status_group") == status_filter]
        return items

    def get_grievance_detail(self, citizen: AuthenticatedCitizen, tracking_ref: str):
        for item in self._records.get(citizen.user_id, []):
            if item.get("tracking_ref") == tracking_ref:
                return item
        return None

    def list_notifications(self, citizen: AuthenticatedCitizen, *, limit: int = 10):
        return [
            {
                "notification_id": "n1",
                "title": "Status Updated",
                "body": "Inspection scheduled",
                "is_read": False,
                "created_at": "2026-12-01T12:00:00Z",
            }
        ]


@pytest.mark.anyio
async def test_a03_owner_isolation_filters_missing_sla_and_private_field_exclusion() -> None:
    owner_a = uuid.uuid4()
    owner_b = uuid.uuid4()
    empty_owner = uuid.uuid4()
    gateway = _SyntheticPersonalGateway(owner_a, owner_b)
    registry = SupportToolRegistry(personal_gateway=gateway)

    ctx_a = ToolExecutionContext(
        session_id=uuid.uuid4(),
        citizen=AuthenticatedCitizen(user_id=owner_a, email="a@example.com"),
        preferred_language="en",
        trace_id="tr_a",
    )
    ctx_b = ToolExecutionContext(
        session_id=uuid.uuid4(),
        citizen=AuthenticatedCitizen(user_id=owner_b, email="b@example.com"),
        preferred_language="en",
        trace_id="tr_b",
    )
    ctx_empty = ToolExecutionContext(
        session_id=uuid.uuid4(),
        citizen=AuthenticatedCitizen(user_id=empty_owner, email="empty@example.com"),
        preferred_language="en",
        trace_id="tr_e",
    )

    # 1. Cross-citizen denial: Citizen B cannot access Citizen A's LS-2026-0101
    res_cross = await registry.execute_tool(
        "personal_grievance_lookup",
        {"lookup_mode": "by_reference", "tracking_ref": "LS-2026-0101"},
        ctx_b,
    )
    assert res_cross.summary.status == "succeeded"
    assert res_cross.data["found"] is False
    assert res_cross.data["grievances"] == []

    # 2. Private field exclusion on Citizen A detail
    res_a_detail = await registry.execute_tool(
        "personal_grievance_lookup",
        {"lookup_mode": "by_reference", "tracking_ref": "LS-2026-0101"},
        ctx_a,
    )
    g = res_a_detail.data["grievances"][0]
    assert "internal_notes" not in g
    assert "location" not in g
    assert "attachments" not in g
    assert len(g["pending_clarification_requests"]) == 1
    assert len(g["permitted_status_history"]) == 2

    # 3. Combined filters (status + category + date range)
    res_filtered = await registry.execute_tool(
        "personal_grievance_lookup",
        {
            "lookup_mode": "filtered",
            "canonical_status": "IN_PROGRESS",
            "category_name": "Water",
            "date_from": "2026-12-01",
            "date_to": "2026-12-02",
        },
        ctx_a,
    )
    assert res_filtered.data["total_matching"] == 1
    assert res_filtered.data["grievances"][0]["tracking_ref"] == "LS-2026-0101"

    # 4. Missing SLA deadline is never invented
    res_no_sla = await registry.execute_tool(
        "personal_grievance_lookup",
        {"lookup_mode": "filtered", "canonical_status": "RESOLVED"},
        ctx_a,
    )
    card = format_personal_grievance_card(res_no_sla.data, locale="en")
    assert "Not recorded" in card

    # 5. Empty account handled gracefully
    res_empty = await registry.execute_tool(
        "personal_grievance_lookup",
        {"lookup_mode": "summary_counts"},
        ctx_empty,
    )
    assert res_empty.data["total_matching"] == 0
    assert "No grievances" in format_personal_grievance_card(res_empty.data, locale="en")


@pytest.mark.anyio
async def test_a03_cloud_llm_privacy_redacts_personal_history_on_followup() -> None:
    owner_a = uuid.uuid4()
    citizen = AuthenticatedCitizen(user_id=owner_a, email="a@example.com")
    gateway = _SyntheticPersonalGateway(owner_a, uuid.uuid4())

    settings = AiSupportSettings(
        _env_file=None,
        provider="gemini",
        model="gemini-test",
        api_key="test-key",
        allow_personal_data_to_cloud_llm=False,
    )
    repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(repo, settings)
    tools = SupportToolRegistry(personal_gateway=gateway)

    turn_num = 0

    def _responder(_req):
        nonlocal turn_num
        turn_num += 1
        if turn_num == 1:
            return SupportLLMResponse(
                intent="support.personal_grievance_status",
                confidence_band="high",
                reply="Checking your grievances.",
                language="en",
                proposed_tool_calls=[
                    ProposedToolCall(
                        call_id="c1",
                        tool_name="personal_grievance_lookup",
                        arguments={"lookup_mode": "latest"},
                    )
                ],
            )
        return SupportLLMResponse(
            intent="support.personal_grievance_status",
            confidence_band="high",
            reply="Follow-up acknowledged.",
            language="mr",
        )

    fake_provider = FakeSupportProvider(_responder)
    orchestrator = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(),
        provider=fake_provider,
        tool_registry=tools,
        telemetry=InMemoryTelemetryEmitter(),
        rate_limiter=SupportRateLimiter(max_requests=20, window_seconds=60),
    )

    sess = sessions.create_session(CreateSupportSessionRequest(), citizen=citizen)
    r1 = await orchestrator.handle_message(
        session_id=sess.session_id,
        payload=SendSupportMessageRequest(
            content="What is the status of LS-2026-0101? My phone is 9876543210."
        ),
        citizen=citizen,
        anon_token=None,
    )
    assert "LS-2026-0101" in r1.reply
    assert "OFFICER_ONLY_SECRET_NOTE" not in r1.reply
    # Initial outbound user message to cloud LLM must scrub tracking ref and phone number
    assert "[REDACTED_REF]" in fake_provider.calls[0].user_message
    assert "[REDACTED_PHONE]" in fake_provider.calls[0].user_message
    assert "LS-2026-0101" not in fake_provider.calls[0].user_message
    assert "9876543210" not in fake_provider.calls[0].user_message

    # Follow-up turn must redact personal assistant message before sending context to cloud LLM
    await orchestrator.handle_message(
        session_id=sess.session_id,
        payload=SendSupportMessageRequest(content="Explain that in Marathi"),
        citizen=citizen,
        anon_token=None,
    )
    ctx_msgs = fake_provider.calls[1].context_messages
    assert any(m["content"] == "[PERSONAL_GRIEVANCE_SUMMARY_REDACTED]" for m in ctx_msgs)
    assert not any("LS-2026-0101" in m["content"] for m in ctx_msgs)
