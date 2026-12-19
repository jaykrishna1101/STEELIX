"""Mailbox & OAuth repository mixin for Phase 5 Department Email Integration."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.features.ai_case.guardrails import redact_secrets
from app.features.department_ai.email_schemas import (
    MailboxConnectionView,
    MailboxStatus,
)
from app.features.department_ai.gmail_client import (
    GmailOAuthTokens,
    seal_token_bundle,
    unseal_token_bundle,
)


class _EmailMailboxRepoMixin:
    _MAILBOX_SELECT = """
        SELECT m.id, m.department_id, d.source_department_id, d.department_name,
            m.department_agent_id,
               m.connector_binding_id, m.provider, m.email_address, m.oauth_scopes,
               m.secret_ref, m.status, m.history_id, m.watch_expiration,
               m.watch_resource_id, m.last_sync_at, m.last_sync_error,
               m.connected_at, m.revoked_at, m.updated_at
        FROM app.department_mailbox_connections m
        JOIN app.departments d ON d.id = m.department_id
    """

    def _row_to_mailbox(self, row: tuple[Any, ...]) -> MailboxConnectionView:
        return MailboxConnectionView(
            id=row[0],
            department_id=row[1],
            department_code=row[2],
            department_name=row[3],
            department_agent_id=row[4],
            connector_binding_id=row[5],
            provider="gmail_oauth",
            email_address=row[7],
            oauth_scopes=list(row[8] or []),
            secret_ref=str(row[9]),
            status=row[10],
            history_id=row[11],
            watch_expiration=row[12],
            watch_resource_id=row[13],
            last_sync_at=row[14],
            last_sync_error=row[15],
            connected_at=row[16],
            revoked_at=row[17],
            updated_at=row[18],
            oauth_configured=bool(
                (self._settings.gmail_oauth_client_id or "").strip()
                and (self._settings.gmail_oauth_client_secret or "").strip()
            ),
        )

    def _require_platform_admin(self, conn: Any, actor_user_id: UUID) -> None:
        row = conn.execute("SELECT app.is_platform_admin(%s)", (str(actor_user_id),)).fetchone()
        if not row or not bool(row[0]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Platform admin privilege required for mailbox OAuth management.",
            )

    def _require_department_staff(
        self, conn: Any, actor_user_id: UUID, department_id: UUID | None = None
    ) -> None:
        admin_row = conn.execute(
            "SELECT app.is_platform_admin(%s)", (str(actor_user_id),)
        ).fetchone()
        if admin_row and bool(admin_row[0]):
            return
        if department_id is not None:
            row = conn.execute(
                """
                SELECT 1 FROM app.staff_assignments sa
                WHERE sa.user_id = %s AND sa.is_active = true
                  AND sa.role IN ('officer', 'supervisor', 'admin')
                  AND sa.department_id = %s
                LIMIT 1
                """,
                (str(actor_user_id), str(department_id)),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT 1 FROM app.staff_assignments sa
                WHERE sa.user_id = %s AND sa.is_active = true
                  AND sa.role IN ('officer', 'supervisor', 'admin')
                LIMIT 1
                """,
                (str(actor_user_id),),
            ).fetchone()
        if not row:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Authorized department staff assignment is required.",
            )

    def list_mailboxes_for_admin(self, actor_user_id: UUID) -> list[MailboxConnectionView]:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_platform_admin(conn, actor_user_id)
            rows = conn.execute(self._MAILBOX_SELECT + " ORDER BY d.department_name ASC").fetchall()
            return [self._row_to_mailbox(r) for r in rows]

    def get_mailbox_for_department(
        self, actor_user_id: UUID, department_id: UUID
    ) -> MailboxConnectionView | None:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_department_staff(conn, actor_user_id, department_id)
            row = conn.execute(
                self._MAILBOX_SELECT + " WHERE m.department_id = %s LIMIT 1",
                (str(department_id),),
            ).fetchone()
            return self._row_to_mailbox(row) if row else None

    def get_mailbox_by_id_for_staff(
        self, actor_user_id: UUID, mailbox_connection_id: UUID
    ) -> MailboxConnectionView:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_department_staff(conn, actor_user_id)
            row = conn.execute(
                self._MAILBOX_SELECT + " WHERE m.id = %s LIMIT 1",
                (str(mailbox_connection_id),),
            ).fetchone()
            if not row:
                raise HTTPException(
                    status_code=404, detail="Department mailbox not found or inaccessible."
                )
            return self._row_to_mailbox(row)

    def upsert_pending_oauth_mailbox(
        self,
        actor_user_id: UUID,
        *,
        department_id: UUID,
        department_agent_id: UUID | None,
        state_hash: str,
        expires_at: datetime,
    ) -> MailboxConnectionView:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_platform_admin(conn, actor_user_id)
            dept_exists = conn.execute(
                "SELECT 1 FROM app.departments WHERE id = %s",
                (str(department_id),),
            ).fetchone()
            if not dept_exists:
                raise HTTPException(status_code=404, detail="Department not found.")
            resolved_agent_id = department_agent_id
            if resolved_agent_id is None:
                ag_row = conn.execute(
                    "SELECT id FROM app.department_agents WHERE department_id = %s LIMIT 1",
                    (str(department_id),),
                ).fetchone()
                resolved_agent_id = ag_row[0] if ag_row else None

        secret_ref = f"vault:gmail-oauth/{department_id}"
        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            row = conn.execute(
                """
                INSERT INTO app.department_mailbox_connections (
                    department_id, department_agent_id, secret_ref, status, connected_by_user_id
                )
                VALUES (%s, %s, %s, 'pending_oauth', %s)
                ON CONFLICT (department_id) DO UPDATE
                SET department_agent_id = COALESCE(EXCLUDED.department_agent_id,
                    app.department_mailbox_connections.department_agent_id),
                    connected_by_user_id = EXCLUDED.connected_by_user_id,
                    status = CASE
                        WHEN app.department_mailbox_connections.status IN (
                            'revoked', 'disconnected', 'error'
                        )
                        THEN 'pending_oauth'
                        ELSE app.department_mailbox_connections.status
                    END,
                    updated_at = now()
                RETURNING id
                """,
                (
                    str(department_id),
                    str(resolved_agent_id) if resolved_agent_id else None,
                    secret_ref,
                    str(actor_user_id),
                ),
            ).fetchone()
            assert row is not None
            conn_id = row[0]
            conn.execute(
                """
                INSERT INTO app.department_mailbox_oauth_states (
                    state_hash, mailbox_connection_id, department_id, initiated_by_user_id,
                    expires_at
                )
                VALUES (%s, %s, %s, %s, %s)
                """,
                (state_hash, str(conn_id), str(department_id), str(actor_user_id), expires_at),
            )
            mb_row = conn.execute(
                self._MAILBOX_SELECT + " WHERE m.id = %s",
                (str(conn_id),),
            ).fetchone()
            assert mb_row is not None
            return self._row_to_mailbox(mb_row)

    def consume_oauth_state(self, *, state_hash: str) -> tuple[UUID, UUID, UUID]:
        with self._open_svc(self._settings) as conn:
            row = conn.execute(
                """
                SELECT mailbox_connection_id, department_id, initiated_by_user_id, expires_at,
                    consumed_at
                FROM app.department_mailbox_oauth_states
                WHERE state_hash = %s
                FOR UPDATE
                """,
                (state_hash,),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=400, detail="Invalid OAuth state parameter.")
            if row[4] is not None:
                raise HTTPException(
                    status_code=400, detail="OAuth state has already been consumed."
                )
            if row[3] < datetime.now(UTC):
                raise HTTPException(status_code=400, detail="OAuth state has expired.")
            conn.execute(
                "UPDATE app.department_mailbox_oauth_states SET consumed_at = now() WHERE "
                "state_hash = %s",
                (state_hash,),
            )
            return row[0], row[1], row[2]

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
    ) -> MailboxConnectionView:
        secret_ref = f"vault:gmail-oauth/{department_id}"
        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            conn.execute(
                """
                INSERT INTO app.department_mailbox_secrets (mailbox_connection_id,
                    sealed_token_bundle, key_version)
                VALUES (%s, %s, 'v1')
                ON CONFLICT (mailbox_connection_id) DO UPDATE
                SET sealed_token_bundle = EXCLUDED.sealed_token_bundle,
                    updated_at = now()
                """,
                (str(mailbox_connection_id), sealed_token_bundle),
            )
            binding_id: UUID | None = None
            ag_row = conn.execute(
                "SELECT id FROM app.department_agents WHERE department_id = %s LIMIT 1",
                (str(department_id),),
            ).fetchone()
            if ag_row:
                agent_id = ag_row[0]
                b_row = conn.execute(
                    """
                    INSERT INTO app.agent_connector_bindings (
                        department_agent_id, connector_key, connector_type, display_name,
                        endpoint_ref, secret_ref, scopes, is_enabled, verification_status,
                        last_health_check_at, last_health_detail
                    )
                    VALUES (%s, 'gmail-mailbox', 'gmail', %s, %s, %s, %s, true, 'verified', now(),
                        %s)
                    ON CONFLICT (department_agent_id, connector_key) DO UPDATE
                    SET display_name = EXCLUDED.display_name,
                        endpoint_ref = EXCLUDED.endpoint_ref,
                        secret_ref = EXCLUDED.secret_ref,
                        scopes = EXCLUDED.scopes,
                        is_enabled = true,
                        verification_status = 'verified',
                        last_health_check_at = now(),
                        last_health_detail = EXCLUDED.last_health_detail,
                        updated_at = now()
                    RETURNING id
                    """,
                    (
                        str(agent_id),
                        f"Department Gmail ({email_address})",
                        f"gmail://{email_address}",
                        secret_ref,
                        oauth_scopes,
                        f"OAuth connected for {email_address}",
                    ),
                ).fetchone()
                binding_id = b_row[0] if b_row else None

            conn.execute(
                """
                UPDATE app.department_mailbox_connections
                SET connector_binding_id = COALESCE(%s, connector_binding_id),
                    email_address = %s,
                    oauth_scopes = %s,
                    secret_ref = %s,
                    status = 'connected',
                    history_id = COALESCE(%s, history_id),
                    watch_expiration = COALESCE(%s, watch_expiration),
                    watch_resource_id = COALESCE(%s, watch_resource_id),
                    last_sync_error = NULL,
                    connected_by_user_id = %s,
                    connected_at = now(),
                    revoked_at = NULL,
                    updated_at = now()
                WHERE id = %s
                """,
                (
                    str(binding_id) if binding_id else None,
                    email_address.strip().lower(),
                    oauth_scopes,
                    secret_ref,
                    history_id,
                    watch_expiration,
                    watch_resource_id,
                    str(actor_user_id),
                    str(mailbox_connection_id),
                ),
            )
            mb_row = conn.execute(
                self._MAILBOX_SELECT + " WHERE m.id = %s",
                (str(mailbox_connection_id),),
            ).fetchone()
            assert mb_row is not None
            return self._row_to_mailbox(mb_row)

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
    ) -> MailboxConnectionView:
        with self._open_svc(self._settings) as conn:
            conn.execute(
                """
                UPDATE app.department_mailbox_connections
                SET history_id = COALESCE(%s, history_id),
                    watch_expiration = COALESCE(%s, watch_expiration),
                    watch_resource_id = COALESCE(%s, watch_resource_id),
                    status = COALESCE(%s, status),
                    last_sync_at = now(),
                    last_sync_error = CASE WHEN %s THEN NULL ELSE COALESCE(%s, last_sync_error) END,
                    updated_at = now()
                WHERE id = %s
                """,
                (
                    history_id,
                    watch_expiration,
                    watch_resource_id,
                    status_override,
                    clear_error,
                    redact_secrets(last_sync_error or "")[:400] if last_sync_error else None,
                    str(mailbox_connection_id),
                ),
            )
            row = conn.execute(
                self._MAILBOX_SELECT + " WHERE m.id = %s",
                (str(mailbox_connection_id),),
            ).fetchone()
            assert row is not None
            return self._row_to_mailbox(row)

    def revoke_mailbox_connection(
        self, actor_user_id: UUID, mailbox_connection_id: UUID, *, reason: str
    ) -> MailboxConnectionView:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_platform_admin(conn, actor_user_id)
        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            conn.execute(
                "DELETE FROM app.department_mailbox_secrets WHERE mailbox_connection_id = %s",
                (str(mailbox_connection_id),),
            )
            row = conn.execute(
                """
                UPDATE app.department_mailbox_connections
                SET status = 'revoked',
                    revoked_at = now(),
                    watch_expiration = NULL,
                    last_sync_error = %s,
                    updated_at = now()
                WHERE id = %s
                RETURNING connector_binding_id
                """,
                (redact_secrets(reason)[:300], str(mailbox_connection_id)),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Department mailbox not found.")
            if row[0] is not None:
                conn.execute(
                    """
                    UPDATE app.agent_connector_bindings
                    SET is_enabled = false, verification_status = 'failed',
                        last_health_check_at = now(), last_health_detail = %s
                    WHERE id = %s
                    """,
                    (redact_secrets(reason)[:300], str(row[0])),
                )
            mb_row = conn.execute(
                self._MAILBOX_SELECT + " WHERE m.id = %s",
                (str(mailbox_connection_id),),
            ).fetchone()
            assert mb_row is not None
            return self._row_to_mailbox(mb_row)

    def load_tokens_system(
        self, mailbox_connection_id: UUID
    ) -> tuple[MailboxConnectionView, GmailOAuthTokens]:
        with self._open_svc(self._settings) as conn:
            mb_row = conn.execute(
                self._MAILBOX_SELECT + " WHERE m.id = %s",
                (str(mailbox_connection_id),),
            ).fetchone()
            if not mb_row:
                raise HTTPException(status_code=404, detail="Department mailbox not found.")
            mb = self._row_to_mailbox(mb_row)
            if mb.status in {"revoked", "disconnected"}:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Mailbox OAuth authorization has been revoked or disconnected.",
                )
            sec_row = conn.execute(
                "SELECT sealed_token_bundle FROM app.department_mailbox_secrets WHERE "
                "mailbox_connection_id = %s",
                (str(mailbox_connection_id),),
            ).fetchone()
            if not sec_row:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="No stored OAuth credentials found for this mailbox.",
                )
            return mb, unseal_token_bundle(str(sec_row[0]), self._settings)

    def save_tokens_system(self, mailbox_connection_id: UUID, tokens: GmailOAuthTokens) -> None:
        sealed = seal_token_bundle(tokens, self._settings)
        with self._open_svc(self._settings) as conn:
            conn.execute(
                """
                INSERT INTO app.department_mailbox_secrets (mailbox_connection_id,
                    sealed_token_bundle, key_version)
                VALUES (%s, %s, 'v1')
                ON CONFLICT (mailbox_connection_id) DO UPDATE
                SET sealed_token_bundle = EXCLUDED.sealed_token_bundle,
                    updated_at = now()
                """,
                (str(mailbox_connection_id), sealed),
            )

    def find_connected_mailbox_by_email_system(
        self, email_address: str
    ) -> MailboxConnectionView | None:
        clean = email_address.strip().lower()
        with self._open_svc(self._settings) as conn:
            row = conn.execute(
                self._MAILBOX_SELECT + " WHERE lower(m.email_address) = %s LIMIT 1",
                (clean,),
            ).fetchone()
            return self._row_to_mailbox(row) if row else None
