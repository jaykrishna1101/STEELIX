"""Phase D verification tests: webhook fail-closed, >5 page Gmail sync, storage binding, honest
conversion, & uncertain email reconciliation.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import HTTPException
from PIL import Image

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.features.department_ai.email_repository import PostgresEmailRepository
from app.features.department_ai.email_schemas import (
    GmailPubSubMessage,
    GmailPushWebhookEnvelope,
)
from app.features.department_ai.email_service import DepartmentEmailService
from app.features.department_ai.gmail_client import (
    EmailError,
    GmailAttachmentMeta,
    GmailHistoryResult,
    GmailMessageDetail,
    GmailOAuthTokens,
)
from app.features.evidence_derivatives.service import validate_and_generate_derivatives
from app.features.evidence_redaction.schemas import BoundingBox, EvidenceRedactionRequest
from app.features.evidence_redaction.service import process_redaction
from tests.test_c1_evidence import _InMemoryStorageGateway
from tests.test_department_ai_phase5_email import (
    ADMIN_ID,
    CITIZEN_ID,
    WATER_DEPT_ID,
    FakeGmailTransport,
    FakeModelTransport,
    InMemoryEmailRepo,
)


def _png_bytes(
    width: int = 32, height: int = 32, color: tuple[int, int, int] = (20, 90, 180)
) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=color).save(buf, format="PNG")
    return buf.getvalue()


class _FakeResult:
    def __init__(self, one: Any = None, many: list[Any] | None = None) -> None:
        self._one = one
        self._many = many if many is not None else []

    def fetchone(self) -> Any:
        return self._one

    def fetchall(self) -> list[Any]:
        return list(self._many)


class _ScriptedCursor:
    def __init__(self, conn: _ScriptedConn) -> None:
        self._conn = conn
        self._last: _FakeResult = _FakeResult()

    def __enter__(self) -> _ScriptedCursor:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        self._last = self._conn.execute(sql, params)

    def fetchone(self) -> Any:
        return self._last.fetchone()

    def fetchall(self) -> list[Any]:
        return self._last.fetchall()


class _ScriptedConn:
    def __init__(self, results: list[_FakeResult] | None = None) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self._results = list(results or [])

    def cursor(self) -> _ScriptedCursor:
        return _ScriptedCursor(self)

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _FakeResult:
        self.calls.append((sql, params))
        if self._results:
            return self._results.pop(0)
        return _FakeResult()


def test_gmail_pubsub_webhook_fails_closed_when_unconfigured() -> None:
    settings = Settings(
        app_env="production",
        gmail_pubsub_verification_token=None,
        department_secret_master_key="master-secret",
        _env_file=None,
    )
    svc = DepartmentEmailService(
        repo=InMemoryEmailRepo(settings=settings),
        gmail=FakeGmailTransport(),
        model_transport=FakeModelTransport(),
        settings=settings,
    )
    payload = GmailPushWebhookEnvelope(
        message=GmailPubSubMessage(
            data=base64.urlsafe_b64encode(
                json.dumps({"emailAddress": "water@example.gov"}).encode()
            ).decode()
        )
    )
    with pytest.raises(HTTPException) as exc:
        svc.handle_pubsub_push(verification_token="anything", envelope=payload)
    assert exc.value.status_code == 503


def test_gmail_sync_handles_more_than_5_pages_and_blocks_cursor_advance_on_fetch_failure() -> None:
    settings = Settings(
        app_env="test",
        gmail_oauth_client_id="cid",
        gmail_oauth_client_secret="csec",
        gmail_pubsub_topic="projects/test/topics/gmail",
        gmail_pubsub_verification_token="tok-123",
        department_secret_master_key="master-secret",
        mailbox_full_sync_max_messages=100,
        _env_file=None,
    )
    repo = InMemoryEmailRepo(settings=settings)
    storage = _InMemoryStorageGateway()

    class _PagedGmail(FakeGmailTransport):
        def __init__(self) -> None:
            super().__init__()
            self.fail_mid: str | None = None

        def list_history(
            self,
            *,
            access_token: str,
            start_history_id: str,
            page_token: str | None = None,
            max_results: int = 50,
        ) -> GmailHistoryResult:
            page_idx = int(page_token or "0")
            if page_idx >= 7:
                return GmailHistoryResult(history_id="2007", added_message_ids=[])
            return GmailHistoryResult(
                history_id=f"200{page_idx + 1}",
                added_message_ids=[f"msg-p{page_idx}"],
                next_page_token=str(page_idx + 1) if page_idx < 6 else None,
            )

        def get_message(self, *, access_token: str, message_id: str) -> GmailMessageDetail:
            if self.fail_mid == message_id:
                raise EmailError("provider_unavailable", "Transient 503 reading message")
            return self.messages[message_id]

    gmail = _PagedGmail()
    for i in range(7):
        gmail.messages[f"msg-p{i}"] = GmailMessageDetail(
            provider_message_id=f"msg-p{i}",
            provider_thread_id=f"th-{i}",
            rfc822_message_id=f"<p{i}@mail.example>",
            in_reply_to=None,
            references=None,
            sender_email="citizen@example.org",
            sender_name="Citizen",
            reply_to_email="citizen@example.org",
            subject=f"Issue page {i}",
            body_text="Street water main broken near Market.",
            attachments=[
                GmailAttachmentMeta(
                    provider_attachment_id=f"att-{i}",
                    filename=f"photo_{i}.png",
                    declared_mime_type="image/png",
                    size_bytes=120,
                    inline_bytes=_png_bytes(),
                )
            ]
            if i == 6
            else [],
        )

    svc = DepartmentEmailService(
        repo=repo,
        gmail=gmail,
        model_transport=FakeModelTransport(),
        settings=settings,
        storage_gateway=storage,
    )
    mb = repo.upsert_pending_oauth_mailbox(
        ADMIN_ID,
        department_id=WATER_DEPT_ID,
        department_agent_id=None,
        state_hash="h1",
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    repo.finalize_oauth_connection(
        mailbox_connection_id=mb.id,
        department_id=WATER_DEPT_ID,
        actor_user_id=ADMIN_ID,
        email_address="water-dept@example.gov",
        oauth_scopes=["gmail.readonly"],
        sealed_token_bundle=repo._seal(
            GmailOAuthTokens(
                access_token="acc",
                refresh_token="ref",
                scope="gmail.readonly",
                expires_at_epoch=int(datetime.now(UTC).timestamp()) + 3600,
            )
        )
        if hasattr(repo, "_seal")
        else "",
        history_id="1000",
        watch_expiration=None,
        watch_resource_id=None,
    )
    from app.features.department_ai.gmail_client import seal_token_bundle

    repo.secrets_store[mb.id] = seal_token_bundle(
        GmailOAuthTokens(
            access_token="acc",
            refresh_token="ref",
            scope="gmail.readonly",
            expires_at_epoch=int(datetime.now(UTC).timestamp()) + 3600,
        ),
        settings,
    )

    # First simulate transient fetch failure on msg-p4 -> cursor MUST remain at 1000!
    gmail.fail_mid = "msg-p4"
    res_partial = svc.sync_mailbox_manual(
        AuthenticatedCitizen(user_id=ADMIN_ID, email="a@g.in"), mb.id
    )
    assert res_partial.failed_count == 1
    assert repo.mailboxes[mb.id].history_id == "1000"
    assert repo.mailboxes[mb.id].status == "error"

    # Now recover -> all 7 pages processed cleanly, attachment uploaded to storage, cursor -> 2007!
    gmail.fail_mid = None
    res_ok = svc.sync_mailbox_manual(AuthenticatedCitizen(user_id=ADMIN_ID, email="a@g.in"), mb.id)
    assert res_ok.fetched_count == 7
    assert res_ok.failed_count == 0
    assert repo.mailboxes[mb.id].history_id == "2007"
    p6_item = next(it for it in repo.intake_items.values() if it.provider_message_id == "msg-p6")
    assert len(p6_item.attachments) == 1
    att_key = p6_item.attachments[0].storage_object_key
    assert att_key is not None
    assert (settings.evidence_storage_bucket, att_key) in storage.objects


def test_evidence_derivatives_upload_and_rollback_on_db_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(app_env="test", _env_file=None)
    storage = _InMemoryStorageGateway()
    user_id = uuid.uuid4()
    att_id = uuid.uuid4()
    b64 = base64.b64encode(_png_bytes(400, 300)).decode("ascii")

    # 1. Success path uploads all 3 WEBP derivatives BEFORE persisting metadata
    owner_auth_conn = _ScriptedConn(
        [
            _FakeResult(
                one=(settings.evidence_storage_bucket, user_id, uuid.uuid4(), None, False, None)
            )
        ]
    )
    ok_conn = _ScriptedConn([_FakeResult(), _FakeResult(), _FakeResult()])
    conns_deriv = iter([owner_auth_conn, ok_conn])
    monkeypatch.setattr(
        "app.features.evidence_derivatives.service.open_rls_transaction",
        lambda _uid, settings=None: contextlib.nullcontext(next(conns_deriv)),
    )
    out = validate_and_generate_derivatives(
        user_id=user_id,
        filename="pothole.png",
        declared_mime="image/png",
        content_base64=b64,
        attachment_id=att_id,
        settings=settings,
        actor_token="jwt-actor",
        storage_gateway=storage,
    )
    assert out.storage_mode == "persisted"
    assert len(storage.objects) == 3
    for d in out.derivatives:
        assert d.storage_object_key is not None
        assert (settings.evidence_storage_bucket, d.storage_object_key) in storage.objects

    # 2. If DB insert raises, uploaded storage objects are rolled back cleanly and raises 503
    class _ExplodingConn(_ScriptedConn):
        def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _FakeResult:
            if "INSERT INTO app.grievance_attachment_derivatives" in sql:
                raise RuntimeError("DB outage")
            return super().execute(sql, params)

    storage2 = _InMemoryStorageGateway()
    conns_deriv_fail = iter(
        [
            _ScriptedConn(
                [
                    _FakeResult(
                        one=(
                            settings.evidence_storage_bucket,
                            user_id,
                            uuid.uuid4(),
                            None,
                            False,
                            None,
                        )
                    )
                ]
            ),
            _ExplodingConn(),
        ]
    )
    monkeypatch.setattr(
        "app.features.evidence_derivatives.service.open_rls_transaction",
        lambda _uid, settings=None: contextlib.nullcontext(next(conns_deriv_fail)),
    )
    with pytest.raises(HTTPException) as exc_deriv:
        validate_and_generate_derivatives(
            user_id=user_id,
            filename="pothole.png",
            declared_mime="image/png",
            content_base64=b64,
            attachment_id=att_id,
            settings=settings,
            actor_token="jwt-actor",
            storage_gateway=storage2,
        )
    assert exc_deriv.value.status_code == 503
    assert len(storage2.objects) == 0


def test_evidence_redaction_binds_to_authoritative_storage_and_rejects_tampered_bytes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.features.officer_dashboard.schemas import StaffScopeItem

    settings = Settings(app_env="test", _env_file=None)
    storage = _InMemoryStorageGateway()
    user_id = uuid.uuid4()
    att_id = uuid.uuid4()
    g_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    source_bytes = _png_bytes(100, 100, (180, 30, 30))
    source_sha = hashlib.sha256(source_bytes).hexdigest()
    source_key = f"{user_id}/{g_id}/src.png"
    storage.upload_object(
        bucket=settings.evidence_storage_bucket,
        object_key=source_key,
        data=source_bytes,
        content_type="image/png",
        citizen_token="jwt-actor",
    )

    staff_scope = StaffScopeItem(
        assignment_id=uuid.uuid4(),
        role="officer",
        department_id=dept_id,
        department_code="D001",
        department_name="Roads",
        jurisdiction_id=jur_id,
        jurisdiction_name="Nanded",
        is_active=True,
    )
    monkeypatch.setattr(
        "app.features.evidence_redaction.service.resolve_staff_scopes",
        lambda _conn, _uid: [staff_scope],
    )
    att_row = (
        att_id,
        g_id,
        settings.evidence_storage_bucket,
        source_key,
        source_sha,
        "image/png",
        "CITIZEN_AND_STAFF",
        dept_id,
        jur_id,
        False,
        user_id,
    )

    # 1. Supplying unrelated/forged caller bytes alongside stored attachment rejects with 409!
    forged_b64 = base64.b64encode(_png_bytes(100, 100, (10, 10, 10))).decode("ascii")
    lookup_conn = _ScriptedConn([_FakeResult(one=att_row)])
    monkeypatch.setattr(
        "app.features.evidence_redaction.service.open_rls_transaction",
        lambda _uid, settings=None: contextlib.nullcontext(lookup_conn),
    )
    with pytest.raises(HTTPException) as exc_tamper:
        process_redaction(
            user_id=user_id,
            payload=EvidenceRedactionRequest(
                attachment_id=att_id,
                reason="Redact face",
                bounding_boxes=[BoundingBox(x=5, y=5, width=20, height=20)],
                image_base64=forged_b64,
            ),
            settings=settings,
            actor_token="jwt-actor",
            storage_gateway=storage,
        )
    assert exc_tamper.value.status_code == 409

    # 2. Omitting image_base64 downloads authoritative bytes, redacts, & uploads output object
    conns = iter(
        [
            _ScriptedConn([_FakeResult(one=att_row)]),
            _ScriptedConn([_FakeResult(), _FakeResult(), _FakeResult()]),
        ]
    )
    monkeypatch.setattr(
        "app.features.evidence_redaction.service.open_rls_transaction",
        lambda _uid, settings=None: contextlib.nullcontext(next(conns)),
    )
    out = process_redaction(
        user_id=user_id,
        payload=EvidenceRedactionRequest(
            attachment_id=att_id,
            reason="Redact face cleanly",
            bounding_boxes=[BoundingBox(x=10, y=10, width=20, height=20)],
        ),
        settings=settings,
        actor_token="jwt-actor",
        storage_gateway=storage,
    )
    assert out.source_sha256 == source_sha
    assert out.redacted_storage_object_key is not None
    assert (settings.evidence_storage_bucket, out.redacted_storage_object_key) in storage.objects


def test_email_conversion_uses_unclassified_sentinel_and_null_jurisdiction_without_fabrication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(database_url="postgresql://u:p@localhost/db", _env_file=None)
    repo = PostgresEmailRepository(settings)
    intake_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    g_id = uuid.uuid4()
    now = datetime.now(UTC)

    conn = _ScriptedConn(
        [
            _FakeResult(
                one=(
                    intake_id,
                    dept_id,
                    "Flooded lane",
                    "Knee-deep stormwater outside school.",
                    "raw body",
                    None,
                    {},  # Empty preview: NO category recommendation
                )
            ),
            _FakeResult(one=(CITIZEN_ID,)),  # citizen_user_id exists
            _FakeResult(one=("PWD-ROADS", None)),  # department default_intake_category_id is NULL
            _FakeResult(),  # INSERT UNCLASSIFIED_PWD-ROADS category
            _FakeResult(
                one=(
                    "UNCLASSIFIED_PWD-ROADS",
                    "Unclassified — Needs Human Triage",
                    "Email Intake Review",
                    dept_id,
                    "Public Works",
                    False,
                    7,
                    False,
                    False,
                    "MEDIUM",
                    False,
                )
            ),
            # Validated attachment present on intake item
            _FakeResult(
                many=[
                    (
                        "flood.png",
                        "image/png",
                        "image/png",
                        512,
                        "a" * 64,
                        f"email-intake/{dept_id}/flood.png",
                        settings.evidence_storage_bucket,
                    )
                ]
            ),
        ]
    )
    captured_intake_kwargs: dict[str, Any] = {}
    captured_transitions: list[str] = []

    def _fake_create_grievance(_conn: Any, **kw: Any) -> Any:
        captured_intake_kwargs.update(kw)
        return type(
            "_Created",
            (),
            {"grievance_id": g_id, "tracking_ref": "LS-2026-EMAIL1"},
        )()

    def _fake_transition(_conn: Any, **kw: Any) -> Any:
        captured_transitions.append(kw["payload"].to_status)
        return type("_Tr", (), {"to_status": kw["payload"].to_status})()

    # After create + transition + attachment copy + update + reload
    conn._results.extend(
        [
            _FakeResult(),  # INSERT grievance_attachments
            _FakeResult(),  # UPDATE department_email_intake_items
            _FakeResult(
                one=(
                    intake_id,
                    uuid.uuid4(),
                    dept_id,
                    "PWD-ROADS",
                    "Public Works",
                    "mid-1",
                    "th-1",
                    "<r@e>",
                    None,
                    "c@e",
                    "Citizen",
                    "c@e",
                    "Flooded lane",
                    "raw",
                    "Knee-deep stormwater outside school.",
                    "NONE",
                    True,
                    False,
                    None,
                    False,
                    None,
                    "CONVERTED_TO_GRIEVANCE",
                    "VERIFIED_OWNER",
                    None,
                    CITIZEN_ID,
                    now,
                    g_id,
                    "LS-2026-EMAIL1",
                    None,
                    None,
                    {"classification_provenance": "unclassified_needs_triage"},
                    None,
                    None,
                    now,
                    now,
                )
            ),
            _FakeResult(many=[]),  # _load_attachments
        ]
    )

    monkeypatch.setattr(
        "app.features.department_ai.email_repository.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(conn),
    )
    monkeypatch.setattr(
        "app.features.department_ai.email_repository.create_grievance_record_in_tx",
        _fake_create_grievance,
    )
    monkeypatch.setattr(
        "app.features.department_ai.email_repository.apply_status_transition_in_tx",
        _fake_transition,
    )

    out, out_gid, out_ref = repo.convert_intake_to_grievance(
        ADMIN_ID,
        intake_item_id=intake_id,
        citizen_user_id=CITIZEN_ID,
        category_code=None,
        jurisdiction_id=None,
        priority=None,
        use_system_actor=True,
    )
    assert out_gid == g_id
    assert out_ref == "LS-2026-EMAIL1"
    assert captured_intake_kwargs["category"].category_id == "UNCLASSIFIED_PWD-ROADS"
    assert captured_intake_kwargs["jurisdiction_id"] is None
    assert captured_intake_kwargs["taluka_name"] is None
    assert captured_intake_kwargs["locality"] is None
    assert captured_transitions == ["TRIAGE_PENDING"]
    assert any("INSERT INTO app.grievance_attachments" in sql for sql, _ in conn.calls)


def test_uncertain_email_reconcile_preserves_uncertainty_unless_explicitly_confirmed() -> None:
    settings = Settings(app_env="test", department_secret_master_key="secret", _env_file=None)
    repo = InMemoryEmailRepo(settings=settings)
    gmail = FakeGmailTransport()
    svc = DepartmentEmailService(
        repo=repo,
        gmail=gmail,
        model_transport=FakeModelTransport(),
        settings=settings,
    )
    from app.features.department_ai.gmail_client import seal_token_bundle

    mb = repo.upsert_pending_oauth_mailbox(
        ADMIN_ID,
        department_id=WATER_DEPT_ID,
        department_agent_id=None,
        state_hash="h-uncertain",
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    mb_conn = mb.model_copy(update={"status": "connected", "email_address": "water@example.gov"})
    repo.mailboxes[mb.id] = mb_conn
    repo.secrets_store[mb.id] = seal_token_bundle(
        GmailOAuthTokens(
            access_token="acc",
            refresh_token="ref",
            scope="gmail.send",
            expires_at_epoch=int(datetime.now(UTC).timestamp()) + 3600,
        ),
        settings,
    )
    draft = repo.create_outbound_email_draft(
        ADMIN_ID,
        mailbox_connection_id=mb.id,
        department_id=WATER_DEPT_ID,
        grievance_id=None,
        intake_item_id=None,
        recipient_email="citizen@example.org",
        subject="Update",
        body_text="Pending reply",
        in_reply_to=None,
        references_header=None,
        provider_thread_id=None,
        rfc822_message_id="<uncertain-1@loksuno>",
        idempotency_key="idem-uncertain-1",
        propose_for_approval=False,
        rationale="Reply",
    )
    repo.transition_outbound_status(draft.id, expected_statuses=("DRAFT",), new_status="APPROVED")
    repo.transition_outbound_status(
        draft.id, expected_statuses=("APPROVED",), new_status="UNCERTAIN"
    )

    actor = AuthenticatedCitizen(user_id=ADMIN_ID, email="admin@loksuno.in")
    # Sent search returns nothing -> MUST remain UNCERTAIN by default!
    res1 = svc.reconcile_uncertain_outbound(actor, draft.id)
    assert res1.send_status == "UNCERTAIN"
    assert res1.error_code == "sent_lookup_inconclusive"

    # Attempting resend while UNCERTAIN blocks cleanly with 409!
    with pytest.raises(HTTPException) as exc:
        svc.execute_approved_email_send(actor, draft.id)
    assert exc.value.status_code == 409

    # Only explicit confirm_resend_risk=True transitions UNCERTAIN -> FAILED
    res2 = svc.reconcile_uncertain_outbound(actor, draft.id, confirm_resend_risk=True)
    assert res2.send_status == "FAILED"
    assert res2.error_code == "unconfirmed_resend_authorized"
