"""Security & functional tests for I5 Authorised PDF, XLSX, and CSV Report Export Service."""

from __future__ import annotations

import html
import io
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.audit.service import AuditPersistenceError
from app.main import create_app
from app.schemas.officer_performance import (
    DataQualitySummary,
    DepartmentPerformanceAppliedFilters,
    DepartmentPerformanceMetrics,
    DepartmentPerformanceResponse,
    DepartmentPerformanceSummary,
)
from app.schemas.officer_queue import (
    OfficerQueueFilterOptions,
    PriorityCountsSummary,
    StaffScopeDepartment,
)
from app.services import report_export_service
from app.services.officer_performance_service import METRIC_DEFINITIONS, _sla_unavailable_slots


def _staff_scope(role: str = "supervisor") -> list[StaffScopeDepartment]:
    return [
        StaffScopeDepartment(
            department_id=uuid.uuid4(),
            department_code="PWD",
            department_name="=Public Works",
            role=role,  # type: ignore[arg-type]
        )
    ]


def _sample_o15_response() -> DepartmentPerformanceResponse:
    dept_id = uuid.uuid4()
    comp_slot, breach_slot = _sla_unavailable_slots()
    return DepartmentPerformanceResponse(
        generated_at=datetime.now(UTC),
        actor_user_id=uuid.uuid4(),
        actor_roles=["supervisor"],
        can_compare_departments=True,
        applied_filters=DepartmentPerformanceAppliedFilters(),
        filter_options=OfficerQueueFilterOptions(
            departments=[],
            categories=[],
            jurisdictions=[],
            statuses=[],
            priorities=[],
        ),
        metric_definitions=list(METRIC_DEFINITIONS),
        summary=DepartmentPerformanceSummary(
            total_intake=10,
            active_backlog=3,
            unassigned_backlog=1,
            resolved_or_closed_count=7,
            resolution_rate_pct=70.0,
            median_resolution_hours=12.5,
            department_count=1,
        ),
        departments=[
            DepartmentPerformanceMetrics(
                department_id=dept_id,
                department_code="PWD",
                department_name="=CMD('calc')",
                total_intake=10,
                active_backlog=3,
                unassigned_backlog=1,
                resolved_or_closed_count=7,
                reopened_count=0,
                resolution_rate_pct=70.0,
                reopen_rate_pct=0.0,
                median_resolution_hours=12.5,
                avg_resolution_hours=14.0,
                p90_resolution_hours=24.0,
                priority_backlog=PriorityCountsSummary(),
                sla_compliance=comp_slot,
                sla_breach_count=breach_slot,
                data_quality=DataQualitySummary(
                    live_grievance_count=10,
                    synthetic_historical_count=0,
                    resolved_with_valid_duration=7,
                    resolved_missing_duration=0,
                ),
            )
        ],
        synthetic_historical=[],
        unavailable_metrics=[comp_slot, breach_slot],
        data_quality_warnings=[],
    )


def _fake_rls_cm():
    cm = MagicMock()
    cm.__enter__.return_value = MagicMock()
    cm.__exit__.return_value = False
    return cm


def test_i5_fails_closed_when_p6_unavailable_and_enforces_cross_dept_scope() -> None:
    """P6 unavailable returns 503; officer cannot export cross-department O15 report."""
    report_export_service.clear_export_store_for_tests()
    actor = AuthenticatedCitizen(user_id=uuid.uuid4(), email="officer@loksuno.gov")

    app_no_p6 = create_app(Settings(app_env="test", p6_export_policy_enabled=False))
    app_no_p6.dependency_overrides[get_current_citizen] = lambda: actor
    r_503 = TestClient(app_no_p6).post(
        "/api/v1/reports/exports",
        json={"report_id": "o15_department_performance", "export_format": "csv"},
    )
    assert r_503.status_code == 503

    app = create_app(
        Settings(app_env="test", database_url="postgresql://unused", p6_export_policy_enabled=True)
    )
    app.dependency_overrides[get_current_citizen] = lambda: actor
    client = TestClient(app)

    with (
        patch(
            "app.services.report_export_service.open_rls_transaction", return_value=_fake_rls_cm()
        ),
        patch(
            "app.services.report_export_service._load_active_staff_scope",
            return_value=_staff_scope("officer"),
        ),
    ):
        r_403 = client.post(
            "/api/v1/reports/exports",
            json={"report_id": "o15_department_performance", "export_format": "csv"},
        )
    assert r_403.status_code == 403


def test_i5_rejects_unapproved_fields_and_aborts_on_p1_failure() -> None:
    """Unapproved columns return 400; P1 audit writer failure aborts export (503)."""
    report_export_service.clear_export_store_for_tests()
    actor = AuthenticatedCitizen(user_id=uuid.uuid4(), email="sup@loksuno.gov")
    app = create_app(
        Settings(app_env="test", database_url="postgresql://unused", p6_export_policy_enabled=True)
    )
    app.dependency_overrides[get_current_citizen] = lambda: actor
    client = TestClient(app)

    r_bad_field = client.post(
        "/api/v1/reports/exports",
        json={
            "report_id": "o15_department_performance",
            "export_format": "csv",
            "selected_fields": ["citizen_email", "exact_point"],
        },
    )
    assert r_bad_field.status_code == 400

    with (
        patch(
            "app.services.report_export_service.open_rls_transaction", return_value=_fake_rls_cm()
        ),
        patch(
            "app.services.report_export_service._load_active_staff_scope",
            return_value=_staff_scope("supervisor"),
        ),
        patch(
            "app.services.report_export_service.officer_performance_service."
            "get_department_performance_comparison",
            return_value=_sample_o15_response(),
        ),
        patch(
            "app.services.report_export_service.record_audit_event",
            side_effect=AuditPersistenceError("P1 down"),
        ),
    ):
        r_p1_fail = client.post(
            "/api/v1/reports/exports",
            json={"report_id": "o15_department_performance", "export_format": "csv"},
        )
    assert r_p1_fail.status_code == 503
    assert "P1" in r_p1_fail.json()["detail"]


def test_i5_csv_xlsx_pdf_formula_protection_audit_and_ttl_download_security() -> None:
    """Verifies CSV/XLSX/PDF generation, formula escaping, P1 audit, owner check, and expiry."""
    report_export_service.clear_export_store_for_tests()
    sup = AuthenticatedCitizen(user_id=uuid.uuid4(), email="sup@loksuno.gov")
    other_sup = AuthenticatedCitizen(user_id=uuid.uuid4(), email="other@loksuno.gov")
    audit_id = uuid.uuid4()

    app = create_app(
        Settings(app_env="test", database_url="postgresql://unused", p6_export_policy_enabled=True)
    )
    app.dependency_overrides[get_current_citizen] = lambda: sup
    client = TestClient(app)

    with (
        patch(
            "app.services.report_export_service.open_rls_transaction", return_value=_fake_rls_cm()
        ),
        patch(
            "app.services.report_export_service._load_active_staff_scope",
            return_value=_staff_scope("supervisor"),
        ),
        patch(
            "app.services.report_export_service.officer_performance_service."
            "get_department_performance_comparison",
            return_value=_sample_o15_response(),
        ),
        patch("app.services.report_export_service.record_audit_event", return_value=audit_id) as p1,
    ):
        # 1. CSV with malicious filename prefix & formula payload
        r_csv = client.post(
            "/api/v1/reports/exports",
            json={
                "report_id": "o15_department_performance",
                "export_format": "csv",
                "filename_prefix": "../../etc/passwd\r\n",
            },
        )
        assert r_csv.status_code == 201
        csv_meta = r_csv.json()
        assert csv_meta["p1_audit_event_id"] == str(audit_id)
        assert ".." not in csv_meta["filename"]
        assert "/" not in csv_meta["filename"]

        # Verify P1 audit metadata never includes exported rows
        audit_input = p1.call_args[0][1]
        assert audit_input.action == "REPORT_EXPORT_GENERATED"
        assert "rows" not in audit_input.safe_metadata

        dl_csv = client.get(csv_meta["download_path"])
        assert dl_csv.status_code == 200
        assert dl_csv.headers["cache-control"] == "no-store, private"
        # Formula injection neutralized with leading single quote
        assert "'=CMD('calc')" in dl_csv.text

        # 2. XLSX (valid OOXML zip)
        r_xlsx = client.post(
            "/api/v1/reports/exports",
            json={"report_id": "o15_department_performance", "export_format": "xlsx"},
        )
        assert r_xlsx.status_code == 201
        dl_xlsx = client.get(r_xlsx.json()["download_path"])
        assert dl_xlsx.status_code == 200
        with zipfile.ZipFile(io.BytesIO(dl_xlsx.content)) as zf:
            assert "xl/workbook.xml" in zf.namelist()
            sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            assert "'=CMD('calc')" in html.unescape(sheet_xml)

        # 3. PDF
        r_pdf = client.post(
            "/api/v1/reports/exports",
            json={"report_id": "o15_department_performance", "export_format": "pdf"},
        )
        assert r_pdf.status_code == 201
        dl_pdf = client.get(r_pdf.json()["download_path"])
        assert dl_pdf.status_code == 200
        assert dl_pdf.content.startswith(b"%PDF-")

        # 4. Different user cannot download someone else's export (403)
        app.dependency_overrides[get_current_citizen] = lambda: other_sup
        r_other = client.get(csv_meta["download_path"])
        assert r_other.status_code == 403

        # 5. Expired export returns 410 Gone
        app.dependency_overrides[get_current_citizen] = lambda: sup
        eid = uuid.UUID(csv_meta["export_id"])
        report_export_service._EXPORT_STORE[eid].expires_at = datetime.now(UTC) - timedelta(
            seconds=10
        )
        r_expired = client.get(csv_meta["download_path"])
        assert r_expired.status_code == 410
