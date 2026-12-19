"""Tests for B08 Resolution Verification & Dispute Assistance."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app


def _make_client() -> TestClient:
    app = create_app(Settings())
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="cit@example.com")
    app.dependency_overrides[get_current_citizen] = lambda: citizen
    return TestClient(app)


def test_b08_verifies_resolution_and_flags_unresolved_dispute() -> None:
    client = _make_client()
    ok_resp = client.post(
        "/api/v1/ai/case/resolution/verify",
        json={
            "grievance_id": "grv-800",
            "original_title": "Deep pothole on Station Road",
            "original_description": "Large pothole near Station Road bus stop.",
            "officer_resolution_notes": (
                "Patched the pothole on Station Road with cold-mix asphalt."
            ),
            "resolution_evidence_attached": True,
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["recommends_reopen_or_dispute"] is False
    assert ok_resp.json()["official_status_changed"] is False

    dispute_resp = client.post(
        "/api/v1/ai/case/resolution/verify",
        json={
            "grievance_id": "grv-801",
            "original_title": "Broken water pipe",
            "original_description": "Water pipe leaking outside house 12.",
            "officer_resolution_notes": "Inspected street area.",
            "resolution_evidence_attached": False,
            "citizen_feedback_note": "Pipe is still leaking, not fixed.",
        },
    )
    assert dispute_resp.status_code == 200
    d2 = dispute_resp.json()
    assert d2["recommends_reopen_or_dispute"] is True
    assert d2["official_status_changed"] is False
    assert len(d2["unresolved_points"]) >= 2
