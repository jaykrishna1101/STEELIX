"""Safe CLI smoke test for A01 live AI provider & fallback verification.

Usage (from backend/):
    .\\.venv\\Scripts\\python.exe -m app.features.ai_support.smoke_test
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from unittest.mock import AsyncMock, patch

import httpx

from app.features.ai_support.config import AiSupportSettings, get_ai_support_settings
from app.features.ai_support.errors import SupportErrorCode
from app.features.ai_support.memory import BoundedMemoryManager
from app.features.ai_support.orchestrator import CitizenSupportOrchestrator, SupportRateLimiter
from app.features.ai_support.provider import (
    FailoverSupportProvider,
    OllamaSupportProvider,
    OpenAICompatibleSupportProvider,
    create_support_provider,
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


def _build_orchestrator(
    settings: AiSupportSettings,
) -> tuple[
    CitizenSupportOrchestrator,
    SupportSessionManager,
    SupportToolRegistry,
]:
    repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(repo, settings)
    tools = SupportToolRegistry()
    orchestrator = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(
            max_turns=settings.max_memory_turns,
            max_tokens=settings.max_memory_tokens,
        ),
        provider=create_support_provider(settings),
        tool_registry=tools,
        telemetry=InMemoryTelemetryEmitter(),
        rate_limiter=SupportRateLimiter(
            max_requests=settings.rate_limit_messages_per_minute,
            window_seconds=60,
        ),
    )
    return orchestrator, sessions, tools


async def _run_smoke_test() -> int:
    settings = get_ai_support_settings()
    print("=== LokSuno A01 Provider Smoke Test ===")
    print(f"provider: {settings.provider}")
    print(f"model: {settings.model}")
    print(f"base_url: {settings.base_url}")
    print(f"timeout_seconds: {settings.timeout_seconds}")
    print(f"api_key_configured: {bool(settings.api_key)}")

    # 1. Verify enabled and disabled tools directly
    registry = SupportToolRegistry()
    ctx = ToolExecutionContext(
        session_id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
        citizen=None,
        preferred_language="en",
        trace_id="tr_smoke",
    )
    app_help_res = await registry.execute_tool(
        "application_help",
        {"topic_id": "submit_grievance", "locale": "en"},
        ctx,
    )
    lang_res = await registry.execute_tool(
        "language_selection",
        {"language_code": "hi", "persist_to_profile": False},
        ctx,
    )
    status_res = await registry.execute_tool(
        "grievance_status_explanation",
        {"canonical_status": "IN_PROGRESS", "locale": "en"},
        ctx,
    )
    a02_res = await registry.execute_tool("knowledge_search", {"query": "water"}, ctx)
    a03_res = await registry.execute_tool("personal_grievance_lookup", {}, ctx)
    a06_res = await registry.execute_tool(
        "human_handoff_request",
        {
            "session_id": str(ctx.session_id),
            "consent_to_share_summary": True,
            "summary": "Citizen requested support callback regarding portal navigation.",
            "preferred_language": "en",
            "idempotency_key": "smoke-idem-001",
        },
        ctx,
    )
    print(
        "tools_check:",
        {
            "application_help": app_help_res.summary.status,
            "language_selection": lang_res.summary.status,
            "grievance_status_explanation": status_res.summary.status,
            "knowledge_search_a02": a02_res.summary.error_code,
            "personal_grievance_lookup_a03_anon": a03_res.summary.error_code,
            "human_handoff_request_a06": a06_res.summary.error_code,
        },
    )

    # 2. Verify malformed & timeout fallbacks on OpenAICompatibleSupportProvider
    fallback_settings = AiSupportSettings(
        provider="openai_compatible",
        model="smoke-fallback-check",
        api_key="sk-smoke-placeholder",
        max_provider_retries=0,
    )
    orch_fb, sess_fb, _ = _build_orchestrator(fallback_settings)
    fb_sess = sess_fb.create_session(CreateSupportSessionRequest(), citizen=None)
    fb_token = fb_sess.anonymous_session_token

    bad_resp = httpx.Response(200, json={"choices": [{"message": {"content": "{bad-json"}}]})
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=bad_resp)):
        malformed_out = await orch_fb.handle_message(
            session_id=fb_sess.session_id,
            payload=SendSupportMessageRequest(content="How do I file a grievance?"),
            citizen=None,
            anon_token=fb_token,
        )
    print(
        "malformed_fallback:",
        malformed_out.error.error_code if malformed_out.error else "NO_ERROR",
        "actions:",
        len(malformed_out.suggested_actions),
    )

    with patch(
        "httpx.AsyncClient.post",
        new=AsyncMock(side_effect=httpx.TimeoutException("simulated timeout")),
    ):
        timeout_out = await orch_fb.handle_message(
            session_id=fb_sess.session_id,
            payload=SendSupportMessageRequest(content="How do I track my request?"),
            citizen=None,
            anon_token=fb_token,
        )
    print(
        "timeout_fallback:",
        timeout_out.error.error_code if timeout_out.error else "NO_ERROR",
        "actions:",
        len(timeout_out.suggested_actions),
    )

    # 3. Live provider check (never fabricated)
    live_ready = (
        settings.provider in {"gemini", "openai_compatible"}
        and bool(settings.api_key)
        and settings.model != "unconfigured"
    )
    if not live_ready:
        orch_unconf, sess_unconf, _ = _build_orchestrator(settings)
        unconf_sess = sess_unconf.create_session(CreateSupportSessionRequest(), citizen=None)
        unconf_out = await orch_unconf.handle_message(
            session_id=unconf_sess.session_id,
            payload=SendSupportMessageRequest(content="How do I submit a grievance?"),
            citizen=None,
            anon_token=unconf_sess.anonymous_session_token,
        )
        code = unconf_out.error.error_code if unconf_out.error else "NONE"
        print(f"live_provider_status: NOT_CONFIGURED (fallback={code})")
        return 0 if code == SupportErrorCode.PROVIDER_UNAVAILABLE.value else 1

    # Live primary provider test (Gemini / OpenAI-compatible + Ollama failover)
    orch_live, sess_live, _ = _build_orchestrator(settings)
    prov = create_support_provider(settings)
    if not isinstance(prov, (OpenAICompatibleSupportProvider, FailoverSupportProvider)):
        print("live_provider_status: UNEXPECTED_PROVIDER_CLASS")
        return 1

    live_sess = sess_live.create_session(CreateSupportSessionRequest(), citizen=None)
    live_token = live_sess.anonymous_session_token

    turn1 = await orch_live.handle_message(
        session_id=live_sess.session_id,
        payload=SendSupportMessageRequest(
            content=(
                "How do I submit a new grievance on LokSuno? "
                "Please call the application_help tool with topic_id submit_grievance."
            )
        ),
        citizen=None,
        anon_token=live_token,
    )
    print(
        "live_provider_status:",
        "ERROR:" + turn1.error.error_code if turn1.error else "SUCCESS",
        "provider_used:",
        turn1.provider_used,
        "model_used:",
        turn1.model_used,
        "fallback_used:",
        turn1.fallback_used,
    )
    print("live_intent:", turn1.intent, "confidence:", turn1.confidence_band)
    print(
        "live_tool_executions:",
        [(t.tool_name, t.status, t.error_code) for t in turn1.tool_executions],
    )
    print("live_suggested_routes:", [a.route for a in turn1.suggested_actions])

    # 4. Safe local Ollama fallback verification (with simulated primary failure)
    ollama_only = AiSupportSettings(
        _env_file=None,
        provider="ollama",
        ollama_base_url=settings.ollama_base_url,
        ollama_model=settings.ollama_model,
        ollama_timeout_seconds=settings.ollama_timeout_seconds,
    )
    ollama_prov = OllamaSupportProvider(ollama_only)
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            selected = await ollama_prov.discover_and_select_model(client)
        print("ollama_local_selected:", selected)
    except Exception as exc:
        print("ollama_local_selected: UNAVAILABLE", type(exc).__name__)

    return 0 if turn1.error is None else 1


def main() -> None:
    sys.exit(asyncio.run(_run_smoke_test()))


if __name__ == "__main__":
    main()
