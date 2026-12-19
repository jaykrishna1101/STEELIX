"""Tests for Phase 3 Department AI classification, policy validation, and dispatch."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from fastapi import HTTPException, status
from fastapi.testclient import TestClient

from app.api.v1.citizen import get_intake_classifier
from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.department_ai.classification_schemas import (
    CatalogueCategoryEntry,
    CatalogueDepartmentEntry,
    CatalogueJurisdictionEntry,
    ClassificationCatalogue,
    ConfirmOrCorrectRoutingRequest,
    ConfirmOrCorrectRoutingResponse,
    DepartmentWorkItemRecord,
    GrievanceClassificationInput,
    GrievanceTriageRunRecord,
    PriorityLevel,
    StaffTriageDetailResponse,
    StaffTriageQueueResponse,
    TriageExecutionEventSummary,
)
from app.features.department_ai.classification_service import (
    GrievanceClassificationService,
)
from app.features.department_ai.model_client import (
    ModelRuntimeError,
    ModelTurnMessage,
    ModelTurnResponse,
    ToolSchemaSpec,
)
from app.features.department_ai.router import get_grievance_classification_service
from app.main import create_app

_DEPT_ROADS = UUID("10000000-0000-0000-0000-000000000001")
_DEPT_WATER = UUID("10000000-0000-0000-0000-000000000002")
_DEPT_PARKS = UUID("10000000-0000-0000-0000-000000000003")

_JUR_CENTRAL = UUID("20000000-0000-0000-0000-000000000001")
_JUR_NORTH = UUID("20000000-0000-0000-0000-000000000002")
_JUR_WARDHA = UUID("20000000-0000-0000-0000-000000000003")

_CITIZEN_ID = UUID("30000000-0000-0000-0000-000000000001")
_ROADS_OFFICER_ID = UUID("30000000-0000-0000-0000-000000000002")
_PARKS_OFFICER_ID = UUID("30000000-0000-0000-0000-000000000003")
_WATER_NORTH_OFFICER_ID = UUID("30000000-0000-0000-0000-000000000004")
_ADMIN_ID = UUID("30000000-0000-0000-0000-000000000009")


@dataclass
class _EmployeeConfigState:
    agent_id: UUID
    department_id: UUID
    status: str  # draft | active | paused
    published_revision_id: UUID | None
    scope_mode: str = "all_jurisdictions"
    jurisdiction_ids: list[UUID] = field(default_factory=list)


@dataclass
class _GrievanceRow:
    id: UUID
    citizen_user_id: UUID
    tracking_ref: str
    title: str
    description: str
    broad_taluka: str | None
    broad_locality: str | None
    category_id: str
    department_id: UUID
    jurisdiction_id: UUID | None
    priority: PriorityLevel
    status: str
    version: int
    is_sensitive: bool
    identity_hiding: bool
    auto_resolution_allowed: bool
    assigned_officer_id: UUID | None = None
    preferred_language: str = "en"


class _StatefulPhase3Repo:
    """Isolated stateful test repository enforcing exact DB trigger, RLS, & dispatch invariants."""

    def __init__(self) -> None:
        self.categories: list[CatalogueCategoryEntry] = [
            CatalogueCategoryEntry(
                category_id="CAT-ROADS-01",
                category_name="Roads",
                subcategory="Road Surface Damage",
                responsible_department_id=_DEPT_ROADS,
                source_department_id="DEPT-ROADS",
                department_name="Roads & Highways",
                service_scope="Arterial roads and potholes",
                sla_days=5,
                sensitive=False,
                identity_hiding=False,
                default_priority="MEDIUM",
                auto_resolution_allowed=True,
                policy_note="Public Works SLA: 5 days",
            ),
            CatalogueCategoryEntry(
                category_id="CAT-WATER-01",
                category_name="Water",
                subcategory="Contaminated Supply",
                responsible_department_id=_DEPT_WATER,
                source_department_id="DEPT-WATER",
                department_name="Water Supply",
                service_scope="Drinking water pipelines and testing",
                sla_days=2,
                sensitive=True,
                identity_hiding=True,
                default_priority="HIGH",
                auto_resolution_allowed=False,
                policy_note="Sensitive public health review required",
            ),
        ]
        self.departments: list[CatalogueDepartmentEntry] = [
            CatalogueDepartmentEntry(
                department_id=_DEPT_ROADS,
                source_department_id="DEPT-ROADS",
                department_name="Roads & Highways",
                service_scope="Arterial roads and potholes",
                jurisdiction_ids=[_JUR_CENTRAL, _JUR_NORTH],
            ),
            CatalogueDepartmentEntry(
                department_id=_DEPT_WATER,
                source_department_id="DEPT-WATER",
                department_name="Water Supply",
                service_scope="Drinking water pipelines and testing",
                jurisdiction_ids=[_JUR_CENTRAL, _JUR_NORTH, _JUR_WARDHA],
            ),
        ]
        self.jurisdictions: list[CatalogueJurisdictionEntry] = [
            CatalogueJurisdictionEntry(
                id=_JUR_CENTRAL,
                jurisdiction_code="NANDED-CENTRAL",
                name="Nanded Central",
                jurisdiction_level="zone",
            ),
            CatalogueJurisdictionEntry(
                id=_JUR_NORTH,
                jurisdiction_code="NANDED-NORTH",
                name="Nanded North",
                jurisdiction_level="zone",
            ),
            CatalogueJurisdictionEntry(
                id=_JUR_WARDHA,
                jurisdiction_code="WARDHA-GENERAL",
                name="Wardha General",
                jurisdiction_level="district",
            ),
        ]
        self.staff_roles: dict[UUID, dict[str, Any]] = {
            _ROADS_OFFICER_ID: {
                "role": "officer",
                "department_id": _DEPT_ROADS,
                "jurisdiction_id": None,
            },
            _PARKS_OFFICER_ID: {
                "role": "officer",
                "department_id": _DEPT_PARKS,
                "jurisdiction_id": None,
            },
            _WATER_NORTH_OFFICER_ID: {
                "role": "officer",
                "department_id": _DEPT_WATER,
                "jurisdiction_id": _JUR_NORTH,
            },
            _ADMIN_ID: {
                "role": "admin",
                "department_id": None,
                "jurisdiction_id": None,
            },
        }
        self.employees: dict[UUID, _EmployeeConfigState] = {
            _DEPT_ROADS: _EmployeeConfigState(
                agent_id=UUID("40000000-0000-0000-0000-000000000001"),
                department_id=_DEPT_ROADS,
                status="active",
                published_revision_id=UUID("50000000-0000-0000-0000-000000000001"),
                scope_mode="all_jurisdictions",
            )
        }
        self.grievances: dict[UUID, _GrievanceRow] = {}
        self.triage_runs: list[GrievanceTriageRunRecord] = []
        self.work_items: list[DepartmentWorkItemRecord] = []
        self.events: dict[UUID, list[TriageExecutionEventSummary]] = {}
        self._seq = 0

    def add_dynamic_parks_catalogue(
        self, *, employee_state: _EmployeeConfigState | None = None
    ) -> None:
        self.departments.append(
            CatalogueDepartmentEntry(
                department_id=_DEPT_PARKS,
                source_department_id="DEPT-PARKS",
                department_name="Parks & Urban Forestry",
                service_scope="Parks, fallen trees, playground safety",
                jurisdiction_ids=[_JUR_CENTRAL],
            )
        )
        self.categories.append(
            CatalogueCategoryEntry(
                category_id="CAT-PARKS-01",
                category_name="Parks",
                subcategory="Playground Equipment & Fallen Trees",
                responsible_department_id=_DEPT_PARKS,
                source_department_id="DEPT-PARKS",
                department_name="Parks & Urban Forestry",
                service_scope="Parks, fallen trees, playground safety",
                sla_days=4,
                sensitive=False,
                identity_hiding=False,
                default_priority="MEDIUM",
                auto_resolution_allowed=True,
                policy_note="Parks SLA: 4 days",
            )
        )
        if employee_state is not None:
            self.employees[_DEPT_PARKS] = employee_state

    def seed_grievance(
        self,
        *,
        grievance_id: UUID | None = None,
        tracking_ref: str = "LS-2026-P3TEST1",
        title: str,
        description: str,
        category_id: str = "CAT-ROADS-01",
        jurisdiction_id: UUID | None = _JUR_CENTRAL,
        broad_taluka: str | None = "Nanded",
        broad_locality: str | None = "Central",
        is_sensitive: bool = False,
        identity_hiding: bool = False,
    ) -> _GrievanceRow:
        gid = grievance_id or uuid.uuid4()
        cat = {c.category_id: c for c in self.categories}[category_id]
        row = _GrievanceRow(
            id=gid,
            citizen_user_id=_CITIZEN_ID,
            tracking_ref=tracking_ref,
            title=title,
            description=description,
            broad_taluka=broad_taluka,
            broad_locality=broad_locality,
            category_id=cat.category_id,
            department_id=cat.responsible_department_id,
            jurisdiction_id=jurisdiction_id,
            priority=cat.default_priority,
            status="SUBMITTED",
            version=1,
            is_sensitive=is_sensitive or cat.sensitive,
            identity_hiding=identity_hiding or cat.identity_hiding,
            auto_resolution_allowed=cat.auto_resolution_allowed,
        )
        self.grievances[gid] = row
        return row

    def _emit(
        self, gid: UUID, event_type: str, actor_kind: str, safe_payload: dict[str, Any]
    ) -> None:
        self._seq += 1
        self.events.setdefault(gid, []).append(
            TriageExecutionEventSummary(
                seq_id=self._seq,
                event_type=event_type,
                actor_kind=actor_kind,
                occurred_at=datetime.now(UTC),
                safe_payload=safe_payload,
            )
        )

    def _require_staff(self, actor_user_id: UUID) -> dict[str, Any]:
        info = self.staff_roles.get(actor_user_id)
        if not info:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Active officer, supervisor, or admin role is required.",
            )
        return info

    def _can_access_grievance(self, actor_user_id: UUID, g: _GrievanceRow) -> bool:
        if actor_user_id == g.citizen_user_id:
            return True
        staff = self.staff_roles.get(actor_user_id)
        if not staff:
            return False
        if staff["role"] == "admin":
            return True
        if staff["department_id"] != g.department_id:
            return False
        if (
            staff["jurisdiction_id"]
            and g.jurisdiction_id
            and staff["jurisdiction_id"] != g.jurisdiction_id
        ):
            return False
        if g.is_sensitive and g.assigned_officer_id != actor_user_id:
            return False
        return True

    def _locate_grievance(self, actor_user_id: UUID, ref_or_id: str) -> _GrievanceRow:
        self._require_staff(actor_user_id)
        cleaned = ref_or_id.strip()
        target: _GrievanceRow | None = None
        for g in self.grievances.values():
            if str(g.id) == cleaned or g.tracking_ref.upper() == cleaned.upper():
                target = g
                break
        if target is None or not self._can_access_grievance(actor_user_id, target):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found or outside authorized staff scope.",
            )
        return target

    def load_catalogue(self, actor_user_id: UUID) -> ClassificationCatalogue:
        return ClassificationCatalogue(
            catalogue_version="dbcat-stateful-v1",
            categories=list(self.categories),
            departments=list(self.departments),
            jurisdictions=list(self.jurisdictions),
        )

    def load_grievance_for_classification(
        self, actor_user_id: UUID, ref_or_id: str
    ) -> GrievanceClassificationInput:
        g = self._locate_grievance(actor_user_id, ref_or_id)
        return GrievanceClassificationInput(
            grievance_id=g.id,
            tracking_ref=g.tracking_ref,
            grievance_version=g.version,
            title=g.title,
            description=g.description,
            broad_taluka=g.broad_taluka,
            broad_locality=g.broad_locality,
            submitted_category_id=g.category_id,
            submitted_department_id=g.department_id,
            submitted_jurisdiction_id=g.jurisdiction_id,
            is_sensitive=g.is_sensitive,
            identity_hiding=g.identity_hiding,
            preferred_language=g.preferred_language,
        )

    def get_existing_triage_by_idempotency(
        self, actor_user_id: UUID, idempotency_key: str
    ) -> GrievanceTriageRunRecord | None:
        for tr in self.triage_runs:
            if tr.idempotency_key == idempotency_key:
                g = self.grievances[tr.grievance_id]
                if not self._can_access_grievance(actor_user_id, g):
                    return None
                return tr
        return None

    def _dispatch_in_tx(
        self,
        *,
        g: _GrievanceRow,
        triage_run_id: UUID,
        target_dept_id: UUID,
        wf_run_id: UUID,
        safe_summary: str,
    ) -> tuple[str, UUID | None, UUID | None, UUID | None]:
        emp = self.employees.get(target_dept_id)
        blocked_reason: str | None = None
        if emp is None:
            d_status = "EMPLOYEE_MISSING"
            blocked_reason = "No AI employee configured for department."
        elif emp.status == "paused":
            d_status = "EMPLOYEE_PAUSED"
            blocked_reason = "Department AI employee is currently paused."
        elif emp.published_revision_id is None or emp.status != "active":
            d_status = "EMPLOYEE_UNPUBLISHED"
            blocked_reason = "Department AI employee has no active published revision."
        elif (
            emp.scope_mode == "selected_jurisdictions"
            and g.jurisdiction_id is not None
            and g.jurisdiction_id not in emp.jurisdiction_ids
        ):
            d_status = "EMPLOYEE_SCOPE_MISMATCH"
            blocked_reason = "Grievance jurisdiction is outside published employee scope."
        else:
            d_status = "DISPATCHED_TO_EMPLOYEE"

        wi = DepartmentWorkItemRecord(
            id=uuid.uuid4(),
            grievance_id=g.id,
            triage_run_id=triage_run_id,
            department_id=target_dept_id,
            department_agent_id=emp.agent_id if emp else None,
            pinned_revision_id=emp.published_revision_id
            if d_status == "DISPATCHED_TO_EMPLOYEE"
            else None,
            workflow_run_id=wf_run_id,
            workflow_job_id=uuid.uuid4(),
            jurisdiction_id=g.jurisdiction_id,
            priority=g.priority,
            status=(
                "QUEUED_FOR_EMPLOYEE"
                if d_status == "DISPATCHED_TO_EMPLOYEE"
                else "BLOCKED_EMPLOYEE_UNAVAILABLE"
            ),
            blocked_reason=blocked_reason,
            safe_summary=safe_summary[:300],
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        self.work_items.append(wi)
        self._emit(
            g.id,
            (
                "department_employee.work_dispatched"
                if d_status == "DISPATCHED_TO_EMPLOYEE"
                else "department_employee.dispatch_blocked"
            ),
            "system",
            {"dispatch_status": d_status, "work_item_id": str(wi.id)},
        )
        return (
            d_status,
            emp.agent_id if emp else None,
            emp.published_revision_id if d_status == "DISPATCHED_TO_EMPLOYEE" else None,
            wi.id,
        )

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
        g = self.grievances[grievance_id]
        for existing in self.triage_runs:
            if existing.idempotency_key == idempotency_key:
                return existing.id, existing.dispatch_status, existing.dispatched_work_item_id, True

        review_req = requires_human_review or g.is_sensitive or g.identity_hiding
        triage_id = uuid.uuid4()
        wf_run_id = uuid.uuid4()
        wf_job_id = uuid.uuid4()
        corr_id = uuid.uuid4()
        now = datetime.now(UTC)

        d_status = "NOT_ELIGIBLE"
        agent_id: UUID | None = None
        rev_id: UUID | None = None
        wi_id: UUID | None = None

        if eligible_for_dispatch and not review_req and recommended_department_id is not None:
            d_status, agent_id, rev_id, wi_id = self._dispatch_in_tx(
                g=g,
                triage_run_id=triage_id,
                target_dept_id=recommended_department_id,
                wf_run_id=wf_run_id,
                safe_summary=rationale,
            )
            g.status = "ROUTED" if d_status == "DISPATCHED_TO_EMPLOYEE" else "TRIAGE_PENDING"
        else:
            g.status = "TRIAGE_PENDING"

        self._emit(
            g.id,
            "grievance.classification_completed",
            "system",
            {
                "triage_run_id": str(triage_id),
                "classification_status": classification_status,
                "validation_outcome": validation_outcome,
                "requires_human_review": review_req,
                "dispatch_status": d_status,
            },
        )

        dept_map = {d.department_id: d for d in self.departments}
        jur_map = {j.id: j for j in self.jurisdictions}
        cur_dept = dept_map[g.department_id]
        cur_jur = jur_map.get(g.jurisdiction_id) if g.jurisdiction_id else None

        rec = GrievanceTriageRunRecord(
            id=triage_id,
            grievance_id=g.id,
            tracking_ref=g.tracking_ref,
            grievance_title=g.title,
            grievance_status=g.status,
            grievance_version=g.version,
            current_category_id=g.category_id,
            current_department_id=g.department_id,
            current_department_code=cur_dept.source_department_id,
            current_department_name=cur_dept.department_name,
            current_jurisdiction_id=g.jurisdiction_id,
            current_jurisdiction_name=cur_jur.name if cur_jur else None,
            is_sensitive=g.is_sensitive,
            identity_hiding=g.identity_hiding,
            workflow_run_id=wf_run_id,
            workflow_job_id=wf_job_id,
            correlation_id=corr_id,
            idempotency_key=idempotency_key,
            classification_status=classification_status,  # type: ignore[arg-type]
            provider_name=provider_name,
            model_name=model_name,
            prompt_version=prompt_version,
            catalogue_version=catalogue_version,
            policy_version="CATEGORY_MASTER_V1",
            recommended_category_id=recommended_category_id,
            recommended_subcategory=recommended_subcategory,
            recommended_department_id=recommended_department_id,
            recommended_department_code=recommended_department_code,
            recommended_jurisdiction_id=recommended_jurisdiction_id,
            recommended_jurisdiction_code=recommended_jurisdiction_code,
            recommended_priority=recommended_priority,  # type: ignore[arg-type]
            confidence=confidence,
            confidence_band=confidence_band,  # type: ignore[arg-type]
            rationale=rationale,
            uncertainty_reasons=uncertainty_reasons,
            missing_details=missing_details,
            validation_outcome=validation_outcome,  # type: ignore[arg-type]
            validation_errors=validation_errors,
            requires_human_review=review_req,
            review_reasons=review_reasons,
            dispatch_status=d_status,  # type: ignore[arg-type]
            target_department_agent_id=agent_id,
            target_agent_revision_id=rev_id,
            dispatched_work_item_id=wi_id,
            human_review_status="PENDING" if review_req else "NONE",
            reviewed_by_user_id=None,
            reviewed_at=None,
            review_note=None,
            error_code=error_code,
            error_detail=error_detail,
            created_at=now,
            updated_at=now,
        )
        self.triage_runs.append(rec)
        return triage_id, d_status, wi_id, False

    def list_staff_triage_queue(
        self,
        actor_user_id: UUID,
        *,
        filter_mode: str = "all",
        department_id: UUID | None = None,
    ) -> StaffTriageQueueResponse:
        self._require_staff(actor_user_id)
        latest: dict[UUID, GrievanceTriageRunRecord] = {}
        for tr in self.triage_runs:
            g = self.grievances[tr.grievance_id]
            if not self._can_access_grievance(actor_user_id, g):
                continue
            if department_id and g.department_id != department_id:
                continue
            latest[g.id] = tr
        items = list(latest.values())
        if filter_mode == "needs_review":
            items = [
                i for i in items if i.requires_human_review and i.human_review_status == "PENDING"
            ]
        elif filter_mode == "dispatched":
            items = [i for i in items if i.dispatch_status == "DISPATCHED_TO_EMPLOYEE"]
        elif filter_mode == "failed":
            items = [
                i
                for i in items
                if i.classification_status == "FAILED"
                or i.dispatch_status not in ("NOT_ELIGIBLE", "DISPATCHED_TO_EMPLOYEE")
            ]
        visible_wi = [
            w
            for w in self.work_items
            if self._can_access_grievance(actor_user_id, self.grievances[w.grievance_id])
        ]
        return StaffTriageQueueResponse(
            items=items,
            work_items=visible_wi,
            catalogue=self.load_catalogue(actor_user_id),
        )

    def get_staff_triage_detail(
        self, actor_user_id: UUID, ref_or_id: str
    ) -> StaffTriageDetailResponse:
        g = self._locate_grievance(actor_user_id, ref_or_id)
        t_runs = [tr for tr in self.triage_runs if tr.grievance_id == g.id]
        wi = [w for w in self.work_items if w.grievance_id == g.id]
        return StaffTriageDetailResponse(
            triage_run=t_runs[-1] if t_runs else None,
            work_item=wi[-1] if wi else None,
            execution_events=list(self.events.get(g.id, [])),
            catalogue=self.load_catalogue(actor_user_id),
        )

    def apply_staff_routing_decision(
        self,
        actor_user_id: UUID,
        ref_or_id: str,
        payload: ConfirmOrCorrectRoutingRequest,
    ) -> ConfirmOrCorrectRoutingResponse:
        g = self._locate_grievance(actor_user_id, ref_or_id)
        if payload.expected_version is not None and g.version != payload.expected_version:
            raise HTTPException(status_code=409, detail="Grievance version conflict.")
        t_runs = [tr for tr in self.triage_runs if tr.grievance_id == g.id]
        latest = t_runs[-1] if t_runs else None
        target_cat_id = (
            payload.category_id
            or (latest.recommended_category_id if latest and payload.action == "confirm" else None)
            or g.category_id
        )
        cat_map = {c.category_id: c for c in self.categories}
        if target_cat_id not in cat_map:
            raise HTTPException(status_code=400, detail="Unknown category_id.")
        cat = cat_map[target_cat_id]
        # Mirror DB trigger enforce_grievance_category_policy()
        g.category_id = cat.category_id
        g.department_id = cat.responsible_department_id
        if payload.jurisdiction_id is not None:
            g.jurisdiction_id = payload.jurisdiction_id
        if payload.priority is not None:
            g.priority = payload.priority
        g.is_sensitive = g.is_sensitive or cat.sensitive
        g.identity_hiding = g.identity_hiding or cat.identity_hiding
        g.auto_resolution_allowed = cat.auto_resolution_allowed
        g.version += 1

        d_status, agent_id, rev_id, wi_id = self._dispatch_in_tx(
            g=g,
            triage_run_id=latest.id if latest else uuid.uuid4(),
            target_dept_id=g.department_id,
            wf_run_id=latest.workflow_run_id if latest else uuid.uuid4(),
            safe_summary=payload.review_note,
        )
        g.status = "ROUTED" if d_status == "DISPATCHED_TO_EMPLOYEE" else "TRIAGE_PENDING"
        if latest:
            latest.human_review_status = "CONFIRMED" if payload.action == "confirm" else "CORRECTED"
            latest.reviewed_by_user_id = actor_user_id
            latest.reviewed_at = datetime.now(UTC)
            latest.review_note = payload.review_note
            latest.dispatch_status = d_status  # type: ignore[assignment]
            latest.target_department_agent_id = agent_id
            latest.target_agent_revision_id = rev_id
            latest.dispatched_work_item_id = wi_id
            latest.current_category_id = g.category_id
            latest.current_department_id = g.department_id
        self._emit(
            g.id,
            "grievance.routing_reviewed_by_staff",
            "officer",
            {"action": payload.action, "category_id": g.category_id, "dispatch_status": d_status},
        )
        return ConfirmOrCorrectRoutingResponse(
            grievance_id=g.id,
            tracking_ref=g.tracking_ref,
            category_id=g.category_id,
            department_id=g.department_id,
            jurisdiction_id=g.jurisdiction_id,
            priority=g.priority,
            is_sensitive=g.is_sensitive,
            identity_hiding=g.identity_hiding,
            status=g.status,
            version=g.version,
            dispatch_status=d_status,  # type: ignore[arg-type]
            work_item_id=wi_id,
        )

    def retry_employee_dispatch(
        self, actor_user_id: UUID, ref_or_id: str
    ) -> tuple[UUID, str, UUID | None, UUID | None, UUID | None]:
        g = self._locate_grievance(actor_user_id, ref_or_id)
        latest = [tr for tr in self.triage_runs if tr.grievance_id == g.id][-1]
        d_status, agent_id, rev_id, wi_id = self._dispatch_in_tx(
            g=g,
            triage_run_id=latest.id,
            target_dept_id=g.department_id,
            wf_run_id=latest.workflow_run_id,
            safe_summary="Staff retried department AI employee dispatch",
        )
        latest.dispatch_status = d_status  # type: ignore[assignment]
        latest.target_department_agent_id = agent_id
        latest.target_agent_revision_id = rev_id
        latest.dispatched_work_item_id = wi_id
        if d_status == "DISPATCHED_TO_EMPLOYEE":
            g.status = "ROUTED"
        return g.id, d_status, agent_id, rev_id, wi_id


class _FakeModelTransport:
    def __init__(self, responder: Any) -> None:
        self._responder = responder
        self.calls: list[dict[str, Any]] = []

    def complete_turn(
        self,
        *,
        provider: str,
        model: str,
        temperature: float,
        messages: list[ModelTurnMessage],
        tools: list[ToolSchemaSpec],
        timeout_seconds: float,
        max_tokens: int,
    ) -> ModelTurnResponse:
        payload = json.loads(messages[1].content)
        self.calls.append({"provider": provider, "model": model, "payload": payload})
        res = self._responder(payload)
        if isinstance(res, Exception):
            raise res
        return ModelTurnResponse(text=res if isinstance(res, str) else json.dumps(res))


def _make_service(repo: _StatefulPhase3Repo, responder: Any) -> GrievanceClassificationService:
    settings = Settings(
        llm_provider="gemini",
        llm_api_key="test-key",
        llm_model="gemini-3.5-flash-lite",
        _env_file=None,
    )
    return GrievanceClassificationService(
        repo=repo,
        transport=_FakeModelTransport(responder),
        settings=settings,
    )


def test_dynamic_db_department_and_category_classifies_and_dispatches_without_code_changes() -> (
    None
):
    repo = _StatefulPhase3Repo()
    repo.add_dynamic_parks_catalogue(
        employee_state=_EmployeeConfigState(
            agent_id=UUID("40000000-0000-0000-0000-000000000003"),
            department_id=_DEPT_PARKS,
            status="active",
            published_revision_id=UUID("50000000-0000-0000-0000-000000000003"),
        )
    )
    g = repo.seed_grievance(
        tracking_ref="LS-2026-PARKS01",
        title="Broken swing chain in children playground",
        description=(
            "Sharp metal hooks exposed on swing frame; contact citizen@example.com or 9876543210."
        ),
        category_id="CAT-PARKS-01",
        jurisdiction_id=_JUR_CENTRAL,
    )

    transport = _FakeModelTransport(
        lambda payload: {
            "recommended_category_id": "CAT-PARKS-01",
            "recommended_subcategory": "Playground Equipment & Fallen Trees",
            "recommended_department_code": "DEPT-PARKS",
            "recommended_jurisdiction_code": "NANDED-CENTRAL",
            "recommended_priority": "HIGH",
            "rationale": (
                "Swing chain hazard at municipal park; contact 9876543210 or citizen@example.com."
            ),
            "uncertainty_reasons": [],
            "missing_details": [],
            "service_guidelines": ["Parks SLA: 4 days"],
            "confidence": 0.94,
        }
    )
    svc = GrievanceClassificationService(
        repo=repo,
        transport=transport,
        settings=Settings(llm_provider="gemini", llm_api_key="test-key", _env_file=None),
    )

    record = svc.classify_grievance_after_intake(
        actor=AuthenticatedCitizen(user_id=_CITIZEN_ID, email="cit@example.com"),
        grievance_id=g.id,
        tracking_ref=g.tracking_ref,
        title=g.title,
        description=g.description,
        broad_taluka=g.broad_taluka,
        broad_locality=g.broad_locality,
        submitted_category_id="CAT-PARKS-01",
        submitted_jurisdiction_id=_JUR_CENTRAL,
    )
    assert record is not None
    # Verify the model received the dynamically added Parks department and category from DB
    sent_cat_ids = {c["category_id"] for c in transport.calls[0]["payload"]["categories"]}
    assert "CAT-PARKS-01" in sent_cat_ids

    assert record.classification_status == "VALIDATED"
    assert record.validation_outcome == "VALIDATED"
    assert record.requires_human_review is False
    assert record.dispatch_status == "DISPATCHED_TO_EMPLOYEE"
    assert record.recommended_department_code == "DEPT-PARKS"
    assert g.status == "ROUTED"
    assert len(repo.work_items) == 1
    assert repo.work_items[0].status == "QUEUED_FOR_EMPLOYEE"
    # Verify PII scrubbed from rationale / safe summaries
    assert "9876543210" not in record.rationale
    assert "citizen@example.com" not in record.rationale
    assert "[REDACTED_PHONE]" in record.rationale


def test_cross_department_mismatch_sensitive_case_and_invalid_mappings_require_human_review() -> (
    None
):
    repo = _StatefulPhase3Repo()
    repo.add_dynamic_parks_catalogue()
    # 1. Citizen submitted CAT-ROADS-01; model identifies CAT-PARKS-01 -> requires confirmation
    g_cross = repo.seed_grievance(
        tracking_ref="LS-2026-CROSS",
        title="Fallen tree blocking park jogging track",
        description="Large tree fell across Nehru Park path.",
        category_id="CAT-ROADS-01",
        jurisdiction_id=_JUR_CENTRAL,
    )
    svc_cross = _make_service(
        repo,
        lambda _p: {
            "recommended_category_id": "CAT-PARKS-01",
            "recommended_department_code": "DEPT-PARKS",
            "recommended_jurisdiction_code": "NANDED-CENTRAL",
            "recommended_priority": "HIGH",
            "rationale": "Belongs to Parks & Urban Forestry rather than Roads.",
            "confidence": 0.91,
        },
    )
    r_cross = svc_cross.classify_grievance_after_intake(
        actor=AuthenticatedCitizen(user_id=_CITIZEN_ID, email="c@e.com"),
        grievance_id=g_cross.id,
        tracking_ref=g_cross.tracking_ref,
        title=g_cross.title,
        description=g_cross.description,
        broad_taluka="Nanded",
        broad_locality="Central",
        submitted_category_id="CAT-ROADS-01",
        submitted_jurisdiction_id=_JUR_CENTRAL,
    )
    assert r_cross is not None
    assert r_cross.classification_status == "NEEDS_REVIEW"
    assert "CROSS_DEPARTMENT_REROUTE_REQUIRES_CONFIRMATION" in r_cross.review_reasons
    assert r_cross.dispatch_status == "NOT_ELIGIBLE"

    # 2. Sensitive / identity-hiding case with 0.99 confidence is ALWAYS held for human review
    g_sens = repo.seed_grievance(
        tracking_ref="LS-2026-SENS",
        title="Severe chemical smell in municipal water",
        description="Drinking water smells contaminated near Ward 3.",
        category_id="CAT-WATER-01",
        jurisdiction_id=_JUR_CENTRAL,
    )
    svc_sens = _make_service(
        repo,
        lambda _p: {
            "recommended_category_id": "CAT-WATER-01",
            "recommended_department_code": "DEPT-WATER",
            "recommended_jurisdiction_code": "NANDED-CENTRAL",
            "recommended_priority": "LOW",
            "rationale": "Contaminated municipal water supply.",
            "confidence": 0.99,
        },
    )
    r_sens = svc_sens.classify_grievance_after_intake(
        actor=AuthenticatedCitizen(user_id=_CITIZEN_ID, email="c@e.com"),
        grievance_id=g_sens.id,
        tracking_ref=g_sens.tracking_ref,
        title=g_sens.title,
        description=g_sens.description,
        broad_taluka="Nanded",
        broad_locality="Central",
        submitted_category_id="CAT-WATER-01",
        submitted_jurisdiction_id=_JUR_CENTRAL,
        is_sensitive=True,
        identity_hiding=True,
    )
    assert r_sens is not None
    assert r_sens.requires_human_review is True
    assert r_sens.validation_outcome == "POLICY_RESTRICTED"
    assert r_sens.recommended_priority == "HIGH"  # Enforced floor for sensitive cases
    assert r_sens.dispatch_status == "NOT_ELIGIBLE"

    # 3. Hallucinated category or department/jurisdiction mismatch fails policy validation cleanly
    g_bad = repo.seed_grievance(
        tracking_ref="LS-2026-BADMAP",
        title="Deep pothole",
        description="Pothole on main road.",
        category_id="CAT-ROADS-01",
        jurisdiction_id=_JUR_CENTRAL,
    )
    svc_bad = _make_service(
        repo,
        lambda _p: {
            "recommended_category_id": "CAT-NONEXISTENT-99",
            "recommended_department_code": "DEPT-WATER",
            "recommended_jurisdiction_code": "WARDHA-GENERAL",
            "recommended_priority": "MEDIUM",
            "rationale": "Invented category.",
            "confidence": 0.95,
        },
    )
    r_bad = svc_bad.classify_grievance_after_intake(
        actor=AuthenticatedCitizen(user_id=_CITIZEN_ID, email="c@e.com"),
        grievance_id=g_bad.id,
        tracking_ref=g_bad.tracking_ref,
        title=g_bad.title,
        description=g_bad.description,
        broad_taluka="Nanded",
        broad_locality="Central",
        submitted_category_id="CAT-ROADS-01",
        submitted_jurisdiction_id=_JUR_CENTRAL,
    )
    assert r_bad is not None
    assert r_bad.validation_outcome == "INVALID_MAPPING"
    assert r_bad.requires_human_review is True
    assert r_bad.recommended_category_id is None
    assert r_bad.dispatch_status == "NOT_ELIGIBLE"


def test_provider_failure_and_idempotency_never_fabricate_classifications() -> None:
    repo = _StatefulPhase3Repo()
    g = repo.seed_grievance(
        tracking_ref="LS-2026-OUTAGE",
        title="Streetlight broken",
        description="Pole is dark.",
        category_id="CAT-ROADS-01",
        jurisdiction_id=_JUR_CENTRAL,
    )
    svc = _make_service(
        repo,
        lambda _p: ModelRuntimeError(
            "PROVIDER_UNAVAILABLE", "Gemini API returned HTTP 503", status_code=503, retryable=True
        ),
    )
    rec = svc.classify_grievance_after_intake(
        actor=AuthenticatedCitizen(user_id=_CITIZEN_ID, email="c@e.com"),
        grievance_id=g.id,
        tracking_ref=g.tracking_ref,
        title=g.title,
        description=g.description,
        broad_taluka="Nanded",
        broad_locality="Central",
        submitted_category_id="CAT-ROADS-01",
        submitted_jurisdiction_id=_JUR_CENTRAL,
    )
    assert rec is not None
    assert rec.classification_status == "FAILED"
    assert rec.validation_outcome == "PROVIDER_FAILURE"
    assert rec.recommended_category_id is None
    assert rec.error_code == "PROVIDER_UNAVAILABLE"
    assert rec.requires_human_review is True
    assert g.status == "TRIAGE_PENDING"

    # Re-running with same idempotency_key returns existing record cleanly without duplicating runs
    rec_dup = svc.classify_grievance_after_intake(
        actor=AuthenticatedCitizen(user_id=_CITIZEN_ID, email="c@e.com"),
        grievance_id=g.id,
        tracking_ref=g.tracking_ref,
        title=g.title,
        description=g.description,
        broad_taluka="Nanded",
        broad_locality="Central",
        submitted_category_id="CAT-ROADS-01",
        submitted_jurisdiction_id=_JUR_CENTRAL,
    )
    assert rec_dup is not None
    assert rec_dup.id == rec.id
    assert len(repo.triage_runs) == 1


def test_employee_paused_unpublished_scope_mismatch_and_retry_dispatch_flow() -> None:
    repo = _StatefulPhase3Repo()
    # Parks employee starts PAUSED
    repo.add_dynamic_parks_catalogue(
        employee_state=_EmployeeConfigState(
            agent_id=UUID("40000000-0000-0000-0000-000000000003"),
            department_id=_DEPT_PARKS,
            status="paused",
            published_revision_id=UUID("50000000-0000-0000-0000-000000000003"),
        )
    )
    g = repo.seed_grievance(
        tracking_ref="LS-2026-PAUSED",
        title="Broken park bench",
        description="Wooden slats snapped on bench near gate.",
        category_id="CAT-PARKS-01",
        jurisdiction_id=_JUR_CENTRAL,
    )
    svc = _make_service(
        repo,
        lambda _p: {
            "recommended_category_id": "CAT-PARKS-01",
            "recommended_department_code": "DEPT-PARKS",
            "recommended_jurisdiction_code": "NANDED-CENTRAL",
            "recommended_priority": "MEDIUM",
            "rationale": "Park infrastructure repair.",
            "confidence": 0.90,
        },
    )
    rec = svc.classify_grievance_after_intake(
        actor=AuthenticatedCitizen(user_id=_CITIZEN_ID, email="c@e.com"),
        grievance_id=g.id,
        tracking_ref=g.tracking_ref,
        title=g.title,
        description=g.description,
        broad_taluka="Nanded",
        broad_locality="Central",
        submitted_category_id="CAT-PARKS-01",
        submitted_jurisdiction_id=_JUR_CENTRAL,
    )
    assert rec is not None
    assert rec.dispatch_status == "EMPLOYEE_PAUSED"
    assert g.status == "TRIAGE_PENDING"
    assert repo.work_items[-1].status == "BLOCKED_EMPLOYEE_UNAVAILABLE"

    # Admin unpauses Parks employee -> officer retries dispatch -> succeeds!
    repo.employees[_DEPT_PARKS].status = "active"
    parks_officer = AuthenticatedCitizen(user_id=_PARKS_OFFICER_ID, email="parks@loksuno.gov.in")
    detail = svc.retry_dispatch(parks_officer, "LS-2026-PAUSED")
    assert detail.triage_run is not None
    assert detail.triage_run.dispatch_status == "DISPATCHED_TO_EMPLOYEE"
    assert g.status == "ROUTED"
    assert detail.work_item is not None
    assert detail.work_item.status == "QUEUED_FOR_EMPLOYEE"


def test_staff_api_authorization_review_confirm_correct_and_citizen_intake_end_to_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _StatefulPhase3Repo()
    repo.add_dynamic_parks_catalogue(
        employee_state=_EmployeeConfigState(
            agent_id=UUID("40000000-0000-0000-0000-000000000003"),
            department_id=_DEPT_PARKS,
            status="active",
            published_revision_id=UUID("50000000-0000-0000-0000-000000000003"),
        )
    )
    g = repo.seed_grievance(
        tracking_ref="LS-2026-REROUTE",
        title="Fallen tree in Nehru Park",
        description="Tree blocking jogging track.",
        category_id="CAT-ROADS-01",
        jurisdiction_id=_JUR_CENTRAL,
    )
    svc = _make_service(
        repo,
        lambda _p: {
            "recommended_category_id": "CAT-PARKS-01",
            "recommended_department_code": "DEPT-PARKS",
            "recommended_jurisdiction_code": "NANDED-CENTRAL",
            "recommended_priority": "HIGH",
            "rationale": "Playground/park tree hazard should go to DEPT-PARKS.",
            "confidence": 0.93,
        },
    )
    svc.classify_grievance_after_intake(
        actor=AuthenticatedCitizen(user_id=_CITIZEN_ID, email="c@e.com"),
        grievance_id=g.id,
        tracking_ref=g.tracking_ref,
        title=g.title,
        description=g.description,
        broad_taluka="Nanded",
        broad_locality="Central",
        submitted_category_id="CAT-ROADS-01",
        submitted_jurisdiction_id=_JUR_CENTRAL,
    )

    app = create_app(Settings(_env_file=None))
    current_actor: dict[str, AuthenticatedCitizen] = {
        "user": AuthenticatedCitizen(user_id=_CITIZEN_ID, email="cit@example.com")
    }
    app.dependency_overrides[get_current_citizen] = lambda: current_actor["user"]
    app.dependency_overrides[get_grievance_classification_service] = lambda: svc
    app.dependency_overrides[get_intake_classifier] = lambda: svc
    client = TestClient(app)

    # 1. Citizen must receive 403 on staff triage queue & routing endpoints
    assert client.get("/api/v1/officer/triage/queue").status_code == 403
    assert (
        client.post(
            "/api/v1/officer/triage/grievances/LS-2026-REROUTE/review",
            json={"action": "confirm", "review_note": "Trying unauthorized confirm"},
        ).status_code
        == 403
    )

    # 2. Wrong-department officer (Parks officer) cannot see Roads case BEFORE reroute
    current_actor["user"] = AuthenticatedCitizen(user_id=_PARKS_OFFICER_ID, email="parks@gov.in")
    assert client.get("/api/v1/officer/triage/grievances/LS-2026-REROUTE").status_code == 404

    # 3. Roads officer confirms recommendation -> reroutes to DEPT-PARKS & dispatches employee
    current_actor["user"] = AuthenticatedCitizen(user_id=_ROADS_OFFICER_ID, email="roads@gov.in")
    q_resp = client.get("/api/v1/officer/triage/queue?filter_mode=needs_review")
    assert q_resp.status_code == 200
    assert len(q_resp.json()["items"]) == 1

    rev_resp = client.post(
        "/api/v1/officer/triage/grievances/LS-2026-REROUTE/review",
        json={"action": "confirm", "review_note": "Verified park tree falls under Parks dept."},
    )
    assert rev_resp.status_code == 200
    rev_data = rev_resp.json()
    assert rev_data["category_id"] == "CAT-PARKS-01"
    assert rev_data["department_id"] == str(_DEPT_PARKS)
    assert rev_data["dispatch_status"] == "DISPATCHED_TO_EMPLOYEE"

    # Parks officer now inspects work item & events; Roads officer loses access
    assert client.get("/api/v1/officer/triage/grievances/LS-2026-REROUTE").status_code == 404
    current_actor["user"] = AuthenticatedCitizen(user_id=_PARKS_OFFICER_ID, email="parks@gov.in")
    parks_detail = client.get("/api/v1/officer/triage/grievances/LS-2026-REROUTE")
    assert parks_detail.status_code == 200
    assert parks_detail.json()["work_item"]["department_id"] == str(_DEPT_PARKS)
    event_types = [e["event_type"] for e in parks_detail.json()["execution_events"]]
    assert "grievance.routing_reviewed_by_staff" in event_types
    assert "department_employee.work_dispatched" in event_types

    # 4. Citizen POST /api/v1/grievances hooks into classifier cleanly
    from app.schemas.citizen import GrievanceDetailResponse, GrievanceStatusHistoryItem

    current_actor["user"] = AuthenticatedCitizen(user_id=_CITIZEN_ID, email="cit@example.com")
    new_gid = uuid.uuid4()

    def _fake_create_manual(
        citizen: AuthenticatedCitizen, payload: Any, settings: Settings
    ) -> GrievanceDetailResponse:
        repo.seed_grievance(
            grievance_id=new_gid,
            tracking_ref="LS-2026-CITIZEN99",
            title=payload.title,
            description=payload.description,
            category_id=payload.category_id,
            jurisdiction_id=payload.jurisdiction_id,
        )
        now = datetime.now(UTC)
        return GrievanceDetailResponse(
            id=new_gid,
            tracking_ref="LS-2026-CITIZEN99",
            title=payload.title,
            description=payload.description,
            category_id=payload.category_id,
            category_name="Parks",
            subcategory="Playground Equipment & Fallen Trees",
            department_name="Parks & Urban Forestry",
            taluka_name="Nanded",
            locality=payload.locality,
            canonical_status="SUBMITTED",
            status_label="Submitted",
            priority="MEDIUM",
            is_sensitive=False,
            identity_hiding=False,
            sla_days=4,
            sla_due_at=now,
            created_at=now,
            updated_at=now,
            status_history=[
                GrievanceStatusHistoryItem(
                    id=uuid.uuid4(),
                    from_status=None,
                    to_status="SUBMITTED",
                    to_status_label="Submitted",
                    actor_kind="citizen",
                    reason_code="CITIZEN_SUBMITTED",
                    safe_note="Submitted by citizen",
                    created_at=now,
                )
            ],
            location=None,
        )

    monkeypatch.setattr(
        "app.api.v1.citizen.citizen_service.create_manual_grievance", _fake_create_manual
    )
    intake_resp = client.post(
        "/api/v1/grievances",
        json={
            "title": "Broken slide in Nehru Park",
            "category_id": "CAT-PARKS-01",
            "subcategory": "Playground Equipment & Fallen Trees",
            "description": "Sharp edge on metal slide in Nehru Park.",
            "jurisdiction_id": str(_JUR_CENTRAL),
            "locality": "Central Park",
        },
    )
    assert intake_resp.status_code == 201
    assert intake_resp.json()["tracking_ref"] == "LS-2026-CITIZEN99"
    # Verify post-intake classifier ran & queued work item for Parks AI employee
    assert any(
        w.grievance_id == new_gid and w.status == "QUEUED_FOR_EMPLOYEE" for w in repo.work_items
    )


def test_classifier_path_missing_or_invalid_confidence_does_not_fabricate_default() -> None:
    repo = _StatefulPhase3Repo()
    g = repo.seed_grievance(
        tracking_ref="LS-2026-NOCONF",
        title="Road cave-in near market",
        description="Asphalt subsided near main gate.",
        category_id="CAT-ROADS-01",
        jurisdiction_id=_JUR_CENTRAL,
    )
    svc = _make_service(
        repo,
        lambda _p: {
            "recommended_category_id": "CAT-ROADS-01",
            "recommended_department_code": "DEPT-ROADS",
            "recommended_jurisdiction_code": "NANDED-CENTRAL",
            "recommended_priority": "HIGH",
            "rationale": "Road damage repair needed urgently.",
            # confidence intentionally omitted by model
        },
    )
    rec = svc.classify_grievance_after_intake(
        actor=AuthenticatedCitizen(user_id=_CITIZEN_ID, email="c@e.com"),
        grievance_id=g.id,
        tracking_ref=g.tracking_ref,
        title=g.title,
        description=g.description,
        broad_taluka="Nanded",
        broad_locality="Central",
        submitted_category_id="CAT-ROADS-01",
        submitted_jurisdiction_id=_JUR_CENTRAL,
    )
    assert rec is not None
    assert rec.confidence is None
    assert rec.confidence_band is None
    assert rec.classification_status == "NEEDS_REVIEW"
    assert rec.requires_human_review is True
    assert "MISSING_OR_INVALID_CONFIDENCE" in rec.review_reasons


def test_deterministic_intake_fast_path_skips_llm_when_enabled() -> None:
    repo = _StatefulPhase3Repo()
    g = repo.seed_grievance(
        tracking_ref="LS-2026-FAST01",
        title="Large pothole on station road",
        description="Deep road pothole causing traffic congestion near station road.",
        category_id="CAT-ROADS-01",
        jurisdiction_id=_JUR_CENTRAL,
    )
    llm_calls = 0

    def _fail_if_called(_p: Any) -> dict[str, Any]:
        nonlocal llm_calls
        llm_calls += 1
        return {
            "recommended_category_id": "CAT-WATER-01",
            "recommended_department_code": "DEPT-WATER",
            "recommended_jurisdiction_code": "NANDED-CENTRAL",
            "recommended_priority": "HIGH",
            "rationale": "LLM fallback.",
            "confidence": 0.9,
        }

    svc_fast = GrievanceClassificationService(
        repo=repo,
        transport=_FakeModelTransport(_fail_if_called),
        settings=Settings(
            llm_provider="gemini",
            llm_api_key="test-key",
            enable_deterministic_intake_fast_path=True,
            _env_file=None,
        ),
    )
    rec = svc_fast.classify_grievance_after_intake(
        actor=AuthenticatedCitizen(user_id=_CITIZEN_ID, email="c@e.com"),
        grievance_id=g.id,
        tracking_ref=g.tracking_ref,
        title=g.title,
        description=g.description,
        broad_taluka="Nanded",
        broad_locality="Vazirabad",
        submitted_category_id="CAT-ROADS-01",
        submitted_jurisdiction_id=_JUR_CENTRAL,
    )
    assert rec is not None
    assert llm_calls == 0
    assert rec.provider_name == "deterministic_rules"
    assert rec.classification_status == "VALIDATED"
    assert rec.requires_human_review is False
    assert rec.recommended_department_code == "DEPT-ROADS"

    # Sensitive grievances still require full policy / LLM evaluation (never fast-pathed)
    g_sens = repo.seed_grievance(
        tracking_ref="LS-2026-FASTSENS",
        title="Urgent sensitive water irregularity",
        description="Detailed report requiring elevated confidential inspection.",
        category_id="CAT-WATER-01",
        jurisdiction_id=_JUR_CENTRAL,
        is_sensitive=True,
    )
    rec_sens = svc_fast.classify_grievance_after_intake(
        actor=AuthenticatedCitizen(user_id=_CITIZEN_ID, email="c@e.com"),
        grievance_id=g_sens.id,
        tracking_ref=g_sens.tracking_ref,
        title=g_sens.title,
        description=g_sens.description,
        broad_taluka="Nanded",
        broad_locality="Vazirabad",
        submitted_category_id="CAT-WATER-01",
        submitted_jurisdiction_id=_JUR_CENTRAL,
        is_sensitive=True,
    )
    assert llm_calls == 1
    assert rec_sens is not None
    assert rec_sens.requires_human_review is True
