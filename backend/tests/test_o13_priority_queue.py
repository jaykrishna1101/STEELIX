"""Tests for LokSuno O13 priority queue sorting, counts, edge cases, and security."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.services import officer_queue_service
from tests.test_o7_officer_queue import _InMemoryO7Store


class _InMemoryO13Store(_InMemoryO7Store):
    """Extended O7 store adding multi-tier priorities, SLA ties, and missing priority/SLA."""

    def __init__(self) -> None:
        super().__init__()
        t0 = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
        self.grievances = [
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000a101"),
                "tracking_ref": "LS-2026-P-LOW",
                "title": "Minor tap drip in Cidco",
                "public_summary": "Low priority tap drip.",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Cidco",
                "status": "SUBMITTED",
                "priority": "LOW",
                "sla_due_at": t0 + timedelta(days=1),
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "created_at": t0 + timedelta(days=1),
                "updated_at": t0 + timedelta(days=1),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000a102"),
                "tracking_ref": "LS-2026-P-HIGH-2",
                "title": "High priority newer valve issue",
                "public_summary": "High priority newer case with earlier SLA.",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 2",
                "status": "ASSIGNED",
                "priority": "HIGH",
                "sla_due_at": t0 + timedelta(days=2),
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "created_at": t0 + timedelta(days=5),
                "updated_at": t0 + timedelta(days=8),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000a103"),
                "tracking_ref": "LS-2026-P-HIGH-1",
                "title": "High priority older valve issue",
                "public_summary": "High priority older case without SLA deadline.",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Ward 1",
                "status": "SUBMITTED",
                "priority": "HIGH",
                "sla_due_at": None,
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "created_at": t0 + timedelta(days=2),
                "updated_at": t0 + timedelta(days=2),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000a104"),
                "tracking_ref": "LS-2026-P-CRIT",
                "title": "Critical contamination alert",
                "public_summary": "Critical emergency borewell failure.",
                "category_id": "C004",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Center",
                "status": "IN_PROGRESS",
                "priority": "CRITICAL",
                "sla_due_at": t0 + timedelta(days=4),
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "created_at": t0 + timedelta(days=6),
                "updated_at": t0 + timedelta(days=7),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000a105"),
                "tracking_ref": "LS-2026-P-NONE",
                "title": "Legacy record without priority",
                "public_summary": "Missing priority edge fixture.",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Old Town",
                "status": "SUBMITTED",
                "priority": None,
                "sla_due_at": None,
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "created_at": t0 + timedelta(days=3),
                "updated_at": t0 + timedelta(days=3),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000a106"),
                "tracking_ref": "LS-2026-P-SENS-CRIT",
                "title": "Sensitive critical complaint for other officer",
                "public_summary": "Sensitive report excluded from Nanded queue.",
                "category_id": "C004",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Restricted",
                "status": "IN_PROGRESS",
                "priority": "CRITICAL",
                "sla_due_at": t0 + timedelta(hours=12),
                "assigned_officer_id": self.officer_water_kinwat,
                "is_sensitive": True,
                "citizen_user_id": self.citizen_id,
                "created_at": t0,
                "updated_at": t0,
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-00000000a107"),
                "tracking_ref": "LS-2026-P-ROADS-CRIT",
                "title": "Cross-dept critical highway collapse",
                "public_summary": "Roads dept only.",
                "category_id": "C001",
                "department_id": self.dept_roads,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "NH-61",
                "status": "SUBMITTED",
                "priority": "CRITICAL",
                "sla_due_at": t0,
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "created_at": t0,
                "updated_at": t0,
            },
        ]

    @staticmethod
    def _priority_rank(val: object) -> int:
        order = {"CRITICAL": 1, "HIGH": 2, "MEDIUM": 3, "LOW": 4}
        return order.get(str(val), 5)

    def rls_context(self, user_id: uuid.UUID, settings: Settings | None = None):
        parent_ctx = super().rls_context(user_id, settings)
        store = self

        @contextmanager
        def _txn():
            with parent_ctx as parent_conn:

                class _PriorityConn:
                    def execute(self, sql: str, params: tuple[object, ...] = ()):
                        norm = " ".join(sql.split())
                        if (
                            "CASE g.priority WHEN 'CRITICAL'" in norm
                            and "FROM app.grievances g JOIN app.category_master cm" in norm
                        ):
                            matched, p_idx = parent_conn._filter_grievances(norm, params)
                            limit_val = int(params[p_idx])  # type: ignore[arg-type]
                            offset_val = int(params[p_idx + 1])  # type: ignore[arg-type]

                            if "g.sla_due_at ASC NULLS LAST" in norm:
                                far_future = datetime(9999, 12, 31, tzinfo=UTC)
                                matched.sort(
                                    key=lambda g: (
                                        store._priority_rank(g["priority"]),
                                        g["sla_due_at"] or far_future,
                                        g["created_at"],
                                        str(g["id"]),
                                    )
                                )
                            elif "g.updated_at DESC" in norm:
                                matched.sort(
                                    key=lambda g: (
                                        store._priority_rank(g["priority"]),
                                        -g["updated_at"].timestamp(),  # type: ignore[union-attr]
                                        str(g["id"]),
                                    )
                                )
                            elif "g.created_at DESC" in norm:
                                matched.sort(
                                    key=lambda g: (
                                        store._priority_rank(g["priority"]),
                                        -g["created_at"].timestamp(),  # type: ignore[union-attr]
                                        str(g["id"]),
                                    )
                                )
                            else:
                                matched.sort(
                                    key=lambda g: (
                                        store._priority_rank(g["priority"]),
                                        g["created_at"],
                                        str(g["id"]),
                                    )
                                )

                            sliced = matched[offset_val : offset_val + limit_val]

                            class _Res:
                                def fetchone(self):
                                    return None

                                def fetchall(self):
                                    return [
                                        (
                                            g["id"],
                                            g["tracking_ref"],
                                            g["title"],
                                            g["public_summary"],
                                            g["category_id"],
                                            parent_conn._cat(g["category_id"])["category_name"],
                                            parent_conn._cat(g["category_id"])["subcategory"],
                                            g["department_id"],
                                            store.departments[g["department_id"]][1],
                                            g["jurisdiction_id"],
                                            g["broad_taluka"],
                                            g["broad_locality"],
                                            g["status"],
                                            g["priority"],
                                            g["sla_due_at"],
                                            g["assigned_officer_id"],
                                            g["is_sensitive"],
                                            g["created_at"],
                                            g["updated_at"],
                                        )
                                        for g in sliced
                                    ]

                            return _Res()
                        return parent_conn.execute(sql, params)

                yield _PriorityConn()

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


def test_o13_priority_sorting_counts_and_security_isolation() -> None:
    """Verify deterministic CRITICAL->HIGH->LOW->None sort, summary counts, and isolation."""
    store = _InMemoryO13Store()
    actor_holder = {
        "current": AuthenticatedCitizen(
            user_id=store.officer_water_nanded, email="water.nanded@example.gov.in"
        )
    }
    client = _make_client_for(actor_holder)

    with patch.object(officer_queue_service, "open_rls_transaction", side_effect=store.rls_context):
        # 1. Default priority_oldest ordering: CRIT -> HIGH-1 (older) -> HIGH-2 -> LOW -> NONE
        res = client.get("/api/v1/officer/grievances?sort=priority_oldest").json()
        assert [i["tracking_ref"] for i in res["items"]] == [
            "LS-2026-P-CRIT",
            "LS-2026-P-HIGH-1",
            "LS-2026-P-HIGH-2",
            "LS-2026-P-LOW",
            "LS-2026-P-NONE",
        ]
        # Verify priority summary counts reflect ONLY visible cases (excludes hidden)
        assert res["priority_counts"] == {
            "critical": 1,
            "high": 2,
            "medium": 0,
            "low": 1,
            "unspecified": 1,
            "total": 5,
        }
        assert res["items"][-1]["priority"] is None
        assert res["items"][1]["sla_due_at"] is None

        # 2. Secondary sort: earliest verified SLA within priority tier (NULL SLA sorts last)
        res_sla = client.get("/api/v1/officer/grievances?sort=priority_sla_due").json()
        assert [i["tracking_ref"] for i in res_sla["items"]] == [
            "LS-2026-P-CRIT",
            "LS-2026-P-HIGH-2",
            "LS-2026-P-HIGH-1",
            "LS-2026-P-LOW",
            "LS-2026-P-NONE",
        ]

        # 3. Priority newest & recently updated sorts
        res_newest = client.get("/api/v1/officer/grievances?sort=priority_newest").json()
        assert [i["tracking_ref"] for i in res_newest["items"]][:3] == [
            "LS-2026-P-CRIT",
            "LS-2026-P-HIGH-2",
            "LS-2026-P-HIGH-1",
        ]
        res_recent = client.get("/api/v1/officer/grievances?sort=priority_recently_updated").json()
        assert [i["tracking_ref"] for i in res_recent["items"]][:3] == [
            "LS-2026-P-CRIT",
            "LS-2026-P-HIGH-2",
            "LS-2026-P-HIGH-1",
        ]

        # 4. Priority + combined filters sync counts and items cleanly
        res_high = client.get(
            "/api/v1/officer/grievances?priority=HIGH&assigned_scope=unassigned&sort=priority_oldest"
        ).json()
        assert [i["tracking_ref"] for i in res_high["items"]] == ["LS-2026-P-HIGH-1"]
        assert res_high["priority_counts"] == {
            "critical": 0,
            "high": 1,
            "medium": 0,
            "low": 0,
            "unspecified": 0,
            "total": 1,
        }

        # 5. Pagination stability: zero duplicate or skipped items across slices
        p1 = client.get("/api/v1/officer/grievances?sort=priority_oldest&limit=2&offset=0").json()
        p2 = client.get("/api/v1/officer/grievances?sort=priority_oldest&limit=2&offset=2").json()
        p3 = client.get("/api/v1/officer/grievances?sort=priority_oldest&limit=2&offset=4").json()
        combined_refs = [
            *(i["tracking_ref"] for i in p1["items"]),
            *(i["tracking_ref"] for i in p2["items"]),
            *(i["tracking_ref"] for i in p3["items"]),
        ]
        assert combined_refs == [
            "LS-2026-P-CRIT",
            "LS-2026-P-HIGH-1",
            "LS-2026-P-HIGH-2",
            "LS-2026-P-LOW",
            "LS-2026-P-NONE",
        ]
        assert len(set(combined_refs)) == 5

        # 6. Cross-department denied (403) & empty priority tier yields zero counts
        assert (
            client.get(
                f"/api/v1/officer/grievances?department_id={store.dept_roads}&sort=priority_oldest"
            ).status_code
            == 403
        )
        empty_res = client.get(
            "/api/v1/officer/grievances?priority=MEDIUM&sort=priority_oldest"
        ).json()
        assert empty_res["total_count"] == 0
        assert empty_res["priority_counts"]["total"] == 0
