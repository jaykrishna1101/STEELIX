"""Security, scoping, filter, sort, and pagination tests for LokSuno O7 queue."""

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


class _InMemoryO7Store:
    """In-memory RLS-scoped dataset mirroring app.grievances and app.staff_assignments."""

    def __init__(self) -> None:
        self.dept_water = uuid.UUID("00000000-0000-4000-8000-00000000d001")
        self.dept_roads = uuid.UUID("00000000-0000-4000-8000-00000000d002")

        self.jur_nanded = uuid.UUID("00000000-0000-4000-8000-00000000a001")
        self.jur_kinwat = uuid.UUID("00000000-0000-4000-8000-00000000a002")

        self.citizen_id = uuid.UUID("00000000-0000-4000-8000-000000000101")
        self.officer_water_nanded = uuid.UUID("00000000-0000-4000-8000-000000000201")
        self.officer_water_kinwat = uuid.UUID("00000000-0000-4000-8000-000000000202")
        self.supervisor_water = uuid.UUID("00000000-0000-4000-8000-000000000301")
        self.inactive_officer = uuid.UUID("00000000-0000-4000-8000-000000000401")

        self.departments = {
            self.dept_water: ("D002", "Water Supply Department"),
            self.dept_roads: ("D001", "Public Works Department"),
        }
        self.jurisdictions = {
            self.jur_nanded: ("TALUKA-NANDED", "Nanded", "TALUKA"),
            self.jur_kinwat: ("TALUKA-KINWAT", "Kinwat", "TALUKA"),
        }
        self.categories = [
            {
                "category_id": "C003",
                "category_name": "Water Supply",
                "subcategory": "Pipeline leakage",
                "dept_id": self.dept_water,
                "sla_days": 3,
                "priority": "HIGH",
                "sensitive": False,
                "identity_hiding": False,
            },
            {
                "category_id": "C004",
                "category_name": "Water Supply",
                "subcategory": "Contaminated water",
                "dept_id": self.dept_water,
                "sla_days": 1,
                "priority": "CRITICAL",
                "sensitive": True,
                "identity_hiding": True,
            },
            {
                "category_id": "C001",
                "category_name": "Roads & Footpaths",
                "subcategory": "Potholes",
                "dept_id": self.dept_roads,
                "sla_days": 7,
                "priority": "MEDIUM",
                "sensitive": False,
                "identity_hiding": False,
            },
        ]
        self.staff_assignments = [
            {
                "user_id": self.officer_water_nanded,
                "role": "officer",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "is_active": True,
            },
            {
                "user_id": self.officer_water_kinwat,
                "role": "officer",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_kinwat,
                "is_active": True,
            },
            {
                "user_id": self.supervisor_water,
                "role": "supervisor",
                "department_id": self.dept_water,
                "jurisdiction_id": None,
                "is_active": True,
            },
            {
                "user_id": self.inactive_officer,
                "role": "officer",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "is_active": False,
            },
        ]

        t0 = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
        self.grievances = [
            {
                "id": uuid.UUID("00000000-0000-4000-8000-000000009001"),
                "tracking_ref": "LS-2026-W001",
                "title": "Burst main pipeline near Ward 7",
                "public_summary": "Ward 7 main valve ruptured.",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Shivaji Nagar",
                "status": "ASSIGNED",
                "priority": "HIGH",
                "sla_due_at": t0 + timedelta(days=3),
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9999999999",
                "created_at": t0 + timedelta(days=1),
                "updated_at": t0 + timedelta(days=4),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-000000009002"),
                "tracking_ref": "LS-2026-W002",
                "title": "Unassigned water leakage in Cidco",
                "public_summary": "Standing water on Cidco lane 2.",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Cidco",
                "status": "SUBMITTED",
                "priority": "HIGH",
                "sla_due_at": t0 + timedelta(days=5),
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9999999999",
                "created_at": t0 + timedelta(days=2),
                "updated_at": t0 + timedelta(days=2),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-000000009003"),
                "tracking_ref": "LS-2026-SENS3",
                "title": "Sensitive contaminated borewell report",
                "public_summary": "Sensitive report assigned to Kinwat officer.",
                "category_id": "C004",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Protected Locality",
                "status": "IN_PROGRESS",
                "priority": "CRITICAL",
                "sla_due_at": t0 + timedelta(days=1),
                "assigned_officer_id": self.officer_water_kinwat,
                "is_sensitive": True,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9999999999",
                "created_at": t0 + timedelta(days=3),
                "updated_at": t0 + timedelta(days=3),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-000000009004"),
                "tracking_ref": "LS-2026-KIN4",
                "title": "Kinwat water pump failure",
                "public_summary": "Kinwat taluka overhead tank offline.",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_kinwat,
                "broad_taluka": "Kinwat",
                "broad_locality": "Kinwat Bazaar",
                "status": "SUBMITTED",
                "priority": "MEDIUM",
                "sla_due_at": t0 + timedelta(days=6),
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9999999999",
                "created_at": t0 + timedelta(days=4),
                "updated_at": t0 + timedelta(days=5),
            },
            {
                "id": uuid.UUID("00000000-0000-4000-8000-000000009005"),
                "tracking_ref": "LS-2026-RD005",
                "title": "Deep pothole near Ward 7 highway",
                "public_summary": "Cross-department road repair Ward 7.",
                "category_id": "C001",
                "department_id": self.dept_roads,
                "jurisdiction_id": self.jur_nanded,
                "broad_taluka": "Nanded",
                "broad_locality": "Highway",
                "status": "SUBMITTED",
                "priority": "MEDIUM",
                "sla_due_at": t0 + timedelta(days=7),
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "raw_private_phone": "9999999999",
                "created_at": t0 + timedelta(days=5),
                "updated_at": t0 + timedelta(days=6),
            },
        ]

    def _visible_to_actor(self, g: dict[str, object], actor_id: uuid.UUID) -> bool:
        for sa in self.staff_assignments:
            if sa["user_id"] != actor_id or not sa["is_active"]:
                continue
            if sa["department_id"] != g["department_id"]:
                continue
            if sa["role"] == "officer":
                if g["assigned_officer_id"] == actor_id:
                    return True
                if (
                    not g["is_sensitive"]
                    and sa["jurisdiction_id"] is not None
                    and sa["jurisdiction_id"] == g["jurisdiction_id"]
                ):
                    return True
            elif sa["role"] == "supervisor":
                if not g["is_sensitive"] and (
                    sa["jurisdiction_id"] is None or sa["jurisdiction_id"] == g["jurisdiction_id"]
                ):
                    return True
        return False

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
            def _cat(self, cid: object) -> dict[str, object]:
                return next(c for c in store.categories if c["category_id"] == cid)

            def _filter_grievances(self, sql_norm: str, params: tuple[object, ...]):
                # Count visible records and apply dynamic service filters in Python matching SQL
                visible = [g for g in store.grievances if store._visible_to_actor(g, user_id)]
                # Re-apply explicit filter attributes via stored active filter introspection
                # Inspect parameter values paired cleanly via SQL predicates:
                idx = 0
                # Advance past scope_sql params
                for sa in store.staff_assignments:
                    if sa["user_id"] == user_id and sa["is_active"]:
                        if "g.department_id = %s" in sql_norm:
                            # scope parameters
                            pass
                # Parse each optional filter predicate deterministically
                parts = sql_norm.split(" WHERE ", 1)[1].split(" ORDER BY ")[0]
                if " ORDER BY " not in sql_norm and parts.endswith(";"):
                    parts = parts[:-1]

                # Count number of `%s` inside first parenthesized scope block
                first_clause_end = parts.find(") AND ")
                if first_clause_end == -1:
                    scope_str = parts
                    tail = ""
                else:
                    scope_str = parts[: first_clause_end + 1]
                    tail = parts[first_clause_end + 6 :]

                idx = scope_str.count("%s")
                # Also filter by selected department_id if scope_sql restricted it
                allowed_depts_in_scope = {
                    params[i] for i in range(idx) if isinstance(params[i], uuid.UUID)
                }
                if allowed_depts_in_scope and len(
                    {
                        sa["department_id"]
                        for sa in store.staff_assignments
                        if sa["user_id"] == user_id and sa["is_active"]
                    }
                ) > len([d for d in allowed_depts_in_scope if d in store.departments]):
                    depts_only = {d for d in allowed_depts_in_scope if d in store.departments}
                    visible = [g for g in visible if g["department_id"] in depts_only]

                if "g.status = %s" in tail:
                    status_val = params[idx]
                    idx += 1
                    visible = [g for g in visible if g["status"] == status_val]
                if "cm.category_id = %s" in tail:
                    c1, c2 = params[idx], params[idx + 1]
                    idx += 2
                    visible = [
                        g
                        for g in visible
                        if g["category_id"] == c1
                        or str(self._cat(g["category_id"])["category_name"]).lower()
                        == str(c2).lower()
                    ]
                if "LOWER(cm.subcategory) = LOWER(%s)" in tail:
                    sub_val = str(params[idx]).lower()
                    idx += 1
                    visible = [
                        g
                        for g in visible
                        if str(self._cat(g["category_id"])["subcategory"]).lower() == sub_val
                    ]
                if "g.jurisdiction_id = %s" in tail:
                    jur_val = params[idx]
                    idx += 1
                    visible = [g for g in visible if g["jurisdiction_id"] == jur_val]
                if "g.assigned_officer_id = %s" in tail:
                    off_val = params[idx]
                    idx += 1
                    visible = [g for g in visible if g["assigned_officer_id"] == off_val]
                elif "g.assigned_officer_id IS NULL" in tail:
                    visible = [g for g in visible if g["assigned_officer_id"] is None]
                if "g.priority = %s" in tail:
                    pri_val = params[idx]
                    idx += 1
                    visible = [g for g in visible if g["priority"] == pri_val]
                if "g.created_at >= %s" in tail:
                    df = params[idx]
                    idx += 1
                    visible = [g for g in visible if g["created_at"] >= df]  # type: ignore[operator]
                if "g.created_at <= %s" in tail:
                    dt = params[idx]
                    idx += 1
                    visible = [g for g in visible if g["created_at"] <= dt]  # type: ignore[operator]
                if "g.tracking_ref ILIKE %s" in tail:
                    raw_pat = str(params[idx]).strip("%").lower()
                    idx += 6
                    visible = [
                        g
                        for g in visible
                        if any(
                            raw_pat in str(field).lower()
                            for field in (
                                g["tracking_ref"],
                                g["title"],
                                g["public_summary"],
                                self._cat(g["category_id"])["category_name"],
                                self._cat(g["category_id"])["subcategory"],
                                g["broad_locality"],
                            )
                        )
                    ]
                return visible, idx

            def execute(self, sql: str, params: tuple[object, ...] = ()) -> _FakeResult:
                norm = " ".join(sql.split())

                if "FROM app.staff_assignments sa" in norm:
                    actor = params[0]
                    rows = [
                        (
                            sa["department_id"],
                            store.departments[sa["department_id"]][0],
                            store.departments[sa["department_id"]][1],
                            sa["role"],
                            sa["jurisdiction_id"],
                            store.jurisdictions[sa["jurisdiction_id"]][1]
                            if sa["jurisdiction_id"]
                            else None,
                        )
                        for sa in store.staff_assignments
                        if sa["user_id"] == actor
                        and sa["is_active"]
                        and sa["role"] in ("officer", "supervisor")
                    ]
                    return _FakeResult(rows)

                if "SELECT COUNT(*)::int" in norm and "FROM app.grievances g" in norm:
                    matched, _ = self._filter_grievances(norm, params)
                    return _FakeResult(
                        [
                            (
                                len(matched),
                                sum(1 for g in matched if g["priority"] == "CRITICAL"),
                                sum(1 for g in matched if g["priority"] == "HIGH"),
                                sum(1 for g in matched if g["priority"] == "MEDIUM"),
                                sum(1 for g in matched if g["priority"] == "LOW"),
                                sum(
                                    1
                                    for g in matched
                                    if g["priority"] not in ("CRITICAL", "HIGH", "MEDIUM", "LOW")
                                ),
                            )
                        ]
                    )

                if "FROM app.grievances g JOIN app.category_master cm" in norm:
                    matched, p_idx = self._filter_grievances(norm, params)
                    limit_val = int(params[p_idx])  # type: ignore[arg-type]
                    offset_val = int(params[p_idx + 1])  # type: ignore[arg-type]

                    if "ORDER BY g.created_at ASC" in norm:
                        matched.sort(key=lambda g: (g["created_at"], str(g["id"])))
                    elif "ORDER BY g.updated_at DESC" in norm:
                        matched.sort(key=lambda g: (g["updated_at"], str(g["id"])), reverse=True)
                    else:
                        matched.sort(key=lambda g: (g["created_at"], str(g["id"])), reverse=True)

                    sliced = matched[offset_val : offset_val + limit_val]
                    return _FakeResult(
                        [
                            (
                                g["id"],
                                g["tracking_ref"],
                                g["title"],
                                g["public_summary"],
                                g["category_id"],
                                self._cat(g["category_id"])["category_name"],
                                self._cat(g["category_id"])["subcategory"],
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
                    )

                if "FROM app.category_master cm" in norm:
                    dept_ids = set(params[0])  # type: ignore[arg-type]
                    return _FakeResult(
                        [
                            (
                                c["category_id"],
                                c["category_name"],
                                c["subcategory"],
                                c["dept_id"],
                                store.departments[c["dept_id"]][0],
                                store.departments[c["dept_id"]][1],
                                c["sla_days"],
                                c["priority"],
                                c["sensitive"],
                                c["identity_hiding"],
                            )
                            for c in store.categories
                            if c["dept_id"] in dept_ids
                        ]
                    )

                if "FROM app.jurisdictions WHERE jurisdiction_level = 'TALUKA'" in norm:
                    return _FakeResult(
                        [
                            (jid, vals[0], vals[1], vals[2])
                            for jid, vals in store.jurisdictions.items()
                        ]
                    )

                raise AssertionError(f"Unhandled SQL query in O7 test store: {norm}")

        @contextmanager
        def _txn():
            yield _FakeConn()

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


def test_o7_requires_authentication_401() -> None:
    """Unauthenticated request to officer work queue fails closed with 401."""
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    client = TestClient(app)
    res = client.get("/api/v1/officer/grievances")
    assert res.status_code == 401


def test_o7_unauthorized_citizen_and_inactive_officer_denied_403() -> None:
    """Ordinary citizens and deactivated staff fail closed with 403 Forbidden."""
    store = _InMemoryO7Store()
    actor_holder = {
        "current": AuthenticatedCitizen(user_id=store.citizen_id, email="citizen@example.org")
    }
    client = _make_client_for(actor_holder)

    with patch.object(officer_queue_service, "open_rls_transaction", side_effect=store.rls_context):
        assert client.get("/api/v1/officer/grievances").status_code == 403

        actor_holder["current"] = AuthenticatedCitizen(
            user_id=store.inactive_officer, email="inactive@example.gov.in"
        )
        assert client.get("/api/v1/officer/grievances").status_code == 403


def test_o7_scoped_listing_sensitive_isolation_and_cross_dept_denial() -> None:
    """Verify department/jurisdiction scope, sensitive isolation, and privacy boundaries."""
    store = _InMemoryO7Store()
    actor_holder = {
        "current": AuthenticatedCitizen(
            user_id=store.officer_water_nanded, email="water.nanded@example.gov.in"
        )
    }
    client = _make_client_for(actor_holder)

    with patch.object(officer_queue_service, "open_rls_transaction", side_effect=store.rls_context):
        res = client.get("/api/v1/officer/grievances")
        assert res.status_code == 200
        body = res.json()

        # Officer in Water/Nanded sees W001 (assigned) and W002 (Nanded unassigned non-sensitive).
        # Must NOT see SENS3 (sensitive assigned to other officer), KIN4 (Kinwat), or RD005 (Roads).
        refs = [item["tracking_ref"] for item in body["items"]]
        assert set(refs) == {"LS-2026-W001", "LS-2026-W002"}
        assert "9999999999" not in res.text
        assert str(store.citizen_id) not in res.text

        # Cross-department query denied cleanly with 403
        cross_res = client.get(f"/api/v1/officer/grievances?department_id={store.dept_roads}")
        assert cross_res.status_code == 403

        # Assigned Kinwat officer DOES see sensitive case explicitly assigned to them,
        # while Water supervisor CANNOT see SENS3 because is_sensitive=true is excluded.
        actor_holder["current"] = AuthenticatedCitizen(
            user_id=store.officer_water_kinwat, email="water.kinwat@example.gov.in"
        )
        kinwat_refs = [
            item["tracking_ref"]
            for item in client.get("/api/v1/officer/grievances").json()["items"]
        ]
        assert "LS-2026-SENS3" in kinwat_refs
        assert "LS-2026-KIN4" in kinwat_refs

        actor_holder["current"] = AuthenticatedCitizen(
            user_id=store.supervisor_water, email="sup.water@example.gov.in"
        )
        sup_refs = [
            item["tracking_ref"]
            for item in client.get("/api/v1/officer/grievances").json()["items"]
        ]
        assert "LS-2026-SENS3" not in sup_refs
        assert set(sup_refs) == {"LS-2026-W001", "LS-2026-W002", "LS-2026-KIN4"}


def test_o7_filters_search_sorting_and_pagination() -> None:
    """Verify all queue filters, scoped search, allowlisted sorting, and pagination."""
    store = _InMemoryO7Store()
    actor_holder = {
        "current": AuthenticatedCitizen(
            user_id=store.supervisor_water, email="sup.water@example.gov.in"
        )
    }
    client = _make_client_for(actor_holder)

    with patch.object(officer_queue_service, "open_rls_transaction", side_effect=store.rls_context):
        # Status filter
        r_status = client.get("/api/v1/officer/grievances?status=ASSIGNED").json()
        assert [i["tracking_ref"] for i in r_status["items"]] == ["LS-2026-W001"]

        # Unassigned filter
        r_unassigned = client.get("/api/v1/officer/grievances?unassigned=true").json()
        assert {i["tracking_ref"] for i in r_unassigned["items"]} == {
            "LS-2026-W002",
            "LS-2026-KIN4",
        }

        # Category & subcategory filter + jurisdiction filter
        r_jur = client.get(
            "/api/v1/officer/grievances?category=Water Supply"
            f"&subcategory=Pipeline leakage&jurisdiction_id={store.jur_kinwat}"
        ).json()
        assert [i["tracking_ref"] for i in r_jur["items"]] == ["LS-2026-KIN4"]

        # Department-scoped search ("Ward 7" matches Water W001, not Roads RD005)
        r_search = client.get("/api/v1/officer/grievances?search=Ward 7").json()
        assert [i["tracking_ref"] for i in r_search["items"]] == ["LS-2026-W001"]

        # Date range filter
        r_dates = client.get(
            "/api/v1/officer/grievances?date_from=2026-11-22&date_to=2026-11-22"
        ).json()
        assert [i["tracking_ref"] for i in r_dates["items"]] == ["LS-2026-W002"]

        # Invalid filter combinations -> 400
        assert (
            client.get(
                f"/api/v1/officer/grievances?unassigned=true&assigned_officer_id={store.officer_water_nanded}"
            ).status_code
            == 400
        )
        assert (
            client.get(
                "/api/v1/officer/grievances?date_from=2026-11-25&date_to=2026-11-20"
            ).status_code
            == 400
        )

        # Sorting & pagination
        p1_oldest = client.get("/api/v1/officer/grievances?sort=oldest&limit=2&offset=0").json()
        p2_oldest = client.get("/api/v1/officer/grievances?sort=oldest&limit=2&offset=2").json()
        assert p1_oldest["total_count"] == 3
        assert p1_oldest["has_more"] is True
        assert [i["tracking_ref"] for i in p1_oldest["items"]] == [
            "LS-2026-W001",
            "LS-2026-W002",
        ]
        assert p2_oldest["has_more"] is False
        assert [i["tracking_ref"] for i in p2_oldest["items"]] == ["LS-2026-KIN4"]

        by_updated = client.get("/api/v1/officer/grievances?sort=recently_updated").json()
        assert by_updated["items"][0]["tracking_ref"] == "LS-2026-KIN4"
