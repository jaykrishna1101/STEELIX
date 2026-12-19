"""Tests for LokSuno V7 Historical Trends & V8 Department Scorecards."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.services import officer_performance_service, officer_trends_scorecards_service
from tests.test_o15_department_performance import _InMemoryO15Store


class _FakeTrendCursor:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self._rows = rows

    def fetchall(self) -> list[tuple[object, ...]]:
        return list(self._rows)

    def fetchone(self) -> tuple[object, ...] | None:
        return self._rows[0] if self._rows else None


class _InMemoryV7V8Store(_InMemoryO15Store):
    """Extends O15 store with DATE_TRUNC trend bucket simulation."""

    def _bucket_date(self, ts: datetime, grain: str) -> date:
        d = ts.date()
        if grain == "month":
            return date(d.year, d.month, 1)
        if grain == "week":
            return d - timedelta(days=d.weekday())
        return d

    def _execute_v7(self, sql: str, params: tuple[object, ...], actor_id: uuid.UUID):
        norm = " ".join(sql.split())

        if "FROM app.historical_grievances hg" in norm and "DATE_TRUNC" in norm:
            grain = str(params[0])
            dept_ids = set(params[1])  # type: ignore[arg-type]
            rows = [h for h in self.historical_grievances if h["department_id"] in dept_ids]
            buckets: dict[date, list[dict[str, object]]] = {}
            for h in rows:
                sub_dt = datetime.combine(h["submission_date"], datetime.min.time(), tzinfo=UTC)  # type: ignore[arg-type]
                b = self._bucket_date(sub_dt, grain)
                buckets.setdefault(b, []).append(h)
            out = []
            for b in sorted(buckets.keys()):
                items = buckets[b]
                out.append(
                    (
                        b,
                        len(items),
                        sum(1 for x in items if x["status"] in ("Submitted", "In Progress")),
                        sum(1 for x in items if x["status"] == "Resolved"),
                        sum(1 for x in items if x["status"] == "Closed"),
                        sum(1 for x in items if x["status"] in ("Resolved", "Closed")),
                        0,
                    )
                )
            return _FakeTrendCursor(out)

        if "FROM app.historical_grievances hg" in norm and "GROUP BY cm.category_id" in norm:
            dept_ids = set(params[0])  # type: ignore[arg-type]
            rows = [h for h in self.historical_grievances if h["department_id"] in dept_ids]
            counts: dict[tuple[str, str], int] = {}
            for h in rows:
                cid = str(h["category_id"])
                counts[(cid, self._cat_name(cid))] = counts.get((cid, self._cat_name(cid)), 0) + 1
            return _FakeTrendCursor([(k[0], k[1], v) for k, v in counts.items()])

        if "DATE_TRUNC(%s, g.created_at" in norm and "GROUP BY bucket_date" in norm:
            grain = str(params[0])
            rows = self._filter_perf_rows(sql, params[1:])
            buckets_l: dict[date, list[dict[str, object]]] = {}
            for g in rows:
                b = self._bucket_date(g["created_at"], grain)  # type: ignore[arg-type]
                buckets_l.setdefault(b, []).append(g)
            out_l = []
            for b in sorted(buckets_l.keys()):
                items = buckets_l[b]
                out_l.append(
                    (
                        b,
                        len(items),
                        sum(1 for g in items if g["status"] not in ("RESOLVED", "CLOSED")),
                        sum(1 for g in items if g["status"] == "RESOLVED"),
                        sum(1 for g in items if g["status"] == "CLOSED"),
                        sum(1 for g in items if g["status"] in ("RESOLVED", "CLOSED")),
                        sum(
                            1
                            for g in items
                            if g["status"] == "REOPENED" or g["id"] in self.reopened_ids
                        ),
                    )
                )
            return _FakeTrendCursor(out_l)

        if "DATE_TRUNC(%s, g.created_at" in norm and "GROUP BY g.department_id" in norm:
            grain = str(params[0])
            rows = self._filter_perf_rows(sql, params[1:])
            dept_buckets: dict[tuple[uuid.UUID, str, date], list[dict[str, object]]] = {}
            for g in rows:
                did: uuid.UUID = g["department_id"]  # type: ignore[assignment]
                dname = str(self.departments[did][1])
                b = self._bucket_date(g["created_at"], grain)  # type: ignore[arg-type]
                dept_buckets.setdefault((did, dname, b), []).append(g)
            out_d = []
            for (did, dname, b), items in sorted(
                dept_buckets.items(), key=lambda x: (x[0][1], x[0][2])
            ):
                out_d.append(
                    (
                        did,
                        dname,
                        b,
                        len(items),
                        sum(1 for g in items if g["status"] not in ("RESOLVED", "CLOSED")),
                        sum(1 for g in items if g["status"] == "RESOLVED"),
                        sum(1 for g in items if g["status"] == "CLOSED"),
                        sum(1 for g in items if g["status"] in ("RESOLVED", "CLOSED")),
                        sum(
                            1
                            for g in items
                            if g["status"] == "REOPENED" or g["id"] in self.reopened_ids
                        ),
                    )
                )
            return _FakeTrendCursor(out_d)

        if "GROUP BY cm.category_id, cm.category_name" in norm:
            rows = self._filter_perf_rows(sql, params)
            counts_c: dict[tuple[str, str], int] = {}
            for g in rows:
                cid = str(g["category_id"])
                cname = self._cat_name(cid)
                counts_c[(cid, cname)] = counts_c.get((cid, cname), 0) + 1
            return _FakeTrendCursor([(k[0], k[1], v) for k, v in counts_c.items()])

        return None

    @contextmanager
    def rls_context(self, user_id: uuid.UUID, settings=None):
        store = self
        store.current_actor_id = user_id
        with super().rls_context(user_id, settings) as base_conn:

            class _V7V8Conn:
                def execute(self, sql: str, params: tuple[object, ...] = ()):
                    res = store._execute_v7(sql, params, user_id)
                    if res is not None:
                        return res
                    return base_conn.execute(sql, params)

            yield _V7V8Conn()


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


def test_v7_trends_grains_auth_and_synthetic_separation() -> None:
    store = _InMemoryV7V8Store()

    with patch.object(
        officer_trends_scorecards_service, "open_rls_transaction", side_effect=store.rls_context
    ):
        cit = _build_client(store.citizen_id)
        assert cit.get("/api/v1/officer/analytics/trends").status_code == 403

        off = _build_client(store.officer_water_nanded)
        assert (
            off.get(
                f"/api/v1/officer/analytics/trends?department_id={store.dept_roads}"
            ).status_code
            == 403
        )
        assert (
            off.get(
                "/api/v1/officer/analytics/trends?date_from=2026-12-10&date_to=2026-12-01"
            ).status_code
            == 400
        )

        # Supervisor multi-department trends across day / week / month
        sup = _build_client(store.multi_dept_supervisor)
        for grain in ("day", "week", "month"):
            res = sup.get(f"/api/v1/officer/analytics/trends?grain={grain}")
            assert res.status_code == 200
            body = res.json()
            assert body["grain"] == grain
            assert body["data_source"] == "LIVE_OPERATIONAL"
            assert body["can_compare_departments"] is True
            assert len(body["department_series"]) == 2
            assert (
                sum(b["intake_count"] for b in body["series"]) == 11
            )  # 9 Water + 2 Roads (no DRAFT)
            assert sum(b["reopened_count"] for b in body["series"]) == 1

        # Category breakdown k=5 suppression (C004 has 4 -> suppressed)
        cats = {c["category_id"]: c for c in res.json()["category_breakdown"]}
        assert cats["C003"]["suppressed"] is False
        assert cats["C004"]["suppressed"] is True
        assert cats["C004"]["intake_count"] is None

        # Synthetic source kept strictly separate
        syn = sup.get("/api/v1/officer/analytics/trends?data_source=SYNTHETIC_DEMO&grain=month")
        assert syn.status_code == 200
        assert syn.json()["data_source"] == "SYNTHETIC_DEMO"
        assert sum(b["intake_count"] for b in syn.json()["series"]) == 2


def test_v8_department_scorecards_reusing_o15() -> None:
    store = _InMemoryV7V8Store()

    with patch.object(
        officer_performance_service, "open_rls_transaction", side_effect=store.rls_context
    ):
        sup = _build_client(store.multi_dept_supervisor)
        res = sup.get("/api/v1/officer/analytics/scorecards")
        assert res.status_code == 200
        body = res.json()
        assert body["can_compare_departments"] is True
        assert len(body["scorecards"]) == 2

        water_sc = next(
            s for s in body["scorecards"] if s["department_id"] == str(store.dept_water)
        )
        by_m = {m["metric_id"]: m for m in water_sc["metrics"]}
        assert by_m["total_intake"]["value"] == 9
        assert by_m["active_backlog"]["value"] == 2
        assert by_m["resolved_or_closed_count"]["value"] == 7
        assert by_m["median_resolution_hours"]["value"] == 30.0
        assert by_m["sla_compliance_rate_pct"]["availability"] == "unavailable"
        assert by_m["sla_compliance_rate_pct"]["value"] is None
