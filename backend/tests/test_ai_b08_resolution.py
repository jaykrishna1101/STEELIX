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


def test_b08_flags_spatial_scope_mismatch_and_runs_multimodal_comparison() -> None:
    from app.features.ai_case.resolution_service import (
        ResolutionVerifyRequest,
        verify_resolution_for_actor,
    )
    from app.features.ai_case.runtime import (
        ActorScope,
        CaseExecutionContext,
        CaseIntelligenceOrchestrator,
    )

    class _FakeVisualProvider:
        is_live_configured = True

        def complete_json(self, *, system_prompt, user_payload, images=None):
            assert images and len(images) == 2
            return {
                "visual_verdict": "partial_or_mismatch",
                "spatial_scope_mismatch_detected": True,
                "visual_comparison_summary": (
                    "Officer completion photo shows one drain cleared, while citizen dispute "
                    "photo still shows standing water at the opposite gate."
                ),
                "addressed_points": ["Drain near main gate appears cleared."],
                "unresolved_points": ["Standing water remains at the opposite gate."],
                "recommends_reopen_or_dispute": True,
                "confidence": 0.82,
            }

    orch = CaseIntelligenceOrchestrator(settings=Settings(), provider=_FakeVisualProvider())
    ctx = CaseExecutionContext(
        actor_user_id="cit-1",
        actor_scope=ActorScope.CITIZEN,
        trace_id="tr-b08-vis",
    )
    res = verify_resolution_for_actor(
        orch,
        ResolutionVerifyRequest(
            grievance_id="grv-school-gate",
            original_title="Standing water near school entrance",
            original_description="Water collecting near the school entrance road.",
            officer_resolution_notes="Cleared drain near school entrance.",
            resolution_evidence_attached=True,
            dispute_evidence_notes=["Standing water remains at the opposite gate."],
            inline_images=[("image/jpeg", "ZmFrZTE="), ("image/jpeg", "ZmFrZTI=")],
        ),
        ctx,
    )
    assert res.visual_comparison_performed is True
    assert res.visual_verdict == "partial_or_mismatch"
    assert res.spatial_scope_mismatch_detected is True
    assert res.recommends_reopen_or_dispute is True
    assert res.official_status_changed is False
