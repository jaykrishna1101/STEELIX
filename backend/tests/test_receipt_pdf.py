"""Tests for LokSuno downloadable grievance PDF receipt service and endpoint."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime
from unittest.mock import patch

from fastapi import HTTPException, status
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.schemas.citizen import (
    CitizenProfileResponse,
    GrievanceDetailResponse,
    GrievanceStatusHistoryItem,
)
from app.services.receipt_service import (
    build_grievance_receipt_pdf,
    safe_receipt_filename,
    sanitize_receipt_text,
)


def _sample_profile(
    preferred_language: str = "en",
    *,
    complete: bool = True,
) -> CitizenProfileResponse:
    now = datetime(2026, 11, 28, 12, 30, 0, tzinfo=UTC)
    return CitizenProfileResponse(
        id=uuid.uuid4(),
        email="citizen.receipt@example.org" if complete else None,
        display_name="Aarav Deshmukh" if complete else None,
        preferred_language=preferred_language,  # type: ignore[arg-type]
        profile_complete=complete,
        account_role="citizen",
        created_at=now,
        updated_at=now,
    )


def _sample_grievance(*, long_description: bool = False) -> GrievanceDetailResponse:
    now = datetime(2026, 11, 28, 12, 34, 56, tzinfo=UTC)
    base_desc = (
        "पिण्याच्या पाण्याची पाईपलाईन गेल्या तीन दिवसांपासून फुटली आहे. "
        "Please repair Ward 12 main supply valve urgently."
    )
    if long_description:
        base_desc = (
            ("पाणीपुरवठा गेल्या तीन दिवसांपासून बंद आहे. कृपया तातडीने दुरुस्ती करावी. " * 40)
            + "\nWater pressure has been zero across Ward 12. "
            + "VeryLongUnbrokenReferenceToken1234567890ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        )
    return GrievanceDetailResponse(
        id=uuid.uuid4(),
        tracking_ref="LS-2026-REC00998",
        title="पाणी पुरवठा खंडित / Main Pipeline Leakage",
        description=base_desc,
        category_id="CAT-WATER-01",
        category_name="Water Supply",
        subcategory="Pipeline Leakage",
        department_name="Water Resources Department",
        taluka_name="Pune City",
        locality="Kothrud",
        canonical_status="SUBMITTED",
        status_label="Submitted",
        priority="HIGH",
        is_sensitive=False,
        identity_hiding=False,
        sla_days=2,
        sla_due_at=now,
        created_at=now,
        updated_at=now,
        status_history=[
            GrievanceStatusHistoryItem(
                id=uuid.uuid4(),
                from_status=None,
                to_status="SUBMITTED",
                to_status_label="Submitted",
                actor_kind="CITIZEN",
                reason_code="INITIAL_SUBMISSION",
                safe_note="INTERNAL_OFFICER_PRIVATE_AUDIT_NOTE",
                created_at=now,
            )
        ],
    )


def _extract_pdf_text(pdf_bytes: bytes) -> tuple[int, str]:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    text = "\n".join((page.extract_text() or "") for page in reader.pages)
    return len(reader.pages), text


def test_receipt_pdf_contains_persisted_fields_and_disclaimer_in_en_hi_mr() -> None:
    """Generated PDFs in en/hi/mr include persisted fields, localized copy, and legal notice."""
    detail = _sample_grievance()

    expected_markers = {
        "en": (
            "Grievance Submission Receipt",
            "This document acknowledges submission on the LokSuno platform.",
            "It is not a government-issued approval or resolution certificate.",
            "Submitted",
        ),
        "hi": (
            "पंजीकरण रसीद",
            "दस्तावेज़ LokSuno",
            "सरकार द्वारा",
            "दर्ज",
        ),
        "mr": (
            "तक्रार नोंदणी पावती",
            "तक्रार नोंदवल्याची पावती",
            "प्रमाणपत्र",
            "नोंदवली",
        ),
    }

    for lang, markers in expected_markers.items():
        profile = _sample_profile(preferred_language=lang)
        pdf_bytes = build_grievance_receipt_pdf(detail, profile, language=lang)
        assert pdf_bytes.startswith(b"%PDF-")

        page_count, text = _extract_pdf_text(pdf_bytes)
        assert page_count >= 1
        assert "LokSuno" in text
        assert detail.tracking_ref in text
        assert "28 Nov 2026, 06:04 PM IST" in text
        assert "Aarav Deshmukh" in text
        assert "citizen.receipt@example.org" in text
        assert "Water Supply" in text
        assert "Pipeline Leakage" in text
        assert "Water Resources Department" in text
        assert "Pune City, Kothrud" in text
        assert "Please repair Ward 12 main supply valve urgently." in text
        assert "Main Pipeline Leakage" in text
        assert "INTERNAL_OFFICER_PRIVATE_AUDIT_NOTE" not in text
        assert "INITIAL_SUBMISSION" not in text

        # Strip HarfBuzz glyph-boundary control markers when checking PDF extracted text
        cleaned_text = " ".join("".join(ch if ord(ch) >= 32 else " " for ch in text).split())
        for marker in markers:
            assert marker in cleaned_text


def test_receipt_pdf_handles_multipage_mixed_script_and_long_tokens() -> None:
    """Long Devanagari + Latin descriptions paginate cleanly without dropping Latin text."""
    detail = _sample_grievance(long_description=True)
    profile = _sample_profile(preferred_language="mr")

    pdf_bytes = build_grievance_receipt_pdf(detail, profile, language="mr")
    page_count, text = _extract_pdf_text(pdf_bytes)

    assert page_count >= 2
    assert "Water pressure has been zero across Ward 12." in text
    assert "VeryLongUnbrokenReferenceToken1234567890" in text
    assert detail.tracking_ref in text


def test_receipt_pdf_handles_missing_optional_profile_fields() -> None:
    """Missing optional display name or email falls back safely without inventing records."""
    detail = _sample_grievance()
    detail.locality = ""
    profile = _sample_profile(preferred_language="en", complete=False)

    pdf_bytes = build_grievance_receipt_pdf(detail, profile)
    _, text = _extract_pdf_text(pdf_bytes)

    assert "Not provided" in text
    assert "Pune City" in text
    assert "None" not in text


def test_receipt_sanitizers() -> None:
    """Filename and text helpers strip unsafe control characters and path traversal symbols."""
    assert safe_receipt_filename("LS-2026-ABC123") == "LokSuno-Receipt-LS-2026-ABC123.pdf"
    assert safe_receipt_filename("../../etc/passwd") == "LokSuno-Receipt-------etc-passwd.pdf"
    assert sanitize_receipt_text("Line1\x00\x07\r\nLine2") == "Line1\nLine2"
    assert sanitize_receipt_text(None, "Fallback") == "Fallback"


def _build_authenticated_test_client(user_id: uuid.UUID) -> TestClient:
    settings = Settings(
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_project_ref="example",
    )
    app = create_app(settings)
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=user_id,
        email="citizen.receipt@example.org",
    )
    return TestClient(app)


def test_download_receipt_endpoint_returns_pdf_for_owner() -> None:
    """Authenticated owner receives a valid localized application/pdf attachment."""
    user_id = uuid.uuid4()
    client = _build_authenticated_test_client(user_id)
    detail = _sample_grievance()
    profile = _sample_profile(preferred_language="hi")

    with (
        patch(
            "app.api.v1.citizen.citizen_service.get_citizen_grievance_detail",
            return_value=detail,
        ) as mock_detail,
        patch(
            "app.api.v1.citizen.citizen_service.get_citizen_profile",
            return_value=profile,
        ) as mock_profile,
    ):
        res = client.get(f"/api/v1/grievances/{detail.tracking_ref}/receipt.pdf")

    assert res.status_code == 200
    assert res.headers["content-type"] == "application/pdf"
    assert res.headers["content-disposition"] == (
        f'attachment; filename="LokSuno-Receipt-{detail.tracking_ref}.pdf"'
    )
    assert res.headers["cache-control"] == "no-store"
    assert res.content.startswith(b"%PDF-")
    _, text = _extract_pdf_text(res.content)
    assert detail.tracking_ref in text
    assert mock_detail.call_count == 1
    assert mock_profile.call_count == 1


def test_download_receipt_endpoint_enforces_ownership_404() -> None:
    """Non-existent or cross-citizen grievances return 404 without generating a PDF."""
    user_id = uuid.uuid4()
    client = _build_authenticated_test_client(user_id)

    with (
        patch(
            "app.api.v1.citizen.citizen_service.get_citizen_grievance_detail",
            side_effect=HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found for the authenticated citizen.",
            ),
        ),
        patch(
            "app.api.v1.citizen.receipt_service.build_grievance_receipt_pdf",
        ) as mock_pdf,
    ):
        res = client.get("/api/v1/grievances/LS-2026-OTHER999/receipt.pdf")

    assert res.status_code == 404
    mock_pdf.assert_not_called()


def test_download_receipt_endpoint_sanitizes_internal_pdf_error() -> None:
    """Internal PDF generation exceptions return generic 500 without leaking paths or traces."""
    user_id = uuid.uuid4()
    client = _build_authenticated_test_client(user_id)
    detail = _sample_grievance()
    profile = _sample_profile(preferred_language="en")

    with (
        patch(
            "app.api.v1.citizen.citizen_service.get_citizen_grievance_detail",
            return_value=detail,
        ),
        patch(
            "app.api.v1.citizen.citizen_service.get_citizen_profile",
            return_value=profile,
        ),
        patch(
            "app.api.v1.citizen.receipt_service.build_grievance_receipt_pdf",
            side_effect=RuntimeError(r"C:\secret\font\path failure"),
        ),
    ):
        res = client.get(f"/api/v1/grievances/{detail.tracking_ref}/receipt.pdf")

    assert res.status_code == 500
    body = res.json()
    assert body["detail"] == "Unable to generate grievance submission receipt right now."
    assert r"C:\secret" not in res.text
