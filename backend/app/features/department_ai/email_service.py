"""
Phase 5 Department Email Service: OAuth, Pub/Sub & Sync, AI Intake Triage, Citizen Claim, & Outbound
Reconciliation.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings, get_settings
from app.features.department_ai.email_outbound_service import _EmailOutboundMixin
from app.features.department_ai.email_repository import (
    EmailRepository,
    PostgresEmailRepository,
)
from app.features.department_ai.email_schemas import (
    EmailIntakeItemView,
    MailboxConnectionView,
    OAuthCallbackRequest,
    OAuthCallbackResponse,
    OAuthStartRequest,
    OAuthStartResponse,
)
from app.features.department_ai.email_sync_service import (
    _INBOX_SYSTEM_PLACEHOLDER_GRIEVANCE,
    _EmailSyncMixin,
    _extract_intake_analysis_messages,
    _utc_from_ms,
)
from app.features.department_ai.gmail_client import (
    EmailError,
    GmailOAuthTokens,
    GmailTransport,
    HttpxGmailTransport,
    hash_opaque_token,
    seal_token_bundle,
)
from app.features.department_ai.model_client import (
    DepartmentModelTransport,
    HttpxDepartmentModelTransport,
)
from app.services.evidence_service import StorageGateway, SupabaseStorageGateway

__all__ = [
    "DepartmentEmailService",
    "_INBOX_SYSTEM_PLACEHOLDER_GRIEVANCE",
    "_extract_intake_analysis_messages",
    "_utc_from_ms",
    "build_department_email_service",
]


class DepartmentEmailService(_EmailSyncMixin, _EmailOutboundMixin):
    """Orchestrates Gmail OAuth, Pub/Sub sync, evidence validation, AI intake triage, claims, and
    sends.
    """

    def __init__(
        self,
        repo: EmailRepository,
        gmail: GmailTransport,
        model_transport: DepartmentModelTransport,
        settings: Settings | None = None,
        classify_and_dispatch_fn: Callable[
            [AuthenticatedCitizen, EmailIntakeItemView], tuple[UUID | None, UUID | None]
        ]
        | None = None,
        storage_gateway: StorageGateway | None = None,
    ) -> None:
        self._repo = repo
        self._gmail = gmail
        self._model = model_transport
        self._settings = settings or get_settings()
        self._classify_and_dispatch_fn = classify_and_dispatch_fn
        if storage_gateway is not None:
            self._storage_gateway: StorageGateway | None = storage_gateway
        elif (self._settings.supabase_url or "").strip() and (
            self._settings.supabase_publishable_key or ""
        ).strip():
            self._storage_gateway = SupabaseStorageGateway(self._settings)
        else:
            self._storage_gateway = None

    # ------------------------------------------------------------------
    # Admin OAuth Connection Lifecycle
    # ------------------------------------------------------------------

    def list_admin_mailboxes(self, actor: AuthenticatedCitizen) -> list[MailboxConnectionView]:
        return self._repo.list_mailboxes_for_admin(actor.user_id)

    def start_oauth(
        self, actor: AuthenticatedCitizen, payload: OAuthStartRequest
    ) -> OAuthStartResponse:
        if not self._gmail.is_oauth_configured():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Gmail OAuth client credentials are not configured on the backend server.",
            )
        raw_state = f"lsoauth_{secrets.token_urlsafe(24)}"
        expires_at = datetime.now(UTC) + timedelta(minutes=15)
        mailbox = self._repo.upsert_pending_oauth_mailbox(
            actor.user_id,
            department_id=payload.department_id,
            department_agent_id=payload.department_agent_id,
            state_hash=hash_opaque_token(raw_state),
            expires_at=expires_at,
        )
        try:
            auth_url = self._gmail.build_oauth_authorize_url(
                state=raw_state, redirect_uri=payload.redirect_uri
            )
        except EmailError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return OAuthStartResponse(
            mailbox_connection_id=mailbox.id,
            department_id=mailbox.department_id,
            authorization_url=auth_url,
            state=raw_state,
            expires_at=expires_at,
            oauth_configured=True,
        )

    def complete_oauth_callback(
        self, actor: AuthenticatedCitizen, payload: OAuthCallbackRequest
    ) -> OAuthCallbackResponse:
        mailbox_id, department_id, initiated_by = self._repo.consume_oauth_state(
            state_hash=hash_opaque_token(payload.state)
        )
        if initiated_by != actor.user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="OAuth callback actor does not match the initiating administrator.",
            )
        try:
            tokens = self._gmail.exchange_oauth_code(
                code=payload.code, redirect_uri=payload.redirect_uri
            )
            email_address = self._gmail.get_profile_email(access_token=tokens.access_token)
        except EmailError as exc:
            self._repo.update_mailbox_watch_and_cursor(
                mailbox_connection_id=mailbox_id,
                status_override="error",
                last_sync_error=str(exc),
            )
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        watch_activated = False
        history_id: str | None = None
        watch_exp: datetime | None = None
        watch_res_id: str | None = None
        topic = (self._settings.gmail_pubsub_topic or "").strip()
        if topic:
            try:
                watch = self._gmail.watch_mailbox(
                    access_token=tokens.access_token, topic_name=topic
                )
                watch_activated = True
                history_id = watch.history_id
                watch_exp = _utc_from_ms(watch.expiration_ms)
                watch_res_id = watch.resource_id
            except EmailError as exc:
                # Mailbox still connects even if Pub/Sub topic watch registration needs retry.
                history_id = None
                self._repo.update_mailbox_watch_and_cursor(
                    mailbox_connection_id=mailbox_id,
                    last_sync_error=f"watch_deferred: {exc}",
                )

        sealed = seal_token_bundle(tokens, self._settings)
        scopes = [s for s in tokens.scope.split() if s] or [
            "https://www.googleapis.com/auth/gmail.readonly",
            "https://www.googleapis.com/auth/gmail.send",
            "https://www.googleapis.com/auth/gmail.modify",
        ]
        mailbox = self._repo.finalize_oauth_connection(
            mailbox_connection_id=mailbox_id,
            department_id=department_id,
            actor_user_id=actor.user_id,
            email_address=email_address,
            oauth_scopes=scopes,
            sealed_token_bundle=sealed,
            history_id=history_id,
            watch_expiration=watch_exp,
            watch_resource_id=watch_res_id,
        )
        return OAuthCallbackResponse(mailbox=mailbox, watch_activated=watch_activated)

    def renew_watch(
        self, actor: AuthenticatedCitizen, mailbox_connection_id: UUID
    ) -> MailboxConnectionView:
        mailbox = self._repo.get_mailbox_by_id_for_staff(actor.user_id, mailbox_connection_id)
        topic = (self._settings.gmail_pubsub_topic or "").strip()
        if not topic:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GMAIL_PUBSUB_TOPIC must be configured to register Gmail push watch.",
            )
        access_token = self._ensure_valid_access_token(mailbox.id)
        try:
            watch = self._gmail.watch_mailbox(access_token=access_token, topic_name=topic)
        except EmailError as exc:
            self._handle_mailbox_email_error(mailbox.id, exc)
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return self._repo.update_mailbox_watch_and_cursor(
            mailbox_connection_id=mailbox.id,
            history_id=watch.history_id,
            watch_expiration=_utc_from_ms(watch.expiration_ms),
            watch_resource_id=watch.resource_id,
            status_override="connected",
            clear_error=True,
        )

    def revoke_mailbox(
        self, actor: AuthenticatedCitizen, mailbox_connection_id: UUID
    ) -> MailboxConnectionView:
        try:
            _, tokens = self._repo.load_tokens_system(mailbox_connection_id)
            if tokens.refresh_token or tokens.access_token:
                self._gmail.revoke_token(token=tokens.refresh_token or tokens.access_token)
        except HTTPException:
            pass
        return self._repo.revoke_mailbox_connection(
            actor.user_id, mailbox_connection_id, reason="Revoked by platform administrator."
        )

    def _ensure_valid_access_token(self, mailbox_connection_id: UUID) -> str:
        _, tokens = self._repo.load_tokens_system(mailbox_connection_id)
        now_epoch = int(datetime.now(UTC).timestamp())
        if tokens.expires_at_epoch and tokens.expires_at_epoch <= now_epoch + 60:
            if not tokens.refresh_token:
                self._repo.update_mailbox_watch_and_cursor(
                    mailbox_connection_id=mailbox_connection_id,
                    status_override="revoked",
                    last_sync_error="OAuth refresh token missing; reauthorization required.",
                )
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Mailbox OAuth refresh token missing or revoked.",
                )
            try:
                refreshed = self._gmail.refresh_access_token(refresh_token=tokens.refresh_token)
                merged = GmailOAuthTokens(
                    access_token=refreshed.access_token,
                    refresh_token=refreshed.refresh_token or tokens.refresh_token,
                    scope=refreshed.scope or tokens.scope,
                    token_type=refreshed.token_type,
                    expires_at_epoch=refreshed.expires_at_epoch,
                )
                self._repo.save_tokens_system(mailbox_connection_id, merged)
                return merged.access_token
            except EmailError as exc:
                self._handle_mailbox_email_error(mailbox_connection_id, exc)
                raise HTTPException(status_code=502, detail=str(exc)) from exc
        return tokens.access_token

    def _handle_mailbox_email_error(self, mailbox_connection_id: UUID, exc: EmailError) -> None:
        if exc.code == "token_revoked":
            self._repo.update_mailbox_watch_and_cursor(
                mailbox_connection_id=mailbox_connection_id,
                status_override="revoked",
                last_sync_error=str(exc),
            )
        else:
            self._repo.update_mailbox_watch_and_cursor(
                mailbox_connection_id=mailbox_connection_id,
                status_override="error",
                last_sync_error=str(exc),
            )


def _default_classify_and_dispatch(
    actor: AuthenticatedCitizen, intake: EmailIntakeItemView, settings: Settings
) -> tuple[UUID | None, UUID | None]:
    if not intake.grievance_id:
        return None, None
    from app.features.department_ai.classification_service import (
        build_grievance_classification_service,
    )

    classifier = build_grievance_classification_service(settings)
    if intake.claimed_by_user_id == actor.user_id:
        triage = classifier.classify_grievance_after_intake(
            actor=actor,
            grievance_id=intake.grievance_id,
            tracking_ref=intake.grievance_tracking_ref
            or f"LS-EMAIL-{str(intake.grievance_id)[:8]}",
            title=intake.subject,
            description=intake.safe_summary or intake.raw_body_sanitized,
            broad_taluka=None,
            broad_locality="Email Intake",
            submitted_category_id="",
            submitted_department_id=intake.department_id,
        )
        return (triage.id, triage.work_item_id) if triage else (None, None)

    detail = classifier.classify_grievance_for_staff(
        actor, str(intake.grievance_id), force_reclassify=True
    )
    if detail.latest_triage:
        return detail.latest_triage.id, detail.latest_triage.work_item_id
    return None, None


def build_department_email_service(settings: Settings | None = None) -> DepartmentEmailService:
    cfg = settings or get_settings()
    return DepartmentEmailService(
        repo=PostgresEmailRepository(cfg),
        gmail=HttpxGmailTransport(cfg),
        model_transport=HttpxDepartmentModelTransport(cfg),
        settings=cfg,
        classify_and_dispatch_fn=lambda a, i: _default_classify_and_dispatch(a, i, cfg),
    )
