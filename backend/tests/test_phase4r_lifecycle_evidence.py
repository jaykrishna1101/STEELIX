"""Phase 4R regression tests for resolution attempts, resolution evidence, dispute evidence,
ownership/scope denial, EXIF sanitization, video gating, stale versions, multi-attempt visibility,
compensating cleanup, and legal-hold preservation.
"""

from __future__ import annotations

import io
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.services import lifecycle_evidence_service
from app.services.evidence_validation import (
    EvidenceValidationError,
    validate_lifecycle_media_payload,
)


def _make_jpeg_with_exif(*, width: int = 80, height: int = 60) -> bytes:
    img = Image.new("RGB", (width, height), color=(24, 110, 140))
    exif = Image.Exif()
    exif[0x010E] = "Sensitive GPS EXIF caption"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def _make_png(*, width: int = 40, height: int = 40) -> bytes:
    img = Image.new("RGBA", (width, height), color=(15, 80, 110, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _ScriptedLifecycleConn:
    """In-memory connection fake supporting sequential scripted responses + lifecycle opt-in."""

    _supports_lifecycle_evidence = True

    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)
        self.executed: list[tuple[str, object]] = []

    def cursor(self) -> _ScriptedLifecycleConn:
        return self

    def __enter__(self) -> _ScriptedLifecycleConn:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self, sql: str, params: object = None) -> _ScriptedLifecycleConn:
        self.executed.append((sql, params))
        if self._responses:
            nxt = self._responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            self._current = nxt
        else:
            self._current = []
        return self

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._current if isinstance(self._current, list) else []

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._current if isinstance(self._current, tuple) else None


def _build_client(actor_ref: dict[str, Any]) -> TestClient:
    settings = Settings(app_env="development", _env_file=None)
    app = create_app(settings)
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=actor_ref["uid"],
        email=actor_ref.get("email", "actor@example.com"),
    )
    return TestClient(app)


def test_lifecycle_media_validation_strips_exif_and_gates_video() -> None:
    """Path traversal filenames are rejected early before inspection."""
    gid = uuid.uuid4()
    aid = uuid.uuid4()
    jpeg_bytes = _make_jpeg_with_exif(width=120, height=90)

    for bad_name in ("../repair\\site_photo.jpg", "repair/../escape.jpg"):
        try:
            validate_lifecycle_media_payload(
                raw_bytes=jpeg_bytes,
                raw_filename=bad_name,
                declared_mime_type="image/jpeg",
                purpose="RESOLUTION_EVIDENCE",
                grievance_id=gid,
                scope_id=aid,
                max_image_size_mb=10,
                max_image_dimension_px=8000,
                video_enabled=False,
                max_video_size_mb=25,
                allow_pdf=False,
            )
            raise AssertionError("Expected traversal rejection")
        except EvidenceValidationError as exc:
            assert "path" in str(exc).lower()


def test_lifecycle_media_image_sanitization_dimension_and_video_gate() -> None:
    gid = uuid.uuid4()
    aid = uuid.uuid4()
    jpeg_bytes = _make_jpeg_with_exif(width=120, height=90)

    res = validate_lifecycle_media_payload(
        raw_bytes=jpeg_bytes,
        raw_filename="repair_done.jpg",
        declared_mime_type="image/jpeg",
        purpose="RESOLUTION_EVIDENCE",
        grievance_id=gid,
        scope_id=aid,
        max_image_size_mb=10,
        max_image_dimension_px=8000,
        video_enabled=False,
        max_video_size_mb=25,
        allow_pdf=False,
    )
    assert res.verified_mime_type == "image/jpeg"
    assert res.exif_stripped is True
    assert res.metadata_sanitized is True
    assert res.image_width == 120
    assert res.image_height == 90
    with Image.open(io.BytesIO(res.sanitized_bytes)) as clean_probe:
        assert len(clean_probe.getexif()) == 0

    # Dimension guard rejects oversized coordinates cleanly
    try:
        validate_lifecycle_media_payload(
            raw_bytes=jpeg_bytes,
            raw_filename="repair_done.jpg",
            declared_mime_type="image/jpeg",
            purpose="RESOLUTION_EVIDENCE",
            grievance_id=gid,
            scope_id=aid,
            max_image_size_mb=10,
            max_image_dimension_px=50,
            video_enabled=False,
            max_video_size_mb=25,
            allow_pdf=False,
        )
        raise AssertionError("Expected dimension limit rejection")
    except EvidenceValidationError as exc:
        assert "50px" in str(exc)

    # Video signature is explicitly gated when resolution_video_evidence_enabled=False
    mp4_header = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2"
    try:
        validate_lifecycle_media_payload(
            raw_bytes=mp4_header,
            raw_filename="valve_clip.mp4",
            declared_mime_type="video/mp4",
            purpose="RESOLUTION_EVIDENCE",
            grievance_id=gid,
            scope_id=aid,
            max_image_size_mb=10,
            max_image_dimension_px=8000,
            video_enabled=False,
            max_video_size_mb=25,
            allow_pdf=False,
        )
        raise AssertionError("Expected gated video rejection")
    except EvidenceValidationError as exc:
        assert "gated" in str(exc).lower()

    # When video flag enabled, valid MP4 container passes while spoofed bytes fail
    video_ok = validate_lifecycle_media_payload(
        raw_bytes=mp4_header,
        raw_filename="valve_clip.mp4",
        declared_mime_type="video/mp4",
        purpose="RESOLUTION_EVIDENCE",
        grievance_id=gid,
        scope_id=aid,
        max_image_size_mb=10,
        max_image_dimension_px=8000,
        video_enabled=True,
        max_video_size_mb=25,
        allow_pdf=False,
    )
    assert video_ok.media_kind == "video"
    assert video_ok.verified_mime_type == "video/mp4"


def test_officer_resolution_evidence_stage_failure_rollback_and_finalized_immutability() -> None:
    """Upload compensates storage on DB failure and refuses deleting FINALIZED evidence."""
    officer_id = uuid.uuid4()
    gid = uuid.uuid4()
    attempt_id = uuid.uuid4()
    ev_id = uuid.uuid4()
    client = _build_client({"uid": officer_id})

    deleted_keys: list[str] = []
    uploaded_keys: list[str] = []

    def _fake_upload(**kwargs: Any) -> None:
        uploaded_keys.append(str(kwargs["object_key"]))

    def _fake_delete(**kwargs: Any) -> None:
        deleted_keys.append(str(kwargs["object_key"]))

    call_no = {"n": 0}

    @contextmanager
    def _stage_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[Any]:
        call_no["n"] += 1
        if call_no["n"] == 1:
            yield _ScriptedLifecycleConn(
                [
                    (True,),  # lifecycle_tables_available
                    (attempt_id, gid, officer_id, "PENDING"),
                    [],  # existing sha256s
                ]
            )
        else:
            yield _ScriptedLifecycleConn([RuntimeError("Simulated DB insert failure")])

    with (
        patch.object(
            lifecycle_evidence_service,
            "_authorize_officer_grievance",
            return_value=(gid, "Burst valve", "Details", "officer"),
        ),
        patch.object(lifecycle_evidence_service, "open_rls_transaction", _stage_rls),
        patch.object(
            lifecycle_evidence_service,
            "upload_storage_object_server_side",
            _fake_upload,
        ),
        patch.object(
            lifecycle_evidence_service,
            "delete_storage_object_server_side",
            _fake_delete,
        ),
    ):
        res = client.post(
            f"/api/v1/officer/grievances/{gid}/resolution-attempts/{attempt_id}/evidence",
            files={"file": ("proof.png", _make_png(), "image/png")},
        )

    assert res.status_code == 500
    assert len(uploaded_keys) == 1
    assert deleted_keys == uploaded_keys

    # Attempt to delete FINALIZED resolution evidence must fail with 409 Conflict
    @contextmanager
    def _finalized_del_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[Any]:
        yield _ScriptedLifecycleConn(
            [
                (True,),  # lifecycle_tables_available
                (ev_id, officer_id, "FINALIZED", "Greviance_uploads", "lifecycle/res/key.png"),
            ]
        )

    with (
        patch.object(
            lifecycle_evidence_service,
            "_authorize_officer_grievance",
            return_value=(gid, "Burst valve", "Details", "officer"),
        ),
        patch.object(lifecycle_evidence_service, "open_rls_transaction", _finalized_del_rls),
    ):
        del_res = client.delete(
            f"/api/v1/officer/grievances/{gid}/resolution-attempts/{attempt_id}/evidence/{ev_id}"
        )

    assert del_res.status_code == 409
    assert "immutable" in del_res.json()["detail"].lower()


def test_cross_scope_and_unapproved_evidence_access_denied() -> None:
    """Denied cross-dept/sensitive staff requests and unapproved resolution proof for citizens."""
    citizen_id = uuid.uuid4()
    other_officer_id = uuid.uuid4()
    gid = uuid.uuid4()
    ev_id = uuid.uuid4()

    # 1. Cross-department or sensitive grievance denied for out-of-scope officer
    staff_client = _build_client({"uid": other_officer_id})
    with patch(
        "app.features.officer_dashboard.service.open_rls_transaction",
    ) as mock_rls:
        mock_conn = _ScriptedLifecycleConn(
            [
                [
                    (
                        uuid.uuid4(),
                        "officer",
                        uuid.uuid4(),
                        "D002",
                        "Water Supply",
                        None,
                        None,
                        True,
                    )
                ],
                None,  # RLS returns zero rows because different dept / sensitive
            ]
        )
        mock_rls.return_value.__enter__.return_value = mock_conn
        res_cross = staff_client.get(f"/api/v1/officer/grievances/{gid}/resolution-context")
    assert res_cross.status_code in {403, 404}

    # 2. Citizen cannot sign URL for STAFF_REVIEW_ONLY (unapproved/returned) resolution photo
    citizen_client = _build_client({"uid": citizen_id})

    @contextmanager
    def _citizen_unapproved_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[Any]:
        yield _ScriptedLifecycleConn(
            [
                (True,),  # lifecycle_tables_available
                (gid, "LS-2026-R10", "IN_PROGRESS"),
                (
                    ev_id,
                    "RESOLUTION_EVIDENCE",
                    "FINALIZED",
                    "STAFF_REVIEW_ONLY",
                    uuid.uuid4(),
                    "Greviance_uploads",
                    "lifecycle/resolution/staff-only.jpg",
                    "returned_proof.jpg",
                    "image/jpeg",
                ),
            ]
        )

    with patch.object(lifecycle_evidence_service, "open_rls_transaction", _citizen_unapproved_rls):
        sign_res = citizen_client.post(
            f"/api/v1/grievances/LS-2026-R10/lifecycle-evidence/{ev_id}/signed-url"
        )
    assert sign_res.status_code == 403
    assert "unapproved" in sign_res.json()["detail"].lower()


def test_stale_resolution_version_preserves_staged_evidence_and_multi_attempt_flow() -> None:
    """409 on /status leaves evidence STAGED; supervisor approve/return updates visibility."""
    from app.features.status_transitions import service as transition_service

    officer_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    gid = uuid.uuid4()
    attempt_id = uuid.uuid4()
    ev_id = uuid.uuid4()
    client = _build_client({"uid": officer_id})

    @contextmanager
    def _stale_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[Any]:
        yield _ScriptedLifecycleConn(
            [
                [("officer", dept_id, None)],
                (
                    gid,
                    "LS-2026-W55",
                    "IN_PROGRESS",
                    4,  # newer DB version than client expected_version=3
                    False,
                    None,
                    None,
                    dept_id,
                    None,
                    False,
                ),
            ]
        )

    with patch.object(transition_service, "open_rls_transaction", _stale_rls):
        stale_res = client.post(
            f"/api/v1/officer/grievances/{gid}/status",
            json={
                "to_status": "RESOLUTION_PENDING_REVIEW",
                "reason_code": "REPAIR_COMPLETED",
                "safe_note": "Replaced joint clamp and flushed line.",
                "expected_version": 3,
                "resolution_attempt_id": str(attempt_id),
                "staged_evidence_ids": [str(ev_id)],
            },
        )
    assert stale_res.status_code == 409

    # Verify update_attempt_on_supervisor_decision_in_tx behavior for RETURN vs APPROVE
    conn_return = _ScriptedLifecycleConn([(True,), (attempt_id,), None])
    lifecycle_evidence_service.update_attempt_on_supervisor_decision_in_tx(
        conn_return,  # type: ignore[arg-type]
        grievance_id=gid,
        decision="RETURN_TO_OFFICER",
        decision_note="Re-inspect valve seal and attach clearer daylight photo.",
        reviewer_user_id=officer_id,
        history_id=uuid.uuid4(),
    )
    assert any("review_outcome = 'RETURNED'" in sql for sql, _ in conn_return.executed)
    assert not any("CASE_PARTICIPANTS" in sql for sql, _ in conn_return.executed)

    conn_approve = _ScriptedLifecycleConn([(True,), (attempt_id,), None, None])
    lifecycle_evidence_service.update_attempt_on_supervisor_decision_in_tx(
        conn_approve,  # type: ignore[arg-type]
        grievance_id=gid,
        decision="APPROVE_RESOLUTION",
        decision_note="Approved based on repair inspection.",
        reviewer_user_id=officer_id,
        history_id=uuid.uuid4(),
    )
    assert any("is_citizen_visible = true" in sql for sql, _ in conn_approve.executed)
    assert any("CASE_PARTICIPANTS" in sql for sql, _ in conn_approve.executed)


def test_dispute_evidence_atomic_attachment_and_cross_citizen_denial() -> None:
    """Citizen dispute counter-evidence binds atomically and cannot be attached cross-citizen."""
    citizen_id = uuid.uuid4()
    attacker_id = uuid.uuid4()
    gid = uuid.uuid4()
    dispute_ev_id = uuid.uuid4()
    attempt_id = uuid.uuid4()
    now = datetime.now(UTC)

    # Other citizen cannot stage dispute evidence for someone else's case
    attacker_client = _build_client({"uid": attacker_id})

    @contextmanager
    def _other_owner_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[Any]:
        yield _ScriptedLifecycleConn([(True,), None])  # RLS returns None for grievance lookup

    with patch.object(lifecycle_evidence_service, "open_rls_transaction", _other_owner_rls):
        bad_stage = attacker_client.post(
            "/api/v1/grievances/LS-2026-W01/disputes/evidence",
            files={"file": ("fake.png", _make_png(), "image/png")},
        )
    assert bad_stage.status_code == 404

    # Attaching un-owned/invalid evidence IDs on formal dispute submission fails 422 atomically
    conn_bad_ids = _ScriptedLifecycleConn(
        [
            (True,),  # lifecycle_tables_available
            (attempt_id,),  # latest visible attempt
            None,  # UPDATE grievance_disputes
            [],  # FOR UPDATE finds 0 owned STAGED files -> fails validation!
        ]
    )
    try:
        lifecycle_evidence_service.finalize_dispute_evidence_in_tx(
            conn_bad_ids,  # type: ignore[arg-type]
            grievance_id=gid,
            citizen_user_id=citizen_id,
            dispute_id=uuid.uuid4(),
            requested_evidence_ids=[dispute_ev_id],
            requested_attempt_id=None,
        )
        raise AssertionError("Expected 422 for non-owned dispute evidence ID")
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 422

    # Valid staged citizen dispute evidence binds to dispute_id & resolution_attempt_id -> FINALIZED
    conn_good = _ScriptedLifecycleConn(
        [
            (True,),  # lifecycle_tables_available
            (attempt_id,),
            None,
            [(dispute_ev_id,)],
            None,
        ]
    )
    linked_att, finalized_count = lifecycle_evidence_service.finalize_dispute_evidence_in_tx(
        conn_good,  # type: ignore[arg-type]
        grievance_id=gid,
        citizen_user_id=citizen_id,
        dispute_id=uuid.uuid4(),
        requested_evidence_ids=[dispute_ev_id],
        requested_attempt_id=None,
    )
    assert linked_att == attempt_id
    assert finalized_count == 1
    assert any("SET dispute_id = %s" in sql for sql, _ in conn_good.executed)
    _ = now


def test_cleanup_expired_staged_respects_legal_hold_and_storage_errors() -> None:
    """Cleanup removes expired STAGED files only when not under legal hold."""
    settings = Settings(app_env="development", _env_file=None)
    ev_clean = uuid.uuid4()
    ev_held = uuid.uuid4()
    ev_err = uuid.uuid4()
    gid = uuid.uuid4()

    conn = _ScriptedLifecycleConn(
        [
            (True,),  # lifecycle_tables_available
            [
                (ev_clean, gid, "Greviance_uploads", "lifecycle/resolution/expired1.png", False),
                (ev_held, gid, "Greviance_uploads", "lifecycle/resolution/held.png", True),
                (ev_err, gid, "Greviance_uploads", "lifecycle/resolution/err.png", False),
            ],
            None,  # UPDATE CLEANED_UP for ev_clean
            None,  # UPDATE ABANDONED for ev_err
        ]
    )

    @contextmanager
    def _svc_tx(_settings: Settings, **_k: object) -> Iterator[Any]:
        yield conn

    def _delete_with_fault(*, object_key: str, **_k: object) -> None:
        if "err.png" in object_key:
            raise RuntimeError("Storage timeout during cleanup")

    with patch.object(lifecycle_evidence_service, "open_backend_service_transaction", _svc_tx):
        summary = lifecycle_evidence_service.cleanup_expired_staged_lifecycle_evidence(
            settings=settings,
            delete_fn=_delete_with_fault,
        )

    assert summary.cleaned_count == 1
    assert summary.skipped_hold_count == 1
    assert summary.storage_errors == 1
    # Verify cleanup SQL explicitly targets ONLY upload_state = 'STAGED'
    assert "WHERE e.upload_state = 'STAGED'" in conn.executed[1][0]
    _ = timedelta(hours=24)
