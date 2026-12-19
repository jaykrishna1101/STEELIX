"""Phase 7 Operational Controls, Rollback, Queue Recovery & Department Splits Tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.department_ai.classification_repository import _load_catalogue_in_conn
from app.features.department_ai.operations_repository import (
    OperationsRepository,
    _compute_provider_health,
)
from app.features.department_ai.operations_schemas import (
    ActiveRunOperationsView,
    ApplyDepartmentSplitRequest,
    ConnectorHealthSummary,
    CreateDepartmentRequest,
    CreateDepartmentResponse,
    DepartmentSplitPlanView,
    EmployeeOperationsItem,
    KnowledgeHealthSummary,
    OperationsDashboardResponse,
    PreviewDepartmentSplitRequest,
    QueueHealthSummary,
    RecentAuditItem,
    SplitConflictItem,
    WorkflowJobView,
)
from app.features.department_ai.operations_service import DepartmentOperationsService
from app.features.department_ai.router import get_department_operations_service, router
from app.features.department_ai.schemas import (
    CategoryPolicySummary,
    DepartmentAgentRecord,
    DepartmentAgentRevisionRecord,
    DepartmentReferenceOption,
    EscalationPolicy,
    JurisdictionReferenceOption,
    OperationalLimits,
    ToolGrantRecord,
)

ADMIN_ID = UUID("11111111-1111-1111-1111-111111111111")
ROADS_OFFICER_ID = UUID("22222222-2222-2222-2222-222222222222")
WATER_OFFICER_ID = UUID("33333333-3333-3333-3333-333333333333")

ROADS_DEPT_ID = UUID("aaaa1111-1111-1111-1111-111111111111")
WATER_DEPT_ID = UUID("bbbb2222-2222-2222-2222-222222222222")
JUR_NORTH_ID = UUID("cccc3333-3333-3333-3333-333333333333")
JUR_SOUTH_ID = UUID("dddd4444-4444-4444-4444-444444444444")
TEMPLATE_STD_ID = UUID("eeee5555-5555-5555-5555-555555555555")


def _now() -> datetime:
    return datetime.now(UTC)


def _make_employee_record(
    *,
    department_id: UUID,
    source_department_id: str,
    department_name: str,
    employee_name: str,
    rev_id: UUID,
    rev_num: int = 1,
    status_val: str = "active",
    draft_version: int = 1,
) -> tuple[DepartmentAgentRecord, dict[UUID, DepartmentAgentRevisionRecord]]:
    now = _now()
    agent_id = uuid4()
    rev1 = DepartmentAgentRevisionRecord(
        id=rev_id,
        department_agent_id=agent_id,
        department_id=department_id,
        revision_number=rev_num,
        source_draft_version=draft_version,
        config_snapshot={"employee_name": employee_name},
        content_sha256="a" * 64,
        publish_note="Initial release",
        published_by=ADMIN_ID,
        published_by_email="admin@loksuno.gov.in",
        published_at=now,
    )
    record = DepartmentAgentRecord(
        id=agent_id,
        department_id=department_id,
        source_department_id=source_department_id,
        department_name=department_name,
        template_id=TEMPLATE_STD_ID,
        template_version_id=uuid4(),
        employee_name=employee_name,
        purpose="Coordinate citizen grievances cleanly.",
        instructions="Follow department SLA policy.",
        model_provider="google_gemini",
        model_name="gemini-2.5-flash",
        temperature=0.2,
        scope_mode="department_all",
        jurisdiction_ids=[],
        enabled_capabilities=["grievance_triage"],
        tool_grants=[
            ToolGrantRecord(
                tool_name="case.get",
                permission_mode="allow",
                scope_patterns=[],
                constraints={},
            )
        ],
        connector_bindings=[],
        operational_limits=OperationalLimits(
            max_steps_per_run=8,
            max_tool_calls_per_run=10,
            max_daily_runs=50,
            max_tokens_per_run=8192,
            timeout_seconds=45,
        ),
        escalation_policy=EscalationPolicy(),
        status=status_val,  # type: ignore[arg-type]
        draft_version=draft_version,
        active_published_revision_id=rev1.id,
        active_published_revision=rev1,
        created_at=now,
        updated_at=now,
    )
    return record, {rev1.id: rev1}


@dataclass
class FakeOperationsRepository(OperationsRepository):
    """Stateful Phase 7 repository double preserving invariants, locks, and audit events."""

    settings: Settings = field(default_factory=Settings)
    admins: set[UUID] = field(default_factory=lambda: {ADMIN_ID})
    staff_departments: dict[UUID, list[UUID]] = field(
        default_factory=lambda: {
            ROADS_OFFICER_ID: [ROADS_DEPT_ID],
            WATER_OFFICER_ID: [WATER_DEPT_ID],
        }
    )
    departments: dict[UUID, DepartmentReferenceOption] = field(default_factory=dict)
    dept_lifecycle: dict[UUID, str] = field(default_factory=dict)
    jurisdictions: dict[UUID, JurisdictionReferenceOption] = field(default_factory=dict)
    categories: dict[str, CategoryPolicySummary] = field(default_factory=dict)
    employees: dict[UUID, DepartmentAgentRecord] = field(default_factory=dict)
    revisions: dict[UUID, dict[UUID, DepartmentAgentRevisionRecord]] = field(default_factory=dict)
    jobs: dict[UUID, WorkflowJobView] = field(default_factory=dict)
    runs: dict[UUID, ActiveRunOperationsView] = field(default_factory=dict)
    work_items: dict[UUID, dict[str, Any]] = field(default_factory=dict)
    grievances: dict[UUID, dict[str, Any]] = field(default_factory=dict)
    split_plans: dict[UUID, DepartmentSplitPlanView] = field(default_factory=dict)
    split_idempotency: dict[tuple[UUID, str], DepartmentSplitPlanView] = field(default_factory=dict)
    routing_overrides: list[dict[str, Any]] = field(default_factory=list)
    audit_events: list[RecentAuditItem] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.departments:
            self.jurisdictions[JUR_NORTH_ID] = JurisdictionReferenceOption(
                id=JUR_NORTH_ID,
                jurisdiction_code="WARD-NORTH",
                name="North Ward",
                jurisdiction_level="WARD",
            )
            self.jurisdictions[JUR_SOUTH_ID] = JurisdictionReferenceOption(
                id=JUR_SOUTH_ID,
                jurisdiction_code="WARD-SOUTH",
                name="South Ward",
                jurisdiction_level="WARD",
            )
            self.departments[ROADS_DEPT_ID] = DepartmentReferenceOption(
                id=ROADS_DEPT_ID,
                source_department_id="DEPT-ROADS",
                department_name="Roads & Bridges",
                service_scope="Potholes, arterial roads, bridges",
                jurisdiction_type="WARD",
                is_exempt_24x7=False,
                jurisdiction_ids=[JUR_NORTH_ID, JUR_SOUTH_ID],
            )
            self.dept_lifecycle[ROADS_DEPT_ID] = "active"
            self.departments[WATER_DEPT_ID] = DepartmentReferenceOption(
                id=WATER_DEPT_ID,
                source_department_id="DEPT-WATER",
                department_name="Water Supply",
                service_scope="Pipelines and drinking water supply",
                jurisdiction_type="WARD",
                is_exempt_24x7=True,
                jurisdiction_ids=[JUR_NORTH_ID],
            )
            self.dept_lifecycle[WATER_DEPT_ID] = "active"

            self.categories["CAT-ROADS-POTHOLE"] = CategoryPolicySummary(
                category_id="CAT-ROADS-POTHOLE",
                category_name="Road Potholes",
                responsible_department_id=ROADS_DEPT_ID,
                sensitive=False,
                auto_resolution_allowed=False,
            )
            self.categories["CAT-ROADS-BRIDGE"] = CategoryPolicySummary(
                category_id="CAT-ROADS-BRIDGE",
                category_name="Bridge Culvert",
                responsible_department_id=ROADS_DEPT_ID,
                sensitive=False,
                auto_resolution_allowed=False,
            )

            rev1_id = uuid4()
            roads_emp, roads_revs = _make_employee_record(
                department_id=ROADS_DEPT_ID,
                source_department_id="DEPT-ROADS",
                department_name="Roads & Bridges",
                employee_name="Roads AI Coordinator",
                rev_id=rev1_id,
                rev_num=1,
                draft_version=2,
            )
            rev2_id = uuid4()
            rev2 = roads_revs[rev1_id].model_copy(
                update={
                    "id": rev2_id,
                    "revision_number": 2,
                    "content_sha256": "b" * 64,
                    "publish_note": "Enabled v2 prompt update",
                }
            )
            roads_revs[rev2_id] = rev2
            roads_emp.active_published_revision_id = rev2_id
            roads_emp.active_published_revision = rev2
            self.employees[ROADS_DEPT_ID] = roads_emp
            self.revisions[ROADS_DEPT_ID] = roads_revs

    def _audit(
        self, actor_kind: str, action: str, target_table: str, target_id: str, meta: dict[str, Any]
    ) -> None:
        self.audit_events.insert(
            0,
            RecentAuditItem(
                id=uuid4(),
                actor_kind=actor_kind,
                action=action,
                target_table=target_table,
                target_id=target_id,
                outcome="SUCCEEDED",
                metadata=meta,
                created_at=_now(),
            ),
        )

    def _require_admin(self, actor_user_id: UUID) -> None:
        if actor_user_id not in self.admins:
            raise HTTPException(status_code=403, detail="Platform admin privilege required.")

    def _resolve_scope(
        self, actor_user_id: UUID, requested_dept: UUID | None
    ) -> tuple[bool, list[UUID]]:
        if actor_user_id in self.admins:
            return True, ([requested_dept] if requested_dept else [])
        assigned = self.staff_departments.get(actor_user_id, [])
        if not assigned:
            raise HTTPException(
                status_code=403, detail="Active department staff assignment required."
            )
        if requested_dept is not None and requested_dept not in assigned:
            raise HTTPException(status_code=403, detail="Unauthorized department operations scope.")
        return False, ([requested_dept] if requested_dept else assigned)

    def set_employee_status(
        self,
        actor_user_id: UUID,
        department_id: UUID,
        *,
        target_status: str,
        reason: str,
        expected_draft_version: int | None,
    ) -> DepartmentAgentRecord:
        self._require_admin(actor_user_id)
        emp = self.employees.get(department_id)
        if not emp:
            raise HTTPException(status_code=404, detail="Department AI employee not found.")
        if expected_draft_version is not None and emp.draft_version != expected_draft_version:
            raise HTTPException(
                status_code=409, detail="Employee configuration changed concurrently."
            )
        emp.status = target_status  # type: ignore[assignment]
        emp.draft_version += 1
        emp.updated_at = _now()
        self._audit(
            "admin",
            f"department_ai.employee_{target_status}",
            "app.department_agents",
            str(emp.id),
            {"reason": reason},
        )
        return emp.model_copy(deep=True)

    def rollback_employee_revision(
        self,
        actor_user_id: UUID,
        department_id: UUID,
        *,
        target_revision_id: UUID,
        note: str,
        expected_draft_version: int | None,
    ) -> DepartmentAgentRecord:
        self._require_admin(actor_user_id)
        emp = self.employees.get(department_id)
        if not emp:
            raise HTTPException(status_code=404, detail="Department AI employee not found.")
        if expected_draft_version is not None and emp.draft_version != expected_draft_version:
            raise HTTPException(status_code=409, detail="Employee changed concurrently.")
        rev = self.revisions.get(department_id, {}).get(target_revision_id)
        if not rev:
            raise HTTPException(status_code=404, detail="Target immutable revision not found.")
        prev_rev = emp.active_published_revision_id
        emp.active_published_revision_id = rev.id
        emp.active_published_revision = rev
        emp.draft_version += 1
        emp.updated_at = _now()
        self._audit(
            "admin",
            "department_ai.revision_rolled_back",
            "app.department_agents",
            str(emp.id),
            {"from_revision_id": str(prev_rev), "to_revision_id": str(rev.id), "note": note},
        )
        return emp.model_copy(deep=True)

    def cancel_run(
        self, actor_user_id: UUID, run_id: UUID, *, reason: str
    ) -> ActiveRunOperationsView:
        is_admin, scoped = self._resolve_scope(actor_user_id, None)
        run = self.runs.get(run_id)
        if not run:
            raise HTTPException(status_code=404, detail="AI execution run not found.")
        if not is_admin and run.department_id not in scoped:
            raise HTTPException(status_code=403, detail="Unauthorized department run cancellation.")
        if run.status not in {"QUEUED", "RUNNING", "WAITING_FOR_APPROVAL"}:
            raise HTTPException(status_code=409, detail=f"Cannot cancel run in state {run.status}.")
        run.status = "CANCELLED"
        run.error_code = "CANCELLED_BY_OPERATOR"
        run.error_detail = reason
        self._audit(
            "admin" if is_admin else "staff",
            "department_ai.run_cancelled",
            "app.department_ai_runs",
            str(run_id),
            {"reason": reason},
        )
        return run.model_copy(deep=True)

    def retry_workflow_job(
        self, actor_user_id: UUID, job_id: UUID, *, force: bool, reason: str
    ) -> WorkflowJobView:
        is_admin, scoped = self._resolve_scope(actor_user_id, None)
        job = self.jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Workflow job not found.")
        if not is_admin and job.department_id not in scoped:
            raise HTTPException(status_code=403, detail="Unauthorized department job retry.")
        if job.status == "DEAD_LETTER" and not force:
            raise HTTPException(
                status_code=409,
                detail="Job is in DEAD_LETTER state. Pass force=true to re-queue.",
            )
        if job.status not in {"FAILED", "DEAD_LETTER"} and not (
            job.status == "LEASED" and job.is_stale_lease
        ):
            raise HTTPException(
                status_code=409, detail=f"Job in status {job.status} cannot be retried."
            )
        job.status = "PENDING"
        job.attempt_count = 0 if job.last_error_code and force else job.attempt_count
        job.lease_until = None
        job.is_stale_lease = False
        job.updated_at = _now()
        self._audit(
            "admin" if is_admin else "staff",
            "workflow_job.retried",
            "app.workflow_jobs",
            str(job_id),
            {"force": force, "reason": reason},
        )
        return job.model_copy(deep=True)

    def move_job_to_dead_letter(
        self, actor_user_id: UUID, job_id: UUID, *, reason: str
    ) -> WorkflowJobView:
        is_admin, scoped = self._resolve_scope(actor_user_id, None)
        job = self.jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Workflow job not found.")
        if not is_admin and job.department_id not in scoped:
            raise HTTPException(status_code=403, detail="Unauthorized dead-letter action.")
        job.status = "DEAD_LETTER"
        job.last_error_code = reason[:64]
        job.updated_at = _now()
        self._audit(
            "admin" if is_admin else "staff",
            "workflow_job.dead_lettered",
            "app.workflow_jobs",
            str(job_id),
            {"reason": reason},
        )
        return job.model_copy(deep=True)

    def get_operations_dashboard(
        self, actor_user_id: UUID, *, department_id: UUID | None = None
    ) -> OperationsDashboardResponse:
        is_admin, scoped = self._resolve_scope(actor_user_id, department_id)
        scoped_set = set(scoped)
        jobs = [j for j in self.jobs.values() if (not scoped_set or j.department_id in scoped_set)]
        runs = [r for r in self.runs.values() if (not scoped_set or r.department_id in scoped_set)]
        emps = [
            EmployeeOperationsItem(
                department_id=d.id,
                source_department_id=d.source_department_id,
                department_name=d.department_name,
                lifecycle_status=self.dept_lifecycle.get(d.id, "active"),
                employee_id=self.employees[d.id].id if d.id in self.employees else None,
                employee_name=self.employees[d.id].employee_name
                if d.id in self.employees
                else None,
                status=self.employees[d.id].status if d.id in self.employees else "unconfigured",
                draft_version=self.employees[d.id].draft_version
                if d.id in self.employees
                else None,
                active_published_revision_id=(
                    self.employees[d.id].active_published_revision_id
                    if d.id in self.employees
                    else None
                ),
                active_published_revision_number=(
                    self.employees[d.id].active_published_revision.revision_number
                    if d.id in self.employees and self.employees[d.id].active_published_revision
                    else None
                ),
                daily_runs_used=sum(1 for r in self.runs.values() if r.department_id == d.id),
                max_daily_runs=(
                    self.employees[d.id].operational_limits.max_daily_runs
                    if d.id in self.employees
                    else None
                ),
                max_steps_per_run=(
                    self.employees[d.id].operational_limits.max_steps_per_run
                    if d.id in self.employees
                    else None
                ),
                max_tool_calls_per_run=(
                    self.employees[d.id].operational_limits.max_tool_calls_per_run
                    if d.id in self.employees
                    else None
                ),
                timeout_seconds=(
                    self.employees[d.id].operational_limits.timeout_seconds
                    if d.id in self.employees
                    else None
                ),
            )
            for d in self.departments.values()
            if (not scoped_set or d.id in scoped_set)
        ]
        failed_or_dlq = [j for j in jobs if j.status in {"FAILED", "DEAD_LETTER"}]
        active_or_blocked = [
            r
            for r in runs
            if r.status in {"QUEUED", "RUNNING", "WAITING_FOR_APPROVAL", "FAILED", "TIMED_OUT"}
        ]
        dlq_count = sum(1 for j in jobs if j.status == "DEAD_LETTER")
        stale_count = sum(1 for j in jobs if j.is_stale_lease)
        return OperationsDashboardResponse(
            scope="platform_admin" if is_admin else "department_staff",
            providers=_compute_provider_health(self.settings),
            queue_health=QueueHealthSummary(
                pending_jobs=sum(1 for j in jobs if j.status == "PENDING"),
                leased_jobs=sum(1 for j in jobs if j.status == "LEASED"),
                stale_leased_jobs=stale_count,
                failed_jobs=sum(1 for j in jobs if j.status == "FAILED"),
                dead_letter_jobs=dlq_count,
                completed_jobs=sum(1 for j in jobs if j.status == "COMPLETED"),
                status="degraded" if (dlq_count > 0 or stale_count > 0) else "healthy",
            ),
            knowledge_health=KnowledgeHealthSummary(status="empty"),
            connector_health=ConnectorHealthSummary(),
            employees=emps,
            failed_or_dead_letter_jobs=failed_or_dlq,
            active_or_blocked_runs=active_or_blocked,
            pending_approvals_count=sum(1 for r in runs if r.status == "WAITING_FOR_APPROVAL"),
            recent_audit_events=self.audit_events[:15],
        )

    def create_department_and_provision(
        self, actor_user_id: UUID, actor_email: str | None, payload: CreateDepartmentRequest
    ) -> CreateDepartmentResponse:
        self._require_admin(actor_user_id)
        code = payload.source_department_id.strip().upper()
        if any(d.source_department_id == code for d in self.departments.values()):
            raise HTTPException(status_code=409, detail=f"Department {code} already exists.")
        for cat in payload.categories:
            if cat.sensitive and cat.auto_resolution_allowed:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Category {cat.category_id} cannot enable auto_resolution_allowed when "
                        "sensitive=true."
                    ),
                )
        dept_id = uuid4()
        linked_jurs: list[JurisdictionReferenceOption] = []
        for jid in payload.existing_jurisdiction_ids:
            if jid in self.jurisdictions:
                linked_jurs.append(self.jurisdictions[jid])
        dept = DepartmentReferenceOption(
            id=dept_id,
            source_department_id=code,
            department_name=payload.department_name.strip(),
            service_scope=payload.service_scope.strip(),
            jurisdiction_type=payload.jurisdiction_type,
            is_exempt_24x7=payload.is_exempt_24x7,
            jurisdiction_ids=[j.id for j in linked_jurs],
        )
        self.departments[dept_id] = dept
        self.dept_lifecycle[dept_id] = "active"

        created_cats: list[CategoryPolicySummary] = []
        for cat in payload.categories:
            summary = CategoryPolicySummary(
                category_id=cat.category_id,
                category_name=cat.category_name,
                responsible_department_id=dept_id,
                sensitive=cat.sensitive,
                auto_resolution_allowed=cat.auto_resolution_allowed,
            )
            self.categories[cat.category_id] = summary
            created_cats.append(summary)

        provisioned_emp: DepartmentAgentRecord | None = None
        if payload.provision_template_id is not None:
            if payload.provision_template_id != TEMPLATE_STD_ID:
                raise HTTPException(status_code=404, detail="Agent template not found.")
            rev_id = uuid4()
            provisioned_emp, revs = _make_employee_record(
                department_id=dept_id,
                source_department_id=code,
                department_name=dept.department_name,
                employee_name=payload.employee_name or f"{dept.department_name} AI Specialist",
                rev_id=rev_id,
                status_val="active" if payload.auto_publish_employee else "draft",
            )
            if not payload.auto_publish_employee:
                provisioned_emp.active_published_revision_id = None
                provisioned_emp.active_published_revision = None
            else:
                self.revisions[dept_id] = revs
            self.employees[dept_id] = provisioned_emp

        self._audit(
            "admin",
            "department.provisioned",
            "app.departments",
            str(dept_id),
            {"source_department_id": code},
        )
        return CreateDepartmentResponse(
            department=dept,
            jurisdictions=linked_jurs,
            categories=created_cats,
            provisioned_employee=provisioned_emp,
        )

    def _compute_conflicts(
        self, source_department_id: UUID, payload: PreviewDepartmentSplitRequest
    ) -> tuple[dict[str, Any], list[SplitConflictItem]]:
        successor_codes = {s.source_department_id.strip().upper() for s in payload.successors}
        mapped_cats = {r.category_id for r in payload.routing_rules}
        conflicts: list[SplitConflictItem] = []

        for cat_id, cat in self.categories.items():
            if cat.responsible_department_id == source_department_id and cat_id not in mapped_cats:
                conflicts.append(
                    SplitConflictItem(
                        code="UNMAPPED_CATEGORY",
                        severity="error",
                        entity_id=cat_id,
                        message=f"Category {cat_id} has no successor routing rule.",
                    )
                )
        for rule in payload.routing_rules:
            if rule.target_source_department_id.strip().upper() not in successor_codes:
                conflicts.append(
                    SplitConflictItem(
                        code="UNKNOWN_RULE_TARGET",
                        severity="error",
                        entity_id=rule.category_id,
                        message=(
                            f"Routing target {rule.target_source_department_id} is not listed as a "
                            "successor."
                        ),
                    )
                )

        open_items = [
            wi
            for wi in self.work_items.values()
            if wi["department_id"] == source_department_id
            and wi["status"]
            in {
                "QUEUED_FOR_EMPLOYEE",
                "RUNNING",
                "WAITING_FOR_REVIEW",
                "BLOCKED_EMPLOYEE_UNAVAILABLE",
            }
        ]
        for wi in open_items:
            if wi["is_running"]:
                conflicts.append(
                    SplitConflictItem(
                        code="RUNNING_WORK_CANNOT_MIGRATE_MID_RUN",
                        severity="warning",
                        entity_id=str(wi["work_item_id"]),
                        message=(
                            f"Work item {wi['work_item_id']} is mid-execution and must remain "
                            "pinned on source revision."
                        ),
                    )
                )
        inventory = {
            "open_count": len(open_items),
            "queued_count": sum(1 for w in open_items if w["status"] == "QUEUED_FOR_EMPLOYEE"),
            "running_count": sum(1 for w in open_items if w["is_running"]),
            "waiting_approval_count": sum(
                1 for w in open_items if w["status"] == "WAITING_FOR_REVIEW"
            ),
            "items": [
                {
                    "work_item_id": str(w["work_item_id"]),
                    "grievance_id": str(w["grievance_id"]),
                    "status": w["status"],
                    "jurisdiction_id": str(w["jurisdiction_id"]) if w["jurisdiction_id"] else None,
                    "pinned_revision_id": str(w["pinned_revision_id"])
                    if w["pinned_revision_id"]
                    else None,
                    "is_running": w["is_running"],
                }
                for w in open_items
            ],
        }
        return inventory, conflicts

    def preview_department_split(
        self, actor_user_id: UUID, payload: PreviewDepartmentSplitRequest
    ) -> DepartmentSplitPlanView:
        self._require_admin(actor_user_id)
        src = self.departments.get(payload.source_department_id)
        if not src:
            raise HTTPException(status_code=404, detail="Source department not found.")
        inventory, conflicts = self._compute_conflicts(payload.source_department_id, payload)
        plan_status = "DRAFT" if any(c.severity == "error" for c in conflicts) else "VALIDATED"
        plan = DepartmentSplitPlanView(
            id=uuid4(),
            source_department_id=src.id,
            source_department_code=src.source_department_id,
            source_department_name=src.department_name,
            effective_at=payload.effective_at,
            plan_status=plan_status,  # type: ignore[arg-type]
            plan_version=1,
            successors=payload.successors,
            routing_rules=payload.routing_rules,
            work_decisions=payload.work_decisions,
            open_work_inventory=inventory,
            conflicts=conflicts,
            created_at=_now(),
        )
        self.split_plans[plan.id] = plan
        return plan.model_copy(deep=True)

    def list_split_plans(
        self, actor_user_id: UUID, *, source_department_id: UUID | None = None
    ) -> list[DepartmentSplitPlanView]:
        self._require_admin(actor_user_id)
        return [
            p.model_copy(deep=True)
            for p in self.split_plans.values()
            if source_department_id is None or p.source_department_id == source_department_id
        ]

    def apply_department_split(
        self,
        actor_user_id: UUID,
        actor_email: str | None,
        split_plan_id: UUID,
        payload: ApplyDepartmentSplitRequest,
    ) -> DepartmentSplitPlanView:
        self._require_admin(actor_user_id)
        _ = actor_email
        if (split_plan_id, payload.idempotency_key) in self.split_idempotency:
            return self.split_idempotency[(split_plan_id, payload.idempotency_key)].model_copy(
                deep=True
            )

        plan = self.split_plans.get(split_plan_id)
        if not plan:
            raise HTTPException(status_code=404, detail="Department split plan not found.")
        if plan.plan_version != payload.expected_plan_version:
            raise HTTPException(status_code=409, detail="Split plan version conflict.")
        if any(c.severity == "error" for c in plan.conflicts):
            raise HTTPException(
                status_code=422, detail="Split plan has unresolved error conflicts."
            )

        decision_map = {d.work_item_id: d for d in payload.work_decisions}
        for raw_item in plan.open_work_inventory.get("items", []):
            wid = UUID(raw_item["work_item_id"])
            wi = self.work_items.get(wid)
            if not wi:
                continue
            dec = decision_map.get(wid)
            if raw_item["is_running"] and dec and dec.action == "migrate_to_successor":
                raise HTTPException(
                    status_code=409,
                    detail=f"Running work item {wid} cannot migrate mid-run.",
                )

        # Create successor departments & AI employees
        code_to_id: dict[str, UUID] = {}
        for spec in plan.successors:
            resp = self.create_department_and_provision(
                actor_user_id,
                None,
                CreateDepartmentRequest(
                    source_department_id=spec.source_department_id,
                    department_name=spec.department_name,
                    service_scope=spec.service_scope,
                    existing_jurisdiction_ids=spec.jurisdiction_ids,
                    provision_template_id=spec.template_id or TEMPLATE_STD_ID,
                    employee_name=spec.employee_name,
                    auto_publish_employee=True,
                ),
            )
            code_to_id[spec.source_department_id.upper()] = resp.department.id

        for rule in plan.routing_rules:
            target_id = code_to_id[rule.target_source_department_id.upper()]
            self.routing_overrides.append(
                {
                    "split_plan_id": plan.id,
                    "source_department_id": plan.source_department_id,
                    "category_id": rule.category_id,
                    "jurisdiction_id": rule.jurisdiction_id,
                    "target_department_id": target_id,
                    "effective_from": plan.effective_at,
                }
            )

        migrated = 0
        pinned = 0
        for raw_item in plan.open_work_inventory.get("items", []):
            wid = UUID(raw_item["work_item_id"])
            wi = self.work_items.get(wid)
            if not wi:
                continue
            dec = decision_map.get(wid)
            if dec and dec.action == "migrate_to_successor" and dec.target_source_department_id:
                wi["department_id"] = code_to_id[dec.target_source_department_id.upper()]
                migrated += 1
            else:
                pinned += 1

        if payload.retire_source_department:
            self.dept_lifecycle[plan.source_department_id] = "retired"

        plan.plan_status = "APPLIED"
        plan.plan_version += 1
        plan.applied_at = _now()
        plan.applied_summary = {
            "successors": code_to_id,
            "migrated_work_items": migrated,
            "pinned_work_items": pinned,
            "retired_source_department": payload.retire_source_department,
        }
        self.split_idempotency[(split_plan_id, payload.idempotency_key)] = plan.model_copy(
            deep=True
        )
        self._audit(
            "admin",
            "department.split_applied",
            "app.department_split_plans",
            str(plan.id),
            plan.applied_summary,
        )
        return plan.model_copy(deep=True)


def _build_client(repo: FakeOperationsRepository, actor: AuthenticatedCitizen) -> TestClient:
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_current_citizen] = lambda: actor
    app.dependency_overrides[get_department_operations_service] = lambda: (
        DepartmentOperationsService(repo)
    )
    return TestClient(app)


def test_provider_health_reports_honest_configured_vs_unconfigured_state() -> None:
    empty_settings = Settings(
        gemini_api_key="", llm_api_key="", openai_api_key="", embedding_api_key=""
    )
    unconfigured = _compute_provider_health(empty_settings)
    by_id = {p.provider_id: p for p in unconfigured}
    assert by_id["google_gemini"].configured is False
    assert by_id["google_gemini"].status == "unconfigured"
    assert by_id["openai_compatible"].configured is False
    assert by_id["embedding_provider"].configured is False

    live_settings = Settings(gemini_api_key="test-gemini-key", openai_api_key="test-openai-key")
    configured = {p.provider_id: p for p in _compute_provider_health(live_settings)}
    assert configured["google_gemini"].configured is True
    assert configured["openai_compatible"].configured is True
    assert configured["embedding_provider"].configured is True


def test_create_department_from_config_validates_policies_and_provisions_employee() -> None:
    repo = FakeOperationsRepository()
    admin_actor = AuthenticatedCitizen(user_id=ADMIN_ID, email="admin@loksuno.gov.in")
    client = _build_client(repo, admin_actor)

    # Reject sensitive + auto_resolution_allowed policy combination
    bad_resp = client.post(
        "/api/v1/admin/ai/departments",
        json={
            "source_department_id": "DEPT-HEALTH-BAD",
            "department_name": "Public Health",
            "service_scope": "Sanitation inspection",
            "categories": [
                {
                    "category_id": "CAT-HEALTH-SEN",
                    "category_name": "Sensitive Inspection",
                    "subcategory": "Quarantine",
                    "sensitive": True,
                    "auto_resolution_allowed": True,
                }
            ],
        },
    )
    assert bad_resp.status_code == 422

    # Valid zero-code department + jurisdiction + category + template employee provisioning
    ok_resp = client.post(
        "/api/v1/admin/ai/departments",
        json={
            "source_department_id": "DEPT-STREETLIGHTS",
            "department_name": "Streetlight Maintenance",
            "service_scope": "Street illumination poles and feeder boxes",
            "existing_jurisdiction_ids": [str(JUR_NORTH_ID)],
            "categories": [
                {
                    "category_id": "CAT-LIGHT-OUTAGE",
                    "category_name": "Pole Light Outage",
                    "subcategory": "Unlit street",
                    "sla_days": 4,
                    "sensitive": False,
                    "auto_resolution_allowed": False,
                }
            ],
            "provision_template_id": str(TEMPLATE_STD_ID),
            "employee_name": "Streetlight AI Coordinator",
            "auto_publish_employee": True,
        },
    )
    assert ok_resp.status_code == 201
    body = ok_resp.json()
    assert body["department"]["source_department_id"] == "DEPT-STREETLIGHTS"
    assert len(body["categories"]) == 1
    assert body["provisioned_employee"]["employee_name"] == "Streetlight AI Coordinator"
    assert body["provisioned_employee"]["active_published_revision"]["revision_number"] == 1

    # Duplicate department code conflicts with 409
    dup_resp = client.post(
        "/api/v1/admin/ai/departments",
        json={
            "source_department_id": "DEPT-STREETLIGHTS",
            "department_name": "Streetlight Duplicate",
            "service_scope": "Duplicate check",
        },
    )
    assert dup_resp.status_code == 409


def test_pause_resume_and_immutable_rollback_preserve_inflight_runs() -> None:
    repo = FakeOperationsRepository()
    emp = repo.employees[ROADS_DEPT_ID]
    rev1_id = next(r.id for r in repo.revisions[ROADS_DEPT_ID].values() if r.revision_number == 1)
    rev2_id = emp.active_published_revision_id
    assert rev2_id is not None

    in_flight_run_id = uuid4()
    repo.runs[in_flight_run_id] = ActiveRunOperationsView(
        run_id=in_flight_run_id,
        run_kind="department_work",
        department_id=ROADS_DEPT_ID,
        department_name="Roads & Bridges",
        grievance_id=uuid4(),
        tracking_ref="LOK-2026-0091",
        status="RUNNING",
        pinned_revision_id=rev2_id,
        pinned_revision_number=2,
        steps_used=2,
        tool_calls_used=1,
        created_at=_now(),
    )

    # Non-admin officer blocked from admin pause/rollback
    officer_client = _build_client(
        repo, AuthenticatedCitizen(user_id=ROADS_OFFICER_ID, email="roads@loksuno.gov.in")
    )
    assert (
        officer_client.post(
            f"/api/v1/admin/ai/employees/{ROADS_DEPT_ID}/lifecycle",
            json={"action": "pause", "reason": "Unauthorized pause"},
        ).status_code
        == 403
    )

    admin_client = _build_client(
        repo, AuthenticatedCitizen(user_id=ADMIN_ID, email="admin@loksuno.gov.in")
    )
    # Pause increments draft_version
    pause_resp = admin_client.post(
        f"/api/v1/admin/ai/employees/{ROADS_DEPT_ID}/lifecycle",
        json={"action": "pause", "reason": "Maintenance pause", "expected_draft_version": 2},
    )
    assert pause_resp.status_code == 200
    assert pause_resp.json()["status"] == "paused"
    assert pause_resp.json()["draft_version"] == 3

    # Stale draft_version yields 409 conflict
    stale_resp = admin_client.post(
        f"/api/v1/admin/ai/employees/{ROADS_DEPT_ID}/lifecycle",
        json={"action": "resume", "reason": "Stale resume", "expected_draft_version": 2},
    )
    assert stale_resp.status_code == 409

    # Resume then roll back pointer from v2 back to v1
    resume_resp = admin_client.post(
        f"/api/v1/admin/ai/employees/{ROADS_DEPT_ID}/lifecycle",
        json={"action": "resume", "reason": "Verified", "expected_draft_version": 3},
    )
    assert resume_resp.status_code == 200

    rb_resp = admin_client.post(
        f"/api/v1/admin/ai/employees/{ROADS_DEPT_ID}/rollback",
        json={
            "target_revision_id": str(rev1_id),
            "note": "Revert prompt change",
            "expected_draft_version": 4,
        },
    )
    assert rb_resp.status_code == 200
    assert rb_resp.json()["active_published_revision_id"] == str(rev1_id)
    assert rb_resp.json()["active_published_revision"]["revision_number"] == 1
    # Immutable v2 snapshot remains untouched, AND running job remains pinned to v2!
    assert repo.revisions[ROADS_DEPT_ID][rev2_id].revision_number == 2
    assert repo.runs[in_flight_run_id].pinned_revision_id == rev2_id


def test_operations_dashboard_dlq_retry_and_run_cancel_authorization() -> None:
    repo = FakeOperationsRepository()
    dlq_job_id = uuid4()
    run_id = uuid4()
    repo.jobs[dlq_job_id] = WorkflowJobView(
        id=dlq_job_id,
        job_type="department_work",
        grievance_id=uuid4(),
        tracking_ref="LOK-2026-0112",
        department_id=ROADS_DEPT_ID,
        department_name="Roads & Bridges",
        status="DEAD_LETTER",
        attempt_count=3,
        last_error_code="TOOL_TIMEOUT",
        updated_at=_now(),
    )
    repo.runs[run_id] = ActiveRunOperationsView(
        run_id=run_id,
        run_kind="department_work",
        department_id=ROADS_DEPT_ID,
        department_name="Roads & Bridges",
        grievance_id=uuid4(),
        tracking_ref="LOK-2026-0113",
        status="WAITING_FOR_APPROVAL",
        pinned_revision_id=repo.employees[ROADS_DEPT_ID].active_published_revision_id,  # type: ignore[arg-type]
        pinned_revision_number=2,
        steps_used=3,
        tool_calls_used=2,
        created_at=_now(),
    )

    water_client = _build_client(
        repo, AuthenticatedCitizen(user_id=WATER_OFFICER_ID, email="water@loksuno.gov.in")
    )
    roads_client = _build_client(
        repo, AuthenticatedCitizen(user_id=ROADS_OFFICER_ID, email="roads@loksuno.gov.in")
    )

    # Cross-department officer cannot cancel or retry Roads work
    assert (
        water_client.post(
            f"/api/v1/officer/ai/jobs/{dlq_job_id}/retry",
            json={"force": True, "reason": "cross dept"},
        ).status_code
        == 403
    )
    assert (
        water_client.post(
            f"/api/v1/officer/ai/runs/{run_id}/cancel", json={"reason": "cross dept"}
        ).status_code
        == 403
    )

    # Roads officer sees degraded queue due to DEAD_LETTER job
    dash = roads_client.get("/api/v1/officer/ai/operations").json()
    assert dash["queue_health"]["status"] == "degraded"
    assert dash["queue_health"]["dead_letter_jobs"] == 1
    assert dash["pending_approvals_count"] == 1

    # Retrying DEAD_LETTER without force=true is blocked (409)
    assert (
        roads_client.post(
            f"/api/v1/officer/ai/jobs/{dlq_job_id}/retry",
            json={"force": False, "reason": "no force"},
        ).status_code
        == 409
    )
    # With force=true, DLQ job re-queues cleanly and attempt_count resets
    retried = roads_client.post(
        f"/api/v1/officer/ai/jobs/{dlq_job_id}/retry",
        json={"force": True, "reason": "Upstream recovered"},
    )
    assert retried.status_code == 200
    assert retried.json()["status"] == "PENDING"
    assert retried.json()["attempt_count"] == 0

    # Cancel waiting run cleanly and block double-cancel with 409
    cancelled = roads_client.post(
        f"/api/v1/officer/ai/runs/{run_id}/cancel",
        json={"reason": "Superseded by supervisor manual action"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert (
        roads_client.post(
            f"/api/v1/officer/ai/runs/{run_id}/cancel", json={"reason": "Again"}
        ).status_code
        == 409
    )


def test_reviewed_department_split_preserves_history_and_midrun_pinning() -> None:
    repo = FakeOperationsRepository()
    queued_work_id = uuid4()
    running_work_id = uuid4()
    historical_grievance_id = uuid4()
    sla_due = _now() + timedelta(days=3)

    repo.grievances[historical_grievance_id] = {
        "id": historical_grievance_id,
        "tracking_ref": "LOK-2026-0042",
        "assigned_department_id": ROADS_DEPT_ID,
        "sla_due_at": sla_due,
    }
    repo.work_items[queued_work_id] = {
        "work_item_id": queued_work_id,
        "grievance_id": historical_grievance_id,
        "department_id": ROADS_DEPT_ID,
        "status": "QUEUED_FOR_EMPLOYEE",
        "jurisdiction_id": JUR_NORTH_ID,
        "pinned_revision_id": repo.employees[ROADS_DEPT_ID].active_published_revision_id,
        "is_running": False,
    }
    repo.work_items[running_work_id] = {
        "work_item_id": running_work_id,
        "grievance_id": uuid4(),
        "department_id": ROADS_DEPT_ID,
        "status": "RUNNING",
        "jurisdiction_id": JUR_SOUTH_ID,
        "pinned_revision_id": repo.employees[ROADS_DEPT_ID].active_published_revision_id,
        "is_running": True,
    }

    admin_client = _build_client(
        repo, AuthenticatedCitizen(user_id=ADMIN_ID, email="admin@loksuno.gov.in")
    )

    # Preview missing CAT-ROADS-BRIDGE -> reports UNMAPPED_CATEGORY error & blocks apply
    incomplete_preview = admin_client.post(
        "/api/v1/admin/ai/departments/splits/preview",
        json={
            "source_department_id": str(ROADS_DEPT_ID),
            "effective_at": _now().isoformat(),
            "successors": [
                {
                    "source_department_id": "DEPT-ROADS-NORTH",
                    "department_name": "Roads North",
                    "service_scope": "Northern arterial roads",
                    "jurisdiction_ids": [str(JUR_NORTH_ID)],
                },
                {
                    "source_department_id": "DEPT-ROADS-SOUTH",
                    "department_name": "Roads South",
                    "service_scope": "Southern arterial roads",
                    "jurisdiction_ids": [str(JUR_SOUTH_ID)],
                },
            ],
            "routing_rules": [
                {
                    "category_id": "CAT-ROADS-POTHOLE",
                    "target_source_department_id": "DEPT-ROADS-NORTH",
                }
            ],
            "work_decisions": [],
        },
    )
    assert incomplete_preview.status_code == 200
    bad_plan = incomplete_preview.json()
    assert bad_plan["plan_status"] == "DRAFT"
    conflict_codes = {c["code"] for c in bad_plan["conflicts"]}
    assert "UNMAPPED_CATEGORY" in conflict_codes
    assert "RUNNING_WORK_CANNOT_MIGRATE_MID_RUN" in conflict_codes
    assert (
        admin_client.post(
            f"/api/v1/admin/ai/departments/splits/{bad_plan['id']}/apply",
            json={
                "expected_plan_version": bad_plan["plan_version"],
                "idempotency_key": "apply-bad",
                "work_decisions": [],
                "retire_source_department": True,
            },
        ).status_code
        == 422
    )

    # Complete preview with both categories mapped
    good_preview = admin_client.post(
        "/api/v1/admin/ai/departments/splits/preview",
        json={
            "source_department_id": str(ROADS_DEPT_ID),
            "effective_at": _now().isoformat(),
            "successors": [
                {
                    "source_department_id": "DEPT-ROADS-NORTH",
                    "department_name": "Roads North",
                    "service_scope": "Northern arterial roads",
                    "jurisdiction_ids": [str(JUR_NORTH_ID)],
                    "template_id": str(TEMPLATE_STD_ID),
                },
                {
                    "source_department_id": "DEPT-ROADS-SOUTH",
                    "department_name": "Roads South",
                    "service_scope": "Southern arterial roads",
                    "jurisdiction_ids": [str(JUR_SOUTH_ID)],
                    "template_id": str(TEMPLATE_STD_ID),
                },
            ],
            "routing_rules": [
                {
                    "category_id": "CAT-ROADS-POTHOLE",
                    "target_source_department_id": "DEPT-ROADS-NORTH",
                },
                {
                    "category_id": "CAT-ROADS-BRIDGE",
                    "target_source_department_id": "DEPT-ROADS-SOUTH",
                },
            ],
            "work_decisions": [],
        },
    ).json()
    assert good_preview["plan_status"] == "VALIDATED"

    # Attempting to force-migrate a running item is blocked with 409
    assert (
        admin_client.post(
            f"/api/v1/admin/ai/departments/splits/{good_preview['id']}/apply",
            json={
                "expected_plan_version": 1,
                "idempotency_key": "try-midrun-migrate",
                "work_decisions": [
                    {
                        "work_item_id": str(running_work_id),
                        "action": "migrate_to_successor",
                        "target_source_department_id": "DEPT-ROADS-SOUTH",
                    }
                ],
                "retire_source_department": True,
            },
        ).status_code
        == 409
    )

    # Atomic apply with safe decisions + idempotency key
    apply_payload = {
        "expected_plan_version": 1,
        "idempotency_key": "apply-clean-split-v1",
        "work_decisions": [
            {
                "work_item_id": str(queued_work_id),
                "action": "migrate_to_successor",
                "target_source_department_id": "DEPT-ROADS-NORTH",
            },
            {
                "work_item_id": str(running_work_id),
                "action": "keep_pinned_on_source",
            },
        ],
        "retire_source_department": True,
    }
    first_apply = admin_client.post(
        f"/api/v1/admin/ai/departments/splits/{good_preview['id']}/apply",
        json=apply_payload,
    )
    assert first_apply.status_code == 200
    applied_body = first_apply.json()
    assert applied_body["plan_status"] == "APPLIED"
    assert applied_body["applied_summary"]["migrated_work_items"] == 1
    assert applied_body["applied_summary"]["pinned_work_items"] == 1
    assert repo.dept_lifecycle[ROADS_DEPT_ID] == "retired"
    north_id = UUID(applied_body["applied_summary"]["successors"]["DEPT-ROADS-NORTH"])
    # Queued item moved, running item stayed on source, historical grievance SLA & attribution
    # preserved
    assert repo.work_items[queued_work_id]["department_id"] == north_id
    assert repo.work_items[running_work_id]["department_id"] == ROADS_DEPT_ID
    assert repo.grievances[historical_grievance_id]["assigned_department_id"] == ROADS_DEPT_ID
    assert repo.grievances[historical_grievance_id]["sla_due_at"] == sla_due

    # Replay with exact idempotency_key returns existing applied summary without re-executing
    replay = admin_client.post(
        f"/api/v1/admin/ai/departments/splits/{good_preview['id']}/apply",
        json=apply_payload,
    )
    assert replay.status_code == 200
    assert replay.json()["plan_status"] == "APPLIED"


class _FakeResult:
    def __init__(self, rows: list[tuple[Any, ...]] | None = None, scalar: Any = None) -> None:
        self._rows = rows or []
        self._scalar = scalar

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows

    def fetchone(self) -> tuple[Any, ...] | None:
        if self._scalar is not None:
            return (self._scalar,)
        return self._rows[0] if self._rows else None


class _FakeCatalogueConn:
    def __init__(self) -> None:
        self.north_id = UUID("11111111-aaaa-1111-1111-111111111111")
        self.queries_seen: list[str] = []

    def execute(self, sql: str, params: Any = None) -> _FakeResult:
        _ = params
        self.queries_seen.append(sql)
        if "to_regclass" in sql:
            return _FakeResult(scalar="app.department_routing_overrides")
        if "FROM app.category_master" in sql:
            return _FakeResult(
                rows=[
                    (
                        "CAT-ROADS-POTHOLE",
                        "Road Potholes",
                        "Asphalt pothole",
                        self.north_id,
                        "DEPT-ROADS-NORTH",
                        "Roads North",
                        "Northern arterial roads",
                        7,
                        False,
                        False,
                        "MEDIUM",
                        False,
                        "Routed via active effective-dated override",
                    )
                ]
            )
        if "FROM app.department_jurisdictions" in sql:
            return _FakeResult(rows=[(self.north_id, JUR_NORTH_ID)])
        if "FROM app.departments" in sql:
            return _FakeResult(
                rows=[
                    (
                        self.north_id,
                        "DEPT-ROADS-NORTH",
                        "Roads North",
                        "Northern arterial roads",
                    )
                ]
            )
        if "FROM app.jurisdictions" in sql:
            return _FakeResult(rows=[(JUR_NORTH_ID, "WARD-NORTH", "North Ward", "WARD")])
        return _FakeResult()


def test_classification_catalogue_loader_applies_effective_routing_overrides() -> None:
    conn = _FakeCatalogueConn()
    cat = _load_catalogue_in_conn(conn)
    assert len(cat.categories) == 1
    assert cat.categories[0].responsible_department_id == conn.north_id
    assert cat.categories[0].source_department_id == "DEPT-ROADS-NORTH"
    assert any("d.is_active = true" in q for q in conn.queries_seen)
    assert any("LEFT JOIN LATERAL" in q for q in conn.queries_seen)
