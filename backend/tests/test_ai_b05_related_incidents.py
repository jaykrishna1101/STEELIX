"""Tests for B05 Duplicate and Related-Incident Detection and BL-01 candidate scoping."""

from __future__ import annotations

import contextlib
import uuid
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app


class _FakeCursor:
    def __init__(self, staff_rows: list[tuple[Any, ...]], g_rows: list[tuple[Any, ...]]) -> None:
        self._batches = iter([staff_rows, g_rows])
        self._current: list[tuple[Any, ...]] = []

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, _sql: str, _params: object = None) -> None:
        self._current = next(self._batches, [])

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._current


class _FakeConn:
    def __init__(self, staff_rows: list[tuple[Any, ...]], g_rows: list[tuple[Any, ...]]) -> None:
        self._staff_rows = staff_rows
        self._g_rows = g_rows

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self._staff_rows, self._g_rows)


def _make_client(uid: uuid.UUID | None = None) -> tuple[TestClient, uuid.UUID]:
    actor_id = uid or uuid.uuid4()
    app = create_app(Settings())
    citizen = AuthenticatedCitizen(user_id=actor_id, email="user@example.com")
    app.dependency_overrides[get_current_citizen] = lambda: citizen
    return TestClient(app), actor_id


def test_b05_detects_same_citizen_duplicate_and_multi_citizen_incident() -> None:
    client, officer_id = _make_client()
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    now = datetime.now(UTC).isoformat()

    staff_rows = [
        (uuid.uuid4(), "officer", dept_id, "D002", "Water Supply", jur_id, "Nanded", True)
    ]
    g_rows = [
        ("grv-src", "LS-1000", "cit-1", dept_id, jur_id, False, officer_id),
        ("grv-dup", "LS-1001", "cit-1", dept_id, jur_id, False, officer_id),
        ("grv-multi", "LS-1002", "cit-2", dept_id, jur_id, False, officer_id),
        ("grv-other-loc", "LS-1003", "cit-3", dept_id, jur_id, False, officer_id),
    ]

    with patch(
        "app.features.ai_case.related_incidents_service.open_rls_transaction",
        lambda _uid, settings=None: contextlib.nullcontext(_FakeConn(staff_rows, g_rows)),
    ):
        resp = client.post(
            "/api/v1/ai/case/related-incidents/detect",
            json={
                "source_grievance_id": "grv-src",
                "source_citizen_user_id": "cit-1",
                "category_id": "CAT-WATER-01",
                "title": "Broken water main on Station Road",
                "description": "Large water pipe leaking heavily near Station Road bus stop.",
                "broad_locality": "Station Road",
                "latitude": 19.1383,
                "longitude": 77.3210,
                "created_at": now,
                "candidates": [
                    {
                        "grievance_id": "grv-dup",
                        "grievance_reference": "LS-1001",
                        "citizen_user_id": "cit-1",
                        "category_id": "CAT-WATER-01",
                        "title": "Water main broken on Station Road",
                        "description": "Water pipe leaking heavily near Station Road bus stop.",
                        "broad_locality": "Station Road",
                        "latitude": 19.1384,
                        "longitude": 77.3211,
                        "created_at": now,
                    },
                    {
                        "grievance_id": "grv-multi",
                        "grievance_reference": "LS-1002",
                        "citizen_user_id": "cit-2",
                        "category_id": "CAT-WATER-01",
                        "title": "Heavy water leakage near bus stop",
                        "description": "Water pipe burst at Station Road bus stop.",
                        "broad_locality": "Station Road",
                        "latitude": 19.1385,
                        "longitude": 77.3212,
                        "created_at": now,
                    },
                    {
                        "grievance_id": "grv-other-loc",
                        "grievance_reference": "LS-1003",
                        "citizen_user_id": "cit-3",
                        "category_id": "CAT-WATER-01",
                        "title": "Water pipe leaking heavily",
                        "description": "Water pipe leaking heavily near market.",
                        "broad_locality": "Cidco",
                        "latitude": 19.1800,
                        "longitude": 77.3600,
                        "created_at": now,
                    },
                ],
            },
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["preserve_individual_references"] is True
    assert data["auto_merged"] is False
    by_id = {item["target_grievance_id"]: item for item in data["suggestions"]}
    assert by_id["grv-dup"]["match_type"] == "same_citizen_duplicate"
    assert by_id["grv-multi"]["match_type"] == "multi_citizen_same_incident"
    assert by_id["grv-other-loc"]["match_type"] == "similar_different_location"


def test_b05_denies_unauthorized_candidate_ids_and_preserves_citizen_self_check() -> None:
    client, citizen_id = _make_client()
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    other_dept = uuid.uuid4()
    now = datetime.now(UTC).isoformat()

    # 1. Citizen allowed when source & candidates belong strictly to the same citizen
    citizen_rows = [
        ("grv-own-1", "LS-2001", citizen_id, dept_id, jur_id, False, None),
        ("grv-own-2", "LS-2002", citizen_id, dept_id, jur_id, False, None),
    ]
    with patch(
        "app.features.ai_case.related_incidents_service.open_rls_transaction",
        lambda _uid, settings=None: contextlib.nullcontext(_FakeConn([], citizen_rows)),
    ):
        ok = client.post(
            "/api/v1/ai/case/related-incidents/detect",
            json={
                "source_grievance_id": "grv-own-1",
                "source_citizen_user_id": str(citizen_id),
                "category_id": "CAT-WATER-01",
                "title": "Broken water main near school",
                "description": "Water pipe broken near school gate since morning.",
                "created_at": now,
                "candidates": [
                    {
                        "grievance_id": "grv-own-2",
                        "grievance_reference": "LS-2002",
                        "citizen_user_id": str(citizen_id),
                        "category_id": "CAT-WATER-01",
                        "title": "Broken water main at school",
                        "description": "Water pipe broken near school gate today.",
                        "created_at": now,
                    }
                ],
            },
        )
        assert ok.status_code == 200

    # 2. Citizen passing another citizen's candidate -> 403
    foreign_rows = [
        ("grv-own-1", "LS-2001", citizen_id, dept_id, jur_id, False, None),
        ("grv-foreign", "LS-9999", uuid.uuid4(), dept_id, jur_id, False, None),
    ]
    with patch(
        "app.features.ai_case.related_incidents_service.open_rls_transaction",
        lambda _uid, settings=None: contextlib.nullcontext(_FakeConn([], foreign_rows)),
    ):
        denied_cit = client.post(
            "/api/v1/ai/case/related-incidents/detect",
            json={
                "source_grievance_id": "grv-own-1",
                "source_citizen_user_id": str(citizen_id),
                "title": "Water main",
                "description": "Water pipe broken near school.",
                "candidates": [
                    {
                        "grievance_id": "grv-foreign",
                        "grievance_reference": "LS-9999",
                        "citizen_user_id": str(citizen_id),
                        "title": "Foreign case",
                        "description": "Foreign citizen description.",
                    }
                ],
            },
        )
        assert denied_cit.status_code == 403

    # 3. Officer passing a candidate from another department -> 403
    staff_rows = [(uuid.uuid4(), "officer", dept_id, "D002", "Water", jur_id, "Nanded", True)]
    cross_dept_rows = [
        ("grv-w1", "LS-3001", "cit-1", dept_id, jur_id, False, citizen_id),
        ("grv-r1", "LS-3002", "cit-2", other_dept, jur_id, False, None),
    ]
    with patch(
        "app.features.ai_case.related_incidents_service.open_rls_transaction",
        lambda _uid, settings=None: contextlib.nullcontext(_FakeConn(staff_rows, cross_dept_rows)),
    ):
        denied_off = client.post(
            "/api/v1/ai/case/related-incidents/detect",
            json={
                "source_grievance_id": "grv-w1",
                "source_citizen_user_id": "cit-1",
                "title": "Water leak",
                "description": "Water pipe leak on main road.",
                "candidates": [
                    {
                        "grievance_id": "grv-r1",
                        "grievance_reference": "LS-3002",
                        "citizen_user_id": "cit-2",
                        "title": "Cross dept pothole",
                        "description": "Road damage case.",
                    }
                ],
            },
        )
        assert denied_off.status_code == 403
