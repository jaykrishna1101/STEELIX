"""Tests for LokSuno V6 Interactive Pivot Reports & V9 Analytics Drill-down."""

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
from app.services import officer_pivot_service
from tests.test_o7_officer_queue import _InMemoryO7Store


class _FakePivotCursor:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self._rows = rows

    def fetchall(self) -> list[tuple[object, ...]]:
        return list(self._rows)

    def fetchone(self) -> tuple[object, ...] | None:
        return self._rows[0] if self._rows else None


class _InMemoryV6V9Store(_InMemoryO7Store):
    """RLS-scoped store supporting V6 pivot & V9 drill-down SQL queries."""

    def __init__(self) -> None:
        super().__init__()
        now = datetime.now(UTC)
        self.historical_grievances = [
            {
                "grievance_id": f"HIST-{i}",
                "department_id": self.dept_water,
                "category_id": "C003",
                "jurisdiction_id": self.jur_nanded,
                "priority": "HIGH",
                "status": "Closed",
                "submission_date": date(2025, 1, 10),
            }
            for i in range(6)
        ]

        # 6 HIGH Water C003 cases (above k=5 suppression!) + 2 MEDIUM Water C004 cases (suppressed!)
        # + 1 DRAFT (excluded) + 1 sensitive Kinwat case + 1 Roads case
        self.grievances = []
        for i in range(6):
            is_res = i < 3
            self.grievances.append(
                {
                    "id": uuid.UUID(f"00000000-0000-4000-8000-00000000e50{i}"),
                    "tracking_ref": f"LS-PIV-H{i}",
                    "title": f"Water high case {i}",
                    "public_summary": "Summary",
                    "category_id": "C003",
                    "department_id": self.dept_water,
                    "jurisdiction_id": self.jur_nanded,
                    "status": "RESOLVED" if is_res else "IN_PROGRESS",
                    "priority": "HIGH",
                    "assigned_officer_id": self.officer_water_nanded if i % 2 == 0 else None,
                    "sla_due_at": now + timedelta(days=2),
                    "is_sensitive": False,
                    "citizen_user_id": self.citizen_id,
                    "created_at": now - timedelta(hours=24 * (i + 1)),
                    "resolved_at": (now - timedelta(hours=12 * (i + 1))) if is_res else None,
                    "updated_at": now,
                }
            )
        for i in range(2):
            self.grievances.append(
                {
                    "id": uuid.UUID(f"00000000-0000-4000-8000-00000000e60{i}"),
                    "tracking_ref": f"LS-PIV-M{i}",
                    "title": f"Water medium case {i}",
                    "public_summary": "Summary",
                    "category_id": "C003",
                    "department_id": self.dept_water,
                    "jurisdiction_id": self.jur_nanded,
                    "status": "SUBMITTED",
                    "priority": "MEDIUM",
                    "assigned_officer_id": None,
                    "sla_due_at": None,
                    "is_sensitive": False,
                    "citizen_user_id": self.citizen_id,
                    "created_at": now - timedelta(hours=10),
                    "resolved_at": None,
                    "updated_at": now,
                }
            )
        # Sensitive case assigned to Kinwat officer (hidden from Nanded officer & supervisor)
        self.grievances.append(
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000e701"),
                "tracking_ref": "LS-PIV-SENS",
                "title": "Sensitive Kinwat case",
                "public_summary": "Summary",
                "category_id": "C004",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "status": "ASSIGNED",
                "priority": "HIGH",
                "assigned_officer_id": self.officer_water_kinwat,
                "sla_due_at": None,
                "is_sensitive": True,
                "citizen_user_id": self.citizen_id,
                "created_at": now - timedelta(hours=5),
                "resolved_at": None,
                "updated_at": now,
            }
        )
        # DRAFT excluded
        self.grievances.append(
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000e801"),
                "tracking_ref": "LS-PIV-DRAFT",
                "title": "Draft",
                "public_summary": "Summary",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "status": "DRAFT",
                "priority": "HIGH",
                "assigned_officer_id": None,
                "sla_due_at": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "created_at": now,
                "resolved_at": None,
                "updated_at": now,
            }
        )

    def _cat_name(self, cid: str) -> str:
        for c in self.categories:
            if c["category_id"] == cid:
                return str(c["category_name"])
        return cid

    @contextmanager
    def rls_context(self, user_id: uuid.UUID, settings=None):
        store = self
        store.current_actor_id = user_id
        with super().rls_context(user_id, settings) as base_conn:

            class _V6V9Conn:
                def execute(self, sql: str, params: tuple[object, ...] = ()):
                    res = store._execute_v6v9(sql, params, user_id)
                    if res is not None:
                        return res
                    return base_conn.execute(sql, params)

            yield _V6V9Conn()

    def _dim_val(self, g: dict[str, object], dim_expr: str) -> tuple[str, str]:
        if "department_id" in dim_expr:
            did = g["department_id"]
            return str(did), str(self.departments[did][1])  # type: ignore[index]
        if "category_id" in dim_expr:
            cid = str(g["category_id"])
            return cid, self._cat_name(cid)
        if "jurisdiction_id" in dim_expr:
            jid = g["jurisdiction_id"]
            if jid is None:
                return "UNSPECIFIED", "Unspecified Jurisdiction"
            return str(jid), str(self.jurisdictions[jid][1])  # type: ignore[index]
        if "priority" in dim_expr:
            p = str(g.get("priority") or "UNSPECIFIED")
            return p, p
        if "status" in dim_expr:
            st = str(g["status"])
            return st, st
        return "ALL", "All"

    def _filter_live(
        self, where_tail: str, params: tuple[object, ...], actor_id: uuid.UUID
    ) -> list[dict[str, object]]:
        scopes = [
            sa
            for sa in self.staff_assignments
            if sa["user_id"] == actor_id
            and sa["is_active"]
            and sa["role"] in ("officer", "supervisor")
        ]
        p_idx = 0
        for sa in scopes:
            p_idx += 4 if sa["role"] == "officer" else 3

        rows = [
            g
            for g in self.grievances
            if self._visible_to_actor(g, actor_id) and g["status"] != "DRAFT"
        ]

        if "AND g.department_id = %s" in where_tail:
            # Could appear once (filter) or twice (filter + drilldown)
            count_d = where_tail.count("AND g.department_id = %s")
            for _ in range(count_d):
                did = params[p_idx]
                p_idx += 1
                rows = [g for g in rows if g["department_id"] == did]

        if "AND g.jurisdiction_id = %s " in where_tail or where_tail.endswith(
            "AND g.jurisdiction_id = %s"
        ):
            jid = params[p_idx]
            p_idx += 1
            rows = [g for g in rows if g["jurisdiction_id"] == jid]

        if "cm.category_id = %s OR" in where_tail:
            c1, c2 = str(params[p_idx]), str(params[p_idx + 1])
            p_idx += 2
            rows = [
                g
                for g in rows
                if g["category_id"] == c1
                or self._cat_name(str(g["category_id"])).lower() == c2.lower()
            ]

        if "AND g.priority = %s" in where_tail:
            for _ in range(where_tail.count("AND g.priority = %s")):
                pr = params[p_idx]
                p_idx += 1
                rows = [g for g in rows if g["priority"] == pr]

        if "AND g.status = %s" in where_tail:
            for _ in range(where_tail.count("AND g.status = %s")):
                st = params[p_idx]
                p_idx += 1
                rows = [g for g in rows if g["status"] == st]

        if "AND cm.category_id = %s" in where_tail:
            cid = params[p_idx]
            p_idx += 1
            rows = [g for g in rows if g["category_id"] == cid]

        if "AND g.status NOT IN ('RESOLVED', 'CLOSED')" in where_tail:
            rows = [g for g in rows if g["status"] not in ("RESOLVED", "CLOSED")]
        if "AND g.assigned_officer_id IS NULL" in where_tail:
            rows = [g for g in rows if g["assigned_officer_id"] is None]
        if "AND g.status IN ('RESOLVED', 'CLOSED')" in where_tail:
            rows = [g for g in rows if g["status"] in ("RESOLVED", "CLOSED")]

        return rows

    def _execute_v6v9(
        self, sql: str, params: tuple[object, ...], actor_id: uuid.UUID
    ) -> _FakePivotCursor | None:
        norm = " ".join(sql.split())

        if "FROM app.jurisdictions ORDER BY" in norm:
            return _FakePivotCursor(
                [(jid, vals[0], vals[1], vals[2]) for jid, vals in self.jurisdictions.items()]
            )

        if "FROM app.historical_grievances hg" in norm:
            dept_ids = set(params[0])  # type: ignore[arg-type]
            h_rows = [h for h in self.historical_grievances if h["department_id"] in dept_ids]
            groups: dict[tuple[str, str, str, str], int] = {}
            select_part = norm.split("SELECT ", 1)[1] if norm.startswith("SELECT ") else norm
            exprs = [e.strip() for e in select_part.split(" FROM ")[0].split(",")]
            for h in h_rows:
                rk, rl = self._dim_val(h, exprs[0])
                ck, cl = self._dim_val(h, exprs[2])
                groups[(rk, rl, ck, cl)] = groups.get((rk, rl, ck, cl), 0) + 1
            return _FakePivotCursor([(k[0], k[1], k[2], k[3], v, v) for k, v in groups.items()])

        if "AS r_key," in norm and "FROM app.grievances g" in norm:
            from_tail = norm.split(" FROM app.grievances g ", 1)[1]
            where_tail = from_tail.split(" WHERE ", 1)[1].split(" GROUP BY ", 1)[0]
            rows = self._filter_live(where_tail, params, actor_id)
            select_head = norm.split(" FROM app.grievances g ", 1)[0]
            r_expr = select_head.split(" AS r_key")[0]
            c_expr = select_head.split(" AS r_lbl, ")[1].split(" AS c_key")[0]

            grouped: dict[tuple[str, str, str, str], list[dict[str, object]]] = {}
            for g in rows:
                rk, rl = self._dim_val(g, r_expr)
                ck, cl = self._dim_val(g, c_expr)
                grouped.setdefault((rk, rl, ck, cl), []).append(g)

            out = []
            for (rk, rl, ck, cl), items in grouped.items():
                if "g.status NOT IN ('RESOLVED', 'CLOSED')" in select_head:
                    cnt = sum(1 for x in items if x["status"] not in ("RESOLVED", "CLOSED"))
                    val: object = cnt
                elif "NULLIF(COUNT(*), 0)" in select_head:
                    cnt = len(items)
                    res_c = sum(1 for x in items if x["status"] in ("RESOLVED", "CLOSED"))
                    val = round((res_c / cnt) * 100.0, 1) if cnt else None
                elif "EXTRACT(EPOCH FROM" in select_head:
                    durs = [
                        (x["resolved_at"] - x["created_at"]).total_seconds() / 3600.0  # type: ignore[operator]
                        for x in items
                        if x["status"] in ("RESOLVED", "CLOSED")
                        and x.get("resolved_at") is not None
                    ]
                    cnt = len(durs)
                    val = statistics.fmean(durs) if durs else None
                else:
                    cnt = len(items)
                    val = cnt
                out.append((rk, rl, ck, cl, val, cnt))
            out.sort(key=lambda x: (str(x[1]), str(x[3])))
            return _FakePivotCursor(out)

        if "SELECT COUNT(*) FROM app.grievances g" in norm:
            where_tail = (
                norm.split(" FROM app.grievances g ", 1)[1].split(" WHERE ", 1)[1].rstrip(";")
            )
            rows = self._filter_live(where_tail, params, actor_id)
            return _FakePivotCursor([(len(rows),)])

        if "(g.assigned_officer_id IS NOT NULL) AS is_assigned" in norm:
            where_tail = (
                norm.split(" FROM app.grievances g ", 1)[1]
                .split(" WHERE ", 1)[1]
                .split(" ORDER BY ")[0]
            )
            rows = self._filter_live(where_tail, params, actor_id)
            limit_v, offset_v = int(params[-2]), int(params[-1])  # type: ignore[arg-type]
            out = [
                (
                    g["id"],
                    g["tracking_ref"],
                    g["title"],
                    self._cat_name(str(g["category_id"])),
                    self.departments[g["department_id"]][1],  # type: ignore[index]
                    self.jurisdictions[g["jurisdiction_id"]][1] if g["jurisdiction_id"] else None,  # type: ignore[index]
                    g["priority"],
                    g["status"],
                    g["assigned_officer_id"] is not None,
                    g["sla_due_at"],
                    g["created_at"],
                )
                for g in rows[offset_v : offset_v + limit_v]
            ]
            return _FakePivotCursor(out)

        return None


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
        email="staff@loksuno.in",
    )
    return TestClient(app)


def test_v6_v9_pivot_validation_suppression_sla_and_drilldown() -> None:
    store = _InMemoryV6V9Store()

    with patch.object(officer_pivot_service, "open_rls_transaction", side_effect=store.rls_context):
        cit = _build_client(store.citizen_id)
        assert cit.get("/api/v1/officer/analytics/pivot").status_code == 403

        off = _build_client(store.officer_water_nanded)

        # Cross-department denied -> 403
        assert (
            off.get(f"/api/v1/officer/analytics/pivot?department_id={store.dept_roads}").status_code
            == 403
        )

        # Invalid same row & col dimension -> 400
        assert (
            off.get(
                "/api/v1/officer/analytics/pivot?row_dimension=department&col_dimension=department"
            ).status_code
            == 400
        )

        # Semantically invalid measure+aggregation -> 400
        assert (
            off.get(
                "/api/v1/officer/analytics/pivot?measure=total_intake&aggregation=avg"
            ).status_code
            == 400
        )

        # Unapproved dimension -> 422
        assert (
            off.get("/api/v1/officer/analytics/pivot?row_dimension=citizen_user_id").status_code
            == 422
        )

        # Pending O5 SLA measure -> unavailable without fake values
        sla_res = off.get(
            "/api/v1/officer/analytics/pivot?measure=sla_compliance_rate_pct&aggregation=rate"
        )
        assert sla_res.status_code == 200
        assert sla_res.json()["measure_available"] is False

        # Valid pivot: department x priority, total_intake count
        piv = off.get(
            "/api/v1/officer/analytics/pivot?row_dimension=department&col_dimension=priority&measure=total_intake&aggregation=count"
        )
        assert piv.status_code == 200
        p_body = piv.json()
        assert len(p_body["rows"]) == 1
        cells = {c["col_key"]: c for c in p_body["rows"][0]["cells"]}

        # HIGH has 6 visible cases -> NOT suppressed & drillable
        assert cells["HIGH"]["value"] == 6
        assert cells["HIGH"]["suppressed"] is False
        assert cells["HIGH"]["drillable"] is True

        # MEDIUM has 2 visible cases -> SUPPRESSED (k=5) & NOT drillable
        assert cells["MEDIUM"]["value"] is None
        assert cells["MEDIUM"]["suppressed"] is True
        assert cells["MEDIUM"]["drillable"] is False

        # V9 drilldown on suppressed MEDIUM cell -> 403
        dd_sup = off.get(
            f"/api/v1/officer/analytics/pivot/drilldown?row_dimension=department&row_key={store.dept_water}&col_dimension=priority&col_key=MEDIUM&measure=total_intake"
        )
        assert dd_sup.status_code == 403

        # V9 drilldown on non-suppressed HIGH cell -> paginated non-PII records (no SENS or DRAFT)
        dd_ok = off.get(
            f"/api/v1/officer/analytics/pivot/drilldown?row_dimension=department&row_key={store.dept_water}&col_dimension=priority&col_key=HIGH&measure=total_intake&limit=4&offset=0"
        )
        assert dd_ok.status_code == 200
        d_body = dd_ok.json()
        assert d_body["total"] == 6
        assert d_body["has_more"] is True
        assert len(d_body["items"]) == 4
        assert all("LS-PIV-H" in item["tracking_ref"] for item in d_body["items"])
        assert "citizen_user_id" not in d_body["items"][0]

        # Synthetic data source is separate & drilldown rejected (400)
        syn = off.get("/api/v1/officer/analytics/pivot?data_source=SYNTHETIC_DEMO")
        assert syn.status_code == 200
        assert syn.json()["data_source"] == "SYNTHETIC_DEMO"
        assert (
            off.get(
                f"/api/v1/officer/analytics/pivot/drilldown?row_dimension=department&row_key={store.dept_water}&data_source=SYNTHETIC_DEMO"
            ).status_code
            == 400
        )
