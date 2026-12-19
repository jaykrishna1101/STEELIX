"""Tests for Sahayak attachment intelligence: receipts, multi-image drafts, and failures."""

from __future__ import annotations

import asyncio
import io
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
from fpdf import FPDF
from PIL import Image

from app.core.auth import AuthenticatedCitizen
from app.features.ai_support.config import AiSupportSettings
from app.features.ai_support.dependencies import (
    get_optional_citizen,
    get_support_orchestrator,
    get_support_session_manager,
)
from app.features.ai_support.memory import BoundedMemoryManager
from app.features.ai_support.orchestrator import CitizenSupportOrchestrator, SupportRateLimiter
from app.features.ai_support.provider import (
    FakeSupportProvider,
    ProposedToolCall,
    SupportLLMRequest,
    SupportLLMResponse,
)
from app.features.ai_support.router import router as ai_support_router
from app.features.ai_support.schemas import (
    CreateSupportSessionRequest,
    PrefilledGrievanceDraft,
    SendSupportMessageRequest,
)
from app.features.ai_support.session_manager import (
    InMemorySupportSessionRepository,
    SupportSessionManager,
)
from app.features.ai_support.telemetry import InMemoryTelemetryEmitter
from app.features.ai_support.tool_registry import SupportToolRegistry


class _ReceiptPersonalGateway:
    """Synthetic personal gateway with an existing citizen grievance matching a PDF receipt."""

    def __init__(self, owner_id: uuid.UUID) -> None:
        self._owner_id = owner_id
        self._item = {
            "tracking_ref": "LS-2026-0101",
            "title": "Water pipeline leakage",
            "category_name": "Water Supply",
            "subcategory": "Pipe Leak",
            "department_name": "Water Works Department",
            "taluka_name": "Nanded",
            "locality": "Vazirabad Main Road",
            "canonical_status": "IN_PROGRESS",
            "status_label": "In Progress",
            "status_group": "in_progress",
            "sla_days": 7,
            "sla_due_at": "2026-12-10T10:00:00Z",
            "created_at": "2026-12-01T09:00:00Z",
            "updated_at": "2026-12-01T12:00:00Z",
            "status_history": [],
        }

    def list_grievances(
        self, citizen: AuthenticatedCitizen, *, status_filter: str = "all"
    ) -> list[dict]:
        _ = status_filter
        return [self._item] if citizen.user_id == self._owner_id else []

    def get_grievance_detail(self, citizen: AuthenticatedCitizen, tracking_ref: str) -> dict | None:
        if citizen.user_id != self._owner_id:
            return None
        if tracking_ref.upper() == self._item["tracking_ref"]:
            return self._item
        return None

    def list_notifications(self, citizen: AuthenticatedCitizen, *, limit: int = 10) -> list[dict]:
        _ = (citizen, limit)
        return []


def _make_receipt_pdf_bytes(tracking_ref: str = "LS-2026-0101") -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, "LokSuno Grievance Acknowledgement Receipt", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 10, f"Tracking Reference: {tracking_ref}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 10, "Category: Water Supply / Pipe Leak", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 10, "Taluka & Locality: Nanded - Vazirabad", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def _make_png_bytes(color: tuple[int, int, int] = (20, 90, 160)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 64), color=color)
    img.save(buf, format="PNG")
    return buf.getvalue()


def _build_orchestrator(
    *,
    provider: FakeSupportProvider,
    gateway: _ReceiptPersonalGateway | None = None,
    cloud_redaction: bool = False,
) -> tuple[CitizenSupportOrchestrator, SupportSessionManager]:
    repo = InMemorySupportSessionRepository()
    settings = AiSupportSettings(
        provider="gemini" if cloud_redaction else "fake",
        model="gemini-test" if cloud_redaction else "fake-test",
        allow_personal_data_to_cloud_llm=False,
    )
    sessions = SupportSessionManager(repo, settings)
    tool_registry = SupportToolRegistry(personal_gateway=gateway)
    orch = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(),
        provider=provider,
        tool_registry=tool_registry,
        rate_limiter=SupportRateLimiter(),
        telemetry=InMemoryTelemetryEmitter(),
    )
    return orch, sessions


def test_receipt_pdf_status_lookup_works_under_cloud_pii_scrubbing() -> None:
    citizen_id = uuid.uuid4()
    citizen = AuthenticatedCitizen(user_id=citizen_id, email="citizen@example.com")
    gateway = _ReceiptPersonalGateway(citizen_id)

    def _responder(req: SupportLLMRequest) -> SupportLLMResponse:
        # Even if cloud PII scrubbing hid the exact LS-... string, personal lookup resolves it.
        assert "ATTACHED FILES SUMMARY" in req.system_prompt
        return SupportLLMResponse(
            intent="support.personal_grievance_status",
            confidence_band="high",
            reply="Let me look up the live status for your uploaded receipt.",
            language="en",
            proposed_tool_calls=[
                ProposedToolCall(
                    call_id="c1",
                    tool_name="personal_grievance_lookup",
                    arguments={"lookup_mode": "by_reference", "tracking_ref": "[REDACTED_REF]"},
                )
            ],
        )

    provider = FakeSupportProvider(responder=_responder)
    orch, sessions = _build_orchestrator(provider=provider, gateway=gateway, cloud_redaction=True)
    session = sessions.create_session(CreateSupportSessionRequest(), citizen=citizen)
    pdf_bytes = _make_receipt_pdf_bytes("LS-2026-0101")

    from app.features.ai_support.attachment_intelligence import RawAttachmentUpload

    resp = asyncio.run(
        orch.handle_message(
            session.session_id,
            SendSupportMessageRequest(content="Please check status using this receipt PDF"),
            citizen=citizen,
            anon_token=None,
            raw_attachments=[
                RawAttachmentUpload(
                    filename="loksuno_receipt.pdf",
                    content_type="application/pdf",
                    data=pdf_bytes,
                )
            ],
        )
    )

    assert resp.intent == "support.personal_grievance_status"
    assert "LS-2026-0101" in resp.reply
    assert "In Progress" in resp.reply
    assert resp.attach_uploaded_files_to_form is False
    assert len(resp.attachments) == 1
    assert resp.attachments[0].file_kind == "pdf"
    assert resp.attachments[0].attachment_purpose == "receipt_status"
    assert resp.attachments[0].extracted_tracking_refs == ["LS-2026-0101"]
    assert resp.attachments[0].attachable_to_form is False


def test_multiple_images_validate_locally_without_vision_and_auto_attach_draft() -> None:
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.com")

    def _turn_responder(req: SupportLLMRequest) -> SupportLLMResponse:
        assert len(req.images) == 0
        assert "Visual Sub-Agent Overview" not in req.system_prompt
        return SupportLLMResponse(
            intent="support.submission_guidance",
            confidence_band="high",
            reply=(
                "I staged both uploaded photos for your Water Supply complaint and prefilled "
                "your draft from the issue details you provided."
            ),
            language="en",
            draft_stage="ready_to_prefill",
            client_action="prefill_grievance_form",
            attach_uploaded_files_to_form=True,
            grievance_draft=PrefilledGrievanceDraft(
                title="Burst municipal water pipeline flooding Vazirabad lane",
                description=(
                    "Municipal water supply pipeline leaking near Vazirabad Ward 4, Nanded."
                ),
                category_hint="Water Supply",
                category_name="Water Supply",
                subcategory="Pipe Leak / Burst",
                department_name="Water Works Department",
                taluka_name="Nanded",
                locality="Vazirabad Ward 4",
                ready_to_prefill=True,
            ),
        )

    provider = FakeSupportProvider(responder=_turn_responder)
    orch, sessions = _build_orchestrator(provider=provider)
    session = sessions.create_session(CreateSupportSessionRequest(), citizen=citizen)

    from app.features.ai_support.attachment_intelligence import RawAttachmentUpload

    resp = asyncio.run(
        orch.handle_message(
            session.session_id,
            SendSupportMessageRequest(content="Draft a grievance using these photos from Nanded"),
            citizen=citizen,
            anon_token=None,
            raw_attachments=[
                RawAttachmentUpload(
                    filename="pipe_close.png",
                    content_type="image/png",
                    data=_make_png_bytes((200, 10, 10)),
                ),
                RawAttachmentUpload(
                    filename="street_flood.png",
                    content_type="image/png",
                    data=_make_png_bytes((10, 200, 200)),
                ),
            ],
        )
    )

    assert len(provider.raw_calls) == 0
    assert resp.client_action == "prefill_grievance_form"
    assert resp.attach_uploaded_files_to_form is True
    assert resp.grievance_draft is not None
    assert resp.grievance_draft.ready_to_prefill is True
    assert len(resp.attachments) == 2
    assert all(
        att.analysis_status == "analyzed" and att.attachable_to_form for att in resp.attachments
    )


def test_corrupt_image_fails_honestly_and_guides_manual_upload() -> None:
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.com")

    def _turn_responder(_req: SupportLLMRequest) -> SupportLLMResponse:
        return SupportLLMResponse(
            intent="support.submission_guidance",
            confidence_band="high",
            reply="I drafted your road repair complaint with your valid photo.",
            language="en",
            draft_stage="ready_to_prefill",
            client_action="prefill_grievance_form",
            attach_uploaded_files_to_form=True,
            grievance_draft=PrefilledGrievanceDraft(
                title="Damaged road surface near Shivaji Nagar",
                description=(
                    "Deep potholes on main approach road near Shivaji Nagar needing urgent repair."
                ),
                category_hint="Roads & Footpaths",
                category_name="Roads & Footpaths",
                taluka_name="Nanded",
                locality="Shivaji Nagar",
                ready_to_prefill=True,
            ),
        )

    provider = FakeSupportProvider(responder=_turn_responder)
    orch, sessions = _build_orchestrator(provider=provider)
    session = sessions.create_session(CreateSupportSessionRequest(), citizen=citizen)

    from app.features.ai_support.attachment_intelligence import RawAttachmentUpload

    resp = asyncio.run(
        orch.handle_message(
            session.session_id,
            SendSupportMessageRequest(content="Draft road grievance with these files"),
            citizen=citizen,
            anon_token=None,
            raw_attachments=[
                RawAttachmentUpload(
                    filename="corrupt.png", content_type="image/png", data=b"not-a-valid-png"
                ),
                RawAttachmentUpload(
                    filename="valid_road.png",
                    content_type="image/png",
                    data=_make_png_bytes(),
                ),
            ],
        )
    )

    by_name = {att.filename: att for att in resp.attachments}
    assert by_name["corrupt.png"].analysis_status == "failed"
    assert by_name["corrupt.png"].attachable_to_form is False
    assert by_name["valid_road.png"].attachable_to_form is True
    assert "corrupt.png" in resp.reply
    assert "Evidence Attachments" in resp.reply


def test_multipart_http_endpoint_accepts_files_and_returns_attachments() -> None:
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.com")
    provider = FakeSupportProvider(
        responder=lambda _req: SupportLLMResponse(
            intent="support.submission_guidance",
            confidence_band="high",
            reply="Inspected your image.",
            language="en",
        )
    )
    orch, sessions = _build_orchestrator(provider=provider)
    session = sessions.create_session(CreateSupportSessionRequest(), citizen=citizen)

    app = FastAPI()
    app.include_router(ai_support_router, prefix="/api/v1")
    app.dependency_overrides[get_optional_citizen] = lambda: citizen
    app.dependency_overrides[get_support_orchestrator] = lambda: orch
    app.dependency_overrides[get_support_session_manager] = lambda: sessions

    client = TestClient(app)
    response = client.post(
        f"/api/v1/ai/support/sessions/{session.session_id}/messages/with-attachments",
        data={"content": "Inspect this image"},
        files=[("files", ("pothole.png", _make_png_bytes(), "image/png"))],
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["attachments"]) == 1
    assert body["attachments"][0]["filename"] == "pothole.png"
