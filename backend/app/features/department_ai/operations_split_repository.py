"""Department provisioning, split conflict evaluation & split execution mixin."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.features.department_ai.operations_schemas import (
    ApplyDepartmentSplitRequest,
    CreateDepartmentRequest,
    CreateDepartmentResponse,
    DepartmentSplitPlanView,
    PreviewDepartmentSplitRequest,
    SplitCategoryRoutingRule,
    SplitConflictItem,
    SplitSuccessorSpec,
    WorkItemMigrationDecision,
)
from app.features.department_ai.schemas import (
    CategoryPolicySummary,
    DepartmentAgentRecord,
    DepartmentReferenceOption,
    JurisdictionReferenceOption,
)


class _OperationsSplitMixin:
    def create_department_and_provision(
        self, actor_user_id: UUID, actor_email: str | None, payload: CreateDepartmentRequest
    ) -> CreateDepartmentResponse:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_admin(conn, actor_user_id)
            dup = conn.execute(
                "SELECT 1 FROM app.departments WHERE UPPER(source_department_id) = UPPER(%s)",
                (payload.source_department_id.strip(),),
            ).fetchone()
            if dup:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Department '{payload.source_department_id}' already exists.",
                )
            for cat in payload.categories:
                if cat.sensitive and cat.auto_resolution_allowed:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail=(
                            f"Category '{cat.category_id}' violates sensitive auto-resolution "
                            "prohibition."
                        ),
                    )

        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            d_ins = conn.execute(
                """
                INSERT INTO app.departments (
                    source_department_id, department_name, service_scope,
                    jurisdiction_type, is_exempt_24x7, is_active, lifecycle_status
                )
                VALUES (%s, %s, %s, %s, %s, true, 'active')
                RETURNING id, source_department_id, department_name, service_scope,
                jurisdiction_type, is_exempt_24x7
                """,
                (
                    payload.source_department_id.strip(),
                    payload.department_name.strip(),
                    payload.service_scope.strip(),
                    payload.jurisdiction_type.strip(),
                    payload.is_exempt_24x7,
                ),
            ).fetchone()
            assert d_ins is not None
            dept_id = d_ins[0]
            dept_opt = DepartmentReferenceOption(
                id=dept_id,
                source_department_id=d_ins[1],
                department_name=d_ins[2],
                service_scope=d_ins[3],
                jurisdiction_type=d_ins[4],
                is_exempt_24x7=bool(d_ins[5]),
            )

            linked_jurs: list[JurisdictionReferenceOption] = []
            for jid in payload.existing_jurisdiction_ids:
                conn.execute(
                    "INSERT INTO app.department_jurisdictions (department_id, jurisdiction_id) "
                    "VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (str(dept_id), str(jid)),
                )
                jr = conn.execute(
                    "SELECT id, jurisdiction_code, name, jurisdiction_level FROM app.jurisdictions "
                    "WHERE id = %s",
                    (str(jid),),
                ).fetchone()
                if jr:
                    linked_jurs.append(
                        JurisdictionReferenceOption(
                            id=jr[0],
                            jurisdiction_code=jr[1],
                            name=jr[2],
                            jurisdiction_level=jr[3],
                        )
                    )

            for nj in payload.new_jurisdictions:
                jr = conn.execute(
                    """
                    INSERT INTO app.jurisdictions (jurisdiction_code, name, jurisdiction_level)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (jurisdiction_code) DO UPDATE SET name = EXCLUDED.name
                    RETURNING id, jurisdiction_code, name, jurisdiction_level
                    """,
                    (nj.jurisdiction_code.strip(), nj.name.strip(), nj.jurisdiction_level),
                ).fetchone()
                assert jr is not None
                conn.execute(
                    "INSERT INTO app.department_jurisdictions (department_id, jurisdiction_id) "
                    "VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (str(dept_id), str(jr[0])),
                )
                linked_jurs.append(
                    JurisdictionReferenceOption(
                        id=jr[0],
                        jurisdiction_code=jr[1],
                        name=jr[2],
                        jurisdiction_level=jr[3],
                    )
                )

            created_cats: list[CategoryPolicySummary] = []
            for cat in payload.categories:
                c_row = conn.execute(
                    """
                    INSERT INTO app.category_master (
                        category_id, category_name, subcategory, responsible_department_id,
                        source_department_id, default_assignee_label, sla_days, sensitive,
                        identity_hiding, default_priority, auto_resolution_allowed, policy_note
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING category_id, category_name, subcategory, sla_days, sensitive,
                              identity_hiding, default_priority, auto_resolution_allowed
                    """,
                    (
                        cat.category_id,
                        cat.category_name,
                        cat.subcategory,
                        str(dept_id),
                        dept_opt.source_department_id,
                        cat.default_assignee_label,
                        cat.sla_days,
                        cat.sensitive,
                        cat.identity_hiding,
                        cat.default_priority,
                        cat.auto_resolution_allowed,
                        cat.policy_note,
                    ),
                ).fetchone()
                assert c_row is not None
                created_cats.append(
                    CategoryPolicySummary(
                        category_id=c_row[0],
                        category_name=c_row[1],
                        responsible_department_id=dept_id,
                        sensitive=bool(c_row[4]),
                        auto_resolution_allowed=bool(c_row[7]),
                    )
                )

            conn.execute(
                """
                SELECT app.append_audit_event(
                    NULL::uuid, 'system', 'department.provisioned',
                    'app.departments', %s, 'department-ai-ops-v1', 'SUCCEEDED', %s::jsonb
                )
                """,
                (
                    str(dept_id),
                    json.dumps(
                        {
                            "source_department_id": dept_opt.source_department_id,
                            "jurisdictions_count": len(linked_jurs),
                            "categories_count": len(created_cats),
                        }
                    ),
                ),
            )

        provisioned_emp: DepartmentAgentRecord | None = None
        if payload.provision_template_id is not None:
            provisioned_emp = self._provision_employee_from_template(
                actor_user_id=actor_user_id,
                actor_email=actor_email,
                department=dept_opt,
                template_id=payload.provision_template_id,
                employee_name=payload.employee_name,
                publish_immediately=payload.auto_publish_employee,
            )

        return CreateDepartmentResponse(
            department=dept_opt,
            jurisdictions=linked_jurs,
            categories=created_cats,
            provisioned_employee=provisioned_emp,
        )

    def _provision_employee_from_template(
        self,
        *,
        actor_user_id: UUID,
        actor_email: str | None,
        department: DepartmentReferenceOption,
        template_id: UUID,
        employee_name: str | None,
        publish_immediately: bool,
        conn: Any | None = None,
    ) -> DepartmentAgentRecord:
        if conn is not None:
            templates = self._ai_repo.list_templates(actor_user_id)
        else:
            templates = self._ai_repo.list_templates(actor_user_id)
        tmpl = next((t for t in templates if t.id == template_id), None)
        if not tmpl or tmpl.latest_version is None:
            raise HTTPException(status_code=404, detail="Agent template not found.")
        lv = tmpl.latest_version
        from app.features.department_ai.schemas import (
            DepartmentEmployeeDraftInput,
            ToolGrantInput,
        )

        draft = DepartmentEmployeeDraftInput(
            department_id=department.id,
            template_id=tmpl.id,
            template_version_id=lv.id,
            employee_name=employee_name or f"{department.department_name} AI Specialist",
            purpose=lv.default_purpose,
            instructions=lv.default_instructions,
            model_provider=lv.default_provider,
            model_name=lv.default_model,
            scope_mode="department_all",
            jurisdiction_ids=[],
            enabled_capabilities=list(lv.default_capabilities),
            tool_grants=[
                ToolGrantInput(
                    tool_name=g.tool_name,
                    permission_mode=g.permission_mode,
                    scope_patterns=list(g.scope_patterns),
                    constraints=dict(g.constraints),
                )
                for g in lv.default_tool_grants
            ],
            connector_bindings=[],
            operational_limits=lv.default_operational_limits,
            escalation_policy=lv.default_escalation_policy,
            status="active" if publish_immediately else "draft",
        )
        if conn is not None:
            emp = self._ai_repo._upsert_employee_draft_in_conn(conn, actor_user_id, draft)
            if publish_immediately:
                emp, _ = self._ai_repo._publish_employee_revision_in_conn(
                    conn,
                    actor_user_id,
                    actor_email,
                    department.id,
                    emp.draft_version,
                    "Initial revision provisioned from template.",
                )
            return emp

        emp = self._ai_repo.upsert_employee_draft(actor_user_id, draft)
        if publish_immediately:
            emp, _ = self._ai_repo.publish_employee_revision(
                actor_user_id,
                actor_email,
                department.id,
                emp.draft_version,
                "Initial revision provisioned from template.",
            )
        return emp

    def _provision_successor_in_conn(
        self,
        *,
        conn: Any,
        actor_user_id: UUID,
        actor_email: str | None,
        src_dept_id: UUID,
        succ_id: UUID,
        spec: SplitSuccessorSpec,
    ) -> tuple[UUID | None, UUID | None]:
        """Atomically provision & publish a successor employee inside the split transaction."""
        dept_opt = DepartmentReferenceOption(
            id=succ_id,
            source_department_id=spec.source_department_id,
            department_name=spec.department_name,
            service_scope=spec.service_scope,
        )
        if spec.template_id is not None:
            emp = self._provision_employee_from_template(
                actor_user_id=actor_user_id,
                actor_email=actor_email,
                department=dept_opt,
                template_id=spec.template_id,
                employee_name=spec.employee_name,
                publish_immediately=True,
                conn=conn,
            )
            return emp.id, (
                emp.published_revision.id
                if emp.published_revision
                else emp.active_published_revision_id
            )

        existing = conn.execute(
            "SELECT id, active_published_revision_id FROM app.department_agents WHERE "
            "department_id = %s",
            (str(succ_id),),
        ).fetchone()
        if existing and existing[1] is not None:
            return existing[0], existing[1]

        src_agent = conn.execute(
            """
            SELECT template_id, template_version_id, employee_name, purpose, instructions,
                   model_provider, model_name, enabled_capabilities, operational_limits,
                   escalation_policy, id
            FROM app.department_agents
            WHERE department_id = %s
            LIMIT 1
            """,
            (str(src_dept_id),),
        ).fetchone()
        if not src_agent:
            return None, None

        grant_rows = conn.execute(
            "SELECT tool_name, permission_mode, scope_patterns, constraints FROM "
            "app.agent_tool_grants WHERE department_agent_id = %s",
            (str(src_agent[10]),),
        ).fetchall()
        from app.features.department_ai.schemas import (
            DepartmentEmployeeDraftInput,
            EscalationPolicy,
            OperationalLimits,
            ToolGrantInput,
        )

        draft = DepartmentEmployeeDraftInput(
            department_id=succ_id,
            template_id=src_agent[0],
            template_version_id=src_agent[1],
            employee_name=spec.employee_name or f"{spec.department_name} AI Specialist",
            purpose=str(src_agent[3]),
            instructions=str(src_agent[4]),
            model_provider=src_agent[5],
            model_name=str(src_agent[6]),
            scope_mode="department_all",
            jurisdiction_ids=[],
            enabled_capabilities=list(src_agent[7] or []),
            tool_grants=[
                ToolGrantInput(
                    tool_name=str(gr[0]),
                    permission_mode=gr[1],
                    scope_patterns=list(gr[2] or []),
                    constraints=dict(gr[3] or {}),
                )
                for gr in grant_rows
            ],
            connector_bindings=[],
            operational_limits=OperationalLimits(**(src_agent[8] or {})),
            escalation_policy=EscalationPolicy(**(src_agent[9] or {})),
            status="active",
        )
        emp = self._ai_repo._upsert_employee_draft_in_conn(conn, actor_user_id, draft)
        emp, rev = self._ai_repo._publish_employee_revision_in_conn(
            conn,
            actor_user_id,
            actor_email,
            succ_id,
            emp.draft_version,
            f"Provisioned successor AI employee for split of {src_dept_id}.",
        )
        return emp.id, rev.id

    def _execute_due_split_effects_in_conn(
        self,
        *,
        conn: Any,
        actor_user_id: UUID | None,
        split_plan_id: UUID,
        src_dept_id: UUID,
        succ_id_by_code: dict[str, UUID],
        succ_agent_by_id: dict[UUID, tuple[UUID | None, UUID | None]],
        work_decisions: list[WorkItemMigrationDecision],
        retire_source_department: bool,
    ) -> tuple[int, int]:
        migrated_cnt = 0
        pinned_kept_cnt = 0
        for dec in work_decisions:
            if (
                dec.action == "migrate_to_successor"
                and dec.target_source_department_id in succ_id_by_code
            ):
                target_id = succ_id_by_code[dec.target_source_department_id]
                succ_agent_id, succ_rev_id = succ_agent_by_id.get(target_id, (None, None))
                res_row = conn.execute(
                    """
                    UPDATE app.department_ai_work_items
                    SET department_id = %s,
                        department_agent_id = COALESCE(%s, department_agent_id),
                        pinned_revision_id = COALESCE(%s, pinned_revision_id),
                        updated_at = now()
                    WHERE id = %s
                      AND department_id = %s
                      AND status = 'QUEUED_FOR_EMPLOYEE'
                    RETURNING grievance_id, jurisdiction_id
                    """,
                    (
                        str(target_id),
                        str(succ_agent_id) if succ_agent_id else None,
                        str(succ_rev_id) if succ_rev_id else None,
                        str(dec.work_item_id),
                        str(src_dept_id),
                    ),
                ).fetchone()
                if res_row is not None:
                    migrated_cnt += 1
                    gid, jid = res_row[0], res_row[1]
                    conn.execute(
                        """
                        UPDATE app.grievances
                        SET department_id = %s, updated_at = now()
                        WHERE id = %s AND department_id = %s
                        """,
                        (str(target_id), str(gid), str(src_dept_id)),
                    )
                    conn.execute(
                        """
                        UPDATE app.grievance_assignments
                        SET effective_to = now()
                        WHERE grievance_id = %s AND effective_to IS NULL
                        """,
                        (str(gid),),
                    )
                    conn.execute(
                        """
                        INSERT INTO app.grievance_assignments (
                            grievance_id, department_id, jurisdiction_id,
                            assigned_by_user_id, assignment_reason
                        )
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (
                            str(gid),
                            str(target_id),
                            str(jid) if jid else None,
                            str(actor_user_id) if actor_user_id else None,
                            f"Migrated queued work item on department split {split_plan_id}",
                        ),
                    )
            elif dec.action == "cancel":
                conn.execute(
                    """
                    UPDATE app.department_ai_work_items
                    SET status = 'HANDLED',
                        blocked_reason = 'Cancelled during department split',
                        updated_at = now()
                    WHERE id = %s AND department_id = %s
                      AND status IN ('QUEUED_FOR_EMPLOYEE', 'BLOCKED_EMPLOYEE_UNAVAILABLE')
                    """,
                    (str(dec.work_item_id), str(src_dept_id)),
                )
            else:
                pinned_kept_cnt += 1

        conn.execute(
            """
            UPDATE app.departments
            SET lifecycle_status = %s,
                is_active = %s,
                retired_at = CASE WHEN %s = 'retired' THEN now() ELSE retired_at END,
                superseded_by_department_ids = %s::uuid[],
                updated_at = now()
            WHERE id = %s
            """,
            (
                "retired" if retire_source_department else "splitting",
                not retire_source_department,
                "retired" if retire_source_department else "splitting",
                [str(x) for x in succ_id_by_code.values()],
                str(src_dept_id),
            ),
        )
        if retire_source_department:
            conn.execute(
                "UPDATE app.department_agents SET status = 'paused', updated_at = now() WHERE "
                "department_id = %s",
                (str(src_dept_id),),
            )
        return migrated_cnt, pinned_kept_cnt

    def _activate_due_splits_best_effort(self) -> int:
        try:
            return self.activate_due_department_splits()
        except Exception:
            return 0

    def activate_due_department_splits(self, actor_user_id: UUID | None = None) -> int:
        activated = 0
        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            has_table = bool(
                conn.execute(
                    "SELECT to_regclass('app.department_split_plans') IS NOT NULL"
                ).fetchone()[0]
            )
            if not has_table:
                return 0
            due_plans = conn.execute(
                """
                SELECT id, source_department_id, work_migration_decisions,
                       applied_summary, open_work_inventory
                FROM app.department_split_plans
                WHERE plan_status = 'SCHEDULED'
                  AND effective_at <= now()
                ORDER BY effective_at ASC
                FOR UPDATE SKIP LOCKED
                """
            ).fetchall()
            for prow in due_plans:
                plan_id, src_dept_id, raw_decs, raw_summary, raw_inv = prow
                summary = dict(raw_summary or {})
                succ_map_raw = summary.get("successor_department_ids") or {}
                succ_id_by_code = {str(k): UUID(str(v)) for k, v in succ_map_raw.items()}
                agents_raw = summary.get("provisioned_successor_agents") or {}
                succ_agent_by_id: dict[UUID, tuple[UUID | None, UUID | None]] = {}
                for d_str, info in agents_raw.items():
                    succ_agent_by_id[UUID(str(d_str))] = (
                        UUID(str(info["agent_id"])) if info.get("agent_id") else None,
                        UUID(str(info["revision_id"])) if info.get("revision_id") else None,
                    )
                decisions = [WorkItemMigrationDecision(**d) for d in (raw_decs or [])]
                retire_flag = bool(summary.get("retire_source_department", True))
                migrated_cnt, kept_cnt = self._execute_due_split_effects_in_conn(
                    conn=conn,
                    actor_user_id=actor_user_id,
                    split_plan_id=plan_id,
                    src_dept_id=src_dept_id,
                    succ_id_by_code=succ_id_by_code,
                    succ_agent_by_id=succ_agent_by_id,
                    work_decisions=decisions,
                    retire_source_department=retire_flag,
                )
                summary["migrated_queued_work_items"] = migrated_cnt
                summary["kept_pinned_work_items"] = kept_cnt
                summary["activated_at"] = datetime.now(UTC).isoformat()
                conn.execute(
                    """
                    UPDATE app.department_split_plans
                    SET plan_status = 'APPLIED',
                        plan_version = plan_version + 1,
                        applied_summary = %s::jsonb,
                        applied_at = now()
                    WHERE id = %s
                    """,
                    (json.dumps(summary), str(plan_id)),
                )
                conn.execute(
                    """
                    SELECT app.append_audit_event(
                        NULL::uuid, 'system', 'department.split_activated',
                        'app.department_split_plans', %s, 'department-ai-ops-v1', 'SUCCEEDED',
                            %s::jsonb
                    )
                    """,
                    (str(plan_id), json.dumps(summary)),
                )
                activated += 1
        return activated

    def _evaluate_split_conflicts(
        self,
        *,
        conn: Any,
        source_dept_id: UUID,
        successors: list[SplitSuccessorSpec],
        routing_rules: list[SplitCategoryRoutingRule],
        work_decisions: list[WorkItemMigrationDecision],
    ) -> tuple[dict[str, Any], list[SplitConflictItem]]:
        conflicts: list[SplitConflictItem] = []
        succ_codes = [s.source_department_id.strip() for s in successors]
        if len(succ_codes) != len(set(succ_codes)):
            conflicts.append(
                SplitConflictItem(
                    code="DUPLICATE_SUCCESSOR_CODE",
                    severity="error",
                    message="Successor departments must have distinct source_department_id codes.",
                )
            )

        cat_rows = conn.execute(
            "SELECT category_id, category_name FROM app.category_master WHERE "
            "responsible_department_id = %s",
            (str(source_dept_id),),
        ).fetchall()
        mapped_cats = {r.category_id for r in routing_rules}
        for cid, cname in cat_rows:
            if cid not in mapped_cats:
                conflicts.append(
                    SplitConflictItem(
                        code="UNMAPPED_CATEGORY",
                        severity="error",
                        entity_id=str(cid),
                        message=f"Category {cid} ({cname}) has no successor routing rule.",
                    )
                )
        for rule in routing_rules:
            if rule.target_source_department_id not in succ_codes:
                conflicts.append(
                    SplitConflictItem(
                        code="UNKNOWN_TARGET_SUCCESSOR",
                        severity="error",
                        entity_id=rule.category_id,
                        message=(
                            f"Routing rule for {rule.category_id} points to unknown successor '"
                            f"{rule.target_source_department_id}'."
                        ),
                    )
                )

        wi_rows = conn.execute(
            """
            SELECT id, status, pinned_revision_id
            FROM app.department_ai_work_items
            WHERE department_id = %s
              AND status IN ('QUEUED_FOR_EMPLOYEE', 'RUNNING', 'WAITING_FOR_REVIEW',
                  'BLOCKED_EMPLOYEE_UNAVAILABLE', 'FAILED')
            """,
            (str(source_dept_id),),
        ).fetchall()
        decision_map = {d.work_item_id: d for d in work_decisions}
        queued_cnt = running_cnt = waiting_cnt = blocked_cnt = failed_cnt = 0
        for wid, wst, _ in wi_rows:
            if wst == "QUEUED_FOR_EMPLOYEE":
                queued_cnt += 1
            elif wst == "RUNNING":
                running_cnt += 1
            elif wst == "WAITING_FOR_REVIEW":
                waiting_cnt += 1
            elif wst == "BLOCKED_EMPLOYEE_UNAVAILABLE":
                blocked_cnt += 1
            elif wst == "FAILED":
                failed_cnt += 1

            dec = decision_map.get(wid)
            if wst in {"RUNNING", "WAITING_FOR_REVIEW"} and dec is None:
                conflicts.append(
                    SplitConflictItem(
                        code="ACTIVE_WORK_REQUIRES_DECISION",
                        severity="warning",
                        entity_id=str(wid),
                        message=(
                            f"Work item {wid} is '{wst}'; explicit migration/keep-pinned decision "
                            "recommended (defaults to keep_pinned_on_source)."
                        ),
                    )
                )
            elif dec and dec.action == "migrate_to_successor" and wst == "RUNNING":
                conflicts.append(
                    SplitConflictItem(
                        code="RUNNING_WORK_CANNOT_MIGRATE_MID_RUN",
                        severity="error",
                        entity_id=str(wid),
                        message=(
                            f"Running work item {wid} is pinned to its original revision and "
                            "cannot migrate mid-flight."
                        ),
                    )
                )

        ap_cnt = int(
            conn.execute(
                "SELECT count(*) FROM app.ai_action_approvals WHERE department_id = %s AND status "
                "= 'PENDING'",
                (str(source_dept_id),),
            ).fetchone()[0]
            or 0
        )
        if ap_cnt > 0:
            conflicts.append(
                SplitConflictItem(
                    code="PENDING_APPROVALS_PRESENT",
                    severity="warning",
                    message=(
                        f"{ap_cnt} pending approval(s) exist on source department; approvals "
                        "remain scoped to original version until resolved."
                    ),
                )
            )
        hist_cnt = int(
            conn.execute(
                "SELECT count(*) FROM app.grievances WHERE department_id = %s",
                (str(source_dept_id),),
            ).fetchone()[0]
            or 0
        )

        inventory = {
            "queued_work_items": queued_cnt,
            "running_work_items": running_cnt,
            "waiting_for_review": waiting_cnt,
            "blocked_work_items": blocked_cnt,
            "failed_work_items": failed_cnt,
            "pending_approvals": ap_cnt,
            "historical_grievances_preserved": hist_cnt,
        }
        return inventory, conflicts

    def preview_department_split(
        self, actor_user_id: UUID, payload: PreviewDepartmentSplitRequest
    ) -> DepartmentSplitPlanView:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_admin(conn, actor_user_id)
            src = conn.execute(
                "SELECT id, source_department_id, department_name, lifecycle_status FROM "
                "app.departments WHERE id = %s",
                (str(payload.source_department_id),),
            ).fetchone()
            if not src:
                raise HTTPException(status_code=404, detail="Source department not found.")
            if src[3] == "retired":
                raise HTTPException(
                    status_code=409, detail="Retired department cannot be split again."
                )

            inventory, conflicts = self._evaluate_split_conflicts(
                conn=conn,
                source_dept_id=payload.source_department_id,
                successors=payload.successors,
                routing_rules=payload.routing_rules,
                work_decisions=payload.work_decisions,
            )

        has_errors = any(c.severity == "error" for c in conflicts)
        plan_status = "DRAFT" if has_errors else "VALIDATED"

        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            ins = conn.execute(
                """
                INSERT INTO app.department_split_plans (
                    source_department_id, effective_at, plan_status,
                    successor_specs, category_routing_rules, work_migration_decisions,
                    open_work_inventory, conflicts, created_by_user_id
                )
                VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s)
                RETURNING id, created_at
                """,
                (
                    str(payload.source_department_id),
                    payload.effective_at,
                    plan_status,
                    json.dumps([s.model_dump(mode="json") for s in payload.successors]),
                    json.dumps([r.model_dump(mode="json") for r in payload.routing_rules]),
                    json.dumps([w.model_dump(mode="json") for w in payload.work_decisions]),
                    json.dumps(inventory),
                    json.dumps([c.model_dump(mode="json") for c in conflicts]),
                    str(actor_user_id),
                ),
            ).fetchone()
            assert ins is not None
            return DepartmentSplitPlanView(
                id=ins[0],
                source_department_id=payload.source_department_id,
                source_department_code=src[1],
                source_department_name=src[2],
                effective_at=payload.effective_at,
                plan_status=plan_status,  # type: ignore[arg-type]
                plan_version=1,
                successors=payload.successors,
                routing_rules=payload.routing_rules,
                work_decisions=payload.work_decisions,
                open_work_inventory=inventory,
                conflicts=conflicts,
                created_at=ins[1],
            )

    def list_split_plans(
        self, actor_user_id: UUID, *, source_department_id: UUID | None = None
    ) -> list[DepartmentSplitPlanView]:
        self._activate_due_splits_best_effort()
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_admin(conn, actor_user_id)
            where = "WHERE p.source_department_id = %s" if source_department_id else ""
            params: tuple[Any, ...] = (str(source_department_id),) if source_department_id else ()
            rows = conn.execute(
                f"""
                SELECT p.id, p.source_department_id, d.source_department_id, d.department_name,
                       p.effective_at, p.plan_status, p.plan_version, p.successor_specs,
                       p.category_routing_rules, p.work_migration_decisions, p.open_work_inventory,
                       p.conflicts, p.applied_summary, p.applied_at, p.created_at
                FROM app.department_split_plans p
                JOIN app.departments d ON d.id = p.source_department_id
                {where}
                ORDER BY p.created_at DESC
                LIMIT 25
                """,
                params,
            ).fetchall()
            return [
                DepartmentSplitPlanView(
                    id=r[0],
                    source_department_id=r[1],
                    source_department_code=r[2],
                    source_department_name=r[3],
                    effective_at=r[4],
                    plan_status=r[5],
                    plan_version=int(r[6]),
                    successors=[SplitSuccessorSpec(**s) for s in (r[7] or [])],
                    routing_rules=[SplitCategoryRoutingRule(**rr) for rr in (r[8] or [])],
                    work_decisions=[WorkItemMigrationDecision(**w) for w in (r[9] or [])],
                    open_work_inventory=dict(r[10] or {}),
                    conflicts=[SplitConflictItem(**c) for c in (r[11] or [])],
                    applied_summary=r[12],
                    applied_at=r[13],
                    created_at=r[14],
                )
                for r in rows
            ]

    def apply_department_split(
        self,
        actor_user_id: UUID,
        actor_email: str | None,
        split_plan_id: UUID,
        payload: ApplyDepartmentSplitRequest,
    ) -> DepartmentSplitPlanView:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_admin(conn, actor_user_id)
            idem = conn.execute(
                "SELECT id FROM app.department_split_plans WHERE idempotency_key = %s",
                (payload.idempotency_key,),
            ).fetchone()
            if idem:
                plans = self.list_split_plans(actor_user_id)
                found = next((p for p in plans if p.id == idem[0]), None)
                if found:
                    return found

        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            p_row = conn.execute(
                """
                SELECT source_department_id, effective_at, plan_status, plan_version,
                       successor_specs, category_routing_rules
                FROM app.department_split_plans
                WHERE id = %s
                FOR UPDATE
                """,
                (str(split_plan_id),),
            ).fetchone()
            if not p_row:
                raise HTTPException(status_code=404, detail="Split plan not found.")
            if int(p_row[3]) != payload.expected_plan_version:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Split plan version conflict: expected {payload.expected_plan_version}, "
                        f"found {p_row[3]}."
                    ),
                )
            if p_row[2] in {"APPLIED", "SCHEDULED"}:
                raise HTTPException(
                    status_code=409, detail=f"Split plan is already {p_row[2].lower()}."
                )

            src_dept_id, eff_at = p_row[0], p_row[1]
            # Lock source department row to serialize concurrent splits
            d_lock = conn.execute(
                "SELECT source_department_id, department_name, lifecycle_status FROM "
                "app.departments WHERE id = %s FOR UPDATE",
                (str(src_dept_id),),
            ).fetchone()
            if not d_lock or d_lock[2] == "retired":
                raise HTTPException(status_code=409, detail="Source department is already retired.")

            successors = [SplitSuccessorSpec(**s) for s in (p_row[4] or [])]
            rules = [SplitCategoryRoutingRule(**r) for r in (p_row[5] or [])]

            inventory, conflicts = self._evaluate_split_conflicts(
                conn=conn,
                source_dept_id=src_dept_id,
                successors=successors,
                routing_rules=rules,
                work_decisions=payload.work_decisions,
            )
            errors = [c for c in conflicts if c.severity == "error"]
            if errors:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "message": "Split plan has unresolved blocking conflicts.",
                        "conflicts": [e.model_dump(mode="json") for e in errors],
                    },
                )

            succ_id_by_code: dict[str, UUID] = {}
            succ_agent_by_id: dict[UUID, tuple[UUID | None, UUID | None]] = {}
            for s in successors:
                s_row = conn.execute(
                    """
                    INSERT INTO app.departments (
                        source_department_id, department_name, service_scope,
                        jurisdiction_type, is_active, lifecycle_status
                    )
                    VALUES (%s, %s, %s, 'WARD', true, 'active')
                    ON CONFLICT (source_department_id) DO UPDATE
                    SET department_name = EXCLUDED.department_name, is_active = true
                    RETURNING id
                    """,
                    (s.source_department_id, s.department_name, s.service_scope),
                ).fetchone()
                assert s_row is not None
                succ_id = s_row[0]
                succ_id_by_code[s.source_department_id] = succ_id
                for jid in s.jurisdiction_ids:
                    conn.execute(
                        "INSERT INTO app.department_jurisdictions (department_id, jurisdiction_id) "
                        "VALUES (%s, %s) ON CONFLICT DO NOTHING",
                        (str(succ_id), str(jid)),
                    )
                succ_agent_by_id[succ_id] = self._provision_successor_in_conn(
                    conn=conn,
                    actor_user_id=actor_user_id,
                    actor_email=actor_email,
                    src_dept_id=src_dept_id,
                    succ_id=succ_id,
                    spec=s,
                )

            for r in rules:
                target_id = succ_id_by_code[r.target_source_department_id]
                conn.execute(
                    """
                    INSERT INTO app.department_routing_overrides (
                        split_plan_id, source_department_id, category_id, jurisdiction_id,
                        target_department_id, effective_from, is_active
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, true)
                    """,
                    (
                        str(split_plan_id),
                        str(src_dept_id),
                        r.category_id,
                        str(r.jurisdiction_id) if r.jurisdiction_id else None,
                        str(target_id),
                        eff_at,
                    ),
                )

            eff_at_utc = eff_at if eff_at.tzinfo else eff_at.replace(tzinfo=UTC)
            is_due_now = eff_at_utc <= datetime.now(UTC)
            provisioned_meta = {
                str(did): {
                    "agent_id": str(aid) if aid else None,
                    "revision_id": str(rid) if rid else None,
                }
                for did, (aid, rid) in succ_agent_by_id.items()
            }

            if is_due_now:
                migrated_cnt, pinned_kept_cnt = self._execute_due_split_effects_in_conn(
                    conn=conn,
                    actor_user_id=actor_user_id,
                    split_plan_id=split_plan_id,
                    src_dept_id=src_dept_id,
                    succ_id_by_code=succ_id_by_code,
                    succ_agent_by_id=succ_agent_by_id,
                    work_decisions=payload.work_decisions,
                    retire_source_department=payload.retire_source_department,
                )
                target_status = "APPLIED"
                audit_action = "department.split_applied"
            else:
                migrated_cnt, pinned_kept_cnt = 0, 0
                conn.execute(
                    """
                    UPDATE app.departments
                    SET lifecycle_status = 'splitting',
                        is_active = true,
                        superseded_by_department_ids = %s::uuid[],
                        updated_at = now()
                    WHERE id = %s
                    """,
                    ([str(x) for x in succ_id_by_code.values()], str(src_dept_id)),
                )
                target_status = "SCHEDULED"
                audit_action = "department.split_scheduled"

            summary = {
                "successor_department_ids": {k: str(v) for k, v in succ_id_by_code.items()},
                "provisioned_successor_agents": provisioned_meta,
                "routing_rules_installed": len(rules),
                "migrated_queued_work_items": migrated_cnt,
                "kept_pinned_work_items": pinned_kept_cnt,
                "historical_grievances_preserved": inventory.get(
                    "historical_grievances_preserved", 0
                ),
                "retire_source_department": payload.retire_source_department,
                "scheduled_for": eff_at_utc.isoformat(),
            }
            conn.execute(
                """
                UPDATE app.department_split_plans
                SET plan_status = %s,
                    plan_version = plan_version + 1,
                    work_migration_decisions = %s::jsonb,
                    applied_summary = %s::jsonb,
                    idempotency_key = %s,
                    applied_by_user_id = %s,
                    applied_at = CASE WHEN %s = 'APPLIED' THEN now() ELSE NULL END
                WHERE id = %s
                """,
                (
                    target_status,
                    json.dumps([w.model_dump(mode="json") for w in payload.work_decisions]),
                    json.dumps(summary),
                    payload.idempotency_key,
                    str(actor_user_id),
                    target_status,
                    str(split_plan_id),
                ),
            )
            conn.execute(
                """
                SELECT app.append_audit_event(
                    NULL::uuid, 'system', %s,
                    'app.department_split_plans', %s, 'department-ai-ops-v1', 'SUCCEEDED', %s::jsonb
                )
                """,
                (audit_action, str(split_plan_id), json.dumps(summary)),
            )

        plans = self.list_split_plans(actor_user_id, source_department_id=src_dept_id)
        return next(p for p in plans if p.id == split_plan_id)
