"""PostgreSQL repository and protocol for Phase 5 Department Gmail & Email Integration."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from uuid import UUID

from app.core.config import Settings, get_settings
from app.core.database import open_backend_service_transaction, open_rls_transaction
from app.features.department_ai.email_intake_repository import _EmailIntakeRepoMixin
from app.features.department_ai.email_mailbox_repository import _EmailMailboxRepoMixin
from app.features.department_ai.email_outbound_repository import _EmailOutboundRepoMixin
from app.features.department_ai.email_schemas import (
    EmailIntakeItemView,
    MailboxConnectionView,
    MailboxStatus,
    OutboundEmailView,
    OutboundSendStatus,
)
from app.features.department_ai.gmail_client import (
    GmailOAuthTokens,
    hash_opaque_token,
)
from app.features.status_transitions.service import apply_status_transition_in_tx
from app.services.grievance_intake_service import create_grievance_record_in_tx


class EmailRepository(Protocol):
    """Repository abstraction supporting RLS-enforced staff reads and server-only token/webhook
    ops.
    """

    def list_mailboxes_for_admin(self, actor_user_id: UUID) -> list[MailboxConnectionView]: ...

    def get_mailbox_for_department(
        self, actor_user_id: UUID, department_id: UUID
    ) -> MailboxConnectionView | None: ...

    def get_mailbox_by_id_for_staff(
        self, actor_user_id: UUID, mailbox_connection_id: UUID
    ) -> MailboxConnectionView: ...

    def upsert_pending_oauth_mailbox(
        self,
        actor_user_id: UUID,
        *,
        department_id: UUID,
        department_agent_id: UUID | None,
        state_hash: str,
        expires_at: datetime,
    ) -> MailboxConnectionView: ...

    def consume_oauth_state(self, *, state_hash: str) -> tuple[UUID, UUID, UUID]: ...

    def finalize_oauth_connection(
        self,
        *,
        mailbox_connection_id: UUID,
        department_id: UUID,
        actor_user_id: UUID,
        email_address: str,
        oauth_scopes: list[str],
        sealed_token_bundle: str,
        history_id: str | None,
        watch_expiration: datetime | None,
        watch_resource_id: str | None,
    ) -> MailboxConnectionView: ...

    def update_mailbox_watch_and_cursor(
        self,
        *,
        mailbox_connection_id: UUID,
        history_id: str | None = None,
        watch_expiration: datetime | None = None,
        watch_resource_id: str | None = None,
        status_override: MailboxStatus | None = None,
        last_sync_error: str | None = None,
        clear_error: bool = False,
    ) -> MailboxConnectionView: ...

    def revoke_mailbox_connection(
        self, actor_user_id: UUID, mailbox_connection_id: UUID, *, reason: str
    ) -> MailboxConnectionView: ...

    def load_tokens_system(
        self, mailbox_connection_id: UUID
    ) -> tuple[MailboxConnectionView, GmailOAuthTokens]: ...

    def save_tokens_system(self, mailbox_connection_id: UUID, tokens: GmailOAuthTokens) -> None: ...

    def find_connected_mailbox_by_email_system(
        self, email_address: str
    ) -> MailboxConnectionView | None: ...

    def list_intake_items(
        self,
        actor_user_id: UUID,
        *,
        department_id: UUID | None = None,
        grievance_id: UUID | None = None,
        limit: int = 50,
    ) -> list[EmailIntakeItemView]: ...

    def get_intake_item(self, actor_user_id: UUID, intake_item_id: UUID) -> EmailIntakeItemView: ...

    def get_intake_item_system(self, intake_item_id: UUID) -> EmailIntakeItemView: ...

    def upsert_staged_intake_system(
        self,
        *,
        mailbox_connection_id: UUID,
        department_id: UUID,
        provider_message_id: str,
        provider_thread_id: str | None,
        rfc822_message_id: str | None,
        in_reply_to: str | None,
        sender_email: str,
        sender_name: str | None,
        reply_to_email: str | None,
        subject: str,
        raw_body_sanitized: str,
        is_auto_reply: bool,
        auto_reply_reason: str | None,
        is_spoof_suspect: bool,
        auth_results_summary: str | None,
        received_at: datetime | None,
        attachments: list[dict[str, Any]],
    ) -> tuple[EmailIntakeItemView, bool]: ...

    def update_intake_triage_result_system(
        self,
        *,
        intake_item_id: UUID,
        safe_summary: str | None,
        privacy_risk: str,
        is_complaint: bool | None,
        processing_status: str,
        identity_status: str,
        classification_preview: dict[str, Any] | None = None,
        error_code: str | None = None,
        error_detail: str | None = None,
    ) -> EmailIntakeItemView: ...

    def issue_claim_token(
        self,
        actor_user_id: UUID,
        *,
        intake_item_id: UUID,
        claim_token_hash: str,
        expires_at: datetime,
    ) -> EmailIntakeItemView: ...

    def claim_intake_by_token(
        self,
        actor_user_id: UUID,
        *,
        claim_token_hash: str,
    ) -> EmailIntakeItemView: ...

    def claim_and_convert_intake_by_token(
        self,
        actor_user_id: UUID,
        *,
        actor_email: str | None,
        claim_token_hash: str,
    ) -> tuple[EmailIntakeItemView, UUID, str]: ...

    def convert_intake_to_grievance(
        self,
        actor_user_id: UUID,
        *,
        intake_item_id: UUID,
        citizen_user_id: UUID,
        category_code: str | None,
        jurisdiction_id: UUID | None,
        priority: str | None,
        use_system_actor: bool = False,
    ) -> tuple[EmailIntakeItemView, UUID, str]: ...

    def link_intake_workflow_records(
        self,
        *,
        intake_item_id: UUID,
        triage_run_id: UUID | None,
        work_item_id: UUID | None,
    ) -> EmailIntakeItemView: ...

    def resolve_grievance_context(
        self, actor_user_id: UUID, grievance_id: UUID
    ) -> dict[str, Any]: ...

    def create_outbound_email_draft(
        self,
        actor_user_id: UUID,
        *,
        mailbox_connection_id: UUID,
        department_id: UUID,
        grievance_id: UUID | None,
        intake_item_id: UUID | None,
        recipient_email: str,
        subject: str,
        body_text: str,
        in_reply_to: str | None,
        references_header: str | None,
        provider_thread_id: str | None,
        rfc822_message_id: str,
        idempotency_key: str,
        propose_for_approval: bool,
        rationale: str,
    ) -> OutboundEmailView: ...

    def list_outbound_emails(
        self,
        actor_user_id: UUID,
        *,
        department_id: UUID | None = None,
        grievance_id: UUID | None = None,
        limit: int = 50,
    ) -> list[OutboundEmailView]: ...

    def get_outbound_email(self, actor_user_id: UUID, outbound_id: UUID) -> OutboundEmailView: ...

    def get_outbound_by_approval(
        self, actor_user_id: UUID, approval_id: UUID
    ) -> OutboundEmailView | None: ...

    def transition_outbound_status(
        self,
        outbound_id: UUID,
        *,
        expected_statuses: tuple[str, ...],
        new_status: OutboundSendStatus,
        provider_message_id: str | None = None,
        provider_thread_id: str | None = None,
        error_code: str | None = None,
        error_detail: str | None = None,
        mark_sent: bool = False,
        mark_approval_status: str | None = None,
    ) -> OutboundEmailView: ...


class PostgresEmailRepository(
    _EmailMailboxRepoMixin,
    _EmailIntakeRepoMixin,
    _EmailOutboundRepoMixin,
):
    """PostgreSQL implementation enforcing strict RLS on staff/citizen paths and system-only token
    isolation.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def _open_rls(self, actor_user_id: UUID, settings: Settings | None = None) -> Any:
        return open_rls_transaction(actor_user_id, settings or self._settings)

    def _open_svc(
        self, settings: Settings | None = None, *, actor_user_id: UUID | None = None
    ) -> Any:
        return open_backend_service_transaction(
            settings or self._settings, actor_user_id=actor_user_id
        )

    def _create_grievance_in_tx(self, conn: Any, **kwargs: Any) -> Any:
        return create_grievance_record_in_tx(conn, **kwargs)

    def _apply_status_transition_in_tx(self, conn: Any, **kwargs: Any) -> Any:
        return apply_status_transition_in_tx(conn, **kwargs)


def make_claim_token_pair(*, ttl_hours: int) -> tuple[str, str, datetime]:
    """Generate a single-use cryptographic claim token and its SHA-256 hash."""
    raw = f"lsclaim_{secrets.token_urlsafe(24)}"
    return raw, hash_opaque_token(raw), datetime.now(UTC) + timedelta(hours=ttl_hours)
