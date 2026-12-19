"""Tests for LokSuno O15 department performance analytics, RLS, SDC, and reconciliation."""

from __future__ import annotations

import statistics
import uuid
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.services import officer_performance_service
from tests.test_o7_officer_queue import _InMemoryO7Store


class _InMemoryO15Store(_InMemoryO7Store):
    """RLS-scoped store supporting SQL aggregate queries for O15 tests."""

    def __init__(self) -> None:
        super().__init__()
        now = datetime.now(UTC)
        self.multi_dept_supervisor = uuid.UUID("00000000-0000-4000-8000-000000000099")
        self.staff_assignments.extend(
            [
                {
                    "user_id": self.multi_dept_supervisor,
                    "department_id": self.dept_water,
                    "jurisdiction_id": None,
                    "role": "supervisor",
                    "is_active": True,
                },
                {
                    "user_id": self.multi_dept_supervisor,
                    "department_id": self.dept_roads,
                    "jurisdiction_id": None,
                    "role": "supervisor",
                    "is_active": True,
                },
            ]
        )

        # Reopened history tracking
        self.reopened_ids: set[uuid.UUID] = set()

        # Synthetic historical grievances (SYNTHETIC_DEMO) — must NEVER mix with live totals
        self.historical_grievances = [
            {
                "grievance_id": "HIST-W-001",
                "department_id": self.dept_water,
                "category_id": "C003",
                "jurisdiction_id": self.jur_nanded,
                "submission_date": date(2025, 1, 10),
                "resolution_date": date(2025, 1, 15),
                "status": "Closed",
                "data_origin": "SYNTHETIC_DEMO",
            },
            {
                "grievance_id": "HIST-R-001",
                "department_id": self.dept_roads,
                "category_id": "C001",
                "jurisdiction_id": self.jur_nanded,
                "submission_date": date(2025, 2, 1),
                "resolution_date": None,
                "status": "In Progress",
                "data_origin": "SYNTHETIC_DEMO",
            },
        ]

        # Live grievances across Water & Roads
        # 5 resolved/closed C003 cases in Water: 10h, 20h, 30h, 40h, 50h
        g_reopened_id = uuid.UUID("00000000-0000-4000-8000-00000000c008")
        self.reopened_ids.add(g_reopened_id)
        self.grievances = [
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000c001"),
                "tracking_ref": "LS-O15-W1",
                "title": "W1 resolved",
                "public_summary": "Summary",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 1",
                "status": "RESOLVED",
                "priority": "HIGH",
                "sla_due_at": now + timedelta(days=1),
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(hours=100),
                "resolved_at": now - timedelta(hours=90),  # 10h
                "closed_at": None,
                "updated_at": now - timedelta(hours=90),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000c002"),
                "tracking_ref": "LS-O15-W2",
                "title": "W2 closed",
                "public_summary": "Summary",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 1",
                "status": "CLOSED",
                "priority": "MEDIUM",
                "sla_due_at": now + timedelta(days=1),
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(hours=100),
                "resolved_at": now - timedelta(hours=80),  # 20h
                "closed_at": now - timedelta(hours=78),
                "updated_at": now - timedelta(hours=78),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000c003"),
                "tracking_ref": "LS-O15-W3",
                "title": "W3 closed",
                "public_summary": "Summary",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 1",
                "status": "CLOSED",
                "priority": "LOW",
                "sla_due_at": now + timedelta(days=1),
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(hours=100),
                "resolved_at": now - timedelta(hours=70),  # 30h
                "closed_at": now - timedelta(hours=69),
                "updated_at": now - timedelta(hours=69),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000c004"),
                "tracking_ref": "LS-O15-W4",
                "title": "W4 resolved",
                "public_summary": "Summary",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 1",
                "status": "RESOLVED",
                "priority": "HIGH",
                "sla_due_at": now + timedelta(days=1),
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(hours=100),
                "resolved_at": now - timedelta(hours=60),  # 40h
                "closed_at": None,
                "updated_at": now - timedelta(hours=60),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000c005"),
                "tracking_ref": "LS-O15-W5",
                "title": "W5 closed",
                "public_summary": "Summary",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 1",
                "status": "CLOSED",
                "priority": "MEDIUM",
                "sla_due_at": now + timedelta(days=1),
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(hours=100),
                "resolved_at": now - timedelta(hours=50),  # 50h
                "closed_at": now - timedelta(hours=49),
                "updated_at": now - timedelta(hours=49),
            },
            # Missing resolved_at timestamp on RESOLVED case
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000c006"),
                "tracking_ref": "LS-O15-W6",
                "title": "W6 resolved missing ts",
                "public_summary": "Summary",
                "category_id": "C004",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 1",
                "status": "RESOLVED",
                "priority": "CRITICAL",
                "sla_due_at": now + timedelta(days=1),
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(hours=20),
                "resolved_at": None,
                "closed_at": None,
                "updated_at": now - timedelta(hours=10),
            },
            # Unassigned active case in Water (Nanded) -> overdue
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000c007"),
                "tracking_ref": "LS-O15-W7",
                "title": "W7 unassigned active",
                "public_summary": "Summary",
                "category_id": "C004",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 1",
                "status": "SUBMITTED",
                "priority": "CRITICAL",
                "sla_due_at": now - timedelta(hours=5),
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(hours=30),
                "resolved_at": None,
                "closed_at": None,
                "updated_at": now - timedelta(hours=5),
            },
            # Reopened case (must count in active_backlog and reopened_count, NOT resolved)
            {
                "id": g_reopened_id,
                "tracking_ref": "LS-O15-W8",
                "title": "W8 reopened",
                "public_summary": "Summary",
                "category_id": "C004",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 1",
                "status": "REOPENED",
                "priority": "HIGH",
                "sla_due_at": now + timedelta(days=2),
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(hours=40),
                "resolved_at": now - timedelta(hours=30),
                "closed_at": None,
                "updated_at": now - timedelta(hours=2),
            },
            # Invalid timestamp (resolved_at < created_at)
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000c009"),
                "tracking_ref": "LS-O15-W9",
                "title": "W9 invalid ts",
                "public_summary": "Summary",
                "category_id": "C004",
                "department_id": self.dept_water,
                "jurisdiction_id": None,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 1",
                "status": "CLOSED",
                "priority": "LOW",
                "sla_due_at": None,
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(hours=10),
                "resolved_at": now - timedelta(hours=20),
                "closed_at": now - timedelta(hours=15),
                "updated_at": now - timedelta(hours=10),
            },
            # DRAFT — MUST BE EXCLUDED from intake, backlog, and resolution
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000c010"),
                "tracking_ref": "LS-O15-W10-DRAFT",
                "title": "W10 draft",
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
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(hours=5),
                "resolved_at": None,
                "closed_at": None,
                "updated_at": now - timedelta(hours=5),
            },
            # Roads department cases (for multi-department supervisor comparison)
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000d001"),
                "tracking_ref": "LS-O15-R1",
                "title": "R1 active",
                "public_summary": "Summary",
                "category_id": "C001",
                "department_id": self.dept_roads,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 3",
                "status": "IN_PROGRESS",
                "priority": "HIGH",
                "sla_due_at": now + timedelta(days=3),
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(days=2),
                "resolved_at": None,
                "closed_at": None,
                "updated_at": now - timedelta(days=1),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000d002"),
                "tracking_ref": "LS-O15-R2",
                "title": "R2 resolved",
                "public_summary": "Summary",
                "category_id": "C001",
                "department_id": self.dept_roads,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 3",
                "status": "RESOLVED",
                "priority": "MEDIUM",
                "sla_due_at": now + timedelta(days=3),
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9876543210",
                "created_at": now - timedelta(hours=24),
                "resolved_at": now - timedelta(hours=12),  # 12h
                "closed_at": None,
                "updated_at": now - timedelta(hours=12),
            },
        ]

    def _cat_name(self, category_id: str) -> str:
        for cat in self.categories:
            if cat["category_id"] == category_id:
                return str(cat["category_name"])
        return category_id

    def _filter_perf_rows(self, sql: str, params: tuple[object, ...]) -> list[dict[str, object]]:
        norm = " ".join(sql.split())
        from_tail = norm.split(" FROM app.grievances g ", 1)[1]
        where_tail = from_tail.split(" WHERE ", 1)[1]
        for kw in (" GROUP BY ", " ORDER BY "):
            if kw in where_tail:
                where_tail = where_tail.split(kw, 1)[0]
        if where_tail.endswith(";"):
            where_tail = where_tail[:-1]

        # Skip leading now_utc param if main query
        p_idx = 1 if "g.sla_due_at < %s" in norm else 0
        # Walk scope predicates matching _build_scope_predicates
        scopes = [
            sa
            for sa in self.staff_assignments
            if sa["user_id"] == self.current_actor_id
            and sa["is_active"]
            and sa["role"] in ("officer", "supervisor")
        ]
        for sa in scopes:
            p_idx += 4 if sa["role"] == "officer" else 3

        rows = [
            g
            for g in self.grievances
            if self._visible_to_actor(g, self.current_actor_id) and g["status"] != "DRAFT"
        ]

        if "g.department_id = ANY(%s)" in where_tail:
            dept_ids = set(params[p_idx])  # type: ignore[arg-type]
            p_idx += 1
            rows = [g for g in rows if g["department_id"] in dept_ids]

        if "cm.category_id = %s" in where_tail:
            c1 = str(params[p_idx])
            c2 = str(params[p_idx + 1])
            p_idx += 2
            rows = [
                g
                for g in rows
                if g["category_id"] == c1
                or self._cat_name(str(g["category_id"])).lower() == c2.lower()
            ]

        if "AND g.jurisdiction_id = %s " in where_tail or where_tail.endswith(
            "AND g.jurisdiction_id = %s"
        ):
            j_id = params[p_idx]
            p_idx += 1
            rows = [g for g in rows if g["jurisdiction_id"] == j_id]

        if "g.created_at >= %s" in where_tail:
            dt_from = params[p_idx]
            p_idx += 1
            rows = [g for g in rows if g["created_at"] >= dt_from]  # type: ignore[operator]

        if "g.created_at <= %s" in where_tail:
            dt_to = params[p_idx]
            p_idx += 1
            rows = [g for g in rows if g["created_at"] <= dt_to]  # type: ignore[operator]

        return rows

    def _compute_durations(self, rows: list[dict[str, object]]) -> list[float]:
        durations: list[float] = []
        for g in rows:
            if (
                g["status"] in ("RESOLVED", "CLOSED")
                and g.get("resolved_at") is not None
                and g["resolved_at"] >= g["created_at"]  # type: ignore[operator]
            ):
                delta = g["resolved_at"] - g["created_at"]  # type: ignore[operator]
                durations.append(delta.total_seconds() / 3600.0)
        durations.sort()
        return durations

    def _percentile(self, sorted_vals: list[float], p: float) -> float | None:
        if not sorted_vals:
            return None
        if len(sorted_vals) == 1:
            return sorted_vals[0]
        idx = (len(sorted_vals) - 1) * p
        lo = int(idx)
        hi = min(lo + 1, len(sorted_vals) - 1)
        frac = idx - lo
        return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac

    @contextmanager
    def rls_context(self, user_id: uuid.UUID, settings=None):
        store = self
        store.current_actor_id = user_id
        with super().rls_context(user_id, settings) as base_conn:

            class _O15Conn:
                def execute(self, sql: str, params: tuple[object, ...] = ()):
                    res = store._execute_o15(sql, params)
                    if res is not None:
                        return res
                    return base_conn.execute(sql, params)

            yield _O15Conn()

    def _execute_o15(self, sql: str, params: tuple[object, ...] = ()):
        norm = " ".join(sql.split())

        if "AVG(EXTRACT(EPOCH FROM" in norm and "GROUP BY g.department_id" in norm:
            now_utc = params[0]
            rows = self._filter_perf_rows(sql, params)
            by_dept: dict[uuid.UUID, list[dict[str, object]]] = {}
            for g in rows:
                by_dept.setdefault(g["department_id"], []).append(g)  # type: ignore[arg-type]

            out = []
            for dept_id, d_rows in by_dept.items():
                dept_code, dept_name = self.departments[dept_id]
                active = [g for g in d_rows if g["status"] not in ("RESOLVED", "CLOSED")]
                durations = self._compute_durations(d_rows)
                out.append(
                    (
                        dept_id,
                        dept_code,
                        dept_name,
                        len(d_rows),
                        len(active),
                        sum(1 for g in active if g["assigned_officer_id"] is not None),
                        sum(1 for g in active if g["assigned_officer_id"] is None),
                        sum(1 for g in d_rows if g["status"] == "RESOLVED"),
                        sum(1 for g in d_rows if g["status"] == "CLOSED"),
                        sum(1 for g in d_rows if g["status"] in ("RESOLVED", "CLOSED")),
                        sum(
                            1
                            for g in d_rows
                            if g["status"] == "REOPENED" or g["id"] in self.reopened_ids
                        ),
                        sum(
                            1
                            for g in active
                            if g["sla_due_at"] is not None and g["sla_due_at"] < now_utc  # type: ignore[operator]
                        ),
                        sum(1 for g in active if g["priority"] == "CRITICAL"),
                        sum(1 for g in active if g["priority"] == "HIGH"),
                        sum(1 for g in active if g["priority"] == "MEDIUM"),
                        sum(1 for g in active if g["priority"] == "LOW"),
                        sum(
                            1
                            for g in active
                            if g["priority"] not in ("CRITICAL", "HIGH", "MEDIUM", "LOW")
                        ),
                        statistics.fmean(durations) if durations else None,
                        self._percentile(durations, 0.5),
                        self._percentile(durations, 0.9),
                        len(durations),
                        sum(
                            1
                            for g in d_rows
                            if g["status"] in ("RESOLVED", "CLOSED")
                            and g.get("resolved_at") is None
                        ),
                        sum(
                            1
                            for g in d_rows
                            if (
                                g.get("resolved_at") is not None
                                and g["resolved_at"] < g["created_at"]  # type: ignore[operator]
                            )
                            or (
                                g.get("closed_at") is not None and g["closed_at"] < g["created_at"]  # type: ignore[operator]
                            )
                        ),
                        sum(1 for g in d_rows if g["jurisdiction_id"] is None),
                    )
                )
            out.sort(key=lambda r: str(r[2]))
            return _FakePerfCursor(out)

        if "GROUP BY g.department_id, cm.category_id, cm.category_name" in norm:
            rows = self._filter_perf_rows(sql, params)
            counts: dict[tuple[uuid.UUID, str, str], int] = {}
            for g in rows:
                cid = str(g["category_id"])
                cname = self._cat_name(cid)
                key = (g["department_id"], cid, cname)  # type: ignore[arg-type]
                counts[key] = counts.get(key, 0) + 1
            out = [(k[0], k[1], k[2], v) for k, v in counts.items()]
            out.sort(key=lambda r: (-r[3], r[2]))
            return _FakePerfCursor(out)

        if "GROUP BY g.department_id, g.jurisdiction_id, j.name" in norm:
            rows = [
                g
                for g in self._filter_perf_rows(sql, params)
                if g["status"] not in ("RESOLVED", "CLOSED")
            ]
            counts_j: dict[tuple[uuid.UUID, str, str], int] = {}
            for g in rows:
                jid = g["jurisdiction_id"]
                j_key = str(jid) if jid is not None else "UNSPECIFIED"
                j_name = (
                    str(self.jurisdictions[jid][1])  # type: ignore[index]
                    if jid is not None
                    else "Unspecified Jurisdiction"
                )
                key = (g["department_id"], j_key, j_name)  # type: ignore[arg-type]
                counts_j[key] = counts_j.get(key, 0) + 1
            out = [(k[0], k[1], k[2], v) for k, v in counts_j.items()]
            out.sort(key=lambda r: (-r[3], r[2]))
            return _FakePerfCursor(out)

        if "AS overall_median_hours" in norm:
            rows = self._filter_perf_rows(sql, params)
            durations = self._compute_durations(rows)
            return _FakePerfCursor([(self._percentile(durations, 0.5),)])

        if "FROM app.historical_grievances hg" in norm:
            dept_ids = set(params[0])  # type: ignore[arg-type]
            h_rows = [h for h in self.historical_grievances if h["department_id"] in dept_ids]
            by_dept_h: dict[uuid.UUID, list[dict[str, object]]] = {}
            for h in h_rows:
                by_dept_h.setdefault(h["department_id"], []).append(h)  # type: ignore[arg-type]
            out_h = []
            for d_id, items in by_dept_h.items():
                dept_code, dept_name = self.departments[d_id]
                res_days = [
                    (h["resolution_date"] - h["submission_date"]).days  # type: ignore[operator]
                    for h in items
                    if h["status"] in ("Resolved", "Closed")
                    and h["resolution_date"] is not None
                    and h["resolution_date"] >= h["submission_date"]  # type: ignore[operator]
                ]
                out_h.append(
                    (
                        d_id,
                        dept_code,
                        dept_name,
                        len(items),
                        sum(1 for h in items if h["status"] in ("Resolved", "Closed")),
                        sum(1 for h in items if h["status"] in ("Submitted", "In Progress")),
                        statistics.fmean(res_days) if res_days else None,
                    )
                )
            return _FakePerfCursor(out_h)

        if "FROM app.jurisdictions ORDER BY" in norm:
            return _FakePerfCursor(
                [(jid, vals[0], vals[1], vals[2]) for jid, vals in self.jurisdictions.items()]
            )

        return None


class _FakePerfCursor:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self._rows = rows

    def fetchall(self) -> list[tuple[object, ...]]:
        return list(self._rows)

    def fetchone(self) -> tuple[object, ...] | None:
        return self._rows[0] if self._rows else None


def _build_test_client(store: _InMemoryO15Store, actor_id: uuid.UUID) -> TestClient:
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


def test_o15_authorization_and_cross_department_denial() -> None:
    store = _InMemoryO15Store()

    with patch.object(
        officer_performance_service, "open_rls_transaction", side_effect=store.rls_context
    ):
        # Citizen (no staff assignment) -> 403
        citizen_client = _build_test_client(store, store.citizen_id)
        r_citizen = citizen_client.get("/api/v1/officer/analytics/department-performance")
        assert r_citizen.status_code == 403

        # Ordinary officer in Water -> cannot access Roads or multi-department comparison
        officer_client = _build_test_client(store, store.officer_water_nanded)
        r_cross = officer_client.get(
            f"/api/v1/officer/analytics/department-performance?department_ids={store.dept_roads}"
        )
        assert r_cross.status_code == 403

        r_multi = officer_client.get(
            f"/api/v1/officer/analytics/department-performance"
            f"?department_ids={store.dept_water}&department_ids={store.dept_roads}"
        )
        assert r_multi.status_code == 403

        r_self = officer_client.get("/api/v1/officer/analytics/department-performance")
        assert r_self.status_code == 200
        body = r_self.json()
        assert body["can_compare_departments"] is False
        assert len(body["departments"]) == 1
        assert body["departments"][0]["department_id"] == str(store.dept_water)


def test_o15_supervisor_comparison_metrics_suppression_and_provenance() -> None:
    store = _InMemoryO15Store()

    with patch.object(
        officer_performance_service, "open_rls_transaction", side_effect=store.rls_context
    ):
        sup_client = _build_test_client(store, store.multi_dept_supervisor)

        # Invalid date range -> 400
        bad_dates = sup_client.get(
            "/api/v1/officer/analytics/department-performance?date_from=2026-12-10&date_to=2026-12-01"
        )
        assert bad_dates.status_code == 400

        res = sup_client.get("/api/v1/officer/analytics/department-performance")
        assert res.status_code == 200
        body = res.json()

        assert body["can_compare_departments"] is True
        assert body["department_attribution"] == "current_department_assignment"
        assert body["suppression_threshold"] == 5
        assert body["data_provenance"] == "LIVE_OPERATIONAL"

        # Unavailable SLA metrics pending O5
        assert len(body["unavailable_metrics"]) == 2
        assert all(
            m["status"] == "unavailable" and m["value"] is None for m in body["unavailable_metrics"]
        )

        # Synthetic historical data is strictly separate and never merged into live intake
        assert len(body["synthetic_historical"]) == 2
        assert all(h["data_provenance"] == "SYNTHETIC_DEMO" for h in body["synthetic_historical"])

        by_id = {d["department_id"]: d for d in body["departments"]}
        water = by_id[str(store.dept_water)]
        roads = by_id[str(store.dept_roads)]

        # Water has 9 non-draft grievances (W1..W9; W10 DRAFT excluded)
        assert water["total_intake"] == 9
        # Active backlog: W7 (SUBMITTED) + W8 (REOPENED) = 2
        assert water["active_backlog"] == 2
        assert water["unassigned_backlog"] == 1
        assert water["assigned_active_count"] == 1
        assert water["reopened_count"] == 1
        # RESOLVED vs CLOSED distinct: W1, W4, W6 = 3 RESOLVED; W2, W3, W5, W9 = 4 CLOSED
        assert water["resolved_only_count"] == 3
        assert water["closed_count"] == 4
        assert water["resolved_or_closed_count"] == 7
        assert water["resolution_rate_pct"] == round((7 / 9) * 100.0, 1)
        # Priority backlog reconciliation
        assert water["priority_backlog"]["total"] == water["active_backlog"]

        # Duration: W1..W5 have 10, 20, 30, 40, 50h -> avg=30.0, median=30.0, p90=46.0
        # W6 missing resolved_at, W9 invalid timestamp -> excluded & flagged
        assert water["avg_resolution_hours"] == 30.0
        assert water["median_resolution_hours"] == 30.0
        assert water["p90_resolution_hours"] == 46.0
        assert water["data_quality"]["missing_resolved_timestamp_count"] == 1
        assert water["data_quality"]["invalid_timestamp_count"] == 1
        assert water["data_quality"]["missing_jurisdiction_count"] == 1

        # Small-count suppression (threshold=5):
        # C003 has 5 cases -> NOT suppressed; C004 has 4 cases -> suppressed!
        cats = {c["key"]: c for c in water["category_distribution"]}
        assert cats["C003"]["count"] == 5 and cats["C003"]["suppressed"] is False
        assert cats["C004"]["count"] is None and cats["C004"]["suppressed"] is True

        # Roads: 2 intake (R1 active, R2 resolved 12h; P90 suppressed because sample < 5)
        assert roads["total_intake"] == 2
        assert roads["active_backlog"] == 1
        assert roads["resolved_or_closed_count"] == 1
        assert roads["median_resolution_hours"] == 12.0
        assert roads["p90_resolution_hours"] is None

        # Summary reconciliation
        summary = body["summary"]
        assert summary["total_intake"] == water["total_intake"] + roads["total_intake"]
        assert summary["active_backlog"] == water["active_backlog"] + roads["active_backlog"]
        assert summary["resolved_or_closed_count"] == (
            water["resolved_or_closed_count"] + roads["resolved_or_closed_count"]
        )

        # Department filter test
        filtered = sup_client.get(
            f"/api/v1/officer/analytics/department-performance?department_ids={store.dept_roads}"
        )
        assert filtered.status_code == 200
        f_body = filtered.json()
        assert len(f_body["departments"]) == 1
        assert f_body["departments"][0]["department_id"] == str(store.dept_roads)

        # Empty state when filtering to future date range
        empty_res = sup_client.get(
            "/api/v1/officer/analytics/department-performance?date_from=2099-01-01&date_to=2099-01-31"
        )
        assert empty_res.status_code == 200
        assert empty_res.json()["is_empty"] is True
        assert empty_res.json()["summary"]["total_intake"] == 0
