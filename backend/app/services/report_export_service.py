"""I5 Authorised PDF, XLSX, and CSV Report Export Service.

Reuses V6-V9 and O15 analytics services, enforces O1/O2 staff scope + P6 export policy,
neutralizes CSV/Excel formula injection, safely encodes PDF output, records mandatory P1
immutable audit events (fail-closed), and serves short-lived authorised downloads.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from html import escape as xml_escape
from typing import Any

from fastapi import HTTPException, status
from fpdf import FPDF

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.audit.schemas import AuditEventInput
from app.features.audit.service import AuditPersistenceError, record_audit_event
from app.schemas.officer_pivot import PivotDataSource
from app.schemas.report_export import (
    CreateReportExportRequest,
    ExportFormat,
    ExportReportId,
    ReportExportMetadataResponse,
)
from app.services import (
    officer_performance_service,
    officer_pivot_service,
    officer_trends_scorecards_service,
)
from app.services.disclosure_contracts import P6_UNAVAILABLE_DETAIL
from app.services.evidence_service import StorageGateway, SupabaseStorageGateway
from app.services.officer_performance_service import DepartmentPerformanceQuery
from app.services.officer_pivot_service import PivotQuery
from app.services.officer_queue_service import _load_active_staff_scope
from app.services.officer_trends_scorecards_service import HistoricalTrendsQuery
from app.services.public_rate_limiter import emit_public_security_event
from app.services.receipt_service import resolve_receipt_fonts

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

_MIME_TYPES: dict[ExportFormat, str] = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}

REPORT_FIELD_ALLOWLISTS: dict[ExportReportId, tuple[str, ...]] = {
    "o15_department_performance": (
        "department_code",
        "department_name",
        "data_source",
        "total_intake",
        "active_backlog",
        "unassigned_backlog",
        "resolved_or_closed_count",
        "resolution_rate_pct",
        "median_resolution_hours",
        "sla_status",
    ),
    "v6_pivot_report": (
        "row_key",
        "row_label",
        "col_key",
        "col_label",
        "data_source",
        "value",
        "suppressed",
    ),
    "v7_historical_trends": (
        "period_key",
        "period_label",
        "data_source",
        "total_intake",
        "resolved_or_closed_count",
        "resolution_rate_pct",
        "active_backlog",
    ),
    "v8_department_scorecards": (
        "department_code",
        "department_name",
        "data_source",
        "total_intake",
        "active_backlog",
        "resolved_or_closed_count",
        "resolution_rate_pct",
        "median_resolution_hours",
    ),
}

_CROSS_DEPARTMENT_REPORTS: frozenset[ExportReportId] = frozenset(
    {"o15_department_performance", "v8_department_scorecards"}
)


@dataclass
class StoredExportArtifact:
    """In-memory ephemeral export artifact with strict owner & expiry metadata."""

    export_id: uuid.UUID
    owner_user_id: uuid.UUID
    report_id: ExportReportId
    export_format: ExportFormat
    data_source: PivotDataSource
    filename: str
    mime_type: str
    content: bytes
    row_count: int
    sha256: str
    selected_fields: list[str]
    p1_audit_event_id: uuid.UUID | None
    correlation_id: str
    created_at: datetime
    expires_at: datetime
    storage_object_key: str | None = None
    is_cross_department: bool = False
    filter_department_id: uuid.UUID | None = None
    filter_jurisdiction_id: uuid.UUID | None = None


_EXPORT_STORE: dict[uuid.UUID, StoredExportArtifact] = {}


def _cleanup_expired_exports(now: datetime | None = None) -> None:
    current = now or datetime.now(UTC)
    expired_ids = [eid for eid, art in _EXPORT_STORE.items() if art.expires_at <= current]
    for eid in expired_ids:
        _EXPORT_STORE.pop(eid, None)


def clear_export_store_for_tests() -> None:
    """Test helper to reset ephemeral export artifacts."""
    _EXPORT_STORE.clear()


def _resolve_export_storage(
    settings: Settings,
    storage_gateway: StorageGateway | None,
    access_token: str | None,
) -> StorageGateway | None:
    if storage_gateway is not None:
        return storage_gateway
    if access_token and settings.supabase_url and settings.supabase_publishable_key:
        return SupabaseStorageGateway(settings)
    return None


def _persist_export_job_if_available(
    actor_user_id: uuid.UUID,
    artifact: StoredExportArtifact,
    settings: Settings,
) -> None:
    try:
        with open_rls_transaction(actor_user_id, settings) as conn:
            with conn.cursor() as cur:
                cur.execute("SAVEPOINT p7_export_job_sp;")
                cur.execute(
                    """
                    INSERT INTO app.report_export_jobs (
                        id, owner_user_id, report_id, export_format, data_source,
                        row_count, sha256, p1_audit_event_id, correlation_id,
                        created_at, expires_at, filename, mime_type, byte_size,
                        selected_fields, storage_object_key, is_cross_department,
                        filter_department_id, filter_jurisdiction_id
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s
                    )
                    """,
                    (
                        artifact.export_id,
                        artifact.owner_user_id,
                        artifact.report_id,
                        artifact.export_format,
                        artifact.data_source,
                        artifact.row_count,
                        artifact.sha256,
                        artifact.p1_audit_event_id,
                        uuid.UUID(artifact.correlation_id),
                        artifact.created_at,
                        artifact.expires_at,
                        artifact.filename,
                        artifact.mime_type,
                        len(artifact.content),
                        artifact.selected_fields,
                        artifact.storage_object_key,
                        artifact.is_cross_department,
                        artifact.filter_department_id,
                        artifact.filter_jurisdiction_id,
                    ),
                )
                cur.execute("RELEASE SAVEPOINT p7_export_job_sp;")
    except Exception:
        emit_public_security_event(
            "EXPORT_DB_METADATA_PENDING",
            endpoint="/api/v1/reports/exports",
            client_fingerprint="backend-export-store",
            detail=f"export_id={artifact.export_id}",
        )


def neutralize_formula_injection(value: Any) -> str:
    """Neutralize CSV/Excel formula injection (CWE-1236) on string cells."""
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def sanitize_export_filename(
    prefix: str | None,
    report_id: ExportReportId,
    export_format: ExportFormat,
) -> str:
    """Produce a safe basename free of path traversal, quotes, or control chars."""
    raw = (prefix or report_id).strip()
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("._-")
    if not cleaned:
        cleaned = report_id
    cleaned = cleaned[:48]
    return f"loksuno-{cleaned}.{export_format}"


def _safe_pdf_text(value: Any) -> str:
    """Sanitize text for UTF-8 PDF table cells without formula injection or control chars."""
    text = neutralize_formula_injection(value)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = "".join(ch for ch in normalized if ch in {"\n", "\t"} or ord(ch) >= 32)
    return cleaned[:500]


def render_csv_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    """Render formula-safe UTF-8 CSV bytes."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([neutralize_formula_injection(h) for h in headers])
    for row in rows:
        writer.writerow([neutralize_formula_injection(cell) for cell in row])
    return buf.getvalue().encode("utf-8")


def _col_letter(idx: int) -> str:
    result = ""
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        result = chr(65 + rem) + result
    return result


def render_xlsx_bytes(
    headers: list[str],
    rows: list[list[Any]],
    *,
    sheet_title: str = "Report",
) -> bytes:
    """Render a minimal standards-compliant OOXML .xlsx workbook using stdlib zipfile."""
    safe_title = re.sub(r"[\[\]:*?/\\]", "_", sheet_title)[:31] or "Report"
    all_rows = [headers, *rows]

    sheet_rows_xml: list[str] = []
    for r_idx, row in enumerate(all_rows, start=1):
        cells_xml: list[str] = []
        for c_idx, raw_val in enumerate(row):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool):
                cells_xml.append(f'<c r="{ref}" t="n"><v>{raw_val}</v></c>')
            else:
                safe_str = xml_escape(neutralize_formula_injection(raw_val))
                cells_xml.append(f'<c r="{ref}" t="inlineStr"><is><t>{safe_str}</t></is></c>')
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    worksheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(sheet_rows_xml)}</sheetData>"
        "</worksheet>"
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{xml_escape(safe_title)}" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    wb_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", root_rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", worksheet_xml)
    return out.getvalue()


def render_pdf_bytes(
    *,
    report_id: ExportReportId,
    data_source: PivotDataSource,
    headers: list[str],
    rows: list[list[Any]],
) -> bytes:
    """Render an authorised tabular PDF report with mandatory Unicode fonts & shaping."""
    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=12)

    try:
        fonts = resolve_receipt_fonts()
        pdf.add_font("LokSunoBody", "", str(fonts.latin_regular))
        pdf.add_font("LokSunoBody", "B", str(fonts.latin_bold))
        if fonts.devanagari_regular is not None and fonts.devanagari_bold is not None:
            pdf.add_font("NotoDeva", "", str(fonts.devanagari_regular))
            pdf.add_font("NotoDeva", "B", str(fonts.devanagari_bold))
            pdf.set_fallback_fonts(["NotoDeva"])
        pdf.set_text_shaping(use_shaping_engine=True)
        body_font = "LokSunoBody"
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PDF export unavailable: Unicode font loading or text shaping failed.",
        ) from exc

    pdf.add_page()
    pdf.set_font(body_font, style="B", size=13)
    pdf.cell(0, 8, _safe_pdf_text(f"LokSuno Authorised Report: {report_id}"), ln=True)
    pdf.set_font(body_font, size=9)
    pdf.cell(
        0,
        6,
        _safe_pdf_text(f"Data Source: {data_source} | Generated: {datetime.now(UTC).isoformat()}"),
        ln=True,
    )
    pdf.ln(3)

    pdf.set_font(body_font, size=8)
    col_count = max(1, len(headers))
    col_width = 270.0 / col_count
    with pdf.table(
        width=270,
        col_widths=[col_width] * col_count,
        text_align="LEFT",
        padding=1.5,
    ) as table:
        header_row = table.row()
        for h in headers:
            header_row.cell(_safe_pdf_text(h))
        for row in rows:
            data_row = table.row()
            for cell in row:
                data_row.cell(_safe_pdf_text(cell))

    return bytes(pdf.output())


def _resolve_selected_fields(
    report_id: ExportReportId,
    requested: list[str] | None,
) -> list[str]:
    allowed = REPORT_FIELD_ALLOWLISTS[report_id]
    if not requested:
        return list(allowed)
    allowed_set = set(allowed)
    invalid = [f for f in requested if f not in allowed_set]
    if invalid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unapproved export fields requested: {', '.join(invalid)}",
        )
    # Deduplicate preserving order
    seen: set[str] = set()
    ordered: list[str] = []
    for f in requested:
        if f not in seen:
            seen.add(f)
            ordered.append(f)
    return ordered


def _extract_report_rows(
    actor: AuthenticatedCitizen,
    req: CreateReportExportRequest,
    settings: Settings,
) -> list[dict[str, Any]]:
    """Invoke the underlying V6-V9 / O15 service so exported data reconciles 100%."""
    f = req.filters
    if f.date_from and f.date_to:
        if f.date_from > f.date_to:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="date_from must not be later than date_to.",
            )
        if (f.date_to - f.date_from).days + 1 > settings.report_export_max_date_range_days:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Export date range cannot exceed "
                    f"{settings.report_export_max_date_range_days} days."
                ),
            )

    if req.report_id == "o15_department_performance":
        res = officer_performance_service.get_department_performance_comparison(
            actor,
            DepartmentPerformanceQuery(
                department_ids=[f.department_id] if f.department_id else [],
                category=f.category,
                jurisdiction_id=f.jurisdiction_id,
                date_from=f.date_from,
                date_to=f.date_to,
            ),
            settings=settings,
        )
        if f.data_source == "SYNTHETIC_DEMO":
            return [
                {
                    "department_code": d.department_code,
                    "department_name": d.department_name,
                    "data_source": "SYNTHETIC_DEMO",
                    "total_intake": d.total_records,
                    "active_backlog": d.active_count,
                    "unassigned_backlog": None,
                    "resolved_or_closed_count": d.resolved_or_closed_count,
                    "resolution_rate_pct": (
                        round((d.resolved_or_closed_count / d.total_records) * 100.0, 1)
                        if d.total_records > 0
                        else None
                    ),
                    "median_resolution_hours": None,
                    "sla_status": "synthetic_historical_only",
                }
                for d in res.synthetic_historical
            ]
        return [
            {
                "department_code": d.department_code,
                "department_name": d.department_name,
                "data_source": "LIVE_OPERATIONAL",
                "total_intake": d.total_intake,
                "active_backlog": d.active_backlog,
                "unassigned_backlog": d.unassigned_backlog,
                "resolved_or_closed_count": d.resolved_or_closed_count,
                "resolution_rate_pct": d.resolution_rate_pct,
                "median_resolution_hours": d.median_resolution_hours,
                "sla_status": d.sla_compliance.status,
            }
            for d in res.departments
        ]

    if req.report_id == "v6_pivot_report":
        pivot = officer_pivot_service.get_pivot_report(
            actor,
            PivotQuery(
                row_dim=f.row_dim,
                col_dim=f.col_dim,
                measure=f.measure,
                data_source=f.data_source,
                department_id=f.department_id,
                jurisdiction_id=f.jurisdiction_id,
                category=f.category,
                priority=f.priority,
                status_filter=f.status,
                date_from=f.date_from,
                date_to=f.date_to,
            ),
            settings=settings,
        )
        rows: list[dict[str, Any]] = []
        col_labels = {c.key: c.label for c in pivot.columns}
        for row_item in pivot.rows:
            for cell in row_item.cells:
                rows.append(
                    {
                        "row_key": row_item.row_key,
                        "row_label": row_item.row_label,
                        "col_key": cell.col_key,
                        "col_label": col_labels.get(cell.col_key, cell.col_key),
                        "data_source": pivot.data_source,
                        "value": None if cell.suppressed else cell.value,
                        "suppressed": cell.suppressed,
                    }
                )
        return rows

    if req.report_id == "v7_historical_trends":
        trends = officer_trends_scorecards_service.get_historical_trends(
            actor,
            HistoricalTrendsQuery(
                grain=f.grain,
                data_source=f.data_source,
                department_id=f.department_id,
                jurisdiction_id=f.jurisdiction_id,
                category=f.category,
                priority=f.priority,
                status_filter=f.status,
                date_from=f.date_from,
                date_to=f.date_to,
            ),
            settings=settings,
        )
        return [
            {
                "period_key": b.period_key,
                "period_label": b.period_label,
                "data_source": trends.data_source,
                "total_intake": b.total_intake,
                "resolved_or_closed_count": b.resolved_or_closed_count,
                "resolution_rate_pct": b.resolution_rate_pct,
                "active_backlog": b.active_backlog,
            }
            for b in trends.periods
        ]

    # v8_department_scorecards
    scorecards = officer_trends_scorecards_service.get_department_scorecards(
        actor,
        department_ids=(f.department_id,) if f.department_id else (),
        date_from=f.date_from,
        date_to=f.date_to,
        category=f.category,
        jurisdiction_id=f.jurisdiction_id,
        settings=settings,
    )
    return [
        {
            "department_code": sc.department_code,
            "department_name": sc.department_name,
            "data_source": "LIVE_OPERATIONAL",
            "total_intake": sc.metrics.total_intake,
            "active_backlog": sc.metrics.active_backlog,
            "resolved_or_closed_count": sc.metrics.resolved_or_closed_count,
            "resolution_rate_pct": sc.metrics.resolution_rate_pct,
            "median_resolution_hours": sc.metrics.median_resolution_hours,
        }
        for sc in scorecards.scorecards
    ]


def _artifact_to_metadata(art: StoredExportArtifact) -> ReportExportMetadataResponse:
    return ReportExportMetadataResponse(
        export_id=art.export_id,
        report_id=art.report_id,
        export_format=art.export_format,
        data_source=art.data_source,
        filename=art.filename,
        mime_type=art.mime_type,
        row_count=art.row_count,
        byte_size=len(art.content),
        sha256=art.sha256,
        selected_fields=art.selected_fields,
        p1_audit_event_id=art.p1_audit_event_id,
        correlation_id=art.correlation_id,
        created_at=art.created_at,
        expires_at=art.expires_at,
        download_path=f"/api/v1/reports/exports/{art.export_id}/download",
    )


def create_authorised_export(
    actor: AuthenticatedCitizen,
    req: CreateReportExportRequest,
    settings: Settings,
    *,
    storage_gateway: StorageGateway | None = None,
    access_token: str | None = None,
) -> ReportExportMetadataResponse:
    """Authorize, generate, P1-audit, and stage a bounded report export."""
    _cleanup_expired_exports()

    if not settings.p6_export_policy_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=P6_UNAVAILABLE_DETAIL,
        )

    selected_fields = _resolve_selected_fields(req.report_id, req.selected_fields)

    # Verify active O1/O2 staff scope & cross-department permission
    is_cross_department = (
        req.report_id in _CROSS_DEPARTMENT_REPORTS and req.filters.department_id is None
    )
    with open_rls_transaction(actor.user_id, settings) as conn:
        scopes = _load_active_staff_scope(conn, actor.user_id)
        is_supervisor = any(s.role in {"supervisor", "admin"} for s in scopes)
        primary_role = "supervisor" if is_supervisor else "officer"

        if is_cross_department and not is_supervisor:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-department report export requires supervisor authorization.",
            )

    raw_rows = _extract_report_rows(actor, req, settings)
    if len(raw_rows) > settings.report_export_max_rows:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Export exceeds maximum allowed row limit ({settings.report_export_max_rows}).",
        )

    projected_rows = [[row.get(field) for field in selected_fields] for row in raw_rows]

    if req.export_format == "csv":
        content = render_csv_bytes(selected_fields, projected_rows)
    elif req.export_format == "xlsx":
        content = render_xlsx_bytes(
            selected_fields,
            projected_rows,
            sheet_title=req.report_id,
        )
    else:
        content = render_pdf_bytes(
            report_id=req.report_id,
            data_source=req.filters.data_source,
            headers=selected_fields,
            rows=projected_rows,
        )

    if len(content) > settings.report_export_max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Generated export exceeds maximum allowed file size.",
        )

    export_id = uuid.uuid4()
    correlation_id = str(uuid.uuid4())
    safe_filename = sanitize_export_filename(
        req.filename_prefix,
        req.report_id,
        req.export_format,
    )
    sha256 = hashlib.sha256(content).hexdigest()
    now = datetime.now(UTC)
    expires_at = now + timedelta(seconds=settings.report_export_ttl_seconds)

    # Mandatory P1 immutable audit event (fail-closed: allow_unprovisioned_fallback=False)
    try:
        with open_rls_transaction(actor.user_id, settings) as audit_conn:
            audit_id = record_audit_event(
                audit_conn,
                AuditEventInput(
                    grievance_id=None,
                    actor_user_id=actor.user_id,
                    actor_kind=primary_role,
                    action="REPORT_EXPORT_GENERATED",
                    target_table="app.report_export_jobs",
                    target_id=str(export_id),
                    policy_version="i5_export_v1",
                    outcome="SUCCEEDED",
                    safe_metadata={
                        "export_id": str(export_id),
                        "actor_role": primary_role,
                        "report_id": req.report_id,
                        "export_format": req.export_format,
                        "data_source": req.filters.data_source,
                        "selected_fields": selected_fields,
                        "row_count": len(projected_rows),
                        "correlation_id": correlation_id,
                        "has_date_from": req.filters.date_from is not None,
                        "has_date_to": req.filters.date_to is not None,
                        "is_cross_department": is_cross_department,
                    },
                ),
                allow_unprovisioned_fallback=False,
            )
    except AuditPersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Export aborted: P1 immutable audit writer failed or is unavailable.",
        ) from exc

    object_key = f"exports/{actor.user_id}/{export_id}/{safe_filename}"
    gateway = _resolve_export_storage(settings, storage_gateway, access_token)
    stored_key: str | None = None
    if gateway is not None:
        gateway.upload_object(
            bucket=settings.evidence_storage_bucket,
            object_key=object_key,
            data=content,
            content_type=_MIME_TYPES[req.export_format],
            citizen_token=access_token or "service-export",
        )
        stored_key = object_key

    artifact = StoredExportArtifact(
        export_id=export_id,
        owner_user_id=actor.user_id,
        report_id=req.report_id,
        export_format=req.export_format,
        data_source=req.filters.data_source,
        filename=safe_filename,
        mime_type=_MIME_TYPES[req.export_format],
        content=content,
        row_count=len(projected_rows),
        sha256=sha256,
        selected_fields=selected_fields,
        p1_audit_event_id=audit_id,
        correlation_id=correlation_id,
        created_at=now,
        expires_at=expires_at,
        storage_object_key=stored_key,
        is_cross_department=is_cross_department,
        filter_department_id=req.filters.department_id,
        filter_jurisdiction_id=req.filters.jurisdiction_id,
    )
    _persist_export_job_if_available(actor.user_id, artifact, settings)
    _EXPORT_STORE[export_id] = artifact
    return _artifact_to_metadata(artifact)


def _authorize_artifact_scope(
    scopes: list[Any],
    *,
    is_cross_department: bool,
    filter_department_id: uuid.UUID | None,
    filter_jurisdiction_id: uuid.UUID | None,
) -> None:
    is_supervisor = any(s.role in {"supervisor", "admin"} for s in scopes)
    if is_cross_department and not is_supervisor:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-department export access requires active supervisor authorization.",
        )
    if filter_department_id is not None and not any(
        s.role == "admin" or s.department_id == filter_department_id for s in scopes
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your current department assignment does not authorize this export artifact.",
        )
    if filter_jurisdiction_id is not None and not any(
        s.role == "admin"
        or (
            (filter_department_id is None or s.department_id == filter_department_id)
            and (
                getattr(s, "jurisdiction_id", None) is None
                or getattr(s, "jurisdiction_id", None) == filter_jurisdiction_id
            )
        )
        for s in scopes
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your current jurisdiction assignment does not authorize this export artifact.",
        )


def _get_owned_artifact(
    actor: AuthenticatedCitizen,
    export_id: uuid.UUID,
    settings: Settings,
    *,
    storage_gateway: StorageGateway | None = None,
    access_token: str | None = None,
) -> StoredExportArtifact:
    if not settings.p6_export_policy_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=P6_UNAVAILABLE_DETAIL,
        )

    # Re-verify active O1/O2 staff scope on every metadata/download request
    with open_rls_transaction(actor.user_id, settings) as conn:
        scopes = _load_active_staff_scope(conn, actor.user_id)

    artifact = _EXPORT_STORE.get(export_id)
    if artifact is None:
        try:
            with open_rls_transaction(actor.user_id, settings) as conn:
                row = conn.execute(
                    """
                    SELECT owner_user_id, report_id, export_format, data_source,
                           row_count, sha256, p1_audit_event_id, correlation_id,
                           created_at, expires_at, filename, mime_type,
                           selected_fields, storage_object_key, is_cross_department,
                           filter_department_id, filter_jurisdiction_id
                    FROM app.report_export_jobs
                    WHERE id = %s
                    LIMIT 1
                    """,
                    (export_id,),
                ).fetchone()
        except Exception:
            row = None

        if row is not None:
            if row[0] != actor.user_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You are not authorised to access this export artifact.",
                )
            restored_cross = (
                bool(row[14]) if len(row) >= 17 else bool(row[1] in _CROSS_DEPARTMENT_REPORTS)
            )
            restored_dept_id = row[15] if len(row) >= 17 else None
            restored_jur_id = row[16] if len(row) >= 17 else None
            _authorize_artifact_scope(
                scopes,
                is_cross_department=restored_cross,
                filter_department_id=restored_dept_id,
                filter_jurisdiction_id=restored_jur_id,
            )
            if row[9] <= datetime.now(UTC):
                raise HTTPException(
                    status_code=status.HTTP_410_GONE,
                    detail="Export download link has expired. Please generate a fresh export.",
                )
            gateway = _resolve_export_storage(settings, storage_gateway, access_token)
            obj_key = row[13]
            if gateway is None or not obj_key:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Export bytes are no longer available in storage.",
                )
            content = gateway.download_object(
                bucket=settings.evidence_storage_bucket,
                object_key=str(obj_key),
                citizen_token=access_token or "service-export",
            )
            if hashlib.sha256(content).hexdigest() != str(row[5]):
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Export artifact integrity check failed (SHA-256 mismatch).",
                )
            artifact = StoredExportArtifact(
                export_id=export_id,
                owner_user_id=row[0],
                report_id=row[1],
                export_format=row[2],
                data_source=row[3],
                filename=str(row[10] or f"loksuno-{row[1]}.{row[2]}"),
                mime_type=str(row[11] or _MIME_TYPES[row[2]]),
                content=content,
                row_count=int(row[4]),
                sha256=str(row[5]),
                selected_fields=list(row[12] or []),
                p1_audit_event_id=row[6],
                correlation_id=str(row[7]),
                created_at=row[8],
                expires_at=row[9],
                storage_object_key=str(obj_key),
                is_cross_department=restored_cross,
                filter_department_id=restored_dept_id,
                filter_jurisdiction_id=restored_jur_id,
            )

    if artifact is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Export artifact not found or already cleaned up.",
        )

    if artifact.owner_user_id != actor.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorised to access this export artifact.",
        )

    _authorize_artifact_scope(
        scopes,
        is_cross_department=artifact.is_cross_department,
        filter_department_id=artifact.filter_department_id,
        filter_jurisdiction_id=artifact.filter_jurisdiction_id,
    )

    if artifact.expires_at <= datetime.now(UTC):
        _EXPORT_STORE.pop(export_id, None)
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Export download link has expired. Please generate a fresh export.",
        )

    return artifact


def get_export_metadata(
    actor: AuthenticatedCitizen,
    export_id: uuid.UUID,
    settings: Settings,
    *,
    storage_gateway: StorageGateway | None = None,
    access_token: str | None = None,
) -> ReportExportMetadataResponse:
    """Return metadata for an owned, non-expired export artifact."""
    return _artifact_to_metadata(
        _get_owned_artifact(
            actor,
            export_id,
            settings,
            storage_gateway=storage_gateway,
            access_token=access_token,
        )
    )


def download_export_artifact(
    actor: AuthenticatedCitizen,
    export_id: uuid.UUID,
    settings: Settings,
    *,
    storage_gateway: StorageGateway | None = None,
    access_token: str | None = None,
) -> StoredExportArtifact:
    """Return owned, non-expired export artifact bytes after re-checking permissions."""
    return _get_owned_artifact(
        actor,
        export_id,
        settings,
        storage_gateway=storage_gateway,
        access_token=access_token,
    )
