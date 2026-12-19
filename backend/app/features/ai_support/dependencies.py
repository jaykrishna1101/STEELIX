"""FastAPI dependency wiring for Citizen Support AI (A01)."""

from __future__ import annotations

from functools import lru_cache

from fastapi import Depends, Header, HTTPException, status

from app.core.auth import AuthenticatedCitizen, get_current_citizen, verify_supabase_access_token
from app.core.config import Settings, get_settings
from app.features.ai_support.config import AiSupportSettings, get_ai_support_settings
from app.features.ai_support.handoff import (
    HandoffTicketRepository,
    InMemoryHandoffTicketRepository,
    SupportHandoffService,
)
from app.features.ai_support.memory import BoundedMemoryManager
from app.features.ai_support.orchestrator import CitizenSupportOrchestrator, SupportRateLimiter
from app.features.ai_support.postgres_sessions import (
    PostgresHandoffTicketRepository,
    PostgresSupportSessionRepository,
    is_postgres_handoff_schema_ready,
    is_postgres_support_schema_ready,
)
from app.features.ai_support.provider import SupportLLMProvider, create_support_provider
from app.features.ai_support.session_manager import (
    InMemorySupportSessionRepository,
    SupportSessionManager,
    SupportSessionRepository,
)
from app.features.ai_support.speech import (
    AiSpeechSettings,
    SupportSpeechProvider,
    create_speech_provider,
    get_ai_speech_settings,
)
from app.features.ai_support.telemetry import InMemoryTelemetryEmitter
from app.features.ai_support.tool_registry import SupportToolRegistry


def get_optional_citizen(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedCitizen | None:
    """Verify Bearer JWT if present; return None for anonymous public support callers."""
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        return None
    return verify_supabase_access_token(parts[1].strip(), settings)


@lru_cache(maxsize=1)
def get_support_session_repository() -> SupportSessionRepository:
    core_settings = get_settings()
    ai_settings = get_ai_support_settings()
    if core_settings.database_url and is_postgres_support_schema_ready(core_settings):
        return PostgresSupportSessionRepository(settings=core_settings)
    if ai_settings.require_persistent_db or core_settings.app_env == "production":
        raise RuntimeError(
            "PostgreSQL support session schema (app.support_sessions) is required but not deployed."
        )
    return InMemorySupportSessionRepository()


@lru_cache(maxsize=1)
def get_support_telemetry() -> InMemoryTelemetryEmitter:
    return InMemoryTelemetryEmitter()


@lru_cache(maxsize=1)
def get_handoff_repository() -> HandoffTicketRepository:
    core_settings = get_settings()
    ai_settings = get_ai_support_settings()
    if core_settings.database_url and is_postgres_handoff_schema_ready(core_settings):
        return PostgresHandoffTicketRepository(settings=core_settings)
    if ai_settings.require_persistent_db or core_settings.app_env == "production":
        raise RuntimeError(
            "PostgreSQL support handoff schema (app.support_handoff_tickets) is required "
            "but not deployed."
        )
    return InMemoryHandoffTicketRepository()


@lru_cache(maxsize=1)
def get_support_tool_registry() -> SupportToolRegistry:
    return SupportToolRegistry(handoff_repo=get_handoff_repository())


def require_support_representative(
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    ai_settings: AiSupportSettings = Depends(get_ai_support_settings),
) -> AuthenticatedCitizen:
    """Restrict support queue access strictly to explicitly allow-listed support reps."""
    allowed = {item.strip() for item in ai_settings.rep_user_ids.split(",") if item.strip()}
    if str(citizen.user_id) not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authorised support representative role required.",
        )
    return citizen


@lru_cache(maxsize=1)
def get_support_rate_limiter() -> SupportRateLimiter:
    ai_settings = get_ai_support_settings()
    return SupportRateLimiter(
        max_requests=ai_settings.rate_limit_messages_per_minute,
        window_seconds=60,
    )


def get_support_provider(
    ai_settings: AiSupportSettings = Depends(get_ai_support_settings),
) -> SupportLLMProvider:
    return create_support_provider(ai_settings)


def get_support_speech_provider(
    speech_settings: AiSpeechSettings = Depends(get_ai_speech_settings),
) -> SupportSpeechProvider:
    return create_speech_provider(speech_settings)


def get_support_session_manager(
    ai_settings: AiSupportSettings = Depends(get_ai_support_settings),
    repo: SupportSessionRepository = Depends(get_support_session_repository),
) -> SupportSessionManager:
    return SupportSessionManager(repo, ai_settings)


def get_handoff_service(
    repo: HandoffTicketRepository = Depends(get_handoff_repository),
    sessions: SupportSessionManager = Depends(get_support_session_manager),
    telemetry: InMemoryTelemetryEmitter = Depends(get_support_telemetry),
) -> SupportHandoffService:
    return SupportHandoffService(repo, sessions, telemetry)


def get_support_orchestrator(
    ai_settings: AiSupportSettings = Depends(get_ai_support_settings),
    session_manager: SupportSessionManager = Depends(get_support_session_manager),
    provider: SupportLLMProvider = Depends(get_support_provider),
    tool_registry: SupportToolRegistry = Depends(get_support_tool_registry),
    telemetry: InMemoryTelemetryEmitter = Depends(get_support_telemetry),
    rate_limiter: SupportRateLimiter = Depends(get_support_rate_limiter),
) -> CitizenSupportOrchestrator:
    memory_manager = BoundedMemoryManager(
        max_turns=ai_settings.max_memory_turns,
        max_tokens=ai_settings.max_memory_tokens,
    )
    return CitizenSupportOrchestrator(
        settings=ai_settings,
        session_manager=session_manager,
        memory_manager=memory_manager,
        provider=provider,
        tool_registry=tool_registry,
        telemetry=telemetry,
        rate_limiter=rate_limiter,
    )
