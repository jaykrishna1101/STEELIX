"""Human support handoff and callback ticket service (A06)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal, Protocol

from pydantic import Field

from app.core.auth import AuthenticatedCitizen
from app.features.ai_support.errors import SupportErrorCode, SupportRuntimeError
from app.features.ai_support.schemas import (
    StrictSupportModel,
    SupportedLocale,
    SupportSessionRecord,
)
from app.features.ai_support.session_manager import SupportSessionManager, hash_session_token
from app.features.ai_support.telemetry import InMemoryTelemetryEmitter

TicketType = Literal["human_handoff", "callback_request"]
TicketStatus = Literal["QUEUED", "CALLBACK_SCHEDULED", "IN_PROGRESS", "COMPLETED", "CANCELLED"]


class HandoffTicketRecord(StrictSupportModel):
    """Persistent-ready human support or callback ticket."""

    ticket_id: uuid.UUID
    session_id: uuid.UUID
    owner_user_id: uuid.UUID | None = None
    anon_token_hash: str | None = None
    request_type: TicketType
    status: TicketStatus
    consent_to_share_summary: bool
    summary: str
    preferred_language: SupportedLocale
    preferred_time_window: str | None = None
    contact_hint: str | None = None
    idempotency_key: str
    assigned_rep_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class CreateHandoffRequest(StrictSupportModel):
    session_id: uuid.UUID
    consent_to_share_summary: bool
    summary: str | None = Field(default=None, max_length=600)
    preferred_language: SupportedLocale = "en"
    idempotency_key: str = Field(..., min_length=8, max_length=64)


class CreateCallbackRequest(StrictSupportModel):
    session_id: uuid.UUID
    consent_to_share_summary: bool
    contact_phone_or_hint: str = Field(..., min_length=7, max_length=20)
    preferred_time_window: str = Field(
        default="ANYTIME",
        pattern=r"^(MORNING_9_12|AFTERNOON_12_16|EVENING_16_19|ANYTIME)$",
    )
    preferred_language: SupportedLocale = "en"
    topic_summary: str | None = Field(default=None, max_length=500)
    idempotency_key: str = Field(..., min_length=8, max_length=64)


class UpdateTicketStatusRequest(StrictSupportModel):
    status: Literal["IN_PROGRESS", "COMPLETED", "CANCELLED"]


class HandoffTicketResponse(StrictSupportModel):
    ticket_id: uuid.UUID
    session_id: uuid.UUID
    request_type: TicketType
    status: TicketStatus
    summary: str
    preferred_language: SupportedLocale
    preferred_time_window: str | None = None
    honest_status_note: str
    created_at: datetime
    updated_at: datetime


class HandoffTicketRepository(Protocol):
    def create(self, ticket: HandoffTicketRecord) -> None: ...
    def get(self, ticket_id: uuid.UUID) -> HandoffTicketRecord | None: ...
    def get_by_idempotency(
        self, session_id: uuid.UUID, idempotency_key: str
    ) -> HandoffTicketRecord | None: ...
    def list_by_session(self, session_id: uuid.UUID) -> list[HandoffTicketRecord]: ...
    def list_queue(self) -> list[HandoffTicketRecord]: ...
    def save(self, ticket: HandoffTicketRecord) -> None: ...


class InMemoryHandoffTicketRepository:
    def __init__(self) -> None:
        self._tickets: dict[uuid.UUID, HandoffTicketRecord] = {}
        self._idempotency: dict[tuple[uuid.UUID, str], uuid.UUID] = {}

    def create(self, ticket: HandoffTicketRecord) -> None:
        self._tickets[ticket.ticket_id] = ticket
        self._idempotency[(ticket.session_id, ticket.idempotency_key)] = ticket.ticket_id

    def get(self, ticket_id: uuid.UUID) -> HandoffTicketRecord | None:
        return self._tickets.get(ticket_id)

    def get_by_idempotency(
        self, session_id: uuid.UUID, idempotency_key: str
    ) -> HandoffTicketRecord | None:
        tid = self._idempotency.get((session_id, idempotency_key))
        return self._tickets.get(tid) if tid else None

    def list_by_session(self, session_id: uuid.UUID) -> list[HandoffTicketRecord]:
        return sorted(
            [t for t in self._tickets.values() if t.session_id == session_id],
            key=lambda t: t.created_at,
            reverse=True,
        )

    def list_queue(self) -> list[HandoffTicketRecord]:
        return sorted(
            [t for t in self._tickets.values() if t.status != "CANCELLED"],
            key=lambda t: t.created_at,
        )

    def save(self, ticket: HandoffTicketRecord) -> None:
        self._tickets[ticket.ticket_id] = ticket


def build_conversation_summary(session: SupportSessionRecord) -> str:
    """Generate a bounded, non-secret summary from recent citizen messages."""
    citizen_turns = [m.content.strip() for m in session.messages if m.role == "citizen"]
    if not citizen_turns:
        return "Citizen requested human support assistance."
    joined = " | ".join(citizen_turns[-3:])
    return joined[:450]


def _honest_note(req_type: TicketType, status: TicketStatus) -> str:
    if status == "CANCELLED":
        return "Support request cancelled. You may continue using AI or standard LokSuno pages."
    if status == "COMPLETED":
        return "Support representative marked this request completed."
    if req_type == "callback_request":
        return (
            "Callback request queued. A callback request is not a completed phone call; "
            "no live representative wait time is guaranteed."
        )
    return (
        "Human support request queued for an authorised LokSuno support representative. "
        "No live agent availability or wait time is fabricated."
    )


def _to_response(t: HandoffTicketRecord) -> HandoffTicketResponse:
    return HandoffTicketResponse(
        ticket_id=t.ticket_id,
        session_id=t.session_id,
        request_type=t.request_type,
        status=t.status,
        summary=t.summary,
        preferred_language=t.preferred_language,
        preferred_time_window=t.preferred_time_window,
        honest_status_note=_honest_note(t.request_type, t.status),
        created_at=t.created_at,
        updated_at=t.updated_at,
    )


class SupportHandoffService:
    """Consent-verified, owner-isolated, idempotent human handoff and callback service."""

    def __init__(
        self,
        repo: HandoffTicketRepository,
        sessions: SupportSessionManager,
        telemetry: InMemoryTelemetryEmitter,
    ) -> None:
        self._repo = repo
        self._sessions = sessions
        self._telemetry = telemetry

    def _verify_ticket_owner(
        self,
        ticket: HandoffTicketRecord,
        *,
        citizen: AuthenticatedCitizen | None,
        anon_token: str | None,
        locale: SupportedLocale = "en",
    ) -> None:
        if ticket.owner_user_id is not None:
            if citizen is None or citizen.user_id != ticket.owner_user_id:
                raise SupportRuntimeError(SupportErrorCode.SESSION_FORBIDDEN, locale=locale)
            return
        if not anon_token or not ticket.anon_token_hash:
            raise SupportRuntimeError(SupportErrorCode.SESSION_FORBIDDEN, locale=locale)
        if hash_session_token(anon_token) != ticket.anon_token_hash:
            raise SupportRuntimeError(SupportErrorCode.SESSION_FORBIDDEN, locale=locale)

    def request_handoff(
        self,
        *,
        session_id: uuid.UUID,
        consent_to_share_summary: bool,
        summary: str | None,
        preferred_language: SupportedLocale,
        idempotency_key: str,
        citizen: AuthenticatedCitizen | None,
        anon_token: str | None,
        trace_id: str,
    ) -> HandoffTicketResponse:
        if not consent_to_share_summary:
            raise SupportRuntimeError(
                SupportErrorCode.TOOL_VALIDATION_FAILED,
                "Explicit citizen consent is required before sharing conversation summary.",
                locale=preferred_language,
            )
        session = self._sessions.load_owned_session(
            session_id,
            citizen=citizen,
            anon_token=anon_token,
        )
        existing = self._repo.get_by_idempotency(session.session_id, idempotency_key)
        if existing is not None:
            return _to_response(existing)

        now = datetime.now(UTC)
        final_summary = (summary or "").strip() or build_conversation_summary(session)
        ticket = HandoffTicketRecord(
            ticket_id=uuid.uuid4(),
            session_id=session.session_id,
            owner_user_id=session.owner_user_id,
            anon_token_hash=session.anon_token_hash,
            request_type="human_handoff",
            status="QUEUED",
            consent_to_share_summary=True,
            summary=final_summary[:500],
            preferred_language=preferred_language,
            idempotency_key=idempotency_key,
            created_at=now,
            updated_at=now,
        )
        self._repo.create(ticket)
        self._telemetry.emit(
            "support.handoff.requested",
            outcome="success",
            trace_id=trace_id,
            safe_dimensions={"locale": preferred_language, "status": "QUEUED"},
        )
        return _to_response(ticket)

    def request_callback(
        self,
        *,
        session_id: uuid.UUID,
        consent_to_share_summary: bool,
        contact_phone_or_hint: str,
        preferred_time_window: str,
        preferred_language: SupportedLocale,
        topic_summary: str | None,
        idempotency_key: str,
        citizen: AuthenticatedCitizen | None,
        anon_token: str | None,
        trace_id: str,
    ) -> HandoffTicketResponse:
        if not consent_to_share_summary:
            raise SupportRuntimeError(
                SupportErrorCode.TOOL_VALIDATION_FAILED,
                "Explicit citizen consent is required before scheduling a callback request.",
                locale=preferred_language,
            )
        session = self._sessions.load_owned_session(
            session_id,
            citizen=citizen,
            anon_token=anon_token,
        )
        existing = self._repo.get_by_idempotency(session.session_id, idempotency_key)
        if existing is not None:
            return _to_response(existing)

        now = datetime.now(UTC)
        final_summary = (topic_summary or "").strip() or build_conversation_summary(session)
        ticket = HandoffTicketRecord(
            ticket_id=uuid.uuid4(),
            session_id=session.session_id,
            owner_user_id=session.owner_user_id,
            anon_token_hash=session.anon_token_hash,
            request_type="callback_request",
            status="CALLBACK_SCHEDULED",
            consent_to_share_summary=True,
            summary=final_summary[:500],
            preferred_language=preferred_language,
            preferred_time_window=preferred_time_window,
            contact_hint=contact_phone_or_hint.strip(),
            idempotency_key=idempotency_key,
            created_at=now,
            updated_at=now,
        )
        self._repo.create(ticket)
        self._telemetry.emit(
            "support.callback.requested",
            outcome="success",
            trace_id=trace_id,
            safe_dimensions={
                "locale": preferred_language,
                "time_window": preferred_time_window,
            },
        )
        return _to_response(ticket)

    def get_ticket(
        self,
        ticket_id: uuid.UUID,
        *,
        citizen: AuthenticatedCitizen | None,
        anon_token: str | None,
    ) -> HandoffTicketResponse:
        ticket = self._repo.get(ticket_id)
        if ticket is None:
            raise SupportRuntimeError(SupportErrorCode.SESSION_NOT_FOUND)
        self._verify_ticket_owner(ticket, citizen=citizen, anon_token=anon_token)
        return _to_response(ticket)

    def cancel_ticket(
        self,
        ticket_id: uuid.UUID,
        *,
        citizen: AuthenticatedCitizen | None,
        anon_token: str | None,
        trace_id: str,
    ) -> HandoffTicketResponse:
        ticket = self._repo.get(ticket_id)
        if ticket is None:
            raise SupportRuntimeError(SupportErrorCode.SESSION_NOT_FOUND)
        self._verify_ticket_owner(ticket, citizen=citizen, anon_token=anon_token)
        if ticket.status != "CANCELLED":
            updated = ticket.model_copy(
                update={"status": "CANCELLED", "updated_at": datetime.now(UTC)}
            )
            self._repo.save(updated)
            ticket = updated
            self._telemetry.emit(
                "support.handoff.cancelled",
                outcome="success",
                trace_id=trace_id,
                safe_dimensions={"request_type": ticket.request_type},
            )
        return _to_response(ticket)

    def list_session_tickets(
        self,
        session_id: uuid.UUID,
        *,
        citizen: AuthenticatedCitizen | None,
        anon_token: str | None,
    ) -> list[HandoffTicketResponse]:
        self._sessions.load_owned_session(session_id, citizen=citizen, anon_token=anon_token)
        return [_to_response(t) for t in self._repo.list_by_session(session_id)]

    def list_rep_queue(self) -> list[HandoffTicketResponse]:
        return [_to_response(t) for t in self._repo.list_queue()]

    def rep_update_status(
        self,
        ticket_id: uuid.UUID,
        *,
        status: Literal["IN_PROGRESS", "COMPLETED", "CANCELLED"],
        rep_user_id: uuid.UUID,
        trace_id: str,
    ) -> HandoffTicketResponse:
        ticket = self._repo.get(ticket_id)
        if ticket is None:
            raise SupportRuntimeError(SupportErrorCode.SESSION_NOT_FOUND)
        updated = ticket.model_copy(
            update={
                "status": status,
                "assigned_rep_id": rep_user_id,
                "updated_at": datetime.now(UTC),
            }
        )
        self._repo.save(updated)
        if status == "COMPLETED":
            self._telemetry.emit(
                "support.handoff.completed",
                outcome="success",
                trace_id=trace_id,
                safe_dimensions={"request_type": updated.request_type},
            )
        return _to_response(updated)
