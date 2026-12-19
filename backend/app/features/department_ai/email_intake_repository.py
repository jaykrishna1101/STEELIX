"""Inbound email staging, claims & grievance conversion mixin for Phase 5."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.features.ai_case.guardrails import redact_secrets
from app.features.department_ai.email_schemas import (
    EmailIntakeItemView,
    IntakeAttachmentView,
)
from app.features.status_transitions.schemas import TransitionRequest
from app.services.grievance_intake_service import CategoryPolicySnapshot


class _EmailIntakeRepoMixin:
    _INTAKE_SELECT = """
        SELECT i.id, i.mailbox_connection_id, i.department_id, d.source_department_id,
            d.department_name,
               i.provider_message_id, i.provider_thread_id, i.rfc822_message_id, i.in_reply_to,
               i.sender_email, i.sender_name, i.reply_to_email, i.subject, i.raw_body_sanitized,
               i.safe_summary, i.privacy_risk, i.is_complaint, i.is_auto_reply, i.auto_reply_reason,
               i.is_spoof_suspect, i.auth_results_summary, i.processing_status, i.identity_status,
               i.claim_expires_at, i.claimed_by_user_id, i.claimed_at, i.grievance_id,
               g.tracking_ref, i.triage_run_id, i.work_item_id, i.classification_preview,
               i.error_code, i.error_detail, i.received_at, i.created_at
        FROM app.department_email_intake_items i
        JOIN app.departments d ON d.id = i.department_id
        LEFT JOIN app.grievances g ON g.id = i.grievance_id
    """

    def _load_attachments(
        self, conn: Any, intake_ids: list[UUID]
    ) -> dict[UUID, list[IntakeAttachmentView]]:
        if not intake_ids:
            return {}
        rows = conn.execute(
            """
            SELECT id, intake_item_id, provider_attachment_id, filename, declared_mime_type,
                   verified_mime_type, size_bytes, sha256, exif_stripped, storage_object_key,
                   validation_status, rejection_reason, created_at
            FROM app.department_email_intake_attachments
            WHERE intake_item_id = ANY(%s::uuid[])
            ORDER BY created_at ASC
            """,
            ([str(x) for x in intake_ids],),
        ).fetchall()
        grouped: dict[UUID, list[IntakeAttachmentView]] = {}
        for r in rows:
            item = IntakeAttachmentView(
                id=r[0],
                intake_item_id=r[1],
                provider_attachment_id=r[2],
                filename=r[3],
                declared_mime_type=r[4],
                verified_mime_type=r[5],
                size_bytes=int(r[6] or 0),
                sha256=r[7],
                exif_stripped=bool(r[8]),
                storage_object_key=r[9],
                validation_status=r[10],
                rejection_reason=r[11],
                created_at=r[12],
            )
            grouped.setdefault(item.intake_item_id, []).append(item)
        return grouped

    def _row_to_intake(
        self, row: tuple[Any, ...], attachments_map: dict[UUID, list[IntakeAttachmentView]]
    ) -> EmailIntakeItemView:
        item_id = row[0]
        return EmailIntakeItemView(
            id=item_id,
            mailbox_connection_id=row[1],
            department_id=row[2],
            department_code=row[3],
            department_name=row[4],
            provider_message_id=row[5],
            provider_thread_id=row[6],
            rfc822_message_id=row[7],
            in_reply_to=row[8],
            sender_email=row[9],
            sender_name=row[10],
            reply_to_email=row[11],
            subject=row[12],
            raw_body_sanitized=row[13],
            safe_summary=row[14],
            privacy_risk=row[15],
            is_complaint=row[16],
            is_auto_reply=bool(row[17]),
            auto_reply_reason=row[18],
            is_spoof_suspect=bool(row[19]),
            auth_results_summary=row[20],
            processing_status=row[21],
            identity_status=row[22],
            claim_expires_at=row[23],
            claimed_by_user_id=row[24],
            claimed_at=row[25],
            grievance_id=row[26],
            grievance_tracking_ref=row[27],
            triage_run_id=row[28],
            work_item_id=row[29],
            classification_preview=row[30],
            error_code=row[31],
            error_detail=row[32],
            received_at=row[33],
            created_at=row[34],
            attachments=attachments_map.get(item_id, []),
        )

    def list_intake_items(
        self,
        actor_user_id: UUID,
        *,
        department_id: UUID | None = None,
        grievance_id: UUID | None = None,
        limit: int = 50,
    ) -> list[EmailIntakeItemView]:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_department_staff(conn, actor_user_id, department_id)
            clauses: list[str] = []
            params: list[Any] = []
            if department_id is not None:
                clauses.append("i.department_id = %s")
                params.append(str(department_id))
            if grievance_id is not None:
                clauses.append("i.grievance_id = %s")
                params.append(str(grievance_id))
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params.append(limit)
            rows = conn.execute(
                self._INTAKE_SELECT + f" {where} ORDER BY i.created_at DESC LIMIT %s",
                tuple(params),
            ).fetchall()
            att_map = self._load_attachments(conn, [r[0] for r in rows])
            return [self._row_to_intake(r, att_map) for r in rows]

    def get_intake_item(self, actor_user_id: UUID, intake_item_id: UUID) -> EmailIntakeItemView:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_department_staff(conn, actor_user_id)
            row = conn.execute(
                self._INTAKE_SELECT + " WHERE i.id = %s LIMIT 1",
                (str(intake_item_id),),
            ).fetchone()
            if not row:
                raise HTTPException(
                    status_code=404, detail="Email intake item not found or inaccessible."
                )
            att_map = self._load_attachments(conn, [row[0]])
            return self._row_to_intake(row, att_map)

    def get_intake_item_system(self, intake_item_id: UUID) -> EmailIntakeItemView:
        with self._open_svc(self._settings) as conn:
            row = conn.execute(
                self._INTAKE_SELECT + " WHERE i.id = %s LIMIT 1",
                (str(intake_item_id),),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Email intake item not found.")
            att_map = self._load_attachments(conn, [row[0]])
            return self._row_to_intake(row, att_map)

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
    ) -> tuple[EmailIntakeItemView, bool]:
        initial_status = "IGNORED_AUTO_REPLY" if is_auto_reply else "STAGED"
        initial_identity = "OFFICER_REVIEW_REQUIRED" if is_spoof_suspect else "UNCLAIMED"
        with self._open_svc(self._settings) as conn:
            existing = conn.execute(
                "SELECT id FROM app.department_email_intake_items WHERE mailbox_connection_id = %s "
                "AND provider_message_id = %s",
                (str(mailbox_connection_id), provider_message_id),
            ).fetchone()
            if existing:
                row = conn.execute(
                    self._INTAKE_SELECT + " WHERE i.id = %s",
                    (str(existing[0]),),
                ).fetchone()
                assert row is not None
                return self._row_to_intake(row, self._load_attachments(conn, [row[0]])), False

            inserted = conn.execute(
                """
                INSERT INTO app.department_email_intake_items (
                    mailbox_connection_id, department_id, provider_message_id, provider_thread_id,
                    rfc822_message_id, in_reply_to, sender_email, sender_name, reply_to_email,
                    subject, raw_body_sanitized, is_auto_reply, auto_reply_reason,
                    is_spoof_suspect, auth_results_summary, processing_status, identity_status,
                    received_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
                RETURNING id
                """,
                (
                    str(mailbox_connection_id),
                    str(department_id),
                    provider_message_id,
                    provider_thread_id,
                    rfc822_message_id,
                    in_reply_to,
                    sender_email,
                    sender_name,
                    reply_to_email,
                    subject,
                    raw_body_sanitized,
                    is_auto_reply,
                    auto_reply_reason,
                    is_spoof_suspect,
                    auth_results_summary,
                    initial_status,
                    initial_identity,
                    received_at,
                ),
            ).fetchone()
            assert inserted is not None
            item_id = inserted[0]
            for att in attachments:
                conn.execute(
                    """
                    INSERT INTO app.department_email_intake_attachments (
                        intake_item_id, provider_attachment_id, filename, declared_mime_type,
                        verified_mime_type, size_bytes, sha256, exif_stripped, storage_object_key,
                        validation_status, rejection_reason
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        str(item_id),
                        att.get("provider_attachment_id"),
                        att["filename"],
                        att.get("declared_mime_type"),
                        att.get("verified_mime_type"),
                        int(att.get("size_bytes") or 0),
                        att.get("sha256"),
                        bool(att.get("exif_stripped", False)),
                        att.get("storage_object_key"),
                        att["validation_status"],
                        att.get("rejection_reason"),
                    ),
                )
            row = conn.execute(
                self._INTAKE_SELECT + " WHERE i.id = %s",
                (str(item_id),),
            ).fetchone()
            assert row is not None
            return self._row_to_intake(row, self._load_attachments(conn, [item_id])), True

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
    ) -> EmailIntakeItemView:
        with self._open_svc(self._settings) as conn:
            conn.execute(
                """
                UPDATE app.department_email_intake_items
                SET safe_summary = COALESCE(%s, safe_summary),
                    privacy_risk = %s,
                    is_complaint = COALESCE(%s, is_complaint),
                    processing_status = %s,
                    identity_status = %s,
                    classification_preview = COALESCE(%s::jsonb, classification_preview),
                    error_code = %s,
                    error_detail = %s,
                    updated_at = now()
                WHERE id = %s
                """,
                (
                    safe_summary,
                    privacy_risk,
                    is_complaint,
                    processing_status,
                    identity_status,
                    json.dumps(classification_preview)
                    if classification_preview is not None
                    else None,
                    error_code,
                    redact_secrets(error_detail or "")[:400] if error_detail else None,
                    str(intake_item_id),
                ),
            )
            row = conn.execute(
                self._INTAKE_SELECT + " WHERE i.id = %s", (str(intake_item_id),)
            ).fetchone()
            assert row is not None
            return self._row_to_intake(row, self._load_attachments(conn, [intake_item_id]))

    def issue_claim_token(
        self,
        actor_user_id: UUID,
        *,
        intake_item_id: UUID,
        claim_token_hash: str,
        expires_at: datetime,
    ) -> EmailIntakeItemView:
        with self._open_rls(actor_user_id, self._settings) as conn:
            item_row = conn.execute(
                "SELECT department_id, is_spoof_suspect, identity_status FROM "
                "app.department_email_intake_items WHERE id = %s",
                (str(intake_item_id),),
            ).fetchone()
            if not item_row:
                raise HTTPException(
                    status_code=404, detail="Email intake item not found or inaccessible."
                )
            self._require_department_staff(conn, actor_user_id, item_row[0])
            if bool(item_row[1]):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Cannot issue self-claim token for spoof-suspect sender; officer "
                        "verification required."
                    ),
                )
            if item_row[2] == "VERIFIED_OWNER":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT, detail="Intake item already claimed."
                )

        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            conn.execute(
                """
                UPDATE app.department_email_intake_items
                SET claim_token_hash = %s,
                    claim_expires_at = %s,
                    identity_status = 'CLAIM_TOKEN_ISSUED',
                    processing_status = CASE
                        WHEN processing_status IN ('TRIAGED', 'STAGED') THEN 'AWAITING_CLAIM'
                        ELSE processing_status
                    END,
                    updated_at = now()
                WHERE id = %s
                """,
                (claim_token_hash, expires_at, str(intake_item_id)),
            )
            row = conn.execute(
                self._INTAKE_SELECT + " WHERE i.id = %s", (str(intake_item_id),)
            ).fetchone()
            assert row is not None
            return self._row_to_intake(row, self._load_attachments(conn, [intake_item_id]))

    def claim_intake_by_token(
        self, actor_user_id: UUID, *, claim_token_hash: str
    ) -> EmailIntakeItemView:
        try:
            with self._open_rls(actor_user_id, self._settings) as conn:
                res = conn.execute(
                    "SELECT app.verify_email_intake_claim_token(%s)",
                    (claim_token_hash,),
                ).fetchone()
                assert res is not None
                intake_id = res[0]
                row = conn.execute(
                    self._INTAKE_SELECT + " WHERE i.id = %s", (str(intake_id),)
                ).fetchone()
                assert row is not None
                return self._row_to_intake(row, self._load_attachments(conn, [intake_id]))
        except Exception as exc:
            msg = str(exc)
            if "Invalid or unknown" in msg:
                raise HTTPException(
                    status_code=404, detail="Invalid or unknown claim token."
                ) from exc
            if "expired" in msg or "already been claimed" in msg:
                raise HTTPException(status_code=409, detail=msg) from exc
            raise

    def _convert_locked_item_in_tx(
        self,
        conn: Any,
        *,
        actor_user_id: UUID,
        intake_item_id: UUID,
        item: tuple[Any, ...],
        citizen_user_id: UUID,
        category_code: str | None,
        jurisdiction_id: UUID | None,
        priority: str | None,
    ) -> tuple[EmailIntakeItemView, UUID, str]:
        if item[5] is not None:
            g_existing = conn.execute(
                "SELECT id, tracking_ref FROM app.grievances WHERE id = %s",
                (str(item[5]),),
            ).fetchone()
            if g_existing:
                row = conn.execute(
                    self._INTAKE_SELECT + " WHERE i.id = %s", (str(intake_item_id),)
                ).fetchone()
                assert row is not None
                return (
                    self._row_to_intake(row, self._load_attachments(conn, [intake_item_id])),
                    g_existing[0],
                    g_existing[1],
                )

        citizen_exists = conn.execute(
            "SELECT id FROM app.user_profiles WHERE id = %s",
            (str(citizen_user_id),),
        ).fetchone()
        if not citizen_exists:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "Target citizen profile does not exist; fake citizen accounts are prohibited."
                ),
            )

        preview = dict(item[6] or {})
        explicit_cat = (category_code or "").strip()
        preview_cat = str(preview.get("recommended_category_id") or "").strip()
        cat_row = None
        classification_provenance = "unclassified_needs_triage"
        is_unclassified = False

        def _fetch_cat(cat_id: str) -> tuple[Any, ...] | None:
            jur_str = str(jurisdiction_id) if jurisdiction_id else None
            return conn.execute(
                """
                SELECT cm.category_id, cm.category_name, cm.subcategory,
                       COALESCE(ov.target_department_id, cm.responsible_department_id),
                       d.department_name, d.is_exempt_24x7,
                       cm.sla_days, cm.sensitive, cm.identity_hiding,
                       cm.default_priority, cm.auto_resolution_allowed
                FROM app.category_master cm
                LEFT JOIN LATERAL (
                    SELECT o.target_department_id
                    FROM app.department_routing_overrides o
                    WHERE o.category_id = cm.category_id
                      AND o.is_active = true
                      AND o.effective_from <= now()
                      AND (
                          o.jurisdiction_id IS NULL
                          OR (%s::uuid IS NOT NULL AND o.jurisdiction_id = %s::uuid)
                      )
                    ORDER BY (o.jurisdiction_id IS NOT NULL) DESC, o.effective_from DESC
                    LIMIT 1
                ) ov ON true
                JOIN app.departments d
                  ON d.id = COALESCE(ov.target_department_id, cm.responsible_department_id)
                WHERE cm.category_id = %s
                LIMIT 1
                """,
                (jur_str, jur_str, cat_id),
            ).fetchone()

        if explicit_cat:
            cat_row = _fetch_cat(explicit_cat)
            if cat_row is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Category '{explicit_cat}' was not found in category_master.",
                )
            classification_provenance = "officer_selected"
        elif preview_cat:
            cat_row = _fetch_cat(preview_cat)
            if cat_row is not None:
                classification_provenance = "ai_preview"

        if cat_row is None:
            dept_meta = conn.execute(
                """
                SELECT d.source_department_id, d.default_intake_category_id
                FROM app.departments d
                WHERE d.id = %s
                LIMIT 1
                """,
                (str(item[1]),),
            ).fetchone()
            if dept_meta is None:
                raise HTTPException(status_code=404, detail="Department not found.")
            dept_code, declared_default_cat = str(dept_meta[0]), dept_meta[1]
            if declared_default_cat:
                cat_row = _fetch_cat(str(declared_default_cat))
                if cat_row is not None:
                    classification_provenance = "declared_department_default"
            if cat_row is None:
                sentinel_id = f"UNCLASSIFIED_{dept_code[:40]}"
                conn.execute(
                    """
                    INSERT INTO app.category_master (
                        category_id, category_name, subcategory,
                        responsible_department_id, sla_days, sensitive,
                        identity_hiding, default_priority, auto_resolution_allowed
                    )
                    VALUES (%s, %s, %s, %s, 7, false, false, 'MEDIUM', false)
                    ON CONFLICT (category_id) DO NOTHING
                    """,
                    (
                        sentinel_id,
                        "Unclassified — Needs Human Triage",
                        "Email Intake Review",
                        str(item[1]),
                    ),
                )
                cat_row = _fetch_cat(sentinel_id)
                is_unclassified = True
                classification_provenance = "unclassified_needs_triage"

        if cat_row is None:
            raise HTTPException(
                status_code=500,
                detail="Unable to resolve category_master policy for email conversion.",
            )

        category = CategoryPolicySnapshot(
            category_id=str(cat_row[0]),
            category_name=str(cat_row[1]),
            subcategory=str(cat_row[2]),
            department_id=cat_row[3],
            department_name=str(cat_row[4]),
            is_exempt_24x7=bool(cat_row[5]),
            sla_days=int(cat_row[6]),
            sensitive=bool(cat_row[7]),
            identity_hiding=bool(cat_row[8]),
            default_priority=str(cat_row[9]),
            auto_resolution_allowed=bool(cat_row[10]),
        )
        eff_prio = priority or preview.get("recommended_priority") or category.default_priority

        j_row = None
        if jurisdiction_id is not None:
            j_row = conn.execute(
                "SELECT id, name FROM app.jurisdictions WHERE id = %s",
                (str(jurisdiction_id),),
            ).fetchone()
            if j_row is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Jurisdiction '{jurisdiction_id}' not found.",
                )
        eff_juris_id = j_row[0] if j_row else None
        taluka_name = str(j_row[1]) if j_row else None

        raw_body = str(item[3] or item[4] or item[2] or "Email complaint").strip()
        created = self._create_grievance_in_tx(
            conn,
            citizen_user_id=citizen_user_id,
            actor_user_id=actor_user_id,
            actor_kind="citizen" if actor_user_id == citizen_user_id else "officer",
            category=category,
            jurisdiction_id=eff_juris_id,
            taluka_name=taluka_name[:100] if taluka_name else None,
            title=str(item[2] or "Email Grievance")[:200],
            description=raw_body,
            locality=None,
            priority_override=eff_prio,
            status_reason_code="EMAIL_INTAKE_CONVERTED",
            status_safe_note="Grievance created from verified department email intake.",
            audit_action="EMAIL_INTAKE_CONVERTED_TO_GRIEVANCE",
            audit_extra_metadata={
                "intake_item_id": str(intake_item_id),
                "classification_provenance": classification_provenance,
                "requires_human_triage": is_unclassified,
            },
        )
        new_g_id, new_ref = created.grievance_id, created.tracking_ref

        if is_unclassified:
            self._apply_status_transition_in_tx(
                conn,
                grievance_lookup_sql="g.id = %s",
                grievance_lookup_val=new_g_id,
                actor_user_id=actor_user_id,
                actor_role="citizen" if actor_user_id == citizen_user_id else "officer",
                actor_kind="system",
                payload=TransitionRequest(
                    to_status="TRIAGE_PENDING",
                    reason_code="UNCLASSIFIED_EMAIL_TRIAGE_REQUIRED",
                    safe_note=(
                        "Email intake lacks verified category or jurisdiction; routed to human "
                        "triage."
                    ),
                    expected_version=1,
                ),
            )

        att_rows = conn.execute(
            """
            SELECT filename, declared_mime_type, verified_mime_type,
                   size_bytes, sha256, storage_object_key,
                   COALESCE(storage_bucket, %s)
            FROM app.department_email_intake_attachments
            WHERE intake_item_id = %s
              AND validation_status = 'VALIDATED'
              AND storage_object_key IS NOT NULL
              AND sha256 ~ '^[0-9a-f]{64}$'
              AND size_bytes > 0
            """,
            (self._settings.evidence_storage_bucket, str(intake_item_id)),
        ).fetchall()
        for a_name, a_decl, a_ver, a_size, a_sha, a_key, a_bucket in att_rows:
            conn.execute(
                """
                INSERT INTO app.grievance_attachments (
                    grievance_id, uploaded_by, storage_bucket, storage_object_key,
                    original_filename, declared_mime_type, verified_mime_type,
                    file_size_bytes, sha256, scan_status, visibility
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'CLEAN', 'CASE_RESTRICTED')
                ON CONFLICT (storage_object_key) DO NOTHING
                """,
                (
                    str(new_g_id),
                    str(citizen_user_id),
                    str(a_bucket),
                    str(a_key),
                    str(a_name),
                    str(a_decl or a_ver or "application/octet-stream"),
                    str(a_ver) if a_ver else None,
                    int(a_size),
                    str(a_sha),
                ),
            )

        preview["classification_provenance"] = classification_provenance
        preview["requires_human_triage"] = is_unclassified
        conn.execute(
            """
            UPDATE app.department_email_intake_items
            SET grievance_id = %s,
                claimed_by_user_id = COALESCE(claimed_by_user_id, %s),
                claimed_at = COALESCE(claimed_at, now()),
                identity_status = 'VERIFIED_OWNER',
                processing_status = 'CONVERTED_TO_GRIEVANCE',
                claim_token_hash = NULL,
                classification_preview = %s::jsonb,
                updated_at = now()
            WHERE id = %s
            """,
            (
                str(new_g_id),
                str(citizen_user_id),
                json.dumps(preview),
                str(intake_item_id),
            ),
        )
        row = conn.execute(
            self._INTAKE_SELECT + " WHERE i.id = %s", (str(intake_item_id),)
        ).fetchone()
        assert row is not None
        return (
            self._row_to_intake(row, self._load_attachments(conn, [intake_item_id])),
            new_g_id,
            new_ref,
        )

    def claim_and_convert_intake_by_token(
        self,
        actor_user_id: UUID,
        *,
        actor_email: str | None,
        claim_token_hash: str,
    ) -> tuple[EmailIntakeItemView, UUID, str]:
        """Atomically verify sender email + single-use token and convert intake into a grievance."""
        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            locked = conn.execute(
                """
                SELECT id, department_id, subject, safe_summary, raw_body_sanitized,
                       grievance_id, classification_preview, sender_email,
                       claimed_by_user_id, claim_expires_at, identity_status, is_spoof_suspect
                FROM app.department_email_intake_items
                WHERE claim_token_hash = %s
                FOR UPDATE
                """,
                (claim_token_hash,),
            ).fetchone()
            if not locked:
                raise HTTPException(status_code=404, detail="Invalid or unknown claim token.")
            intake_id = locked[0]
            claimed_by = locked[8]
            expires_at = locked[9]
            identity_status = str(locked[10] or "")
            is_spoof = bool(locked[11])
            if (
                claimed_by is not None
                or identity_status == "VERIFIED_OWNER"
                or locked[5] is not None
            ):
                raise HTTPException(
                    status_code=409,
                    detail="This email complaint has already been claimed.",
                )
            if expires_at is not None and expires_at <= datetime.now(UTC):
                raise HTTPException(status_code=409, detail="This email claim token has expired.")
            if is_spoof:
                raise HTTPException(
                    status_code=409,
                    detail="Cannot claim spoof-suspect email item.",
                )

            sender_email = str(locked[7] or "").strip().lower()
            normalized_actor = (actor_email or "").strip().lower()
            if not sender_email or not normalized_actor or sender_email != normalized_actor:
                raise HTTPException(
                    status_code=403,
                    detail=(
                        "Claim rejected: signed-in citizen email does not match the email "
                        "complaint sender."
                    ),
                )

            return self._convert_locked_item_in_tx(
                conn,
                actor_user_id=actor_user_id,
                intake_item_id=intake_id,
                item=locked[:7],
                citizen_user_id=actor_user_id,
                category_code=None,
                jurisdiction_id=None,
                priority=None,
            )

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
    ) -> tuple[EmailIntakeItemView, UUID, str]:
        if not use_system_actor:
            with self._open_rls(actor_user_id, self._settings) as conn:
                item_meta = conn.execute(
                    "SELECT department_id FROM app.department_email_intake_items WHERE id = %s",
                    (str(intake_item_id),),
                ).fetchone()
                if not item_meta:
                    raise HTTPException(
                        status_code=404, detail="Email intake item not found or inaccessible."
                    )
                self._require_department_staff(conn, actor_user_id, item_meta[0])

        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            item = conn.execute(
                """
                SELECT id, department_id, subject, safe_summary, raw_body_sanitized,
                       grievance_id, classification_preview
                FROM app.department_email_intake_items
                WHERE id = %s
                FOR UPDATE
                """,
                (str(intake_item_id),),
            ).fetchone()
            if not item:
                raise HTTPException(status_code=404, detail="Email intake item not found.")
            return self._convert_locked_item_in_tx(
                conn,
                actor_user_id=actor_user_id,
                intake_item_id=intake_item_id,
                item=item,
                citizen_user_id=citizen_user_id,
                category_code=category_code,
                jurisdiction_id=jurisdiction_id,
                priority=priority,
            )

    def link_intake_workflow_records(
        self,
        *,
        intake_item_id: UUID,
        triage_run_id: UUID | None,
        work_item_id: UUID | None,
    ) -> EmailIntakeItemView:
        with self._open_svc(self._settings) as conn:
            conn.execute(
                """
                UPDATE app.department_email_intake_items
                SET triage_run_id = COALESCE(%s, triage_run_id),
                    work_item_id = COALESCE(%s, work_item_id),
                    updated_at = now()
                WHERE id = %s
                """,
                (
                    str(triage_run_id) if triage_run_id else None,
                    str(work_item_id) if work_item_id else None,
                    str(intake_item_id),
                ),
            )
            row = conn.execute(
                self._INTAKE_SELECT + " WHERE i.id = %s", (str(intake_item_id),)
            ).fetchone()
            assert row is not None
            return self._row_to_intake(row, self._load_attachments(conn, [intake_item_id]))

    def resolve_grievance_context(self, actor_user_id: UUID, grievance_id: UUID) -> dict[str, Any]:
        with self._open_rls(actor_user_id, self._settings) as conn:
            row = conn.execute(
                """
                SELECT g.id, g.department_id, g.jurisdiction_id, g.version, g.tracking_ref,
                       u.email
                FROM app.grievances g
                LEFT JOIN app.user_profiles u ON u.id = g.citizen_user_id
                WHERE g.id = %s
                """,
                (str(grievance_id),),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Grievance not found or inaccessible.")
            self._require_department_staff(conn, actor_user_id, row[1])
            return {
                "grievance_id": row[0],
                "department_id": row[1],
                "jurisdiction_id": row[2],
                "version": int(row[3]),
                "tracking_ref": row[4],
                "citizen_email": row[5],
            }
