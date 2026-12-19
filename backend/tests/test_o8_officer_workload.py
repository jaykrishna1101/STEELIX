"""Tests for LokSuno O8 officer workload SQL aggregation, reconciliation, and security."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.services import officer_workload_service
from app.services.officer_workload_service import scoped_officer_key
from tests.test_o7_officer_queue import _InMemoryO7Store


class _InMemoryO8Store(_InMemoryO7Store):
    """RLS-scoped store supporting SQL aggregate queries for O8 tests."""

    def __init__(self) -> None:
        super().__init__()
        now = datetime.now(UTC)
        self.grievances = [
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000b001"),
                "tracking_ref": "LS-2026-WL-1",
                "title": "Nanded officer active overdue critical",
                "public_summary": "Summary 1",
                "category_id": "C004",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 1",
                "status": "IN_PROGRESS",
                "priority": "CRITICAL",
                "sla_due_at": now - timedelta(days=1),
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(days=3),
                "updated_at": now - timedelta(days=1),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000b002"),
                "tracking_ref": "LS-2026-WL-2",
                "title": "Nanded officer resolved high",
                "public_summary": "Summary 2",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 2",
                "status": "RESOLVED",
                "priority": "HIGH",
                "sla_due_at": now + timedelta(days=2),
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(days=5),
                "updated_at": now - timedelta(days=2),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000b003"),
                "tracking_ref": "LS-2026-WL-3",
                "title": "Kinwat officer non-sensitive on-track in Kinwat",
                "public_summary": "Summary 3",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_kinwat,
                "broad_taluka": "Kinwat",
                "broad_locality": "Market",
                "status": "ASSIGNED",
                "priority": "HIGH",
                "sla_due_at": now + timedelta(days=4),
                "assigned_officer_id": self.officer_water_kinwat,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(days=2),
                "updated_at": now - timedelta(days=1),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000b004"),
                "tracking_ref": "LS-2026-WL-4",
                "title": "Unassigned active no SLA",
                "public_summary": "Summary 4",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Cidco",
                "status": "SUBMITTED",
                "priority": "MEDIUM",
                "sla_due_at": None,
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(days=1),
                "updated_at": now - timedelta(days=1),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000b005"),
                "tracking_ref": "LS-2026-WL-SENS",
                "title": "Sensitive Kinwat assigned case",
                "public_summary": "Summary 5",
                "category_id": "C004",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_kinwat,
                "broad_taluka": "Kinwat",
                "broad_locality": "Sensitive",
                "status": "IN_PROGRESS",
                "priority": "CRITICAL",
                "sla_due_at": now - timedelta(hours=4),
                "assigned_officer_id": self.officer_water_kinwat,
                "is_sensitive": True,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(days=1),
                "updated_at": now,
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000b006"),
                "tracking_ref": "LS-2026-WL-ROADS",
                "title": "Cross-dept Roads grievance",
                "public_summary": "Summary 6",
                "category_id": "C001",
                "department_id": self.dept_roads,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "NH",
                "status": "SUBMITTED",
                "priority": "CRITICAL",
                "sla_due_at": now - timedelta(days=2),
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(days=2),
                "updated_at": now,
            },
        ]

    @staticmethod
    def _is_terminal(st: object) -> bool:
        return str(st) in ("RESOLVED", "CLOSED")

    @staticmethod
    def _is_overdue(g: dict[str, object], ref_now: datetime) -> bool:
        sla = g["sla_due_at"]
        return (
            not _InMemoryO8Store._is_terminal(g["status"])
            and isinstance(sla, datetime)
            and sla < ref_now
        )

    @staticmethod
    def _is_on_track(g: dict[str, object], ref_now: datetime) -> bool:
        sla = g["sla_due_at"]
        return (
            not _InMemoryO8Store._is_terminal(g["status"])
            and isinstance(sla, datetime)
            and sla >= ref_now
        )

    @staticmethod
    def _is_missing_sla(g: dict[str, object]) -> bool:
        return not _InMemoryO8Store._is_terminal(g["status"]) and g["sla_due_at"] is None

    def rls_context(self, user_id: uuid.UUID, settings: Settings | None = None):
        parent_ctx = super().rls_context(user_id, settings)
        store = self
        now = datetime.now(UTC)

        @contextmanager
        def _txn():
            with parent_ctx as parent_conn:

                class _WorkloadConn:
                    def _filter_workload_rows(self, norm: str, params: tuple[object, ...]):
                        visible = [
                            g for g in store.grievances if store._visible_to_actor(g, user_id)
                        ]
                        where_tail = norm.split(" FROM app.grievances g WHERE ", 1)[1]
                        if " GROUP BY " in where_tail:
                            where_tail = where_tail.split(" GROUP BY ", 1)[0]
                        elif where_tail.endswith(";"):
                            where_tail = where_tail[:-1]

                        first_end = where_tail.find(") AND ")
                        if first_end == -1:
                            scope_str = where_tail
                            tail = ""
                        else:
                            scope_str = where_tail[: first_end + 1]
                            tail = where_tail[first_end + 6 :]

                        idx = scope_str.count("%s")
                        if tail == "FALSE" or "FALSE" in tail.split(" AND "):
                            return []
                        if (
                            "g.assigned_officer_id = %s" in tail
                            and "AND g.assigned_officer_id IS NOT NULL" not in tail
                        ):
                            off_val = params[idx]
                            idx += 1
                            visible = [g for g in visible if g["assigned_officer_id"] == off_val]
                        if "g.priority = %s" in tail:
                            p_val = params[idx]
                            idx += 1
                            visible = [g for g in visible if g["priority"] == p_val]
                        if "g.status = %s" in tail:
                            s_val = params[idx]
                            idx += 1
                            visible = [g for g in visible if g["status"] == s_val]
                        if "g.jurisdiction_id = %s" in tail:
                            j_val = params[idx]
                            idx += 1
                            visible = [g for g in visible if g["jurisdiction_id"] == j_val]
                        if "g.sla_due_at < now()" in tail:
                            visible = [g for g in visible if store._is_overdue(g, now)]
                        elif "g.sla_due_at >= now()" in tail:
                            visible = [g for g in visible if store._is_on_track(g, now)]
                        elif "g.sla_due_at IS NULL" in tail:
                            visible = [g for g in visible if store._is_missing_sla(g)]
                        if "g.created_at >= %s" in tail:
                            df = params[idx]
                            idx += 1
                            visible = [g for g in visible if g["created_at"] >= df]  # type: ignore[operator]
                        if "g.created_at <= %s" in tail:
                            dt = params[idx]
                            idx += 1
                            visible = [g for g in visible if g["created_at"] <= dt]  # type: ignore[operator]
                        return visible

                    def execute(self, sql: str, params: tuple[object, ...] = ()):
                        norm = " ".join(sql.split())

                        class _Res:
                            def __init__(self, rows: list[tuple[object, ...]]) -> None:
                                self._rows = rows

                            def fetchone(self):
                                return self._rows[0] if self._rows else None

                            def fetchall(self):
                                return list(self._rows)

                        if "SELECT DISTINCT g.assigned_officer_id FROM app.grievances g" in norm:
                            vis = [
                                g
                                for g in store.grievances
                                if store._visible_to_actor(g, user_id)
                                and g["assigned_officer_id"] is not None
                            ]
                            distinct_ids = sorted({g["assigned_officer_id"] for g in vis}, key=str)
                            return _Res([(oid,) for oid in distinct_ids])

                        if "AS total_grievances" in norm and "FROM app.grievances g" in norm:
                            rows = self._filter_workload_rows(norm, params)
                            unass = [g for g in rows if g["assigned_officer_id"] is None]
                            row_tuple = (
                                len(rows),
                                sum(1 for g in rows if g["assigned_officer_id"] is not None),
                                len(unass),
                                sum(1 for g in rows if not store._is_terminal(g["status"])),
                                sum(1 for g in rows if store._is_terminal(g["status"])),
                                sum(1 for g in rows if store._is_overdue(g, now)),
                                sum(1 for g in rows if store._is_on_track(g, now)),
                                sum(1 for g in rows if store._is_missing_sla(g)),
                                sum(1 for g in rows if g["priority"] == "CRITICAL"),
                                sum(1 for g in rows if g["priority"] == "HIGH"),
                                sum(1 for g in rows if g["priority"] == "MEDIUM"),
                                sum(1 for g in rows if g["priority"] == "LOW"),
                                sum(
                                    1
                                    for g in rows
                                    if g["priority"] not in ("CRITICAL", "HIGH", "MEDIUM", "LOW")
                                ),
                                sum(1 for g in unass if not store._is_terminal(g["status"])),
                                sum(1 for g in unass if store._is_terminal(g["status"])),
                                sum(1 for g in unass if g["priority"] == "CRITICAL"),
                                sum(1 for g in unass if g["priority"] == "HIGH"),
                                sum(1 for g in unass if g["priority"] == "MEDIUM"),
                                sum(1 for g in unass if g["priority"] == "LOW"),
                                sum(
                                    1
                                    for g in unass
                                    if g["priority"] not in ("CRITICAL", "HIGH", "MEDIUM", "LOW")
                                ),
                            )
                            return _Res([row_tuple])

                        if "GROUP BY g.assigned_officer_id" in norm:
                            rows = [
                                g
                                for g in self._filter_workload_rows(norm, params)
                                if g["assigned_officer_id"] is not None
                            ]
                            grouped: dict[uuid.UUID, list[dict[str, object]]] = {}
                            for g in rows:
                                oid = g["assigned_officer_id"]  # type: ignore[assignment]
                                grouped.setdefault(oid, []).append(g)
                            out = []
                            for oid, grp in grouped.items():
                                out.append(
                                    (
                                        oid,
                                        len(grp),
                                        sum(1 for g in grp if not store._is_terminal(g["status"])),
                                        sum(1 for g in grp if store._is_terminal(g["status"])),
                                        sum(1 for g in grp if g["priority"] == "CRITICAL"),
                                        sum(1 for g in grp if g["priority"] == "HIGH"),
                                        sum(1 for g in grp if g["priority"] == "MEDIUM"),
                                        sum(1 for g in grp if g["priority"] == "LOW"),
                                        sum(
                                            1
                                            for g in grp
                                            if g["priority"]
                                            not in ("CRITICAL", "HIGH", "MEDIUM", "LOW")
                                        ),
                                        sum(1 for g in grp if store._is_overdue(g, now)),
                                    )
                                )
                            return _Res(out)

                        if "GROUP BY g.status" in norm:
                            rows = self._filter_workload_rows(norm, params)
                            by_status: dict[str, list[dict[str, object]]] = {}
                            for g in rows:
                                by_status.setdefault(str(g["status"]), []).append(g)
                            return _Res(
                                [
                                    (
                                        st,
                                        len(grp),
                                        sum(1 for g in grp if g["assigned_officer_id"] is None),
                                    )
                                    for st, grp in by_status.items()
                                ]
                            )

                        return parent_conn.execute(sql, params)

                yield _WorkloadConn()

        return _txn()


def _make_client_for(actor_holder: dict[str, AuthenticatedCitizen]) -> TestClient:
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    app.dependency_overrides[get_current_citizen] = lambda: actor_holder["current"]
    return TestClient(app)


def test_o8_auth_cross_dept_and_privacy_isolation() -> None:
    """Enforce 401/403 authorization, cross-department denial, and zero PII/UUID leaks."""
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    assert TestClient(app).get("/api/v1/officer/workload").status_code == 401

    store = _InMemoryO8Store()
    actor_holder = {
        "current": AuthenticatedCitizen(user_id=store.citizen_id, email="cit@example.org")
    }
    client = _make_client_for(actor_holder)

    with patch.object(
        officer_workload_service, "open_rls_transaction", side_effect=store.rls_context
    ):
        assert client.get("/api/v1/officer/workload").status_code == 403

        actor_holder["current"] = AuthenticatedCitizen(
            user_id=store.supervisor_water, email="sup.water@example.gov.in"
        )
        assert (
            client.get(f"/api/v1/officer/workload?department_id={store.dept_roads}").status_code
            == 403
        )

        res = client.get("/api/v1/officer/workload")
        assert res.status_code == 200
        # Colleague officer UUIDs, citizen UUID, and citizen phone NEVER exposed
        assert str(store.officer_water_nanded) not in res.text
        assert str(store.officer_water_kinwat) not in res.text
        assert str(store.citizen_id) not in res.text
        assert "9876543210" not in res.text


def test_o8_reconciliation_filters_sorting_and_empty_states() -> None:
    """Verify exact metric reconciliation, officer sorting, filters, and empty workload."""
    store = _InMemoryO8Store()
    actor_holder = {
        "current": AuthenticatedCitizen(
            user_id=store.supervisor_water, email="sup.water@example.gov.in"
        )
    }
    client = _make_client_for(actor_holder)

    with patch.object(
        officer_workload_service, "open_rls_transaction", side_effect=store.rls_context
    ):
        # Supervisor sees WL-1, WL-2, WL-3, WL-4 (4 total); SENS & ROADS excluded!
        body = client.get("/api/v1/officer/workload").json()
        summary = body["department_summary"]
        assert summary["total_grievances"] == 4
        assert summary["assigned_grievances"] == 3
        assert summary["unassigned_grievances"] == 1
        assert summary["active_grievances"] == 3
        assert summary["resolved_grievances"] == 1
        assert summary["overdue_grievances"] == 1
        assert summary["on_track_grievances"] == 1
        assert summary["missing_sla_grievances"] == 1

        # Exact mathematical reconciliation
        assert (
            summary["assigned_grievances"] + summary["unassigned_grievances"]
            == summary["total_grievances"]
        )
        assert (
            summary["active_grievances"] + summary["resolved_grievances"]
            == summary["total_grievances"]
        )
        assert sum(w["assigned_total"] for w in body["officer_workloads"]) == 3
        assert sum(body["status_breakdown"].values()) == 4
        assert body["priority_breakdown"]["total"] == 4
        assert body["data_availability"]["staff_directory_available"] is False

        # Highest workload -> Nanded officer (2 total, 50.0%) then Kinwat officer (1 total, 25.0%)
        assert [w["assigned_total"] for w in body["officer_workloads"]] == [2, 1]
        assert [w["share_of_total_percent"] for w in body["officer_workloads"]] == [50.0, 25.0]

        # Lowest workload reverses order
        lowest = client.get("/api/v1/officer/workload?sort=lowest_workload").json()
        assert [w["assigned_total"] for w in lowest["officer_workloads"]] == [1, 2]

        # Filter by SLA overdue -> 1 active overdue case (WL-1)
        overdue_only = client.get("/api/v1/officer/workload?sla_state=overdue").json()
        assert overdue_only["department_summary"]["total_grievances"] == 1
        assert overdue_only["department_summary"]["overdue_grievances"] == 1

        # Filter by scoped officer_key cleanly
        nanded_key = scoped_officer_key(store.officer_water_nanded)
        by_key = client.get(f"/api/v1/officer/workload?officer_key={nanded_key}").json()
        assert by_key["department_summary"]["total_grievances"] == 2
        assert by_key["department_summary"]["unassigned_grievances"] == 0

        # Invalid date range rejected -> 400
        assert (
            client.get(
                "/api/v1/officer/workload?date_from=2026-11-30&date_to=2026-11-01"
            ).status_code
            == 400
        )

        # Empty filtered workload
        empty = client.get("/api/v1/officer/workload?status=CLOSED").json()
        assert empty["department_summary"]["total_grievances"] == 0
        assert empty["officer_workloads"] == []
        assert empty["data_availability"]["sla_data_present"] is False
