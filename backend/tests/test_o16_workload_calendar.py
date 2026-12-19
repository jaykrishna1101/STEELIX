"""Tests for LokSuno O16 Officer Workload Calendar API, RLS, timezone, and SLA semantics."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.services import officer_workload_calendar_service
from app.services.officer_workload_service import scoped_officer_key
from tests.test_o7_officer_queue import _InMemoryO7Store


class _FakeCalendarCursor:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self._rows = rows

    def fetchall(self) -> list[tuple[object, ...]]:
        return list(self._rows)

    def fetchone(self) -> tuple[object, ...] | None:
        return self._rows[0] if self._rows else None


class _InMemoryO16Store(_InMemoryO7Store):
    """RLS-scoped store supporting O16 workload calendar queries."""

    def __init__(self) -> None:
        super().__init__()
        now = datetime.now(UTC)
        # Fixed test window: 2026-11-01 to 2026-11-30
        self.grievances = [
            # 1) Assigned to Nanded officer, verified SLA due in window, overdue
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000e001"),
                "tracking_ref": "LS-CAL-001",
                "title": "Water pipe leak Ward 1",
                "public_summary": "Summary",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 1",
                "status": "IN_PROGRESS",
                "priority": "CRITICAL",
                "sla_due_at": datetime(2026, 11, 10, 10, 0, tzinfo=UTC),
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "created_at": datetime(2026, 11, 5, 8, 0, tzinfo=UTC),
                "updated_at": now,
            },
            # 2) Unassigned in Nanded, missing sla_due_at (unavailable), submitted at 20:00 UTC
            #    2026-11-15T20:00:00Z == 2026-11-16T01:30:00+05:30 in Asia/Kolkata!
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000e002"),
                "tracking_ref": "LS-CAL-002",
                "title": "Unassigned water pressure issue",
                "public_summary": "Summary",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 2",
                "status": "SUBMITTED",
                "priority": "HIGH",
                "sla_due_at": None,
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "created_at": datetime(2026, 11, 15, 20, 0, tzinfo=UTC),
                "updated_at": now,
            },
            # 3) Sensitive case assigned to Kinwat officer (hidden from Nanded officer/supervisor)
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000e003"),
                "tracking_ref": "LS-CAL-SENS-003",
                "title": "Sensitive water contamination",
                "public_summary": "Summary",
                "category_id": "C004",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 3",
                "status": "ASSIGNED",
                "priority": "CRITICAL",
                "sla_due_at": datetime(2026, 11, 12, 12, 0, tzinfo=UTC),
                "assigned_officer_id": self.officer_water_kinwat,
                "is_sensitive": True,
                "citizen_user_id": self.citizen_id,
                "created_at": datetime(2026, 11, 10, 9, 0, tzinfo=UTC),
                "updated_at": now,
            },
            # 4) Roads case (must NOT leak to Water staff)
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000e004"),
                "tracking_ref": "LS-CAL-ROADS-004",
                "title": "Pothole main road",
                "public_summary": "Summary",
                "category_id": "C001",
                "department_id": self.dept_roads,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Main Road",
                "status": "ASSIGNED",
                "priority": "MEDIUM",
                "sla_due_at": datetime(2026, 11, 20, 9, 0, tzinfo=UTC),
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "created_at": datetime(2026, 11, 18, 9, 0, tzinfo=UTC),
                "updated_at": now,
            },
            # 5) DRAFT case — must be excluded
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000e005"),
                "tracking_ref": "LS-CAL-DRAFT-005",
                "title": "Draft complaint",
                "public_summary": "Summary",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 1",
                "status": "DRAFT",
                "priority": "LOW",
                "sla_due_at": None,
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "created_at": datetime(2026, 11, 11, 9, 0, tzinfo=UTC),
                "updated_at": now,
            },
        ]

    @contextmanager
    def rls_context(self, user_id: uuid.UUID, settings=None):
        store = self
        store.current_actor_id = user_id
        with super().rls_context(user_id, settings) as base_conn:

            class _O16Conn:
                def execute(self, sql: str, params: tuple[object, ...] = ()):
                    res = store._execute_o16(sql, params)
                    if res is not None:
                        return res
                    return base_conn.execute(sql, params)

            yield _O16Conn()

    def _cat_name(self, category_id: str) -> str:
        for cat in self.categories:
            if cat["category_id"] == category_id:
                return str(cat["category_name"])
        return category_id

    def _execute_o16(self, sql: str, params: tuple[object, ...] = ()):
        norm = " ".join(sql.split())

        if "SELECT DISTINCT g.assigned_officer_id FROM app.grievances g" in norm:
            vis = [
                g
                for g in self.grievances
                if self._visible_to_actor(g, self.current_actor_id)
                and g["assigned_officer_id"] is not None
            ]
            ids = sorted({g["assigned_officer_id"] for g in vis}, key=str)  # type: ignore[arg-type]
            return _FakeCalendarCursor([(i,) for i in ids])

        if "LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id" in norm:
            where_tail = norm.split(" WHERE ", 1)[1].split(" ORDER BY ", 1)[0]
            scopes = [
                sa
                for sa in self.staff_assignments
                if sa["user_id"] == self.current_actor_id
                and sa["is_active"]
                and sa["role"] in ("officer", "supervisor")
            ]
            p_idx = 0
            for sa in scopes:
                p_idx += 4 if sa["role"] == "officer" else 3

            w_start = params[p_idx]
            w_end = params[p_idx + 1]
            p_idx += 4  # w_start, w_end, w_start, w_end

            rows = [
                g
                for g in self.grievances
                if self._visible_to_actor(g, self.current_actor_id)
                and g["status"] != "DRAFT"
                and (
                    (w_start <= g["created_at"] <= w_end)  # type: ignore[operator]
                    or (
                        g.get("sla_due_at") is not None and w_start <= g["sla_due_at"] <= w_end  # type: ignore[operator]
                    )
                )
            ]

            if "AND g.assigned_officer_id = %s" in where_tail:
                target_off = params[p_idx]
                p_idx += 1
                rows = [g for g in rows if g["assigned_officer_id"] == target_off]
            elif "AND g.assigned_officer_id IS NULL" in where_tail:
                rows = [g for g in rows if g["assigned_officer_id"] is None]

            if "AND g.priority = %s" in where_tail:
                prio = params[p_idx]
                p_idx += 1
                rows = [g for g in rows if g["priority"] == prio]

            if "AND g.status = %s" in where_tail:
                st = params[p_idx]
                p_idx += 1
                rows = [g for g in rows if g["status"] == st]

            if "AND g.jurisdiction_id = %s " in where_tail or where_tail.endswith(
                "AND g.jurisdiction_id = %s"
            ):
                jid = params[p_idx]
                p_idx += 1
                rows = [g for g in rows if g["jurisdiction_id"] == jid]

            out = []
            for g in rows:
                jid = g["jurisdiction_id"]
                j_name = self.jurisdictions[jid][1] if jid is not None else None  # type: ignore[index]
                dept_name = self.departments[g["department_id"]][1]  # type: ignore[index]
                out.append(
                    (
                        g["id"],
                        g["tracking_ref"],
                        g["title"],
                        g["category_id"],
                        self._cat_name(str(g["category_id"])),
                        g["department_id"],
                        dept_name,
                        jid,
                        j_name,
                        g["priority"],
                        g["status"],
                        g["assigned_officer_id"],
                        g["sla_due_at"],
                        g["created_at"],
                        g["is_sensitive"],
                    )
                )
            return _FakeCalendarCursor(out)

        if "FROM app.jurisdictions ORDER BY" in norm:
            return _FakeCalendarCursor(
                [(jid, vals[0], vals[1], vals[2]) for jid, vals in self.jurisdictions.items()]
            )

        return None


def _build_client(store: _InMemoryO16Store, actor_id: uuid.UUID) -> TestClient:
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
        email="staff@loksuno.in",
    )
    return TestClient(app)


def test_o16_auth_validation_and_sensitive_isolation() -> None:
    store = _InMemoryO16Store()

    with patch.object(
        officer_workload_calendar_service, "open_rls_transaction", side_effect=store.rls_context
    ):
        # Citizen denied
        citizen_client = _build_client(store, store.citizen_id)
        assert citizen_client.get("/api/v1/officer/workload-calendar").status_code == 403

        # Officer cross-department denied
        officer_client = _build_client(store, store.officer_water_nanded)
        assert (
            officer_client.get(
                f"/api/v1/officer/workload-calendar?department_id={store.dept_roads}"
            ).status_code
            == 403
        )

        # Range > 62 days -> 400
        assert (
            officer_client.get(
                "/api/v1/officer/workload-calendar?start_date=2026-01-01&end_date=2026-04-01"
            ).status_code
            == 400
        )

        # start_date > end_date -> 400
        assert (
            officer_client.get(
                "/api/v1/officer/workload-calendar?start_date=2026-11-20&end_date=2026-11-10"
            ).status_code
            == 400
        )

        # Sensitive case assigned to Kinwat officer must NOT leak to Nanded officer
        res = officer_client.get(
            "/api/v1/officer/workload-calendar?start_date=2026-11-01&end_date=2026-11-30"
        )
        assert res.status_code == 200
        body = res.json()
        refs = {e["tracking_ref"] for e in body["events"]}
        assert "LS-CAL-SENS-003" not in refs
        assert "LS-CAL-ROADS-004" not in refs
        assert "LS-CAL-DRAFT-005" not in refs
        assert refs == {"LS-CAL-001", "LS-CAL-002"}


def test_o16_events_timezone_sla_semantics_and_filters() -> None:
    store = _InMemoryO16Store()

    with patch.object(
        officer_workload_calendar_service, "open_rls_transaction", side_effect=store.rls_context
    ):
        officer_client = _build_client(store, store.officer_water_nanded)
        res = officer_client.get(
            "/api/v1/officer/workload-calendar?view=month&start_date=2026-11-01&end_date=2026-11-30"
        )
        assert res.status_code == 200
        body = res.json()

        # LS-CAL-001 has both SUBMISSION (2026-11-05) and SLA_DUE (2026-11-10)
        # LS-CAL-002 has SUBMISSION (2026-11-15T20:00Z -> 2026-11-16 IST!) and missing SLA
        events = body["events"]
        assert len(events) == 3
        event_ids = {e["event_id"] for e in events}
        assert len(event_ids) == 3

        cal_002 = next(e for e in events if e["tracking_ref"] == "LS-CAL-002")
        assert cal_002["event_type"] == "SUBMISSION"
        assert cal_002["event_date"] == "2026-11-16"
        assert cal_002["sla_status"] == "unavailable"
        assert cal_002["sla_due_at"] is None
        assert cal_002["assignment_state"] == "unassigned"

        cal_001_sla = next(
            e for e in events if e["tracking_ref"] == "LS-CAL-001" and e["event_type"] == "SLA_DUE"
        )
        assert cal_001_sla["event_date"] == "2026-11-10"
        assert cal_001_sla["assignment_state"] == "assigned_to_me"
        assert cal_001_sla["assigned_officer_key"] == scoped_officer_key(store.officer_water_nanded)

        # Summary indicators
        summary = body["summary"]
        assert summary["total_grievances_in_period"] == 2
        assert summary["total_events"] == 3
        assert summary["assigned_count"] == 1
        assert summary["unassigned_count"] == 1
        assert summary["critical_high_count"] == 2
        assert summary["missing_sla_count"] == 1
        assert body["data_availability"]["sla_engine_integrated"] is False
        assert body["data_availability"]["timezone"] == "Asia/Kolkata"

        # Priority filter = HIGH -> only LS-CAL-002
        high_res = officer_client.get(
            "/api/v1/officer/workload-calendar?start_date=2026-11-01&end_date=2026-11-30&priority=HIGH"
        )
        assert high_res.status_code == 200
        assert [e["tracking_ref"] for e in high_res.json()["events"]] == ["LS-CAL-002"]

        # Assigned to me filter -> only LS-CAL-001
        mine_res = officer_client.get(
            "/api/v1/officer/workload-calendar?start_date=2026-11-01&end_date=2026-11-30&assigned_scope=assigned_to_me"
        )
        assert mine_res.status_code == 200
        assert {e["tracking_ref"] for e in mine_res.json()["events"]} == {"LS-CAL-001"}

        # Empty range
        empty_res = officer_client.get(
            "/api/v1/officer/workload-calendar?start_date=2099-01-01&end_date=2099-01-07&view=week"
        )
        assert empty_res.status_code == 200
        assert empty_res.json()["is_empty"] is True
        assert len(empty_res.json()["daily_summaries"]) == 7
