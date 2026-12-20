"""Repository protocol and PostgreSQL persistence for Phase 3 classification & dispatch."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Protocol
from uuid import UUID

import psycopg
from fastapi import HTTPException, status

from app.core.config import Settings, get_settings
from app.core.database import open_rls_transaction
from app.features.department_ai.classification_schemas import (
    CatalogueCategoryEntry,
    CatalogueDepartmentEntry,
    CatalogueJurisdictionEntry,
    CatalogueRoutingOverride,
    ClassificationCatalogue,
    ConfirmOrCorrectRoutingRequest,
    ConfirmOrCorrectRoutingResponse,
    DepartmentWorkItemRecord,
    GrievanceClassificationInput,
    GrievanceTriageRunRecord,
    StaffTriageDetailResponse,
    StaffTriageQueueResponse,
    TriageExecutionEventSummary,
)

TriageQueueFilter = Literal_Filter = str


def compute_catalogue_version(
    categories: list[CatalogueCategoryEntry],
    departments: list[CatalogueDepartmentEntry],
    jurisdictions: list[CatalogueJurisdictionEntry],
) -> str:
    payload = {
        "categories": [c.model_dump(mode="json") for c in categories],
        "departments": [d.model_dump(mode="json") for d in departments],
        "jurisdictions": [j.model_dump(mode="json") for j in jurisdictions],
    }
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return f"dbcat-{hashlib.sha256(raw).hexdigest()[:16]}"


class ClassificationRepository(Protocol):
    def load_catalogue(self, actor_user_id: UUID) -> ClassificationCatalogue: ...

    def load_grievance_for_classification(
        self, actor_user_id: UUID, ref_or_id: str
    ) -> GrievanceClassificationInput: ...

    def get_existing_triage_by_idempotency(
        self, actor_user_id: UUID, idempotency_key: str
    ) -> GrievanceTriageRunRecord | None: ...

    def save_triage_and_dispatch(
        self,
        actor_user_id: UUID,
        *,
        grievance_id: UUID,
        idempotency_key: str,
        classification_status: str,
        provider_name: str | None,
        model_name: str | None,
        prompt_version: str,
        catalogue_version: str,
        recommended_category_id: str | None,
        recommended_subcategory: str | None,
        recommended_department_id: UUID | None,
        recommended_department_code: str | None,
        recommended_jurisdiction_id: UUID | None,
        recommended_jurisdiction_code: str | None,
        recommended_priority: str | None,
        confidence: float | None,
        confidence_band: str | None,
        rationale: str,
        uncertainty_reasons: list[str],
        missing_details: list[str],
        validation_outcome: str,
        validation_errors: list[str],
        requires_human_review: bool,
        review_reasons: list[str],
        eligible_for_dispatch: bool,
        error_code: str | None = None,
        error_detail: str | None = None,
    ) -> tuple[UUID, str, UUID | None, bool]: ...

    def list_staff_triage_queue(
        self,
        actor_user_id: UUID,
        *,
        filter_mode: str = "all",
        department_id: UUID | None = None,
    ) -> StaffTriageQueueResponse: ...

    def get_staff_triage_detail(
        self, actor_user_id: UUID, ref_or_id: str
    ) -> StaffTriageDetailResponse: ...

    def apply_staff_routing_decision(
        self,
        actor_user_id: UUID,
        ref_or_id: str,
        payload: ConfirmOrCorrectRoutingRequest,
    ) -> ConfirmOrCorrectRoutingResponse: ...

    def retry_employee_dispatch(
        self, actor_user_id: UUID, ref_or_id: str
    ) -> tuple[UUID, str, UUID | None, UUID | None, UUID | None]: ...


def _load_catalogue_in_conn(conn: Any) -> ClassificationCatalogue:
    jur_rows = conn.execute(
        """
        SELECT j.id, j.jurisdiction_code, j.name, j.jurisdiction_level
        FROM app.jurisdictions j
        WHERE j.jurisdiction_code = 'DISTRICT-NAGPUR'
           OR j.parent_jurisdiction_id = (
               SELECT id FROM app.jurisdictions
               WHERE jurisdiction_code = 'DISTRICT-NAGPUR' LIMIT 1
           )
        ORDER BY j.jurisdiction_code ASC
        """
    ).fetchall()
    jurisdictions = [
        CatalogueJurisdictionEntry(
            id=r[0],
            jurisdiction_code=str(r[1]),
            name=str(r[2]),
            jurisdiction_level=str(r[3]),
        )
        for r in jur_rows
    ]

    dj_rows = conn.execute(
        "SELECT department_id, jurisdiction_id FROM app.department_jurisdictions"
    ).fetchall()
    dept_jurs: dict[UUID, list[UUID]] = {}
    for dep_id, jur_id in dj_rows:
        dept_jurs.setdefault(dep_id, []).append(jur_id)

    has_split_tables = bool(
        conn.execute(
            "SELECT to_regclass('app.department_routing_overrides') IS NOT NULL"
        ).fetchone()[0]
    )

    if has_split_tables:
        dept_rows = conn.execute(
            """
            SELECT d.id, d.source_department_id, d.department_name, d.service_scope
            FROM app.departments d
            WHERE d.is_active = true
            ORDER BY d.source_department_id ASC
            """
        ).fetchall()
    else:
        dept_rows = conn.execute(
            """
            SELECT d.id, d.source_department_id, d.department_name, d.service_scope
            FROM app.departments d
            ORDER BY d.source_department_id ASC
            """
        ).fetchall()
    departments = [
        CatalogueDepartmentEntry(
            department_id=r[0],
            source_department_id=str(r[1]),
            department_name=str(r[2]),
            service_scope=str(r[3] or ""),
            jurisdiction_ids=sorted(dept_jurs.get(r[0], []), key=str),
        )
        for r in dept_rows
    ]

    if has_split_tables:
        cat_rows = conn.execute(
            """
            SELECT
                cm.category_id,
                cm.category_name,
                cm.subcategory,
                COALESCE(ov.target_department_id, cm.responsible_department_id) AS eff_dept_id,
                eff_d.source_department_id,
                eff_d.department_name,
                eff_d.service_scope,
                cm.sla_days,
                cm.sensitive,
                cm.identity_hiding,
                cm.default_priority,
                cm.auto_resolution_allowed,
                cm.policy_note
            FROM app.category_master cm
            LEFT JOIN LATERAL (
                SELECT o.target_department_id
                FROM app.department_routing_overrides o
                WHERE o.category_id = cm.category_id
                  AND o.is_active = true
                  AND o.effective_from <= now()
                  AND o.jurisdiction_id IS NULL
                ORDER BY o.effective_from DESC
                LIMIT 1
            ) ov ON true
            JOIN app.departments eff_d
              ON eff_d.id = COALESCE(ov.target_department_id, cm.responsible_department_id)
            ORDER BY cm.category_id ASC
            """
        ).fetchall()
    else:
        cat_rows = conn.execute(
            """
            SELECT
                cm.category_id,
                cm.category_name,
                cm.subcategory,
                cm.responsible_department_id,
                cm.source_department_id,
                d.department_name,
                d.service_scope,
                cm.sla_days,
                cm.sensitive,
                cm.identity_hiding,
                cm.default_priority,
                cm.auto_resolution_allowed,
                cm.policy_note
            FROM app.category_master cm
            JOIN app.departments d ON d.id = cm.responsible_department_id
            ORDER BY cm.category_id ASC
            """
        ).fetchall()
    categories = [
        CatalogueCategoryEntry(
            category_id=str(r[0]),
            category_name=str(r[1]),
            subcategory=str(r[2]),
            responsible_department_id=r[3],
            source_department_id=str(r[4]),
            department_name=str(r[5]),
            service_scope=str(r[6] or ""),
            sla_days=int(r[7]),
            sensitive=bool(r[8]),
            identity_hiding=bool(r[9]),
            default_priority=r[10],
            auto_resolution_allowed=bool(r[11]),
            policy_note=str(r[12] or ""),
        )
        for r in cat_rows
    ]

    routing_overrides: list[CatalogueRoutingOverride] = []
    if has_split_tables:
        ov_rows = conn.execute(
            """
            SELECT category_id, jurisdiction_id, target_department_id, effective_from
            FROM app.department_routing_overrides
            WHERE is_active = true
              AND effective_from <= now()
            ORDER BY effective_from DESC
            """
        ).fetchall()
        routing_overrides = [
            CatalogueRoutingOverride(
                category_id=str(orow[0]),
                jurisdiction_id=orow[1],
                target_department_id=orow[2],
                effective_from=orow[3],
            )
            for orow in ov_rows
        ]

    return ClassificationCatalogue(
        catalogue_version=compute_catalogue_version(categories, departments, jurisdictions),
        categories=categories,
        departments=departments,
        jurisdictions=jurisdictions,
        routing_overrides=routing_overrides,
    )


def _row_to_triage_run(row: tuple[Any, ...]) -> GrievanceTriageRunRecord:
    return GrievanceTriageRunRecord(
        id=row[0],
        grievance_id=row[1],
        tracking_ref=str(row[2]),
        grievance_title=str(row[3]),
        grievance_status=str(row[4]),
        grievance_version=int(row[5]),
        current_category_id=str(row[6]),
        current_department_id=row[7],
        current_department_code=row[8],
        current_department_name=row[9],
        current_jurisdiction_id=row[10],
        current_jurisdiction_name=row[11],
        is_sensitive=bool(row[12]),
        identity_hiding=bool(row[13]),
        workflow_run_id=row[14],
        workflow_job_id=row[15],
        correlation_id=row[16],
        idempotency_key=str(row[17]),
        classification_status=row[18],
        provider_name=row[19],
        model_name=row[20],
        prompt_version=str(row[21]),
        catalogue_version=str(row[22]),
        policy_version=str(row[23]),
        recommended_category_id=row[24],
        recommended_subcategory=row[25],
        recommended_department_id=row[26],
        recommended_department_code=row[27],
        recommended_jurisdiction_id=row[28],
        recommended_jurisdiction_code=row[29],
        recommended_priority=row[30],
        confidence=float(row[31]) if row[31] is not None else None,
        confidence_band=row[32],
        rationale=str(row[33] or ""),
        uncertainty_reasons=list(row[34] or []),
        missing_details=list(row[35] or []),
        validation_outcome=row[36],
        validation_errors=list(row[37] or []),
        requires_human_review=bool(row[38]),
        review_reasons=list(row[39] or []),
        dispatch_status=row[40],
        target_department_agent_id=row[41],
        target_agent_revision_id=row[42],
        dispatched_work_item_id=row[43],
        human_review_status=row[44],
        reviewed_by_user_id=row[45],
        reviewed_at=row[46],
        review_note=row[47],
        error_code=row[48],
        error_detail=row[49],
        created_at=row[50],
        updated_at=row[51],
    )


def _row_to_work_item(row: tuple[Any, ...]) -> DepartmentWorkItemRecord:
    return DepartmentWorkItemRecord(
        id=row[0],
        grievance_id=row[1],
        triage_run_id=row[2],
        department_id=row[3],
        department_agent_id=row[4],
        pinned_revision_id=row[5],
        workflow_run_id=row[6],
        workflow_job_id=row[7],
        jurisdiction_id=row[8],
        priority=row[9],
        status=row[10],
        blocked_reason=row[11],
        safe_summary=str(row[12] or ""),
        created_at=row[13],
        updated_at=row[14],
    )


_TRIAGE_SELECT_SQL = """
SELECT
    tr.id,
    tr.grievance_id,
    g.tracking_ref,
    g.title,
    g.status,
    tr.grievance_version,
    g.category_id,
    g.department_id,
    d.source_department_id,
    d.department_name,
    g.jurisdiction_id,
    j.name,
    g.is_sensitive,
    g.identity_hiding,
    tr.workflow_run_id,
    tr.workflow_job_id,
    tr.correlation_id,
    tr.idempotency_key,
    tr.classification_status,
    tr.provider_name,
    tr.model_name,
    tr.prompt_version,
    tr.catalogue_version,
    tr.policy_version,
    tr.recommended_category_id,
    tr.recommended_subcategory,
    tr.recommended_department_id,
    tr.recommended_department_code,
    tr.recommended_jurisdiction_id,
    tr.recommended_jurisdiction_code,
    tr.recommended_priority,
    tr.confidence,
    tr.confidence_band,
    tr.rationale,
    tr.uncertainty_reasons,
    tr.missing_details,
    tr.validation_outcome,
    tr.validation_errors,
    tr.requires_human_review,
    tr.review_reasons,
    tr.dispatch_status,
    tr.target_department_agent_id,
    tr.target_agent_revision_id,
    tr.dispatched_work_item_id,
    tr.human_review_status,
    tr.reviewed_by_user_id,
    tr.reviewed_at,
    tr.review_note,
    tr.error_code,
    tr.error_detail,
    tr.created_at,
    tr.updated_at
FROM app.grievance_triage_runs tr
JOIN app.grievances g ON g.id = tr.grievance_id
JOIN app.departments d ON d.id = g.department_id
LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
"""


class PostgresClassificationRepository:
    """PostgreSQL RLS-enforced repository for Phase 3 classification & dispatch."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @staticmethod
    def _require_staff_or_admin(conn: Any, actor_user_id: UUID) -> None:
        is_admin = bool(
            conn.execute("SELECT app.is_platform_admin(%s)", (str(actor_user_id),)).fetchone()[0]
        )
        if is_admin:
            return
        staff = conn.execute(
            """
            SELECT 1 FROM app.staff_assignments
            WHERE user_id = %s AND is_active = true AND role IN ('officer', 'supervisor', 'admin')
            LIMIT 1
            """,
            (str(actor_user_id),),
        ).fetchone()
        if staff is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Active officer, supervisor, or admin assignment required.",
            )

    @staticmethod
    def _map_pg_error(exc: Exception) -> HTTPException:
        msg = getattr(getattr(exc, "diag", None), "message_primary", None) or str(exc)
        if isinstance(exc, psycopg.errors.InsufficientPrivilege):
            return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=msg)
        if isinstance(exc, psycopg.errors.NoDataFound):
            return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        if isinstance(exc, psycopg.errors.SerializationFailure):
            return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=msg)
        if isinstance(exc, psycopg.errors.InvalidParameterValue):
            return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=msg)
        return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=msg)

    def load_catalogue(self, actor_user_id: UUID) -> ClassificationCatalogue:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            return _load_catalogue_in_conn(conn)

    def load_grievance_for_classification(
        self, actor_user_id: UUID, ref_or_id: str
    ) -> GrievanceClassificationInput:
        cleaned = ref_or_id.strip()
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            self._require_staff_or_admin(conn, actor_user_id)
            try:
                g_uuid = UUID(cleaned)
                where_sql, lookup_val = "g.id = %s", str(g_uuid)
            except ValueError:
                where_sql, lookup_val = "UPPER(g.tracking_ref) = UPPER(%s)", cleaned
            row = conn.execute(
                f"""
                SELECT
                    g.id, g.tracking_ref, g.version, g.title,
                    COALESCE(pd.raw_complaint_text, g.public_summary),
                    g.broad_taluka, g.broad_locality,
                    g.category_id, g.department_id, g.jurisdiction_id,
                    g.is_sensitive, g.identity_hiding, g.preferred_language
                FROM app.grievances g
                LEFT JOIN app.grievance_private_details pd ON pd.grievance_id = g.id
                WHERE {where_sql}
                LIMIT 1
                """,
                (lookup_val,),
            ).fetchone()
            if row is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Grievance not found or outside authorized staff scope.",
                )
            return GrievanceClassificationInput(
                grievance_id=row[0],
                tracking_ref=str(row[1]),
                grievance_version=int(row[2]),
                title=str(row[3]),
                description=str(row[4] or ""),
                broad_taluka=row[5],
                broad_locality=row[6],
                submitted_category_id=str(row[7]),
                submitted_department_id=row[8],
                submitted_jurisdiction_id=row[9],
                is_sensitive=bool(row[10]),
                identity_hiding=bool(row[11]),
                preferred_language=str(row[12] or "en"),
            )

    def get_existing_triage_by_idempotency(
        self, actor_user_id: UUID, idempotency_key: str
    ) -> GrievanceTriageRunRecord | None:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            row = conn.execute(
                _TRIAGE_SELECT_SQL + " WHERE tr.idempotency_key = %s LIMIT 1",
                (idempotency_key,),
            ).fetchone()
            return _row_to_triage_run(row) if row else None

    def save_triage_and_dispatch(
        self,
        actor_user_id: UUID,
        *,
        grievance_id: UUID,
        idempotency_key: str,
        classification_status: str,
        provider_name: str | None,
        model_name: str | None,
        prompt_version: str,
        catalogue_version: str,
        recommended_category_id: str | None,
        recommended_subcategory: str | None,
        recommended_department_id: UUID | None,
        recommended_department_code: str | None,
        recommended_jurisdiction_id: UUID | None,
        recommended_jurisdiction_code: str | None,
        recommended_priority: str | None,
        confidence: float | None,
        confidence_band: str | None,
        rationale: str,
        uncertainty_reasons: list[str],
        missing_details: list[str],
        validation_outcome: str,
        validation_errors: list[str],
        requires_human_review: bool,
        review_reasons: list[str],
        eligible_for_dispatch: bool,
        error_code: str | None = None,
        error_detail: str | None = None,
    ) -> tuple[UUID, str, UUID | None, bool]:
        try:
            with open_rls_transaction(actor_user_id, self._settings) as conn:
                row = conn.execute(
                    """
                    SELECT triage_run_id, dispatch_status, work_item_id, deduplicated
                    FROM app.record_grievance_triage_result(
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s::jsonb, %s, %s::jsonb,
                        %s, %s, %s
                    )
                    """,
                    (
                        str(grievance_id),
                        idempotency_key,
                        classification_status,
                        provider_name,
                        model_name,
                        prompt_version,
                        catalogue_version,
                        recommended_category_id,
                        recommended_subcategory,
                        str(recommended_department_id) if recommended_department_id else None,
                        recommended_department_code,
                        str(recommended_jurisdiction_id) if recommended_jurisdiction_id else None,
                        recommended_jurisdiction_code,
                        recommended_priority,
                        confidence,
                        confidence_band,
                        rationale,
                        json.dumps(uncertainty_reasons),
                        json.dumps(missing_details),
                        validation_outcome,
                        json.dumps(validation_errors),
                        requires_human_review,
                        json.dumps(review_reasons),
                        eligible_for_dispatch,
                        error_code,
                        error_detail,
                    ),
                ).fetchone()
                assert row is not None
                return row[0], str(row[1]), row[2], bool(row[3])
        except (
            psycopg.errors.InsufficientPrivilege,
            psycopg.errors.NoDataFound,
            psycopg.errors.SerializationFailure,
            psycopg.errors.InvalidParameterValue,
        ) as exc:
            raise self._map_pg_error(exc) from exc

    def list_staff_triage_queue(
        self,
        actor_user_id: UUID,
        *,
        filter_mode: str = "all",
        department_id: UUID | None = None,
    ) -> StaffTriageQueueResponse:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            self._require_staff_or_admin(conn, actor_user_id)
            clauses: list[str] = ["TRUE"]
            params: list[Any] = []
            if department_id is not None:
                clauses.append("(g.department_id = %s OR tr.recommended_department_id = %s)")
                params.extend([str(department_id), str(department_id)])
            if filter_mode == "needs_review":
                clauses.append("tr.requires_human_review = true")
            elif filter_mode == "dispatched":
                clauses.append("tr.dispatch_status = 'DISPATCHED_TO_EMPLOYEE'")
            elif filter_mode == "failed":
                clauses.append(
                    "(tr.classification_status = 'FAILED' OR tr.dispatch_status IN "
                    "('EMPLOYEE_MISSING', 'EMPLOYEE_UNPUBLISHED', 'EMPLOYEE_PAUSED', "
                    "'EMPLOYEE_SCOPE_MISMATCH', 'FAILED'))"
                )
            rows = conn.execute(
                _TRIAGE_SELECT_SQL
                + " WHERE "
                + " AND ".join(clauses)
                + " ORDER BY tr.created_at DESC LIMIT 100",
                params,
            ).fetchall()

            wi_rows = conn.execute(
                """
                SELECT id, grievance_id, triage_run_id, department_id, department_agent_id,
                       pinned_revision_id, workflow_run_id, workflow_job_id, jurisdiction_id,
                       priority, status, blocked_reason, safe_summary, created_at, updated_at
                FROM app.department_ai_work_items
                ORDER BY created_at DESC
                LIMIT 100
                """
            ).fetchall()

            catalogue = _load_catalogue_in_conn(conn)
            return StaffTriageQueueResponse(
                items=[_row_to_triage_run(r) for r in rows],
                work_items=[_row_to_work_item(w) for w in wi_rows],
                catalogue=catalogue,
            )

    def get_staff_triage_detail(
        self, actor_user_id: UUID, ref_or_id: str
    ) -> StaffTriageDetailResponse:
        cleaned = ref_or_id.strip()
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            self._require_staff_or_admin(conn, actor_user_id)
            try:
                g_uuid = UUID(cleaned)
                where_sql, lookup_val = "g.id = %s", str(g_uuid)
            except ValueError:
                where_sql, lookup_val = "UPPER(g.tracking_ref) = UPPER(%s)", cleaned

            g_row = conn.execute(
                f"SELECT id FROM app.grievances g WHERE {where_sql} LIMIT 1",
                (lookup_val,),
            ).fetchone()
            if g_row is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Grievance not found or outside authorized staff scope.",
                )
            gid = g_row[0]
            t_row = conn.execute(
                _TRIAGE_SELECT_SQL
                + " WHERE tr.grievance_id = %s ORDER BY tr.created_at DESC LIMIT 1",
                (str(gid),),
            ).fetchone()
            triage_rec = _row_to_triage_run(t_row) if t_row else None

            wi_row = conn.execute(
                """
                SELECT id, grievance_id, triage_run_id, department_id, department_agent_id,
                       pinned_revision_id, workflow_run_id, workflow_job_id, jurisdiction_id,
                       priority, status, blocked_reason, safe_summary, created_at, updated_at
                FROM app.department_ai_work_items
                WHERE grievance_id = %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (str(gid),),
            ).fetchone()
            work_item = _row_to_work_item(wi_row) if wi_row else None

            ev_rows = conn.execute(
                """
                SELECT seq_id, event_type, actor_kind, occurred_at, safe_payload
                FROM app.execution_events
                WHERE grievance_id = %s
                ORDER BY seq_id ASC
                """,
                (str(gid),),
            ).fetchall()
            events = [
                TriageExecutionEventSummary(
                    seq_id=int(e[0]),
                    event_type=str(e[1]),
                    actor_kind=str(e[2]),
                    occurred_at=e[3],
                    safe_payload=dict(e[4] or {}),
                )
                for e in ev_rows
            ]
            catalogue = _load_catalogue_in_conn(conn)
            return StaffTriageDetailResponse(
                triage_run=triage_rec,
                work_item=work_item,
                execution_events=events,
                catalogue=catalogue,
            )

    def apply_staff_routing_decision(
        self,
        actor_user_id: UUID,
        ref_or_id: str,
        payload: ConfirmOrCorrectRoutingRequest,
    ) -> ConfirmOrCorrectRoutingResponse:
        try:
            with open_rls_transaction(actor_user_id, self._settings) as conn:
                self._require_staff_or_admin(conn, actor_user_id)
                row = conn.execute(
                    """
                    SELECT grievance_id, tracking_ref, category_id, department_id,
                           jurisdiction_id, priority, is_sensitive, identity_hiding,
                           status, version, dispatch_status, work_item_id
                    FROM app.apply_grievance_routing_review(
                        %s, %s, %s, %s, %s, %s, %s
                    )
                    """,
                    (
                        ref_or_id.strip(),
                        payload.action,
                        payload.category_id,
                        str(payload.jurisdiction_id) if payload.jurisdiction_id else None,
                        payload.priority,
                        payload.review_note,
                        payload.expected_version,
                    ),
                ).fetchone()
                if row is None:
                    raise HTTPException(status_code=404, detail="Grievance not found.")
                return ConfirmOrCorrectRoutingResponse(
                    grievance_id=row[0],
                    tracking_ref=str(row[1]),
                    category_id=str(row[2]),
                    department_id=row[3],
                    jurisdiction_id=row[4],
                    priority=row[5],
                    is_sensitive=bool(row[6]),
                    identity_hiding=bool(row[7]),
                    status=str(row[8]),
                    version=int(row[9]),
                    dispatch_status=row[10],
                    work_item_id=row[11],
                )
        except (
            psycopg.errors.InsufficientPrivilege,
            psycopg.errors.NoDataFound,
            psycopg.errors.SerializationFailure,
            psycopg.errors.InvalidParameterValue,
        ) as exc:
            raise self._map_pg_error(exc) from exc

    def retry_employee_dispatch(
        self, actor_user_id: UUID, ref_or_id: str
    ) -> tuple[UUID, str, UUID | None, UUID | None, UUID | None]:
        try:
            with open_rls_transaction(actor_user_id, self._settings) as conn:
                self._require_staff_or_admin(conn, actor_user_id)
                row = conn.execute(
                    """
                    SELECT grievance_id, dispatch_status, target_agent_id,
                           target_revision_id, work_item_id
                    FROM app.retry_grievance_employee_dispatch(%s)
                    """,
                    (ref_or_id.strip(),),
                ).fetchone()
                assert row is not None
                return row[0], str(row[1]), row[2], row[3], row[4]
        except (
            psycopg.errors.InsufficientPrivilege,
            psycopg.errors.NoDataFound,
        ) as exc:
            raise self._map_pg_error(exc) from exc
