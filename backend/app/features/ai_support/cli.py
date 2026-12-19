"""Interactive CLI for manual end-to-end testing of the LokSuno Citizen Support Agent (A05).

Usage (from backend/):
    .\\.venv\\Scripts\\python.exe -m app.features.ai_support.cli
"""

from __future__ import annotations

import argparse
import asyncio

from app.core.auth import verify_supabase_access_token
from app.core.config import get_settings
from app.features.ai_support.config import get_ai_support_settings
from app.features.ai_support.dependencies import (
    get_support_orchestrator,
    get_support_provider,
    get_support_rate_limiter,
    get_support_session_manager,
    get_support_session_repository,
    get_support_telemetry,
    get_support_tool_registry,
)
from app.features.ai_support.schemas import (
    CreateSupportSessionRequest,
    SendSupportMessageRequest,
    SupportedLocale,
)


async def _interactive_loop(jwt_token: str | None) -> None:
    ai_settings = get_ai_support_settings()
    core_settings = get_settings()
    citizen = verify_supabase_access_token(jwt_token, core_settings) if jwt_token else None

    repo = get_support_session_repository()
    sessions = get_support_session_manager(ai_settings, repo)
    provider = get_support_provider(ai_settings)
    tools = get_support_tool_registry()
    telemetry = get_support_telemetry()
    rate_limiter = get_support_rate_limiter()
    orchestrator = get_support_orchestrator(
        ai_settings=ai_settings,
        session_manager=sessions,
        provider=provider,
        tool_registry=tools,
        telemetry=telemetry,
        rate_limiter=rate_limiter,
    )

    sess = sessions.create_session(CreateSupportSessionRequest(), citizen=citizen)
    anon_token = sess.anonymous_session_token
    current_lang: SupportedLocale | None = None

    print("=== LokSuno Citizen Support Agent (A05 Interactive CLI) ===")
    print(f"Session: {sess.session_id} ({sess.owner_type})")
    print(f"Primary Provider: {ai_settings.provider} | Model: {ai_settings.model}")
    print("Commands: /lang en|hi|mr | /quit\n")

    while True:
        try:
            user_input = input("Citizen> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSession ended.")
            break
        if not user_input:
            continue
        if user_input.lower() in {"/quit", "/exit"}:
            break
        if user_input.lower().startswith("/lang "):
            lang_arg = user_input.split(" ", 1)[1].strip().lower()
            if lang_arg in {"en", "hi", "mr"}:
                current_lang = lang_arg  # type: ignore[assignment]
                print(f"[Language set to {current_lang}]")
            else:
                print("[Supported languages: en, hi, mr]")
            continue

        resp = await orchestrator.handle_message(
            session_id=sess.session_id,
            payload=SendSupportMessageRequest(content=user_input, language_hint=current_lang),
            citizen=citizen,
            anon_token=anon_token,
        )
        meta = (
            f"{resp.language} | {resp.intent} | "
            f"{resp.provider_used}/{resp.model_used} | fallback={resp.fallback_used}"
        )
        print(f"\nLokSuno AI ({meta}):")
        print(resp.reply)
        if resp.citations:
            print("Citations:", [f"{c.document_id}: {c.title}" for c in resp.citations])
        if resp.suggested_actions:
            print("Actions:", [f"{a.label} -> {a.route}" for a in resp.suggested_actions])
        if resp.tool_executions:
            print("Tools:", [(t.tool_name, t.status, t.error_code) for t in resp.tool_executions])
        if resp.error:
            print("Error:", resp.error.error_code)
        print()


def main() -> None:
    parser = argparse.ArgumentParser(description="LokSuno Citizen Support AI Interactive CLI")
    parser.add_argument("--token", default=None, help="Optional Supabase citizen Bearer JWT")
    args = parser.parse_args()
    asyncio.run(_interactive_loop(args.token))


if __name__ == "__main__":
    main()
