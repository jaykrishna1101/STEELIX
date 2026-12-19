"""Tests for LokSuno P9 Complaint Correction History, original preservation, and P1 guard."""

from __future__ import annotations

import copy
import json
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.schemas.correction import CorrectionDecisionPayload, CreateCorrectionRequestPayload
from app.services import correction_service
from tests.test_o7_officer_queue import _InMemoryO7Store


class _FakeP9Cursor:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self._rows = rows

    def fetchone(self) -> tuple[object, ...] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[tuple[object, ...]]:
        return list(self._rows)


class _InMemoryP9Store(_InMemoryO7Store):
    """Transactional in-memory RLS store for P9 correction history tests."""

    def __init__(self) -> None:
        super().__init__()
        now = datetime.now(UTC)
        self.other_citizen_id = uuid.UUID("00000000-0000-4000-8000-000000000888")
        self.g_own_id = uuid.UUID("00000000-0000-4000-8000-00000000f101")
        self.g_other_id = uuid.UUID("00000000-0000-4000-8000-00000000f102")
        self.g_roads_id = uuid.UUID("00000000-0000-4000-8000-00000000f103")

        self.snapshots: dict[uuid.UUID, dict[str, object]] = {}
        self.correction_requests: list[dict[str, object]] = []
        self.grievances = [
            {
                "id": self.g_own_id,
                "tracking_ref": "LS-COR-001",
                "citizen_user_id": self.citizen_id,
                "status": "SUBMITTED",
                "version": 1,
                "title": "Original pipe leak title",
                "public_summary": "Original summary describing pipe leak near market.",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Old Ward 1",
                "priority": "HIGH",
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": self.g_other_id,
                "tracking_ref": "LS-COR-OTHER",
                "citizen_user_id": self.other_citizen_id,
                "status": "SUBMITTED",
                "version": 1,
                "title": "Other citizen grievance",
                "public_summary": "Other citizen summary text.",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 2",
                "priority": "MEDIUM",
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": self.g_roads_id,
                "tracking_ref": "LS-COR-ROADS",
                "citizen_user_id": self.citizen_id,
                "status": "SUBMITTED",
                "version": 1,
                "title": "Roads pothole complaint",
                "public_summary": "Road pothole summary text.",
                "category_id": "C001",
                "department_id": self.dept_roads,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Main Road",
                "priority": "MEDIUM",
                "assigned_officer_id": None,
                "is_sensitive": False,
                "created_at": now,
                "updated_at": now,
            },
        ]

    @contextmanager
    def rls_context(self, user_id: uuid.UUID, settings=None):
        store = self
        store.current_actor_id = user_id
        # Snapshot state for atomic rollback on exception
        snap_grievances = copy.deepcopy(store.grievances)
        snap_snapshots = copy.deepcopy(store.snapshots)
        snap_reqs = copy.deepcopy(store.correction_requests)
        try:
            with super().rls_context(user_id, settings) as base_conn:

                class _P9Conn:
                    def execute(self, sql: str, params: tuple[object, ...] = ()):
                        res = store._execute_p9(sql, params, user_id)
                        if res is not None:
                            return res
                        return base_conn.execute(sql, params)

                yield _P9Conn()
        except Exception:
            store.grievances = snap_grievances
            store.snapshots = snap_snapshots
            store.correction_requests = snap_reqs
            raise

    def _find_g(self, gid: uuid.UUID) -> dict[str, object] | None:
        return next((g for g in self.grievances if g["id"] == gid), None)

    def _req_tuple(self, r: dict[str, object], tracking_ref: str) -> tuple[object, ...]:
        return (
            r["id"],
            r["grievance_id"],
            tracking_ref,
            r["previous_values"],
            r["requested_changes"],
            r["correction_reason"],
            r["status"],
            r["grievance_version_at_request"],
            r["reviewed_by_user_id"],
            r["reviewed_at"],
            r["decision_reason"],
            r["applied_at"],
            r["p1_audit_event_id"],
            r["created_at"],
            r["updated_at"],
        )

    def _execute_p9(
        self, sql: str, params: tuple[object, ...], actor_id: uuid.UUID
    ) -> _FakeP9Cursor | None:
        norm = " ".join(sql.split())

        if "g.citizen_user_id = %s LIMIT 1" in norm:
            target, cit = params[0], params[1]
            for g in self.grievances:
                if g["citizen_user_id"] == cit and (
                    g["id"] == target or g["tracking_ref"] == target
                ):
                    return _FakeP9Cursor(
                        [
                            (
                                g["id"],
                                g["tracking_ref"],
                                g["citizen_user_id"],
                                g["status"],
                                g["version"],
                                g["title"],
                                g["public_summary"],
                                g["category_id"],
                                g["jurisdiction_id"],
                                g["broad_taluka"],
                                g["broad_locality"],
                                g["created_at"],
                            )
                        ]
                    )
            return _FakeP9Cursor([])

        if (
            "SELECT id FROM app.grievance_correction_requests "
            "WHERE grievance_id = %s AND status = 'PENDING'" in norm
        ):
            gid = params[0]
            hit = [
                (r["id"],)
                for r in self.correction_requests
                if r["grievance_id"] == gid and r["status"] == "PENDING"
            ]
            return _FakeP9Cursor(hit[:1])

        if "FROM app.category_master WHERE category_id = %s" in norm:
            cid = params[0]
            hit = [(c["category_id"],) for c in self.categories if c["category_id"] == cid]
            return _FakeP9Cursor(hit[:1])

        if "FROM app.jurisdictions WHERE id = %s" in norm:
            jid = params[0]
            return _FakeP9Cursor([(jid,)] if jid in self.jurisdictions else [])

        if "INSERT INTO app.grievance_original_snapshots" in norm:
            gid = params[0]
            if gid not in self.snapshots:
                self.snapshots[gid] = {  # type: ignore[index]
                    "grievance_id": gid,
                    "original_title": params[1],
                    "original_public_summary": params[2],
                    "original_category_id": params[3],
                    "original_jurisdiction_id": params[4],
                    "original_broad_taluka": params[5],
                    "original_broad_locality": params[6],
                    "original_submitted_at": params[7],
                }
            return _FakeP9Cursor([])

        if "INSERT INTO app.grievance_correction_requests" in norm:
            now = datetime.now(UTC)
            req_id = uuid.uuid4()
            rec: dict[str, object] = {
                "id": req_id,
                "grievance_id": params[0],
                "requested_by_user_id": params[1],
                "previous_values": json.loads(str(params[2])),
                "requested_changes": json.loads(str(params[3])),
                "correction_reason": params[4],
                "status": "PENDING",
                "grievance_version_at_request": params[5],
                "reviewed_by_user_id": None,
                "reviewed_at": None,
                "decision_reason": None,
                "applied_at": None,
                "p1_audit_event_id": None,
                "created_at": now,
                "updated_at": now,
            }
            self.correction_requests.append(rec)
            return _FakeP9Cursor([self._req_tuple(rec, str(params[6]))])

        if "FROM app.grievance_original_snapshots WHERE grievance_id = %s" in norm:
            s = self.snapshots.get(params[0])  # type: ignore[arg-type]
            if not s:
                return _FakeP9Cursor([])
            return _FakeP9Cursor(
                [
                    (
                        s["grievance_id"],
                        s["original_title"],
                        s["original_public_summary"],
                        s["original_category_id"],
                        s["original_jurisdiction_id"],
                        s["original_broad_taluka"],
                        s["original_broad_locality"],
                        s["original_submitted_at"],
                    )
                ]
            )

        if "FROM app.grievance_correction_requests cr WHERE cr.grievance_id = %s" in norm:
            ref, gid = str(params[0]), params[1]
            items = [
                self._req_tuple(r, ref)
                for r in reversed(self.correction_requests)
                if r["grievance_id"] == gid
            ]
            return _FakeP9Cursor(items)

        if "SET status = 'CANCELLED'" in norm:
            now_ts, req_id, gid, cit_id, ref = params
            for r in self.correction_requests:
                if (
                    r["id"] == req_id
                    and r["grievance_id"] == gid
                    and r["requested_by_user_id"] == cit_id
                    and r["status"] == "PENDING"
                ):
                    r["status"] = "CANCELLED"
                    r["updated_at"] = now_ts
                    return _FakeP9Cursor([self._req_tuple(r, str(ref))])
            return _FakeP9Cursor([])

        if "FROM app.grievance_correction_requests cr JOIN app.grievances g" in norm:
            visible_gids = {g["id"] for g in self.grievances if self._visible_to_actor(g, actor_id)}
            if "AND cr.id = %s" in norm:
                req_id = params[-1]
                for r in self.correction_requests:
                    if r["id"] == req_id and r["grievance_id"] in visible_gids:
                        g = self._find_g(r["grievance_id"])  # type: ignore[arg-type]
                        assert g is not None
                        return _FakeP9Cursor(
                            [
                                (
                                    r["id"],
                                    r["grievance_id"],
                                    g["tracking_ref"],
                                    r["previous_values"],
                                    r["requested_changes"],
                                    r["correction_reason"],
                                    r["status"],
                                    r["grievance_version_at_request"],
                                    r["requested_by_user_id"],
                                    g["version"],
                                )
                            ]
                        )
                return _FakeP9Cursor([])

            matched = [
                r for r in reversed(self.correction_requests) if r["grievance_id"] in visible_gids
            ]
            if "cr.status = %s" in norm:
                st = params[-3] if "LIMIT %s" in norm else params[-1]
                matched = [r for r in matched if r["status"] == st]

            if "SELECT COUNT(*)" in norm:
                return _FakeP9Cursor([(len(matched),)])

            limit_v = int(params[-2])  # type: ignore[arg-type]
            offset_v = int(params[-1])  # type: ignore[arg-type]
            out = []
            for r in matched[offset_v : offset_v + limit_v]:
                g = self._find_g(r["grievance_id"])  # type: ignore[arg-type]
                assert g is not None
                out.append(self._req_tuple(r, str(g["tracking_ref"])))
            return _FakeP9Cursor(out)

        if "SET status = 'REJECTED'" in norm:
            rev_id, now_ts, dec_reason, _, req_id, ref = params
            for r in self.correction_requests:
                if r["id"] == req_id:
                    r["status"] = "REJECTED"
                    r["reviewed_by_user_id"] = rev_id
                    r["reviewed_at"] = now_ts
                    r["decision_reason"] = dec_reason
                    r["updated_at"] = now_ts
                    return _FakeP9Cursor([self._req_tuple(r, str(ref))])
            return _FakeP9Cursor([])

        if "UPDATE app.grievances SET version = version + 1" in norm:
            gid, expected_ver = params[-2], params[-1]
            g = self._find_g(gid)  # type: ignore[arg-type]
            if g is None or g["version"] != expected_ver:
                return _FakeP9Cursor([])
            g["version"] = int(g["version"]) + 1  # type: ignore[arg-type]
            g["updated_at"] = params[0]
            # Parse SET col = %s pairs
            set_part = norm.split(" SET ", 1)[1].split(" WHERE ", 1)[0]
            assigns = [a.strip() for a in set_part.split(",")]
            p_i = 1
            for a in assigns[2:]:
                col = a.split("=", 1)[0].strip()
                g[col] = params[p_i]
                p_i += 1
            return _FakeP9Cursor([(g["version"],)])

        if "SET status = 'APPROVED'" in norm:
            rev_id, now_ts, dec_reason, app_ts, p1_id, _, req_id, ref = params
            for r in self.correction_requests:
                if r["id"] == req_id:
                    r["status"] = "APPROVED"
                    r["reviewed_by_user_id"] = rev_id
                    r["reviewed_at"] = now_ts
                    r["decision_reason"] = dec_reason
                    r["applied_at"] = app_ts
                    r["p1_audit_event_id"] = p1_id
                    r["updated_at"] = now_ts
                    return _FakeP9Cursor([self._req_tuple(r, str(ref))])
            return _FakeP9Cursor([])

        return None


class _MockP1Writer:
    def __init__(self, *, should_fail: bool = False) -> None:
        self.should_fail = should_fail
        self.recorded: list[dict[str, object]] = []

    @property
    def is_available(self) -> bool:
        return True

    def record_correction_event(self, conn: object, **kwargs: object) -> str:
        if self.should_fail:
            raise RuntimeError("Simulated P1 audit write failure")
        self.recorded.append(dict(kwargs))
        return "p1-evt-9001"


def _build_client(actor_id: uuid.UUID) -> TestClient:
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_anon_key="anon-key",
            supabase_jwt_secret="test-secret",
            database_url="postgresql://postgres:postgres@localhost:5432/postgres",
        )
    )
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=actor_id,
        email="user@loksuno.in",
    )
    return TestClient(app)


def test_p9_citizen_request_cancel_reject_and_p1_unavailable_guard() -> None:
    assert correction_service._DEFAULT_WRITER.is_available is True
    store = _InMemoryP9Store()

    with (
        patch.object(correction_service, "open_rls_transaction", side_effect=store.rls_context),
        patch.object(
            correction_service,
            "_DEFAULT_WRITER",
            correction_service.UnavailableP1AuditWriter(),
        ),
    ):
        cit_client = _build_client(store.citizen_id)
        off_client = _build_client(store.officer_water_nanded)

        # Invalid field rejected (422)
        bad_field = cit_client.post(
            "/api/v1/grievances/LS-COR-001/correction-requests",
            json={
                "requested_changes": {"priority": "CRITICAL"},
                "correction_reason": "Valid reason",
            },
        )
        assert bad_field.status_code == 422

        # Missing/short reason rejected (422)
        bad_reason = cit_client.post(
            "/api/v1/grievances/LS-COR-001/correction-requests",
            json={"requested_changes": {"broad_locality": "Ward 9"}, "correction_reason": "abc"},
        )
        assert bad_reason.status_code == 422

        # Citizen cannot request correction for another citizen's grievance
        other_res = cit_client.post(
            "/api/v1/grievances/LS-COR-OTHER/correction-requests",
            json={
                "requested_changes": {"broad_locality": "Ward 9"},
                "correction_reason": "Wrong ward",
            },
        )
        assert other_res.status_code == 404

        # Valid correction request -> PENDING; original snapshot preserved, grievance untouched
        ok_res = cit_client.post(
            "/api/v1/grievances/LS-COR-001/correction-requests",
            json={
                "requested_changes": {"broad_locality": "New Ward 5"},
                "correction_reason": "Typed Ward 1 instead of Ward 5",
            },
        )
        assert ok_res.status_code == 201
        req_id = ok_res.json()["id"]
        assert ok_res.json()["status"] == "PENDING"
        assert store.grievances[0]["broad_locality"] == "Old Ward 1"  # untouched

        # Officer in Water cannot approve while P1 writer is unavailable -> 503 & untouched
        app_fail = off_client.post(
            f"/api/v1/officer/correction-requests/{req_id}/approve",
            json={"decision_reason": "Verified ward boundary"},
        )
        assert app_fail.status_code == 503
        assert store.grievances[0]["broad_locality"] == "Old Ward 1"

        # Officer rejects request -> REJECTED, grievance still untouched
        rej = off_client.post(
            f"/api/v1/officer/correction-requests/{req_id}/reject",
            json={"decision_reason": "Insufficient locality proof"},
        )
        assert rej.status_code == 200
        assert rej.json()["status"] == "REJECTED"
        assert store.grievances[0]["broad_locality"] == "Old Ward 1"

        # Citizen submits second request & cancels it
        ok2 = cit_client.post(
            "/api/v1/grievances/LS-COR-001/correction-requests",
            json={
                "requested_changes": {"broad_locality": "Ward 7"},
                "correction_reason": "Actually Ward 7 near station",
            },
        )
        assert ok2.status_code == 201
        req2_id = ok2.json()["id"]
        cancel = cit_client.post(
            f"/api/v1/grievances/LS-COR-001/correction-requests/{req2_id}/cancel"
        )
        assert cancel.status_code == 200
        assert cancel.json()["status"] == "CANCELLED"

        # History retains both requests separately
        hist = cit_client.get("/api/v1/grievances/LS-COR-001/correction-history")
        assert hist.status_code == 200
        h_body = hist.json()
        assert len(h_body["requests"]) == 2
        assert h_body["original_submission"]["original_broad_locality"] == "Old Ward 1"
        assert h_body["p1_audit_writer_available"] is False


def test_p9_p1_backed_atomic_approval_self_approve_and_concurrency() -> None:
    store = _InMemoryP9Store()
    citizen = AuthenticatedCitizen(user_id=store.citizen_id, email="cit@loksuno.in")
    officer = AuthenticatedCitizen(user_id=store.officer_water_nanded, email="off@loksuno.in")
    roads_officer = AuthenticatedCitizen(user_id=store.citizen_id, email="cit@loksuno.in")
    del roads_officer

    with patch.object(correction_service, "open_rls_transaction", side_effect=store.rls_context):
        created = correction_service.create_correction_request(
            citizen,
            "LS-COR-001",
            CreateCorrectionRequestPayload(
                requested_changes={"title": "Updated pipe leak title", "broad_locality": "Ward 8"},
                correction_reason="Corrected title and ward number",
                expected_version=1,
            ),
        )

        # Requester cannot approve own request even if they had staff access
        store.staff_assignments.append(
            {
                "user_id": store.citizen_id,
                "role": "officer",
                "department_id": store.dept_water,
                "jurisdiction_id": store.jur_nanded,
                "is_active": True,
            }
        )
        with pytest.raises(Exception) as exc_self:
            correction_service.review_correction_request(
                citizen,
                created.id,
                approve=True,
                payload=CorrectionDecisionPayload(decision_reason="Self approve attempt"),
                writer=_MockP1Writer(),
            )
        assert getattr(exc_self.value, "status_code", None) == 403

        # P1 audit write failure rolls back everything atomically
        failing_writer = _MockP1Writer(should_fail=True)
        with pytest.raises(RuntimeError):
            correction_service.review_correction_request(
                officer,
                created.id,
                approve=True,
                payload=CorrectionDecisionPayload(decision_reason="Approved after check"),
                writer=failing_writer,
            )
        assert store.grievances[0]["title"] == "Original pipe leak title"
        assert store.grievances[0]["version"] == 1

        # Successful P1-backed approval updates current values, preserves original, records event
        writer = _MockP1Writer(should_fail=False)
        approved = correction_service.review_correction_request(
            officer,
            created.id,
            approve=True,
            payload=CorrectionDecisionPayload(decision_reason="Verified and approved"),
            writer=writer,
        )
        assert approved.status == "APPROVED"
        assert approved.p1_audit_event_id == "p1-evt-9001"
        assert len(writer.recorded) == 1
        assert store.grievances[0]["title"] == "Updated pipe leak title"
        assert store.grievances[0]["broad_locality"] == "Ward 8"
        assert store.grievances[0]["version"] == 2
        assert store.snapshots[store.g_own_id]["original_title"] == "Original pipe leak title"
        assert store.snapshots[store.g_own_id]["original_broad_locality"] == "Old Ward 1"
