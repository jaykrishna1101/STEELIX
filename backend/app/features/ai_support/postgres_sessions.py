"""PostgreSQL-backed SupportSessionRepository and HandoffTicketRepository (A01 / A06)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from app.core.config import Settings, get_settings
from app.core.database import open_backend_service_transaction
from app.features.ai_support.handoff import HandoffTicketRecord
from app.features.ai_support.schemas import (
    CitationItem,
    ConversationState,
    SupportMessageRecord,
    SupportSessionRecord,
    ToolExecutionSummary,
)


def _check_support_table_ready(table_name: str, settings: Settings | None = None) -> bool:
    cfg = settings or get_settings()
    if not cfg.database_url:
        return False
    try:
        with open_backend_service_transaction(cfg) as conn:
            row = conn.execute(f"SELECT to_regclass('{table_name}')").fetchone()
            return bool(row and row[0] is not None)
    except Exception:
        return False


def is_postgres_support_schema_ready(settings: Settings | None = None) -> bool:
    """Return True iff DATABASE_URL is configured and app.support_sessions exists."""
    return _check_support_table_ready("app.support_sessions", settings)


def is_postgres_handoff_schema_ready(settings: Settings | None = None) -> bool:
    """Return True iff DATABASE_URL is configured and app.support_handoff_tickets exists."""
    return _check_support_table_ready("app.support_handoff_tickets", settings)


class PostgresSupportSessionRepository:
    """Real PostgreSQL repository implementing SupportSessionRepository protocol."""

    def __init__(
        self,
        database_url_or_settings: str | Settings | None = None,
        *,
        settings: Settings | None = None,
    ) -> None:
        if settings is not None:
            self._settings = settings
        elif isinstance(database_url_or_settings, Settings):
            self._settings = database_url_or_settings
        elif isinstance(database_url_or_settings, str) and database_url_or_settings:
            self._settings = Settings(database_url=database_url_or_settings, _env_file=None)
        else:
            self._settings = get_settings()

    def create_session(self, record: SupportSessionRecord) -> SupportSessionRecord:
        with open_backend_service_transaction(
            self._settings, actor_user_id=record.owner_user_id
        ) as conn:
            conn.execute(
                """
                INSERT INTO app.support_sessions (
                    session_id, owner_user_id, anon_token_hash, owner_type, status,
                    preferred_language, conversation_state, created_at, expires_at,
                    last_activity_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)
                """,
                (
                    str(record.session_id),
                    str(record.owner_user_id) if record.owner_user_id else None,
                    record.anon_token_hash,
                    record.owner_type,
                    record.status,
                    record.preferred_language,
                    record.conversation_state.model_dump_json(),
                    record.created_at,
                    record.expires_at,
                    record.last_activity_at,
                    record.updated_at,
                ),
            )
            self._persist_messages(conn, record.messages)
        return record.model_copy(deep=True)

    def get_session(self, session_id: uuid.UUID) -> SupportSessionRecord | None:
        with open_backend_service_transaction(self._settings) as conn:
            row = conn.execute(
                """
                SELECT session_id, owner_user_id, anon_token_hash, owner_type, status,
                       preferred_language, conversation_state, created_at, expires_at,
                       last_activity_at, updated_at
                FROM app.support_sessions
                WHERE session_id = %s
                """,
                (str(session_id),),
            ).fetchone()
            if row is None:
                return None
            msg_rows = conn.execute(
                """
                SELECT message_id, session_id, turn_index, role, content, language,
                       intent, citations, tool_calls_summary, created_at
                FROM app.support_messages
                WHERE session_id = %s
                ORDER BY turn_index ASC
                """,
                (str(session_id),),
            ).fetchall()

        messages = [
            SupportMessageRecord(
                message_id=uuid.UUID(str(m[0])),
                session_id=uuid.UUID(str(m[1])),
                turn_index=int(m[2]),
                role=m[3],
                content=m[4],
                language=m[5],
                intent=m[6],
                citations=[CitationItem.model_validate(c) for c in (m[7] or [])],
                tool_calls_summary=[ToolExecutionSummary.model_validate(t) for t in (m[8] or [])],
                created_at=m[9],
            )
            for m in msg_rows
        ]
        return SupportSessionRecord(
            session_id=uuid.UUID(str(row[0])),
            owner_user_id=uuid.UUID(str(row[1])) if row[1] else None,
            anon_token_hash=row[2],
            owner_type=row[3],
            status=row[4],
            preferred_language=row[5],
            conversation_state=ConversationState.model_validate(row[6] or {}),
            messages=messages,
            created_at=row[7],
            expires_at=row[8],
            last_activity_at=row[9],
            updated_at=row[10] if len(row) > 10 and row[10] else row[9],
        )

    def save_session(self, record: SupportSessionRecord) -> SupportSessionRecord:
        with open_backend_service_transaction(
            self._settings, actor_user_id=record.owner_user_id
        ) as conn:
            conn.execute(
                """
                UPDATE app.support_sessions
                SET status = %s,
                    preferred_language = %s,
                    conversation_state = %s::jsonb,
                    last_activity_at = %s,
                    expires_at = %s,
                    updated_at = %s
                WHERE session_id = %s
                """,
                (
                    record.status,
                    record.preferred_language,
                    record.conversation_state.model_dump_json(),
                    record.last_activity_at,
                    record.expires_at,
                    record.updated_at,
                    str(record.session_id),
                ),
            )
            self._persist_messages(conn, record.messages)
        return record.model_copy(deep=True)

    @staticmethod
    def _persist_messages(conn: Any, messages: list[SupportMessageRecord]) -> None:
        for msg in messages:
            conn.execute(
                """
                INSERT INTO app.support_messages (
                    message_id, session_id, turn_index, role, content, language,
                    intent, citations, tool_calls_summary, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
                ON CONFLICT (session_id, turn_index) DO NOTHING
                """,
                (
                    str(msg.message_id),
                    str(msg.session_id),
                    msg.turn_index,
                    msg.role,
                    msg.content,
                    msg.language,
                    msg.intent,
                    json.dumps([c.model_dump(mode="json") for c in msg.citations]),
                    json.dumps([t.model_dump(mode="json") for t in msg.tool_calls_summary]),
                    msg.created_at,
                ),
            )


class PostgresHandoffTicketRepository:
    """Durable PostgreSQL repository for support handoff & callback tickets (A06)."""

    _SELECT_COLS = """
        ticket_id, session_id, owner_user_id, anon_token_hash, request_type, status,
        consent_to_share_summary, summary, preferred_language, preferred_time_window,
        contact_hint, idempotency_key, assigned_rep_id, created_at, updated_at
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @staticmethod
    def _row_to_ticket(row: tuple[Any, ...]) -> HandoffTicketRecord:
        return HandoffTicketRecord(
            ticket_id=uuid.UUID(str(row[0])),
            session_id=uuid.UUID(str(row[1])),
            owner_user_id=uuid.UUID(str(row[2])) if row[2] else None,
            anon_token_hash=row[3],
            request_type=row[4],
            status=row[5],
            consent_to_share_summary=bool(row[6]),
            summary=str(row[7]),
            preferred_language=row[8],
            preferred_time_window=row[9],
            contact_hint=row[10],
            idempotency_key=str(row[11]),
            assigned_rep_id=uuid.UUID(str(row[12])) if row[12] else None,
            created_at=row[13],
            updated_at=row[14],
        )

    def create(self, ticket: HandoffTicketRecord) -> None:
        with open_backend_service_transaction(
            self._settings, actor_user_id=ticket.owner_user_id
        ) as conn:
            conn.execute(
                """
                INSERT INTO app.support_handoff_tickets (
                    ticket_id, session_id, owner_user_id, anon_token_hash, request_type, status,
                    consent_to_share_summary, summary, preferred_language, preferred_time_window,
                    contact_hint, idempotency_key, assigned_rep_id, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (session_id, idempotency_key) DO NOTHING
                """,
                (
                    str(ticket.ticket_id),
                    str(ticket.session_id),
                    str(ticket.owner_user_id) if ticket.owner_user_id else None,
                    ticket.anon_token_hash,
                    ticket.request_type,
                    ticket.status,
                    ticket.consent_to_share_summary,
                    ticket.summary,
                    ticket.preferred_language,
                    ticket.preferred_time_window,
                    ticket.contact_hint,
                    ticket.idempotency_key,
                    str(ticket.assigned_rep_id) if ticket.assigned_rep_id else None,
                    ticket.created_at,
                    ticket.updated_at,
                ),
            )

    def get(self, ticket_id: uuid.UUID) -> HandoffTicketRecord | None:
        with open_backend_service_transaction(self._settings) as conn:
            row = conn.execute(
                f"SELECT {self._SELECT_COLS} FROM app.support_handoff_tickets WHERE ticket_id = %s",
                (str(ticket_id),),
            ).fetchone()
        return self._row_to_ticket(row) if row else None

    def get_by_idempotency(
        self, session_id: uuid.UUID, idempotency_key: str
    ) -> HandoffTicketRecord | None:
        with open_backend_service_transaction(self._settings) as conn:
            row = conn.execute(
                f"""
                SELECT {self._SELECT_COLS}
                FROM app.support_handoff_tickets
                WHERE session_id = %s AND idempotency_key = %s
                """,
                (str(session_id), idempotency_key),
            ).fetchone()
        return self._row_to_ticket(row) if row else None

    def list_by_session(self, session_id: uuid.UUID) -> list[HandoffTicketRecord]:
        with open_backend_service_transaction(self._settings) as conn:
            rows = conn.execute(
                f"""
                SELECT {self._SELECT_COLS}
                FROM app.support_handoff_tickets
                WHERE session_id = %s
                ORDER BY created_at DESC
                """,
                (str(session_id),),
            ).fetchall()
        return [self._row_to_ticket(r) for r in rows]

    def list_queue(self) -> list[HandoffTicketRecord]:
        with open_backend_service_transaction(self._settings) as conn:
            rows = conn.execute(
                f"""
                SELECT {self._SELECT_COLS}
                FROM app.support_handoff_tickets
                WHERE status <> 'CANCELLED'
                ORDER BY created_at ASC
                """
            ).fetchall()
        return [self._row_to_ticket(r) for r in rows]

    def save(self, ticket: HandoffTicketRecord) -> None:
        with open_backend_service_transaction(
            self._settings, actor_user_id=ticket.owner_user_id
        ) as conn:
            conn.execute(
                """
                UPDATE app.support_handoff_tickets
                SET status = %s,
                    assigned_rep_id = %s,
                    updated_at = %s
                WHERE ticket_id = %s
                """,
                (
                    ticket.status,
                    str(ticket.assigned_rep_id) if ticket.assigned_rep_id else None,
                    ticket.updated_at,
                    str(ticket.ticket_id),
                ),
            )
