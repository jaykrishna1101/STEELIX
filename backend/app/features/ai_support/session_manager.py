"""Support session lifecycle and owner-isolation management (A01)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Protocol

from app.core.auth import AuthenticatedCitizen
from app.features.ai_support.config import AiSupportSettings
from app.features.ai_support.errors import SupportErrorCode, SupportRuntimeError
from app.features.ai_support.schemas import (
    ConversationState,
    CreateSupportSessionRequest,
    SupportedLocale,
    SupportMessageRecord,
    SupportSessionRecord,
    SupportSessionResponse,
)


def hash_session_token(raw_token: str) -> str:
    """Compute SHA-256 digest for opaque anonymous session tokens."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class SupportSessionRepository(Protocol):
    """Persistence contract for support sessions (InMemory in A01, Postgres post-migration)."""

    def create_session(self, record: SupportSessionRecord) -> SupportSessionRecord: ...

    def get_session(self, session_id: uuid.UUID) -> SupportSessionRecord | None: ...

    def save_session(self, record: SupportSessionRecord) -> SupportSessionRecord: ...


class InMemorySupportSessionRepository:
    """Thread-safe in-memory store for A01 runtime & tests."""

    def __init__(self) -> None:
        self._sessions: dict[uuid.UUID, SupportSessionRecord] = {}

    def create_session(self, record: SupportSessionRecord) -> SupportSessionRecord:
        self._sessions[record.session_id] = record.model_copy(deep=True)
        return record.model_copy(deep=True)

    def get_session(self, session_id: uuid.UUID) -> SupportSessionRecord | None:
        rec = self._sessions.get(session_id)
        return rec.model_copy(deep=True) if rec is not None else None

    def save_session(self, record: SupportSessionRecord) -> SupportSessionRecord:
        self._sessions[record.session_id] = record.model_copy(deep=True)
        return record.model_copy(deep=True)


class SupportSessionManager:
    """Enforces session ownership, TTL expiration, anonymous token hashing, and lifecycle."""

    def __init__(
        self,
        repository: SupportSessionRepository,
        settings: AiSupportSettings,
    ) -> None:
        self._repo = repository
        self._settings = settings

    def _ttl_for(self, owner_type: str) -> timedelta:
        hours = (
            self._settings.auth_session_ttl_hours
            if owner_type == "citizen"
            else self._settings.anon_session_ttl_hours
        )
        return timedelta(hours=hours)

    def create_session(
        self,
        payload: CreateSupportSessionRequest,
        *,
        citizen: AuthenticatedCitizen | None,
        now: datetime | None = None,
    ) -> SupportSessionResponse:
        ts = now or datetime.now(UTC)
        session_id = uuid.uuid4()
        if citizen is not None:
            owner_type = "citizen"
            owner_user_id = citizen.user_id
            raw_anon_token: str | None = None
            anon_token_hash: str | None = None
        else:
            owner_type = "anonymous"
            owner_user_id = None
            raw_anon_token = secrets.token_urlsafe(32)
            anon_token_hash = hash_session_token(raw_anon_token)

        expires_at = ts + self._ttl_for(owner_type)
        record = SupportSessionRecord(
            session_id=session_id,
            owner_user_id=owner_user_id,
            anon_token_hash=anon_token_hash,
            owner_type=owner_type,
            status="ACTIVE",
            preferred_language=payload.preferred_language,
            conversation_state=ConversationState(preferred_language=payload.preferred_language),
            messages=[],
            last_activity_at=ts,
            expires_at=expires_at,
            created_at=ts,
            updated_at=ts,
        )
        self._repo.create_session(record)
        return SupportSessionResponse(
            session_id=record.session_id,
            owner_type=record.owner_type,
            status=record.status,
            preferred_language=record.preferred_language,
            expires_at=record.expires_at,
            anonymous_session_token=raw_anon_token,
            conversation_state=record.conversation_state,
            messages=[],
        )

    def load_owned_session(
        self,
        session_id: uuid.UUID,
        *,
        citizen: AuthenticatedCitizen | None,
        anon_token: str | None,
        now: datetime | None = None,
    ) -> SupportSessionRecord:
        ts = now or datetime.now(UTC)
        record = self._repo.get_session(session_id)
        if record is None:
            raise SupportRuntimeError(SupportErrorCode.SESSION_NOT_FOUND)

        if record.owner_type == "citizen":
            if citizen is None or record.owner_user_id != citizen.user_id:
                raise SupportRuntimeError(SupportErrorCode.SESSION_FORBIDDEN)
        else:
            if not anon_token or not record.anon_token_hash:
                raise SupportRuntimeError(SupportErrorCode.SESSION_FORBIDDEN)
            presented_hash = hash_session_token(anon_token)
            if not hmac.compare_digest(presented_hash, record.anon_token_hash):
                raise SupportRuntimeError(SupportErrorCode.SESSION_FORBIDDEN)

        if record.status == "CLOSED":
            raise SupportRuntimeError(
                SupportErrorCode.SESSION_EXPIRED,
                "This support session has been closed. Start a new session to continue.",
                locale=record.preferred_language,
            )

        if record.status == "IDLE_EXPIRED" or ts >= record.expires_at:
            record.status = "IDLE_EXPIRED"
            record.updated_at = ts
            self._repo.save_session(record)
            raise SupportRuntimeError(
                SupportErrorCode.SESSION_EXPIRED,
                locale=record.preferred_language,
            )

        return record

    def append_turn_messages(
        self,
        record: SupportSessionRecord,
        *,
        new_messages: list[SupportMessageRecord],
        updated_state: ConversationState,
        preferred_language: SupportedLocale | None = None,
        now: datetime | None = None,
    ) -> SupportSessionRecord:
        ts = now or datetime.now(UTC)
        record.messages.extend(new_messages)
        # Keep bounded history in memory (at most 2 * max_turns messages)
        max_stored = max(self._settings.max_memory_turns * 2, 20)
        if len(record.messages) > max_stored:
            record.messages = record.messages[-max_stored:]
        record.conversation_state = updated_state
        if preferred_language is not None:
            record.preferred_language = preferred_language
        record.last_activity_at = ts
        record.expires_at = ts + self._ttl_for(record.owner_type)
        record.updated_at = ts
        return self._repo.save_session(record)

    def close_session(
        self,
        session_id: uuid.UUID,
        *,
        citizen: AuthenticatedCitizen | None,
        anon_token: str | None,
        now: datetime | None = None,
    ) -> SupportSessionRecord:
        ts = now or datetime.now(UTC)
        record = self.load_owned_session(session_id, citizen=citizen, anon_token=anon_token, now=ts)
        record.status = "CLOSED"
        record.updated_at = ts
        return self._repo.save_session(record)
