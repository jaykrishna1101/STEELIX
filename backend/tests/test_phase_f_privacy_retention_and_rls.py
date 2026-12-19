"""Phase F tests: retention release/fail-closed execution, free-text PII redaction, and notification
RLS.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from psycopg import errors as pg_errors

from app.core.config import Settings
from app.features.identity_anonymisation.schemas import BatchSafeExportRequest
from app.features.identity_anonymisation.service import (
    batch_safe_export,
    get_anonymised_grievance,
    redact_public_free_text,
)
from app.features.retention_policies.schemas import (
    LegalHoldRequest,
    RetentionExecutionRequest,
)
from app.features.retention_policies.service import (
    execute_retention_policy,
    toggle_legal_hold,
)
from app.services.public_grievance_service import _row_to_public_projection


def test_legal_hold_release_updates_existing_hold_and_404s_when_missing() -> None:
    uid = uuid.uuid4()
    gid = uuid.uuid4()
    executed: list[str] = []

    class _FakeCursor:
        def __init__(self, rowcount: int) -> None:
            self.rowcount = rowcount
            self._last_sql = ""

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._last_sql = sql
            executed.append(" ".join(sql.split()))

        def fetchone(self):
            if "FROM app.platform_admins" in self._last_sql:
                return (True,)
            return None

        def fetchall(self):
            return []

    class _FakeConn:
        def __init__(self, rowcount: int) -> None:
            self._rc = rowcount

        def cursor(self) -> _FakeCursor:
            return _FakeCursor(self._rc)

    @contextmanager
    def _fake_rls_found(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn(1)

    with patch("app.features.retention_policies.service.open_rls_transaction", _fake_rls_found):
        res = toggle_legal_hold(
            uid,
            LegalHoldRequest(grievance_id=gid, hold_reason="Inquiry closed", is_active=False),
            Settings(),
        )
    assert res.is_active is False
    assert any("UPDATE app.retention_holds SET is_active = false" in s for s in executed)
    assert not any("INSERT INTO app.retention_holds" in s for s in executed)

    @contextmanager
    def _fake_rls_missing(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn(0)

    with patch("app.features.retention_policies.service.open_rls_transaction", _fake_rls_missing):
        with pytest.raises(HTTPException) as exc:
            toggle_legal_hold(
                uid,
                LegalHoldRequest(grievance_id=gid, hold_reason="Inquiry closed", is_active=False),
                Settings(),
            )
    assert exc.value.status_code == 404


def test_retention_execution_rejects_unsupported_category_and_zeros_on_rollback() -> None:
    uid = uuid.uuid4()
    with pytest.raises(HTTPException) as exc:
        execute_retention_policy(
            uid,
            RetentionExecutionRequest(data_category="AUDIT_LOGS"),
            Settings(),
        )
    assert exc.value.status_code == 422

    # Rollback must reset counters to zero instead of returning stale archived counts
    class _FakeCursor:
        def __init__(self) -> None:
            self.rowcount = 7
            self._last_sql = ""

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._last_sql = sql
            if "INSERT INTO app.retention_execution_logs" in sql:
                raise pg_errors.UndefinedTable("simulated missing table")

        def fetchone(self) -> tuple[object, ...]:
            if "FROM app.platform_admins" in self._last_sql:
                return (True,)
            return (3,)

        def fetchall(self):
            return []

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.retention_policies.service.open_rls_transaction", _fake_rls):
        res = execute_retention_policy(
            uid,
            RetentionExecutionRequest(data_category="EVIDENCE_ATTACHMENTS"),
            Settings(),
        )
    assert res.audit_storage_mode == "migration_pending"
    assert res.items_archived == 0
    assert res.items_held == 0


def test_public_projection_scrubs_free_text_pii_and_reports_honest_audit_mode() -> None:
    raw = "Call 9876543210 or email citizen.name@example.com ID 1234-5678-9012"
    cleaned = redact_public_free_text(raw)
    assert "9876543210" not in cleaned
    assert "citizen.name@example.com" not in cleaned
    assert "1234-5678-9012" not in cleaned

    pub = _row_to_public_projection(
        (
            "PUB-1",
            "Leak reported by ramesh@example.org ph 9876543210",
            "WATER",
            "Water",
            "Leak",
            "WATER_DEPT",
            "Water Dept",
            "Ward 1",
            "SUBMITTED",
            "HIGH",
            datetime.now(UTC),
            None,
        )
    )
    assert "ramesh@example.org" not in pub.public_title
    assert "9876543210" not in pub.public_title

    uid = uuid.uuid4()
    g_id = uuid.uuid4()
    now = datetime.now(UTC)

    class _FakeCursor:
        def __init__(self) -> None:
            self._last_sql = ""

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._last_sql = sql
            if "INSERT INTO app.data_disclosure_audit_logs" in sql:
                raise pg_errors.UndefinedTable("missing table")

        def fetchone(self) -> tuple[object, ...]:
            return (
                g_id,
                "LS-2026-PII01",
                "Broken main contact +91 9876543210 test@example.in",
                "SUBMITTED",
                "HIGH",
                "Water",
                "Lane 9876543210",
                "Nanded",
                False,
                False,
                now,
                now,
            )

        def fetchall(self):
            return [("supervisor", None, None)]

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.identity_anonymisation.service.open_rls_transaction", _fake_rls):
        proj = get_anonymised_grievance("LS-2026-PII01", uid, "PUBLIC", Settings())
        assert "9876543210" not in proj.title
        assert "test@example.in" not in proj.title
        assert "9876543210" not in (proj.broad_locality or "")

        batch = batch_safe_export(
            uid, BatchSafeExportRequest(grievance_ids=[g_id], audience="PUBLIC"), Settings()
        )
        assert batch.audit_storage_mode == "migration_pending"


def test_phase_f_notification_rls_migration_scopes_outbox_by_department() -> None:
    mig = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "20261204001000_phase_f_notifications_and_security.sql"
    )
    sql = mig.read_text(encoding="utf-8")
    assert "notification_outbox_department_scoped" in sql
    assert "sa.department_id = app.notification_outbox.department_id" in sql
    assert "notification_suppression_privileged_write" in sql
