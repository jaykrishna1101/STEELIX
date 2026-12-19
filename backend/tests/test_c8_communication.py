"""Comprehensive security, validation, and functional tests for LokSuno C8 communication."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.services import communication_service


@dataclass
class _StoredMessage:
    id: uuid.UUID
    grievance_id: uuid.UUID
    sender_user_id: uuid.UUID | None
    sender_type: str
    message_kind: str
    department_id: uuid.UUID | None
    message_body: str
    read_by_citizen_at: datetime | None
    read_by_department_at: datetime | None
    created_at: datetime


@dataclass
class _StoredInternalNote:
    id: uuid.UUID
    grievance_id: uuid.UUID
    author_user_id: uuid.UUID
    author_role: str
    note_body: str
    created_at: datetime


class _InMemoryC8Store:
    """In-memory RLS-aware store mirroring C8 tables for fast unit & API tests."""

    def __init__(self) -> None:
        self.dept_water_id = uuid.UUID("00000000-0000-4000-8000-00000000d001")
        self.dept_roads_id = uuid.UUID("00000000-0000-4000-8000-00000000d002")
        self.jur_nanded_id = uuid.UUID("00000000-0000-4000-8000-00000000a001")

        self.citizen_a_id = uuid.UUID("00000000-0000-4000-8000-000000000101")
        self.citizen_b_id = uuid.UUID("00000000-0000-4000-8000-000000000102")
        self.officer_water_id = uuid.UUID("00000000-0000-4000-8000-000000000201")
        self.officer_roads_id = uuid.UUID("00000000-0000-4000-8000-000000000202")
        self.supervisor_water_id = uuid.UUID("00000000-0000-4000-8000-000000000301")

        self.grievance_id = uuid.UUID("00000000-0000-4000-8000-000000009001")
        self.tracking_ref = "LS-2026-COMM0001"
        self.sensitive_grievance_id = uuid.UUID("00000000-0000-4000-8000-000000009002")
        self.sensitive_ref = "LS-2026-SENS0002"

        self.departments = {
            self.dept_water_id: "Water Supply Department",
            self.dept_roads_id: "Public Works Department",
        }
        self.grievances = {
            self.grievance_id: {
                "id": self.grievance_id,
                "tracking_ref": self.tracking_ref,
                "citizen_user_id": self.citizen_a_id,
                "department_id": self.dept_water_id,
                "jurisdiction_id": self.jur_nanded_id,
                "assigned_officer_id": self.officer_water_id,
                "is_sensitive": False,
            },
            self.sensitive_grievance_id: {
                "id": self.sensitive_grievance_id,
                "tracking_ref": self.sensitive_ref,
                "citizen_user_id": self.citizen_a_id,
                "department_id": self.dept_water_id,
                "jurisdiction_id": self.jur_nanded_id,
                "assigned_officer_id": self.officer_water_id,
                "is_sensitive": True,
            },
        }
        self.staff_assignments = [
            {
                "user_id": self.officer_water_id,
                "role": "officer",
                "department_id": self.dept_water_id,
                "jurisdiction_id": self.jur_nanded_id,
                "is_active": True,
            },
            {
                "user_id": self.officer_roads_id,
                "role": "officer",
                "department_id": self.dept_roads_id,
                "jurisdiction_id": self.jur_nanded_id,
                "is_active": True,
            },
            {
                "user_id": self.supervisor_water_id,
                "role": "supervisor",
                "department_id": self.dept_water_id,
                "jurisdiction_id": None,
                "is_active": True,
            },
        ]
        self.messages: list[_StoredMessage] = []
        self.internal_notes: list[_StoredInternalNote] = []

    def rls_context(self, user_id: uuid.UUID, _settings: Settings | None = None):
        store = self

        class _FakeResult:
            def __init__(self, rows: list[tuple[object, ...]]) -> None:
                self._rows = rows

            def fetchone(self):
                return self._rows[0] if self._rows else None

            def fetchall(self):
                return list(self._rows)

        class _FakeConn:
            def execute(self, sql: str, params: tuple[object, ...] = ()) -> _FakeResult:
                normalized = " ".join(sql.split())

                # 1. Resolve citizen grievance ownership
                if (
                    "FROM app.grievances g JOIN app.departments d" in normalized
                    and "g.citizen_user_id = %s" in normalized
                ):
                    lookup_val, actor = params
                    for g in store.grievances.values():
                        if (g["id"] == lookup_val or g["tracking_ref"] == lookup_val) and g[
                            "citizen_user_id"
                        ] == actor:
                            return _FakeResult(
                                [
                                    (
                                        g["id"],
                                        g["tracking_ref"],
                                        store.departments[g["department_id"]],
                                    )
                                ]
                            )
                    return _FakeResult([])

                # 2. Fetch active staff assignments
                if "FROM app.staff_assignments" in normalized:
                    actor = params[0]
                    rows = [
                        (sa["role"], sa["department_id"], sa["jurisdiction_id"])
                        for sa in store.staff_assignments
                        if sa["user_id"] == actor and sa["is_active"]
                    ]
                    return _FakeResult(rows)

                # 3. Resolve grievance for staff check
                if (
                    "FROM app.grievances g JOIN app.departments d" in normalized
                    and "g.citizen_user_id" not in normalized
                ):
                    lookup_val = params[0]
                    for g in store.grievances.values():
                        if g["id"] == lookup_val or g["tracking_ref"] == lookup_val:
                            return _FakeResult(
                                [
                                    (
                                        g["id"],
                                        g["tracking_ref"],
                                        g["department_id"],
                                        store.departments[g["department_id"]],
                                        g["jurisdiction_id"],
                                        g["assigned_officer_id"],
                                        g["is_sensitive"],
                                    )
                                ]
                            )
                    return _FakeResult([])

                # 4. Conversation counts
                if "SELECT COUNT(*)::int, COUNT(*) FILTER" in normalized:
                    gid = params[0]
                    thread = [m for m in store.messages if m.grievance_id == gid]
                    unread_cit = sum(
                        1
                        for m in thread
                        if m.read_by_citizen_at is None and m.sender_type != "CITIZEN"
                    )
                    unread_dept = sum(
                        1
                        for m in thread
                        if m.read_by_department_at is None and m.sender_type == "CITIZEN"
                    )
                    return _FakeResult([(len(thread), unread_cit, unread_dept)])

                # 5. Paginated conversation list
                if "FROM app.grievance_messages m WHERE m.grievance_id = %s ORDER BY" in normalized:
                    gid, limit_val, offset_val = params
                    thread = sorted(
                        [m for m in store.messages if m.grievance_id == gid],
                        key=lambda m: (m.created_at, str(m.id)),
                    )
                    sliced = thread[int(offset_val) : int(offset_val) + int(limit_val)]
                    return _FakeResult(
                        [
                            (
                                m.id,
                                m.grievance_id,
                                m.sender_type,
                                m.message_kind,
                                m.message_body,
                                m.read_by_citizen_at,
                                m.read_by_department_at,
                                m.created_at,
                            )
                            for m in sliced
                        ]
                    )

                # 6. Insert citizen or officer message
                if "INSERT INTO app.grievance_messages" in normalized:
                    if "'CITIZEN'" in normalized:
                        gid, sender_id, kind, body = params
                        msg = _StoredMessage(
                            id=uuid.uuid4(),
                            grievance_id=gid,
                            sender_user_id=sender_id,
                            sender_type="CITIZEN",
                            message_kind=str(kind),
                            department_id=None,
                            message_body=str(body),
                            read_by_citizen_at=None,
                            read_by_department_at=None,
                            created_at=datetime.now(UTC)
                            + timedelta(microseconds=len(store.messages)),
                        )
                    else:
                        gid, sender_id, kind, dept_id, body = params
                        msg = _StoredMessage(
                            id=uuid.uuid4(),
                            grievance_id=gid,
                            sender_user_id=sender_id,
                            sender_type="DEPARTMENT_OFFICER",
                            message_kind=str(kind),
                            department_id=dept_id,
                            message_body=str(body),
                            read_by_citizen_at=None,
                            read_by_department_at=None,
                            created_at=datetime.now(UTC)
                            + timedelta(microseconds=len(store.messages)),
                        )
                    store.messages.append(msg)
                    return _FakeResult(
                        [
                            (
                                msg.id,
                                msg.grievance_id,
                                msg.sender_type,
                                msg.message_kind,
                                msg.message_body,
                                msg.read_by_citizen_at,
                                msg.read_by_department_at,
                                msg.created_at,
                            )
                        ]
                    )

                # 7. Update read timestamp
                if "UPDATE app.grievance_messages SET read_by_citizen_at" in normalized:
                    mid, gid = params
                    for m in store.messages:
                        if m.id == mid and m.grievance_id == gid and m.sender_type != "CITIZEN":
                            if m.read_by_citizen_at is None:
                                m.read_by_citizen_at = datetime.now(UTC)
                            return _FakeResult(
                                [
                                    (
                                        m.id,
                                        m.grievance_id,
                                        m.read_by_citizen_at,
                                        m.read_by_department_at,
                                    )
                                ]
                            )
                    return _FakeResult([])

                if "UPDATE app.grievance_messages SET read_by_department_at" in normalized:
                    mid, gid = params
                    for m in store.messages:
                        if m.id == mid and m.grievance_id == gid and m.sender_type == "CITIZEN":
                            if m.read_by_department_at is None:
                                m.read_by_department_at = datetime.now(UTC)
                            return _FakeResult(
                                [
                                    (
                                        m.id,
                                        m.grievance_id,
                                        m.read_by_citizen_at,
                                        m.read_by_department_at,
                                    )
                                ]
                            )
                    return _FakeResult([])

                # 8. Internal notes count & list
                if "SELECT COUNT(*)::int FROM app.grievance_internal_notes" in normalized:
                    gid = params[0]
                    return _FakeResult(
                        [(sum(1 for n in store.internal_notes if n.grievance_id == gid),)]
                    )

                if "FROM app.grievance_internal_notes WHERE grievance_id = %s" in normalized:
                    gid, limit_val, offset_val = params
                    notes = sorted(
                        [n for n in store.internal_notes if n.grievance_id == gid],
                        key=lambda n: (n.created_at, str(n.id)),
                    )
                    sliced = notes[int(offset_val) : int(offset_val) + int(limit_val)]
                    return _FakeResult(
                        [
                            (
                                n.id,
                                n.grievance_id,
                                n.author_user_id,
                                n.author_role,
                                n.note_body,
                                n.created_at,
                            )
                            for n in sliced
                        ]
                    )

                if "INSERT INTO app.grievance_internal_notes" in normalized:
                    gid, author_id, role, note_body = params
                    note = _StoredInternalNote(
                        id=uuid.uuid4(),
                        grievance_id=gid,
                        author_user_id=author_id,
                        author_role=str(role),
                        note_body=str(note_body),
                        created_at=datetime.now(UTC),
                    )
                    store.internal_notes.append(note)
                    return _FakeResult(
                        [
                            (
                                note.id,
                                note.grievance_id,
                                note.author_user_id,
                                note.author_role,
                                note.note_body,
                                note.created_at,
                            )
                        ]
                    )

                raise AssertionError(f"Unhandled SQL query in C8 test store: {normalized}")

        @contextmanager
        def _txn():
            yield _FakeConn()

        return _txn()


def _make_client_for_actor(actor_holder: dict[str, AuthenticatedCitizen]) -> TestClient:
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    app.dependency_overrides[get_current_citizen] = lambda: actor_holder["current"]
    return TestClient(app)


def test_c8_routes_require_authentication_401() -> None:
    """Every C8 citizen and officer communication route must fail closed with 401."""
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    client = TestClient(app)
    msg_id = uuid.uuid4()

    for method, path in [
        ("GET", "/api/v1/grievances/LS-2026-COMM0001/messages"),
        ("POST", "/api/v1/grievances/LS-2026-COMM0001/messages"),
        ("POST", f"/api/v1/grievances/LS-2026-COMM0001/messages/{msg_id}/read"),
        ("GET", "/api/v1/officer/grievances/LS-2026-COMM0001/messages"),
        ("POST", "/api/v1/officer/grievances/LS-2026-COMM0001/messages"),
        ("POST", f"/api/v1/officer/grievances/LS-2026-COMM0001/messages/{msg_id}/read"),
        ("GET", "/api/v1/officer/grievances/LS-2026-COMM0001/communication-internal-notes"),
        ("POST", "/api/v1/officer/grievances/LS-2026-COMM0001/communication-internal-notes"),
    ]:
        resp = client.request(method, path)
        assert resp.status_code == 401, f"{method} {path} returned {resp.status_code}"


def test_c8_citizen_and_officer_workflow_with_strict_isolation() -> None:
    """Verify full C8 lifecycle: owner access, cross-citizen block, and note isolation."""
    store = _InMemoryC8Store()
    actor_holder = {
        "current": AuthenticatedCitizen(user_id=store.citizen_a_id, email="citizen.a@example.org")
    }
    client = _make_client_for_actor(actor_holder)

    with patch.object(communication_service, "open_rls_transaction", side_effect=store.rls_context):
        # 1. Citizen reads initially empty thread
        r_empty = client.get(f"/api/v1/grievances/{store.tracking_ref}/messages")
        assert r_empty.status_code == 200
        assert r_empty.json()["items"] == []
        assert r_empty.json()["total_count"] == 0

        # 2. Validation: reject blank, whitespace-only, over-length, and sender spoofing payloads
        for bad_payload in [
            {"message_body": ""},
            {"message_body": "   \n\t  "},
            {"message_body": "x" * 2001},
            {"message_body": "Legit text", "sender_type": "DEPARTMENT_OFFICER"},
        ]:
            r_bad = client.post(
                f"/api/v1/grievances/{store.tracking_ref}/messages",
                json=bad_payload,
            )
            assert r_bad.status_code == 422

        # 3. Citizen posts a clarification reply -> sender_type forced to CITIZEN
        r_cit_msg = client.post(
            f"/api/v1/grievances/{store.tracking_ref}/messages",
            json={
                "message_body": "Valve near primary school gate is still leaking.",
                "message_kind": "CLARIFICATION",
            },
        )
        assert r_cit_msg.status_code == 201
        cit_msg_data = r_cit_msg.json()
        assert cit_msg_data["sender_type"] == "CITIZEN"
        assert cit_msg_data["message_kind"] == "CLARIFICATION"

        # 4. Citizen cannot call officer endpoints even with spoofed headers
        r_priv_esc = client.post(
            f"/api/v1/officer/grievances/{store.tracking_ref}/messages",
            json={"message_body": "Forged official response", "message_kind": "REPLY"},
            headers={"X-Officer-Role": "officer"},
        )
        assert r_priv_esc.status_code == 403

        r_notes_denied = client.get(
            f"/api/v1/officer/grievances/{store.tracking_ref}/communication-internal-notes"
        )
        assert r_notes_denied.status_code == 403

        # 5. Cross-citizen B cannot read or post on Citizen A's grievance
        actor_holder["current"] = AuthenticatedCitizen(
            user_id=store.citizen_b_id, email="citizen.b@example.org"
        )
        assert client.get(f"/api/v1/grievances/{store.tracking_ref}/messages").status_code == 404
        assert (
            client.post(
                f"/api/v1/grievances/{store.tracking_ref}/messages",
                json={"message_body": "Hijack attempt"},
            ).status_code
            == 404
        )

        # 6. Wrong-department officer cannot access Water grievance
        actor_holder["current"] = AuthenticatedCitizen(
            user_id=store.officer_roads_id, email="officer.roads@example.gov.in"
        )
        assert (
            client.post(
                f"/api/v1/officer/grievances/{store.tracking_ref}/messages",
                json={"message_body": "Wrong department reply"},
            ).status_code
            == 403
        )

        # 7. Assigned Water officer acknowledges citizen message, replies, and logs note
        actor_holder["current"] = AuthenticatedCitizen(
            user_id=store.officer_water_id, email="officer.water@example.gov.in"
        )
        r_dept_read = client.post(
            f"/api/v1/officer/grievances/{store.tracking_ref}/messages/{cit_msg_data['id']}/read"
        )
        assert r_dept_read.status_code == 200
        assert r_dept_read.json()["read_by_department_at"] is not None

        r_off_reply = client.post(
            f"/api/v1/officer/grievances/{store.tracking_ref}/messages",
            json={
                "message_body": "Field team dispatched. Please share nearby landmark.",
                "message_kind": "INFO_REQUEST",
            },
        )
        assert r_off_reply.status_code == 201
        off_msg_data = r_off_reply.json()
        assert off_msg_data["sender_type"] == "DEPARTMENT_OFFICER"
        assert off_msg_data["sender_label"] == "Water Supply Department"

        secret_note = "PRIVATE_STAFF_ESCALATION_MEMO_DO_NOT_SHOW_TO_CITIZEN"
        r_note = client.post(
            f"/api/v1/officer/grievances/{store.tracking_ref}/communication-internal-notes",
            json={"note_body": secret_note},
        )
        assert r_note.status_code == 201
        assert r_note.json()["note_body"] == secret_note

        # Officer verifies internal note is stored cleanly in staff endpoint
        r_notes_list = client.get(
            f"/api/v1/officer/grievances/{store.tracking_ref}/communication-internal-notes"
        )
        assert r_notes_list.status_code == 200
        assert len(r_notes_list.json()["items"]) == 1

        # 8. Supervisor cannot inspect sensitive grievance communication
        actor_holder["current"] = AuthenticatedCitizen(
            user_id=store.supervisor_water_id, email="supervisor.water@example.gov.in"
        )
        assert (
            client.get(f"/api/v1/officer/grievances/{store.sensitive_ref}/messages").status_code
            == 403
        )

        # 9. Citizen A reads thread: chronological order, internal note absent, read works
        actor_holder["current"] = AuthenticatedCitizen(
            user_id=store.citizen_a_id, email="citizen.a@example.org"
        )
        r_thread = client.get(f"/api/v1/grievances/{store.tracking_ref}/messages")
        assert r_thread.status_code == 200
        thread_json = r_thread.json()
        assert thread_json["total_count"] == 2
        assert thread_json["unread_for_citizen_count"] == 1
        assert [item["sender_type"] for item in thread_json["items"]] == [
            "CITIZEN",
            "DEPARTMENT_OFFICER",
        ]
        assert secret_note not in r_thread.text

        # Citizen cannot mark their own outgoing message as read
        assert (
            client.post(
                f"/api/v1/grievances/{store.tracking_ref}/messages/{cit_msg_data['id']}/read"
            ).status_code
            == 404
        )

        # Citizen marks incoming department message as read -> unread count drops to 0
        r_cit_read = client.post(
            f"/api/v1/grievances/{store.tracking_ref}/messages/{off_msg_data['id']}/read"
        )
        assert r_cit_read.status_code == 200
        assert r_cit_read.json()["read_by_citizen_at"] is not None

        r_thread_after = client.get(f"/api/v1/grievances/{store.tracking_ref}/messages")
        assert r_thread_after.json()["unread_for_citizen_count"] == 0


def test_c8_chronological_pagination_consistency() -> None:
    """Verify deterministic chronological ordering and pagination metadata across pages."""
    store = _InMemoryC8Store()
    actor_holder = {
        "current": AuthenticatedCitizen(user_id=store.citizen_a_id, email="citizen.a@example.org")
    }
    client = _make_client_for_actor(actor_holder)

    with patch.object(communication_service, "open_rls_transaction", side_effect=store.rls_context):
        for idx in range(1, 6):
            res = client.post(
                f"/api/v1/grievances/{store.tracking_ref}/messages",
                json={"message_body": f"Chronological message #{idx}"},
            )
            assert res.status_code == 201

        page1 = client.get(
            f"/api/v1/grievances/{store.tracking_ref}/messages?limit=2&offset=0"
        ).json()
        page2 = client.get(
            f"/api/v1/grievances/{store.tracking_ref}/messages?limit=2&offset=2"
        ).json()
        page3 = client.get(
            f"/api/v1/grievances/{store.tracking_ref}/messages?limit=2&offset=4"
        ).json()

    assert page1["total_count"] == 5
    assert page1["has_more"] is True
    assert [m["message_body"] for m in page1["items"]] == [
        "Chronological message #1",
        "Chronological message #2",
    ]
    assert page2["has_more"] is True
    assert [m["message_body"] for m in page2["items"]] == [
        "Chronological message #3",
        "Chronological message #4",
    ]
    assert page3["has_more"] is False
    assert [m["message_body"] for m in page3["items"]] == ["Chronological message #5"]


def test_c8_migration_sql_rls_and_immutability_guarantees() -> None:
    """Verify C8 SQL migration enforces two-table separation, RLS, and least-privilege grants."""
    sql_path = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "20261129000200_c8_grievance_communication.sql"
    )
    sql = sql_path.read_text(encoding="utf-8")

    for required_fragment in [
        "CREATE TABLE IF NOT EXISTS app.grievance_messages",
        "CREATE TABLE IF NOT EXISTS app.grievance_internal_notes",
        "ENABLE ROW LEVEL SECURITY",
        "REVOKE ALL ON TABLE app.grievance_messages FROM PUBLIC, anon, authenticated",
        "REVOKE ALL ON TABLE app.grievance_internal_notes FROM PUBLIC, anon, authenticated",
        (
            "GRANT UPDATE (read_by_citizen_at, read_by_department_at) "
            "ON TABLE app.grievance_messages TO authenticated"
        ),
        "CREATE POLICY grievance_messages_select ON app.grievance_messages",
        "CREATE POLICY grievance_messages_citizen_insert ON app.grievance_messages",
        "CREATE POLICY grievance_messages_officer_insert ON app.grievance_messages",
        "CREATE POLICY grievance_messages_citizen_mark_read ON app.grievance_messages",
        "CREATE POLICY grievance_internal_notes_staff_select ON app.grievance_internal_notes",
        "CREATE POLICY grievance_internal_notes_staff_insert ON app.grievance_internal_notes",
        "CREATE TRIGGER trg_grievance_message_immutable",
    ]:
        assert required_fragment in sql, f"Missing SQL guarantee: {required_fragment}"
