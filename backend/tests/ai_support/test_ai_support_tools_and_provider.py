"""Tool registry, strict validation, provider adapter, timeout, and idempotency tests (A01)."""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.core.auth import AuthenticatedCitizen
from app.features.ai_support.config import AiSupportSettings
from app.features.ai_support.errors import SupportErrorCode, SupportRuntimeError
from app.features.ai_support.provider import (
    OpenAICompatibleSupportProvider,
    SupportLLMRequest,
    UnconfiguredSupportProvider,
)
from app.features.ai_support.tool_registry import SupportToolRegistry
from app.features.ai_support.tool_validation import (
    APPROVED_NAVIGATION_REGISTRY,
    ToolExecutionContext,
)


@pytest.mark.anyio
async def test_tool_registry_rejects_unregistered_and_auth_override_and_unapproved_routes() -> None:
    registry = SupportToolRegistry()
    ctx = ToolExecutionContext(
        session_id=uuid.uuid4(),
        citizen=None,
        preferred_language="en",
        trace_id="tr_test",
    )

    # Arbitrary/unregistered tool blocked
    res_unknown = await registry.execute_tool(
        "exec_sql", {"query": "SELECT * FROM app.grievances"}, ctx
    )
    assert res_unknown.summary.status == "validation_failed"
    assert res_unknown.summary.error_code == SupportErrorCode.TOOL_VALIDATION_FAILED.value

    # Model-injected is_authenticated blocked
    res_auth_inject = await registry.execute_tool(
        "application_help",
        {"topic_id": "submit_grievance", "locale": "en", "is_authenticated": True},
        ctx,
    )
    assert res_auth_inject.summary.status == "validation_failed"
    assert res_auth_inject.summary.error_code == SupportErrorCode.UNEXPECTED_AUTH_PARAMETER.value

    # Unapproved redirect URL blocked
    res_bad_topic = await registry.execute_tool(
        "application_help",
        {"topic_id": "https://evil.example/redirect", "locale": "en"},
        ctx,
    )
    assert res_bad_topic.summary.status == "validation_failed"
    assert res_bad_topic.summary.error_code == SupportErrorCode.INVALID_NAVIGATION_TOPIC.value

    # Valid approved topic resolves deterministically from registry
    res_valid = await registry.execute_tool(
        "application_help",
        {"topic_id": "submit_grievance", "locale": "en"},
        ctx,
    )
    assert res_valid.summary.status == "succeeded"
    assert res_valid.data is not None
    assert (
        res_valid.data["target_route"] == APPROVED_NAVIGATION_REGISTRY["submit_grievance"]["route"]
    )
    assert res_valid.data["user_signed_in"] is False


@pytest.mark.anyio
async def test_unimplemented_a02_a03_a06_tools_return_honest_unavailable_and_enforce_auth() -> None:
    registry = SupportToolRegistry()
    anon_ctx = ToolExecutionContext(
        session_id=uuid.uuid4(),
        citizen=None,
        preferred_language="en",
        trace_id="tr_anon",
    )
    auth_ctx = ToolExecutionContext(
        session_id=uuid.uuid4(),
        citizen=AuthenticatedCitizen(user_id=uuid.uuid4(), email="u@example.com"),
        preferred_language="en",
        trace_id="tr_auth",
    )

    # Anonymous cannot call A03 personal lookup
    res_a03_anon = await registry.execute_tool(
        "personal_grievance_lookup",
        {"lookup_mode": "list_recent"},
        anon_ctx,
    )
    assert res_a03_anon.summary.status == "denied"
    assert res_a03_anon.summary.error_code == SupportErrorCode.AUTH_REQUIRED.value

    # Authenticated A03 executes cleanly against gateway (without DATABASE_URL returns empty/safe)
    class _EmptyGateway:
        def list_grievances(self, citizen, *, status_filter="all"):
            return []

        def get_grievance_detail(self, citizen, tracking_ref):
            return None

        def list_notifications(self, citizen, *, limit=10):
            return []

    auth_registry = SupportToolRegistry(personal_gateway=_EmptyGateway())
    res_a03_auth = await auth_registry.execute_tool(
        "personal_grievance_lookup",
        {"lookup_mode": "list_recent"},
        auth_ctx,
    )
    assert res_a03_auth.summary.status == "succeeded"
    assert res_a03_auth.data is not None
    assert res_a03_auth.data["total_matching"] == 0

    # A02 knowledge_search is enabled and returns real grounded citations
    res_a02 = await registry.execute_tool(
        "knowledge_search", {"query": "submit grievance"}, anon_ctx
    )
    assert res_a02.summary.status == "succeeded"
    assert res_a02.data is not None
    assert len(res_a02.data["citations"]) >= 1

    # A06 human_handoff_request succeeds with consent and idempotency
    res_a06 = await registry.execute_tool(
        "human_handoff_request",
        {
            "session_id": str(anon_ctx.session_id),
            "consent_to_share_summary": True,
            "summary": "Citizen wants to speak with a support agent.",
            "preferred_language": "en",
            "idempotency_key": "idem-key-a06",
        },
        anon_ctx,
    )
    assert res_a06.summary.status == "succeeded"
    assert res_a06.data is not None
    assert res_a06.data["status"] == "QUEUED"


@pytest.mark.anyio
async def test_tool_timeout_and_idempotency_deduplication() -> None:
    registry = SupportToolRegistry()
    calls = 0

    async def slow_then_fail(_args, _ctx):
        await asyncio.sleep(0.2)
        return {"ok": True}

    async def idempotent_handoff(_args, _ctx):
        nonlocal calls
        calls += 1
        return {"handoff_id": "h1", "status": "NO_AGENT_AVAILABLE"}

    registry.register_handler("knowledge_search", slow_then_fail, enabled=True)
    # Override timeout small to verify timeout handling
    spec = registry._specs["knowledge_search"]
    registry._specs["knowledge_search"] = type(spec)(
        **{**spec.__dict__, "timeout_seconds": 0.02, "max_retries": 0}
    )

    ctx = ToolExecutionContext(
        session_id=uuid.uuid4(),
        citizen=None,
        preferred_language="en",
        trace_id="tr_idem",
    )
    res_timeout = await registry.execute_tool("knowledge_search", {"query": "potholes"}, ctx)
    assert res_timeout.summary.status == "timed_out"
    assert res_timeout.summary.error_code == SupportErrorCode.TOOL_TIMEOUT.value

    registry.register_handler("human_handoff_request", idempotent_handoff, enabled=True)
    payload = {
        "session_id": str(ctx.session_id),
        "consent_to_share_summary": True,
        "summary": "Citizen wants to talk to a support agent regarding navigation.",
        "preferred_language": "en",
        "idempotency_key": "idem-key-0001",
    }
    first = await registry.execute_tool("human_handoff_request", payload, ctx)
    second = await registry.execute_tool("human_handoff_request", payload, ctx)
    assert first.summary.status == "succeeded"
    assert second.summary.status == "succeeded"
    assert calls == 1


@pytest.mark.anyio
async def test_provider_adapter_unconfigured_timeout_malformed_and_success() -> None:
    req = SupportLLMRequest(
        system_prompt="sys",
        user_message="How do I track a grievance?",
        context_messages=[],
        preferred_language="en",
        trace_id="tr_prov",
    )

    unconf = UnconfiguredSupportProvider()
    with pytest.raises(SupportRuntimeError) as exc_unconf:
        await unconf.generate_support_turn(req)
    assert exc_unconf.value.code == SupportErrorCode.PROVIDER_UNAVAILABLE

    settings = AiSupportSettings(
        provider="openai_compatible",
        model="test-model",
        api_key="sk-test-secret",
        max_provider_retries=0,
    )
    adapter = OpenAICompatibleSupportProvider(settings)

    # Timeout normalization
    with patch(
        "httpx.AsyncClient.post", new=AsyncMock(side_effect=httpx.TimeoutException("timeout"))
    ):
        with pytest.raises(SupportRuntimeError) as exc_to:
            await adapter.generate_support_turn(req)
        assert exc_to.value.code == SupportErrorCode.PROVIDER_TIMEOUT

    # Malformed JSON response normalization
    bad_resp = httpx.Response(
        200,
        json={"choices": [{"message": {"content": "not-json"}}]},
    )
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=bad_resp)):
        with pytest.raises(SupportRuntimeError) as exc_bad:
            await adapter.generate_support_turn(req)
        assert exc_bad.value.code == SupportErrorCode.INVALID_PROVIDER_RESPONSE

    # Valid structured JSON response
    ok_resp = httpx.Response(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "intent": "support.app_navigation",
                                "confidence_band": "high",
                                "clarification_needed": False,
                                "reply": "Use Track Request to look up public status.",
                                "language": "en",
                                "suggested_topic_ids": ["public_track"],
                            }
                        )
                    }
                }
            ]
        },
    )
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=ok_resp)):
        parsed = await adapter.generate_support_turn(req)
        assert parsed.intent == "support.app_navigation"
        assert parsed.suggested_topic_ids == ["public_track"]
