"""Tests for I3 Email Notification Outbox, Retry, Real Transport, and Suppression."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.notifications.service import NotificationTransportError, dispatch_outbox_batch
from app.main import create_app


def _make_client(user_id: uuid.UUID | None = None) -> TestClient:
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    if user_id is not None:
        app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
            user_id=user_id,
            email="system@nanded.gov.in",
        )
    return TestClient(app)


def test_i3_unauthenticated_request_rejected_401() -> None:
    client = _make_client()
    res = client.get("/api/v1/notifications/outbox")
    assert res.status_code == 401


def test_i3_enqueue_notification_returns_persisted_and_handles_conflict() -> None:
    user_id = uuid.uuid4()
    client = _make_client(user_id)
    now = datetime.now(UTC)
    existing_id = uuid.uuid4()
    rows: list[tuple[object, ...]] = []

    class _FakeCursor:
        def __init__(self) -> None:
            self._one: tuple[object, ...] | None = None
            self._rows: list[tuple[object, ...]] = []

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            p = params if isinstance(params, tuple) else ()
            if "FROM app.platform_admins" in sql:
                self._one = (True,)
            elif "FROM app.staff_assignments" in sql:
                self._rows = [("admin", None, None)]
            elif "FROM app.notification_suppressions" in sql:
                self._one = None
            elif "INSERT INTO app.notification_outbox" in sql:
                if rows:
                    self._one = None  # Simulate ON CONFLICT (idempotency_key) DO NOTHING
                else:
                    row = (
                        existing_id,
                        p[1],
                        p[2],
                        p[4],
                        p[5],
                        0,
                        5,
                        None,
                        p[6],
                        p[7],
                        None,
                        p[8],
                    )
                    rows.append(row)
                    self._one = row
            elif "FROM app.notification_outbox" in sql:
                self._one = rows[0] if rows else None
            else:
                self._one = None

        def fetchone(self) -> tuple[object, ...] | None:
            return self._one

        def fetchall(self) -> list[tuple[object, ...]]:
            return self._rows

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.notifications.service.open_rls_transaction", _fake_rls):
        res1 = client.post(
            "/api/v1/notifications/enqueue",
            json={
                "recipient_email": "citizen@example.gov.in",
                "subject": "Grievance LS-2026-001 Updated",
                "body_text": "Your water pipeline issue has been assigned to an officer.",
                "idempotency_key": "IDEM-NOTIF-0001",
            },
        )
        assert res1.status_code == 200
        d1 = res1.json()
        assert d1["id"] == str(existing_id)
        assert d1["status"] == "PENDING"

        # Duplicate idempotency_key must return original persisted id, NOT a newly generated UUID!
        res2 = client.post(
            "/api/v1/notifications/enqueue",
            json={
                "recipient_email": "citizen@example.gov.in",
                "subject": "Grievance LS-2026-001 Updated",
                "body_text": "Duplicate retry",
                "idempotency_key": "IDEM-NOTIF-0001",
            },
        )
        assert res2.status_code == 200
        assert res2.json()["id"] == str(existing_id)
        assert res2.json()["created_at"].startswith(now.strftime("%Y-%m-%d"))


def test_i3_enqueue_propagates_db_failure_instead_of_faking_success() -> None:
    user_id = uuid.uuid4()
    client = _make_client(user_id)

    class _BrokenCursor:
        def __enter__(self) -> _BrokenCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            if "INSERT INTO app.notification_outbox" in sql:
                raise RuntimeError("DB write constraint violation")

        def fetchone(self) -> None:
            return None

    class _FakeConn:
        def cursor(self) -> _BrokenCursor:
            return _BrokenCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    # FastAPI/TestClient raises unhandled DB exception unless caught explicitly
    client_no_raise = TestClient(client.app, raise_server_exceptions=False)  # type: ignore[arg-type]
    with patch("app.features.notifications.service.open_rls_transaction", _fake_rls):
        res = client_no_raise.post(
            "/api/v1/notifications/enqueue",
            json={
                "recipient_email": "citizen@example.gov.in",
                "subject": "DB failure check",
                "body_text": "Should fail instead of returning fake ID",
                "idempotency_key": "IDEM-FAIL-0001",
            },
        )
    assert res.status_code >= 500


def test_i3_suppressed_email_enqueues_as_suppressed() -> None:
    user_id = uuid.uuid4()
    client = _make_client(user_id)

    class _FakeCursor:
        def __init__(self) -> None:
            self._one: tuple[object, ...] | None = None
            self._rows: list[tuple[object, ...]] = []

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            p = params if isinstance(params, tuple) else ()
            if "FROM app.platform_admins" in sql:
                self._one = (True,)
            elif "FROM app.staff_assignments" in sql:
                self._rows = [("admin", None, None)]
            elif "FROM app.notification_suppressions" in sql:
                self._one = (1,)
            elif "INSERT INTO app.notification_outbox" in sql:
                self._one = (
                    uuid.uuid4(),
                    p[1],
                    p[2],
                    p[4],
                    p[5],
                    0,
                    5,
                    None,
                    p[6],
                    p[7],
                    None,
                    p[8],
                )

        def fetchone(self) -> tuple[object, ...] | None:
            return self._one

        def fetchall(self) -> list[tuple[object, ...]]:
            return self._rows

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.notifications.service.open_rls_transaction", _fake_rls):
        res = client.post(
            "/api/v1/notifications/enqueue",
            json={
                "recipient_email": "bounced@example.gov.in",
                "subject": "Notification",
                "body_text": "Update",
                "idempotency_key": "IDEM-SUPPRESSED-0002",
            },
        )

    assert res.status_code == 200
    assert res.json()["status"] == "SUPPRESSED"


def test_i3_dispatch_outbox_uses_real_transport_and_fails_honestly_when_unconfigured() -> None:
    user_id = uuid.uuid4()
    row_ok = uuid.uuid4()
    row_err = uuid.uuid4()
    updates: list[tuple[str, tuple[object, ...]]] = []

    class _FakeCursor:
        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            if "UPDATE app.notification_outbox" in sql and isinstance(params, tuple):
                updates.append((sql, params))

        def fetchall(self) -> list[tuple[object, ...]]:
            return [
                (row_ok, "valid@nanded.gov.in", "Subj 1", "<p>Hi</p>", "Hi", 0, 5, "k-1"),
                (row_err, "bounce@nanded.gov.in", "Subj 2", "<p>Hi</p>", "Hi", 0, 5, "k-2"),
            ]

        def fetchone(self) -> None:
            return None

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    # 1. With unconfigured SMTP, neither row is falsely marked SENT!
    with patch("app.features.notifications.service.open_rls_transaction", _fake_rls):
        unconf = dispatch_outbox_batch(user_id, Settings(app_env="test", _env_file=None))
    assert unconf.dispatched_count == 0
    assert unconf.failed_count == 2
    assert any("SMTP_UNCONFIGURED" in str(u[1][3]) for u in updates)

    # 2. With a real/injected transport, only succeeded deliveries mark SENT; errors schedule
    # backoff
    updates.clear()
    sent_keys: list[str] = []

    class _SelectiveTransport:
        def send_email(
            self,
            *,
            recipient_email: str,
            subject: str,
            body_text: str,
            body_html: str,
            idempotency_key: str,
        ) -> None:
            if recipient_email == "bounce@nanded.gov.in":
                raise NotificationTransportError("451 Temporary recipient deferral")
            sent_keys.append(idempotency_key)

    with patch("app.features.notifications.service.open_rls_transaction", _fake_rls):
        res = dispatch_outbox_batch(
            user_id,
            Settings(app_env="test", _env_file=None),
            transport=_SelectiveTransport(),
        )
    assert res.dispatched_count == 1
    assert res.failed_count == 1
    assert sent_keys == ["k-1"]
    assert any("Temporary recipient deferral" in str(u[1][3]) for u in updates if len(u[1]) == 5)


def test_i3_add_suppression_entry() -> None:
    user_id = uuid.uuid4()
    client = _make_client(user_id)

    class _FakeCursor:
        def __init__(self) -> None:
            self._last_sql = ""

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: object = None) -> None:
            self._last_sql = sql

        def fetchone(self) -> tuple[object, ...] | None:
            if "FROM app.platform_admins" in self._last_sql:
                return (True,)
            return None

        def fetchall(self) -> list[tuple[object, ...]]:
            return []

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConn]:
        yield _FakeConn()

    with patch("app.features.notifications.service.open_rls_transaction", _fake_rls):
        res = client.post(
            "/api/v1/notifications/suppress",
            json={"email": "unsub@example.com", "reason": "User unsubscribed from notifications"},
        )

    assert res.status_code == 200
    data = res.json()
    assert data["email"] == "unsub@example.com"
    assert data["is_suppressed"] is True


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
