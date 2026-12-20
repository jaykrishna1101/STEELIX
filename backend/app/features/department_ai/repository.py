"""Repository protocol and PostgreSQL implementation for Department AI Employees."""

from __future__ import annotations

import json
from typing import Any, Protocol
from uuid import UUID

import psycopg
from fastapi import HTTPException, status

from app.core.config import Settings, get_settings
from app.core.database import open_rls_transaction
from app.features.department_ai.catalog import TOOL_CATALOG
from app.features.department_ai.schemas import (
    AgentTemplateCreateInput,
    AgentTemplateSummary,
    AgentTemplateVersionCreateInput,
    AgentTemplateVersionRecord,
    CategoryPolicySummary,
    ConnectorBindingRecord,
    DepartmentAgentRecord,
    DepartmentAgentRevisionRecord,
    DepartmentCapabilityView,
    DepartmentEmployeeDraftInput,
    DepartmentReferenceOption,
    EscalationPolicy,
    JurisdictionReferenceOption,
    OperationalLimits,
    StaffConnectorCapabilityItem,
    StaffToolCapabilityItem,
    ToolGrantRecord,
)
from app.features.department_ai.validators import (
    build_and_validate_publish_snapshot,
    derive_staff_runtime_health,
    validate_department_employee_draft,
)
from app.services.admin_service import _require_active_platform_admin


class DepartmentAiRepository(Protocol):
    """Persistence abstraction backed by RLS-enforced PostgreSQL or test stores."""

    def verify_platform_admin(self, actor_user_id: UUID) -> None: ...

    def list_reference_data(
        self, actor_user_id: UUID
    ) -> tuple[
        list[DepartmentReferenceOption],
        list[JurisdictionReferenceOption],
        list[CategoryPolicySummary],
    ]: ...

    def list_templates(self, actor_user_id: UUID) -> list[AgentTemplateSummary]: ...

    def create_template(
        self,
        actor_user_id: UUID,
        payload: AgentTemplateCreateInput,
        version_sha256: str,
    ) -> AgentTemplateSummary: ...

    def create_template_version(
        self,
        actor_user_id: UUID,
        template_id: UUID,
        payload: AgentTemplateVersionCreateInput,
        version_sha256: str,
    ) -> AgentTemplateVersionRecord: ...

    def list_employees(self, actor_user_id: UUID) -> list[DepartmentAgentRecord]: ...

    def get_employee_by_department(
        self, actor_user_id: UUID, department_id: UUID
    ) -> DepartmentAgentRecord | None: ...

    def upsert_employee_draft(
        self, actor_user_id: UUID, draft: DepartmentEmployeeDraftInput
    ) -> DepartmentAgentRecord: ...

    def publish_employee_revision(
        self,
        actor_user_id: UUID,
        actor_email: str | None,
        department_id: UUID,
        expected_draft_version: int | None,
        publish_note: str,
    ) -> tuple[DepartmentAgentRecord, DepartmentAgentRevisionRecord]: ...

    def list_revisions(
        self, actor_user_id: UUID, department_id: UUID
    ) -> list[DepartmentAgentRevisionRecord]: ...

    def list_staff_published_capabilities(
        self, actor_user_id: UUID, department_id: UUID | None = None
    ) -> list[DepartmentCapabilityView]: ...


def _row_to_template_version(row: tuple[Any, ...]) -> AgentTemplateVersionRecord:
    raw_grants = row[7] if isinstance(row[7], list) else []
    raw_limits = row[8] if isinstance(row[8], dict) else {}
    raw_esc = row[9] if isinstance(row[9], dict) else {}
    return AgentTemplateVersionRecord(
        id=row[0],
        template_id=row[1],
        version_number=int(row[2]),
        default_purpose=row[3],
        default_instructions=row[4],
        default_provider=row[5],
        default_model=row[6],
        default_capabilities=list(row[12] or []),
        default_tool_grants=[ToolGrantRecord(**g) for g in raw_grants],
        default_operational_limits=OperationalLimits(**raw_limits),
        default_escalation_policy=EscalationPolicy(**raw_esc),
        content_sha256=row[10],
        created_by=row[11],
        created_at=row[13],
    )


def _row_to_revision(row: tuple[Any, ...]) -> DepartmentAgentRevisionRecord:
    snapshot = row[5] if isinstance(row[5], dict) else json.loads(row[5])
    return DepartmentAgentRevisionRecord(
        id=row[0],
        department_agent_id=row[1],
        department_id=row[2],
        revision_number=int(row[3]),
        source_draft_version=int(row[4]),
        config_snapshot=snapshot,
        content_sha256=row[6],
        publish_note=row[7] or "",
        published_by=row[8],
        published_by_email=row[9],
        published_at=row[10],
    )


class PostgresDepartmentAiRepository:
    """PostgreSQL implementation executing inside open_rls_transaction."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @staticmethod
    def _audit(
        conn: Any,
        *,
        action: str,
        target_table: str,
        target_id: str,
        outcome: str = "SUCCEEDED",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        conn.execute(
            """
            SELECT app.append_audit_event(
                NULL::uuid,
                'system',
                %s,
                %s,
                %s,
                'department-ai-v1',
                %s,
                %s::jsonb
            )
            """,
            (
                action,
                target_table,
                target_id,
                outcome,
                json.dumps(metadata or {}),
            ),
        )

    def verify_platform_admin(self, actor_user_id: UUID) -> None:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            _require_active_platform_admin(conn, actor_user_id)

    def list_reference_data(
        self, actor_user_id: UUID
    ) -> tuple[
        list[DepartmentReferenceOption],
        list[JurisdictionReferenceOption],
        list[CategoryPolicySummary],
    ]:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            return self._load_reference_data_in_conn(conn)

    @staticmethod
    def _load_reference_data_in_conn(
        conn: Any,
    ) -> tuple[
        list[DepartmentReferenceOption],
        list[JurisdictionReferenceOption],
        list[CategoryPolicySummary],
    ]:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT j.id, j.jurisdiction_code, j.name, j.jurisdiction_level
                FROM app.jurisdictions j
                WHERE j.jurisdiction_code = 'DISTRICT-NAGPUR'
                   OR j.parent_jurisdiction_id = (
                       SELECT id FROM app.jurisdictions
                       WHERE jurisdiction_code = 'DISTRICT-NAGPUR' LIMIT 1
                   )
                ORDER BY j.name ASC
                """
            )
            jurisdictions = [
                JurisdictionReferenceOption(
                    id=r[0],
                    jurisdiction_code=r[1],
                    name=r[2],
                    jurisdiction_level=r[3],
                )
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT dj.department_id, dj.jurisdiction_id
                FROM app.department_jurisdictions dj
                JOIN app.jurisdictions j ON j.id = dj.jurisdiction_id
                WHERE j.jurisdiction_code = 'DISTRICT-NAGPUR'
                   OR j.parent_jurisdiction_id = (
                       SELECT id FROM app.jurisdictions
                       WHERE jurisdiction_code = 'DISTRICT-NAGPUR' LIMIT 1
                   )
                """
            )
            dept_jurs: dict[UUID, list[UUID]] = {}
            for dep_id, jur_id in cur.fetchall():
                dept_jurs.setdefault(dep_id, []).append(jur_id)

            cur.execute(
                """
                SELECT d.id, d.source_department_id, d.department_name,
                       d.service_scope, d.jurisdiction_type, d.is_exempt_24x7
                FROM app.departments d
                ORDER BY d.department_name ASC
                """
            )
            departments = [
                DepartmentReferenceOption(
                    id=r[0],
                    source_department_id=r[1],
                    department_name=r[2],
                    service_scope=r[3],
                    jurisdiction_type=r[4],
                    is_exempt_24x7=bool(r[5]),
                    jurisdiction_ids=dept_jurs.get(r[0], []),
                )
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT c.category_id, c.category_name, c.responsible_department_id,
                       c.sensitive, c.auto_resolution_allowed
                FROM app.category_master c
                ORDER BY c.category_name ASC
                """
            )
            categories = [
                CategoryPolicySummary(
                    category_id=str(r[0]),
                    category_name=r[1],
                    responsible_department_id=r[2],
                    sensitive=bool(r[3]),
                    auto_resolution_allowed=bool(r[4]),
                )
                for r in cur.fetchall()
            ]
            return departments, jurisdictions, categories

    def list_templates(self, actor_user_id: UUID) -> list[AgentTemplateSummary]:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            _require_active_platform_admin(conn, actor_user_id)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT t.id, t.template_key, t.display_name, t.description,
                           t.category_scope, t.is_active, t.created_at, t.updated_at
                    FROM app.agent_templates t
                    ORDER BY t.display_name ASC
                    """
                )
                templates = cur.fetchall()
                results: list[AgentTemplateSummary] = []
                for row in templates:
                    cur.execute(
                        """
                        SELECT v.id, v.template_id, v.version_number, v.default_purpose,
                               v.default_instructions, v.default_provider, v.default_model,
                               v.default_tool_grants, v.default_operational_limits,
                               v.default_escalation_policy, v.content_sha256,
                               v.created_by, v.default_capabilities, v.created_at
                        FROM app.agent_template_versions v
                        WHERE v.template_id = %s
                        ORDER BY v.version_number DESC
                        LIMIT 1
                        """,
                        (str(row[0]),),
                    )
                    ver_row = cur.fetchone()
                    results.append(
                        AgentTemplateSummary(
                            id=row[0],
                            template_key=row[1],
                            display_name=row[2],
                            description=row[3],
                            category_scope=list(row[4] or []),
                            is_active=bool(row[5]),
                            latest_version=_row_to_template_version(ver_row) if ver_row else None,
                            created_at=row[6],
                            updated_at=row[7],
                        )
                    )
                return results

    def create_template(
        self,
        actor_user_id: UUID,
        payload: AgentTemplateCreateInput,
        version_sha256: str,
    ) -> AgentTemplateSummary:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            _require_active_platform_admin(conn, actor_user_id)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO app.agent_templates (
                        template_key, display_name, description, category_scope, created_by
                    ) VALUES (%s, %s, %s, %s, %s)
                    RETURNING id, template_key, display_name, description,
                              category_scope, is_active, created_at, updated_at
                    """,
                    (
                        payload.template_key.strip(),
                        payload.display_name.strip(),
                        payload.description.strip(),
                        list(payload.category_scope),
                        str(actor_user_id),
                    ),
                )
                t_row = cur.fetchone()
                v_in = payload.initial_version
                cur.execute(
                    """
                    INSERT INTO app.agent_template_versions (
                        template_id, version_number, default_purpose, default_instructions,
                        default_provider, default_model, default_capabilities,
                        default_tool_grants, default_operational_limits,
                        default_escalation_policy, content_sha256, created_by
                    ) VALUES (%s, 1, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s)
                    RETURNING id, template_id, version_number, default_purpose,
                              default_instructions, default_provider, default_model,
                              default_tool_grants, default_operational_limits,
                              default_escalation_policy, content_sha256,
                              created_by, default_capabilities, created_at
                    """,
                    (
                        str(t_row[0]),
                        v_in.default_purpose.strip(),
                        v_in.default_instructions,
                        v_in.default_provider,
                        v_in.default_model.strip(),
                        list(v_in.default_capabilities),
                        json.dumps([g.model_dump(mode="json") for g in v_in.default_tool_grants]),
                        v_in.default_operational_limits.model_dump_json(),
                        v_in.default_escalation_policy.model_dump_json(),
                        version_sha256,
                        str(actor_user_id),
                    ),
                )
                ver_row = cur.fetchone()
                self._audit(
                    conn,
                    action="department_ai.template_created",
                    target_table="app.agent_templates",
                    target_id=str(t_row[0]),
                    metadata={"template_key": t_row[1], "version": 1},
                )
                return AgentTemplateSummary(
                    id=t_row[0],
                    template_key=t_row[1],
                    display_name=t_row[2],
                    description=t_row[3],
                    category_scope=list(t_row[4] or []),
                    is_active=bool(t_row[5]),
                    latest_version=_row_to_template_version(ver_row),
                    created_at=t_row[6],
                    updated_at=t_row[7],
                )

    def create_template_version(
        self,
        actor_user_id: UUID,
        template_id: UUID,
        payload: AgentTemplateVersionCreateInput,
        version_sha256: str,
    ) -> AgentTemplateVersionRecord:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            _require_active_platform_admin(conn, actor_user_id)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT COALESCE(MAX(version_number), 0) + 1
                    FROM app.agent_template_versions
                    WHERE template_id = %s
                    """,
                    (str(template_id),),
                )
                next_ver = int(cur.fetchone()[0])
                cur.execute(
                    """
                    INSERT INTO app.agent_template_versions (
                        template_id, version_number, default_purpose, default_instructions,
                        default_provider, default_model, default_capabilities,
                        default_tool_grants, default_operational_limits,
                        default_escalation_policy, content_sha256, created_by
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s)
                    RETURNING id, template_id, version_number, default_purpose,
                              default_instructions, default_provider, default_model,
                              default_tool_grants, default_operational_limits,
                              default_escalation_policy, content_sha256,
                              created_by, default_capabilities, created_at
                    """,
                    (
                        str(template_id),
                        next_ver,
                        payload.default_purpose.strip(),
                        payload.default_instructions,
                        payload.default_provider,
                        payload.default_model.strip(),
                        list(payload.default_capabilities),
                        json.dumps(
                            [g.model_dump(mode="json") for g in payload.default_tool_grants]
                        ),
                        payload.default_operational_limits.model_dump_json(),
                        payload.default_escalation_policy.model_dump_json(),
                        version_sha256,
                        str(actor_user_id),
                    ),
                )
                ver_row = cur.fetchone()
                self._audit(
                    conn,
                    action="department_ai.template_version_created",
                    target_table="app.agent_template_versions",
                    target_id=str(ver_row[0]),
                    metadata={"template_id": str(template_id), "version_number": next_ver},
                )
                return _row_to_template_version(ver_row)

    def _hydrate_employee_in_conn(
        self,
        conn: Any,
        agent_row: tuple[Any, ...],
        dept_map: dict[UUID, DepartmentReferenceOption],
        jur_map: dict[UUID, JurisdictionReferenceOption],
    ) -> DepartmentAgentRecord:
        agent_id: UUID = agent_row[0]
        dept_id: UUID = agent_row[1]
        dept_ref = dept_map[dept_id]
        scope_mode = agent_row[9]
        raw_jur_ids = list(agent_row[10] or [])
        resolved_ids = dept_ref.jurisdiction_ids if scope_mode == "department_all" else raw_jur_ids
        resolved_jurs = [jur_map[jid] for jid in resolved_ids if jid in jur_map]

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, tool_name, permission_mode, scope_patterns, constraints
                FROM app.agent_tool_grants
                WHERE department_agent_id = %s
                ORDER BY tool_name ASC
                """,
                (str(agent_id),),
            )
            grants = [
                ToolGrantRecord(
                    id=r[0],
                    tool_name=r[1],
                    permission_mode=r[2],
                    scope_patterns=list(r[3] or []),
                    constraints=dict(r[4] or {}),
                )
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT id, connector_key, connector_type, display_name, endpoint_ref,
                       secret_ref, scopes, is_enabled, verification_status,
                       last_health_check_at, last_health_detail
                FROM app.agent_connector_bindings
                WHERE department_agent_id = %s
                ORDER BY connector_key ASC
                """,
                (str(agent_id),),
            )
            connectors = [
                ConnectorBindingRecord(
                    id=r[0],
                    connector_key=r[1],
                    connector_type=r[2],
                    display_name=r[3],
                    endpoint_ref=r[4] or "",
                    secret_ref=r[5],
                    scopes=list(r[6] or []),
                    is_enabled=bool(r[7]),
                    verification_status=r[8],
                    last_health_check_at=r[9],
                    last_health_detail=r[10],
                )
                for r in cur.fetchall()
            ]

            active_rev: DepartmentAgentRevisionRecord | None = None
            if agent_row[16] is not None:
                cur.execute(
                    """
                    SELECT id, department_agent_id, department_id, revision_number,
                           source_draft_version, config_snapshot, content_sha256,
                           publish_note, published_by, published_by_email, published_at
                    FROM app.department_agent_revisions
                    WHERE id = %s
                    """,
                    (str(agent_row[16]),),
                )
                rev_row = cur.fetchone()
                if rev_row is not None:
                    active_rev = _row_to_revision(rev_row)

        return DepartmentAgentRecord(
            id=agent_row[0],
            department_id=agent_row[1],
            department_name=dept_ref.department_name,
            source_department_id=dept_ref.source_department_id,
            template_id=agent_row[2],
            template_version_id=agent_row[3],
            employee_name=agent_row[4],
            purpose=agent_row[5],
            instructions=agent_row[6],
            model_provider=agent_row[7],
            model_name=agent_row[8],
            temperature=float(agent_row[11]),
            scope_mode=scope_mode,
            jurisdiction_ids=raw_jur_ids,
            resolved_jurisdictions=resolved_jurs,
            enabled_capabilities=list(agent_row[12] or []),
            tool_grants=grants,
            connector_bindings=connectors,
            operational_limits=OperationalLimits(**(agent_row[13] or {})),
            escalation_policy=EscalationPolicy(**(agent_row[14] or {})),
            status=agent_row[15],
            draft_version=int(agent_row[17]),
            active_published_revision_id=agent_row[16],
            active_published_revision=active_rev,
            updated_by=agent_row[18],
            created_at=agent_row[19],
            updated_at=agent_row[20],
        )

    def list_employees(self, actor_user_id: UUID) -> list[DepartmentAgentRecord]:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            _require_active_platform_admin(conn, actor_user_id)
            depts, jurs, _ = self._load_reference_data_in_conn(conn)
            dept_map = {d.id: d for d in depts}
            jur_map = {j.id: j for j in jurs}
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, department_id, template_id, template_version_id,
                           employee_name, purpose, instructions, model_provider,
                           model_name, scope_mode, jurisdiction_ids, temperature,
                           enabled_capabilities, operational_limits, escalation_policy,
                           status, active_published_revision_id, draft_version,
                           updated_by, created_at, updated_at
                    FROM app.department_agents
                    ORDER BY updated_at DESC
                    """
                )
                rows = cur.fetchall()
            return [self._hydrate_employee_in_conn(conn, row, dept_map, jur_map) for row in rows]

    def get_employee_by_department(
        self, actor_user_id: UUID, department_id: UUID
    ) -> DepartmentAgentRecord | None:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            _require_active_platform_admin(conn, actor_user_id)
            depts, jurs, _ = self._load_reference_data_in_conn(conn)
            dept_map = {d.id: d for d in depts}
            jur_map = {j.id: j for j in jurs}
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, department_id, template_id, template_version_id,
                           employee_name, purpose, instructions, model_provider,
                           model_name, scope_mode, jurisdiction_ids, temperature,
                           enabled_capabilities, operational_limits, escalation_policy,
                           status, active_published_revision_id, draft_version,
                           updated_by, created_at, updated_at
                    FROM app.department_agents
                    WHERE department_id = %s
                    """,
                    (str(department_id),),
                )
                row = cur.fetchone()
            if row is None:
                return None
            return self._hydrate_employee_in_conn(conn, row, dept_map, jur_map)

    def upsert_employee_draft(
        self, actor_user_id: UUID, draft: DepartmentEmployeeDraftInput
    ) -> DepartmentAgentRecord:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            _require_active_platform_admin(conn, actor_user_id)
            return self._upsert_employee_draft_in_conn(conn, actor_user_id, draft)

    def _upsert_employee_draft_in_conn(
        self, conn: Any, actor_user_id: UUID, draft: DepartmentEmployeeDraftInput
    ) -> DepartmentAgentRecord:
        depts, jurs, cats = self._load_reference_data_in_conn(conn)
        dept_map = {d.id: d for d in depts}
        jur_map = {j.id: j for j in jurs}

        preview = validate_department_employee_draft(
            draft,
            department=dept_map.get(draft.department_id),
            all_jurisdictions=jur_map,
            category_policies=cats,
        )
        if not preview.valid:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={
                    "message": "Department AI configuration failed validation.",
                    "errors": [e.model_dump(mode="json") for e in preview.errors],
                },
            )

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT draft_version
                FROM app.department_agents
                WHERE department_id = %s
                FOR UPDATE
                """,
                (str(draft.department_id),),
            )
            locked_existing = cur.fetchone()
            if draft.expected_draft_version is not None:
                current_ver = int(locked_existing[0]) if locked_existing else None
                if current_ver != draft.expected_draft_version:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Draft changed concurrently (expected draft_version "
                            f"{draft.expected_draft_version}, found {current_ver})."
                        ),
                    )

            cur.execute(
                """
                INSERT INTO app.department_agents (
                    department_id, template_id, template_version_id,
                    employee_name, purpose, instructions, model_provider,
                    model_name, temperature, scope_mode, jurisdiction_ids,
                    enabled_capabilities, operational_limits, escalation_policy,
                    status, draft_version, updated_by
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::uuid[], %s,
                    %s::jsonb, %s::jsonb, %s, 1, %s
                )
                ON CONFLICT (department_id) DO UPDATE SET
                    template_id = EXCLUDED.template_id,
                    template_version_id = EXCLUDED.template_version_id,
                    employee_name = EXCLUDED.employee_name,
                    purpose = EXCLUDED.purpose,
                    instructions = EXCLUDED.instructions,
                    model_provider = EXCLUDED.model_provider,
                    model_name = EXCLUDED.model_name,
                    temperature = EXCLUDED.temperature,
                    scope_mode = EXCLUDED.scope_mode,
                    jurisdiction_ids = EXCLUDED.jurisdiction_ids,
                    enabled_capabilities = EXCLUDED.enabled_capabilities,
                    operational_limits = EXCLUDED.operational_limits,
                    escalation_policy = EXCLUDED.escalation_policy,
                    status = EXCLUDED.status,
                    draft_version = app.department_agents.draft_version + 1,
                    updated_by = EXCLUDED.updated_by
                RETURNING id, department_id, template_id, template_version_id,
                          employee_name, purpose, instructions, model_provider,
                          model_name, scope_mode, jurisdiction_ids, temperature,
                          enabled_capabilities, operational_limits, escalation_policy,
                          status, active_published_revision_id, draft_version,
                          updated_by, created_at, updated_at
                """,
                (
                    str(draft.department_id),
                    str(draft.template_id) if draft.template_id else None,
                    str(draft.template_version_id) if draft.template_version_id else None,
                    draft.employee_name.strip(),
                    draft.purpose.strip(),
                    draft.instructions,
                    draft.model_provider,
                    draft.model_name.strip(),
                    draft.temperature,
                    draft.scope_mode,
                    [str(j) for j in draft.jurisdiction_ids],
                    list(draft.enabled_capabilities),
                    draft.operational_limits.model_dump_json(),
                    draft.escalation_policy.model_dump_json(),
                    draft.status,
                    str(actor_user_id),
                ),
            )
            agent_row = cur.fetchone()
            agent_id = agent_row[0]

            cur.execute(
                "DELETE FROM app.agent_tool_grants WHERE department_agent_id = %s",
                (str(agent_id),),
            )
            for grant in draft.tool_grants:
                cur.execute(
                    """
                    INSERT INTO app.agent_tool_grants (
                        department_agent_id, tool_name, permission_mode,
                        scope_patterns, constraints
                    ) VALUES (%s, %s, %s, %s, %s::jsonb)
                    """,
                    (
                        str(agent_id),
                        grant.tool_name,
                        grant.permission_mode,
                        list(grant.scope_patterns),
                        json.dumps(grant.constraints),
                    ),
                )

            cur.execute(
                "DELETE FROM app.agent_connector_bindings WHERE department_agent_id = %s",
                (str(agent_id),),
            )
            for conn_binding in draft.connector_bindings:
                detail_msg = (
                    f"External {conn_binding.connector_type} client runtime is not mounted; "
                    "configuration stored as non-operational metadata."
                    if conn_binding.connector_type in {"mcp", "webhook", "database"}
                    else "Saved configuration has not been verified by a backend health check."
                )
                cur.execute(
                    """
                    INSERT INTO app.agent_connector_bindings (
                        department_agent_id, connector_key, connector_type,
                        display_name, endpoint_ref, secret_ref, scopes,
                        is_enabled, verification_status, last_health_check_at,
                        last_health_detail
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, 'unverified', NULL,
                        %s
                    )
                    """,
                    (
                        str(agent_id),
                        conn_binding.connector_key.strip(),
                        conn_binding.connector_type,
                        conn_binding.display_name.strip(),
                        conn_binding.endpoint_ref.strip(),
                        conn_binding.secret_ref.strip() if conn_binding.secret_ref else None,
                        list(conn_binding.scopes),
                        conn_binding.is_enabled,
                        detail_msg,
                    ),
                )

            self._audit(
                conn,
                action="department_ai.draft_saved",
                target_table="app.department_agents",
                target_id=str(agent_id),
                metadata={
                    "department_id": str(draft.department_id),
                    "draft_version": int(agent_row[17]),
                    "tool_count": len(draft.tool_grants),
                    "connector_count": len(draft.connector_bindings),
                },
            )
        return self._hydrate_employee_in_conn(conn, agent_row, dept_map, jur_map)

    def publish_employee_revision(
        self,
        actor_user_id: UUID,
        actor_email: str | None,
        department_id: UUID,
        expected_draft_version: int | None,
        publish_note: str,
    ) -> tuple[DepartmentAgentRecord, DepartmentAgentRevisionRecord]:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            _require_active_platform_admin(conn, actor_user_id)
            return self._publish_employee_revision_in_conn(
                conn,
                actor_user_id,
                actor_email,
                department_id,
                expected_draft_version,
                publish_note,
            )

    def _publish_employee_revision_in_conn(
        self,
        conn: Any,
        actor_user_id: UUID,
        actor_email: str | None,
        department_id: UUID,
        expected_draft_version: int | None,
        publish_note: str,
    ) -> tuple[DepartmentAgentRecord, DepartmentAgentRevisionRecord]:
        depts, jurs, cats = self._load_reference_data_in_conn(conn)
        dept_map = {d.id: d for d in depts}
        jur_map = {j.id: j for j in jurs}

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, department_id, template_id, template_version_id,
                       employee_name, purpose, instructions, model_provider,
                       model_name, scope_mode, jurisdiction_ids, temperature,
                       enabled_capabilities, operational_limits, escalation_policy,
                       status, active_published_revision_id, draft_version,
                       updated_by, created_at, updated_at
                FROM app.department_agents
                WHERE department_id = %s
                FOR UPDATE
                """,
                (str(department_id),),
            )
            locked_row = cur.fetchone()
            if locked_row is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Save a valid draft before publishing this department AI employee.",
                )

            agent_id = locked_row[0]
            locked_draft_version = int(locked_row[17])
            if (
                expected_draft_version is not None
                and locked_draft_version != expected_draft_version
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Draft changed concurrently (expected draft_version "
                        f"{expected_draft_version}, found {locked_draft_version}). "
                        "Re-validate the latest draft before publishing."
                    ),
                )

            locked_employee = self._hydrate_employee_in_conn(conn, locked_row, dept_map, jur_map)
            try:
                snapshot, content_sha256 = build_and_validate_publish_snapshot(
                    locked_employee,
                    department=dept_map.get(department_id),
                    all_jurisdictions=jur_map,
                    category_policies=cats,
                )
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail={
                        "message": ("Draft cannot be published because validation errors remain."),
                        "errors": json.loads(str(exc)),
                    },
                ) from exc

            cur.execute(
                """
                SELECT COALESCE(MAX(revision_number), 0) + 1
                FROM app.department_agent_revisions
                WHERE department_agent_id = %s
                """,
                (str(agent_id),),
            )
            next_rev = int(cur.fetchone()[0])

            cur.execute(
                """
                INSERT INTO app.department_agent_revisions (
                    department_agent_id, department_id, revision_number,
                    source_draft_version, config_snapshot, content_sha256,
                    publish_note, published_by, published_by_email
                ) VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)
                RETURNING id, department_agent_id, department_id, revision_number,
                          source_draft_version, config_snapshot, content_sha256,
                          publish_note, published_by, published_by_email, published_at
                """,
                (
                    str(agent_id),
                    str(department_id),
                    next_rev,
                    locked_draft_version,
                    json.dumps(snapshot, default=str),
                    content_sha256,
                    publish_note.strip(),
                    str(actor_user_id),
                    actor_email,
                ),
            )
            rev_row = cur.fetchone()

            cur.execute(
                """
                UPDATE app.department_agents
                SET active_published_revision_id = %s,
                    status = CASE WHEN status = 'draft' THEN 'active' ELSE status END,
                    updated_by = %s
                WHERE id = %s
                RETURNING id, department_id, template_id, template_version_id,
                          employee_name, purpose, instructions, model_provider,
                          model_name, scope_mode, jurisdiction_ids, temperature,
                          enabled_capabilities, operational_limits, escalation_policy,
                          status, active_published_revision_id, draft_version,
                          updated_by, created_at, updated_at
                """,
                (str(rev_row[0]), str(actor_user_id), str(agent_id)),
            )
            agent_row = cur.fetchone()

            self._audit(
                conn,
                action="department_ai.revision_published",
                target_table="app.department_agent_revisions",
                target_id=str(rev_row[0]),
                metadata={
                    "department_id": str(department_id),
                    "revision_number": next_rev,
                    "source_draft_version": locked_draft_version,
                    "content_sha256": content_sha256,
                },
            )
        return (
            self._hydrate_employee_in_conn(conn, agent_row, dept_map, jur_map),
            _row_to_revision(rev_row),
        )

    def list_revisions(
        self, actor_user_id: UUID, department_id: UUID
    ) -> list[DepartmentAgentRevisionRecord]:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            _require_active_platform_admin(conn, actor_user_id)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, department_agent_id, department_id, revision_number,
                           source_draft_version, config_snapshot, content_sha256,
                           publish_note, published_by, published_by_email, published_at
                    FROM app.department_agent_revisions
                    WHERE department_id = %s
                    ORDER BY revision_number DESC
                    """,
                    (str(department_id),),
                )
                return [_row_to_revision(r) for r in cur.fetchall()]

    def list_staff_published_capabilities(
        self, actor_user_id: UUID, department_id: UUID | None = None
    ) -> list[DepartmentCapabilityView]:
        try:
            with open_rls_transaction(actor_user_id, self._settings) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT department_id, department_name, source_department_id,
                               published, employee_name, purpose, model_provider,
                               model_name, scope_mode, resolved_jurisdictions,
                               enabled_capabilities, tool_grants, configured_connections,
                               approval_requirements, published_revision_id,
                               published_revision_number, published_at
                        FROM app.get_department_published_capabilities(%s)
                        """,
                        (str(department_id) if department_id else None,),
                    )
                    rows = cur.fetchall()
        except psycopg.errors.InsufficientPrivilege as exc:
            msg = getattr(getattr(exc, "diag", None), "message_primary", None)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=msg or "Access denied for department AI capabilities.",
            ) from exc

        views: list[DepartmentCapabilityView] = []
        for row in rows:
            published = bool(row[3])
            if not published:
                views.append(
                    DepartmentCapabilityView(
                        department_id=row[0],
                        department_name=row[1],
                        source_department_id=row[2],
                        published=False,
                        runtime_health=derive_staff_runtime_health([], published=False),
                    )
                )
                continue

            raw_jurs = row[9] if isinstance(row[9], list) else json.loads(row[9] or "[]")
            raw_grants = row[11] if isinstance(row[11], list) else json.loads(row[11] or "[]")
            raw_conns = row[12] if isinstance(row[12], list) else json.loads(row[12] or "[]")
            raw_esc = row[13] if isinstance(row[13], dict) else json.loads(row[13] or "{}")
            esc_policy = EscalationPolicy(**raw_esc)
            approval_set = set(esc_policy.require_human_approval_for)

            tool_items: list[StaffToolCapabilityItem] = []
            for g in raw_grants:
                t_name = str(g.get("tool_name", ""))
                meta = TOOL_CATALOG.get(t_name)
                p_mode = g.get("permission_mode", "require_approval")
                if p_mode == "deny":
                    continue
                tool_items.append(
                    StaffToolCapabilityItem(
                        tool_name=t_name,
                        display_name=meta.display_name if meta else t_name,
                        permission_mode=p_mode,
                        scope_patterns=list(g.get("scope_patterns") or []),
                        requires_human_approval=(
                            p_mode == "require_approval"
                            or t_name in approval_set
                            or (meta.requires_human_approval if meta else True)
                        ),
                    )
                )

            conn_items = [
                StaffConnectorCapabilityItem(
                    connector_key=str(c.get("connector_key", "")),
                    connector_type=c.get("connector_type", "mcp"),
                    display_name=str(c.get("display_name", "")),
                    scopes=list(c.get("scopes") or []),
                    is_enabled=bool(c.get("is_enabled", True)),
                    verification_status=c.get("verification_status", "unverified"),
                    last_health_check_at=c.get("last_health_check_at"),
                    last_health_detail=c.get("last_health_detail"),
                )
                for c in raw_conns
            ]

            views.append(
                DepartmentCapabilityView(
                    department_id=row[0],
                    department_name=row[1],
                    source_department_id=row[2],
                    published=True,
                    employee_name=row[4],
                    purpose=row[5],
                    model_provider=row[6],
                    model_name=row[7],
                    scope_mode=row[8],
                    jurisdictions=[JurisdictionReferenceOption(**j) for j in raw_jurs],
                    enabled_capabilities=list(row[10] or []),
                    tool_grants=tool_items,
                    configured_connections=conn_items,
                    approval_requirements=esc_policy,
                    published_revision_id=row[14],
                    published_revision_number=int(row[15]) if row[15] is not None else None,
                    published_at=row[16],
                    runtime_health=derive_staff_runtime_health(conn_items, published=True),
                )
            )
        return views
