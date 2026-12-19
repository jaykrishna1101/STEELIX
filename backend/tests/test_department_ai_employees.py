"""Phase 1 tests for Department AI Employees, Versioning & Staff Capability Views."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException, status
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.features.department_ai.catalog import TOOL_CATALOG
from app.features.department_ai.router import get_department_ai_service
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
from app.features.department_ai.service import DepartmentAiService
from app.features.department_ai.validators import (
    build_and_validate_publish_snapshot,
    derive_staff_runtime_health,
    validate_department_employee_draft,
)
from app.features.officer_dashboard.service import StaffScopeItem
from app.main import create_app


class FileBackedTestDepartmentAiRepository:
    """Isolated persistent test repository modeling RLS and immutable revisions."""

    def __init__(self, state_file: Path) -> None:
        self._state_file = state_file

    def _load(self) -> dict[str, Any]:
        return json.loads(self._state_file.read_text(encoding="utf-8"))

    def _save(self, data: dict[str, Any]) -> None:
        self._state_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def verify_platform_admin(self, actor_user_id: UUID) -> None:
        data = self._load()
        if str(actor_user_id) not in set(data["admins"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Active platform administrator access required.",
            )

    def list_reference_data(
        self, actor_user_id: UUID
    ) -> tuple[
        list[DepartmentReferenceOption],
        list[JurisdictionReferenceOption],
        list[CategoryPolicySummary],
    ]:
        data = self._load()
        return (
            [DepartmentReferenceOption(**d) for d in data["departments"]],
            [JurisdictionReferenceOption(**j) for j in data["jurisdictions"]],
            [CategoryPolicySummary(**c) for c in data.get("categories", [])],
        )

    def list_templates(self, actor_user_id: UUID) -> list[AgentTemplateSummary]:
        self.verify_platform_admin(actor_user_id)
        data = self._load()
        out: list[AgentTemplateSummary] = []
        for raw in data["templates"]:
            versions = [
                AgentTemplateVersionRecord(**v)
                for v in data["template_versions"]
                if v["template_id"] == raw["id"]
            ]
            latest = max(versions, key=lambda v: v.version_number) if versions else None
            out.append(AgentTemplateSummary(**raw, latest_version=latest))
        return out

    def create_template(
        self,
        actor_user_id: UUID,
        payload: AgentTemplateCreateInput,
        version_sha256: str,
    ) -> AgentTemplateSummary:
        self.verify_platform_admin(actor_user_id)
        data = self._load()
        now = datetime.now(UTC).isoformat()
        tid = str(uuid4())
        vid = str(uuid4())
        t_rec = {
            "id": tid,
            "template_key": payload.template_key.strip(),
            "display_name": payload.display_name.strip(),
            "description": payload.description.strip(),
            "category_scope": list(payload.category_scope),
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        }
        v_in = payload.initial_version
        v_rec = {
            "id": vid,
            "template_id": tid,
            "version_number": 1,
            "default_purpose": v_in.default_purpose.strip(),
            "default_instructions": v_in.default_instructions,
            "default_provider": v_in.default_provider,
            "default_model": v_in.default_model.strip(),
            "default_capabilities": list(v_in.default_capabilities),
            "default_tool_grants": [g.model_dump(mode="json") for g in v_in.default_tool_grants],
            "default_operational_limits": v_in.default_operational_limits.model_dump(mode="json"),
            "default_escalation_policy": v_in.default_escalation_policy.model_dump(mode="json"),
            "content_sha256": version_sha256,
            "created_by": str(actor_user_id),
            "created_at": now,
        }
        data["templates"].append(t_rec)
        data["template_versions"].append(v_rec)
        self._save(data)
        return AgentTemplateSummary(**t_rec, latest_version=AgentTemplateVersionRecord(**v_rec))

    def create_template_version(
        self,
        actor_user_id: UUID,
        template_id: UUID,
        payload: AgentTemplateVersionCreateInput,
        version_sha256: str,
    ) -> AgentTemplateVersionRecord:
        self.verify_platform_admin(actor_user_id)
        data = self._load()
        now = datetime.now(UTC).isoformat()
        existing_vers = [
            v for v in data["template_versions"] if v["template_id"] == str(template_id)
        ]
        next_num = max((v["version_number"] for v in existing_vers), default=0) + 1
        v_rec = {
            "id": str(uuid4()),
            "template_id": str(template_id),
            "version_number": next_num,
            "default_purpose": payload.default_purpose.strip(),
            "default_instructions": payload.default_instructions,
            "default_provider": payload.default_provider,
            "default_model": payload.default_model.strip(),
            "default_capabilities": list(payload.default_capabilities),
            "default_tool_grants": [g.model_dump(mode="json") for g in payload.default_tool_grants],
            "default_operational_limits": payload.default_operational_limits.model_dump(
                mode="json"
            ),
            "default_escalation_policy": payload.default_escalation_policy.model_dump(mode="json"),
            "content_sha256": version_sha256,
            "created_by": str(actor_user_id),
            "created_at": now,
        }
        data["template_versions"].append(v_rec)
        self._save(data)
        return AgentTemplateVersionRecord(**v_rec)

    def _hydrate_employee(self, raw: dict[str, Any], data: dict[str, Any]) -> DepartmentAgentRecord:
        dept_map = {d["id"]: DepartmentReferenceOption(**d) for d in data["departments"]}
        jur_map = {j["id"]: JurisdictionReferenceOption(**j) for j in data["jurisdictions"]}
        dept = dept_map[raw["department_id"]]
        resolved_ids = (
            [str(jid) for jid in dept.jurisdiction_ids]
            if raw["scope_mode"] == "department_all"
            else list(raw["jurisdiction_ids"])
        )
        resolved_jurs = [jur_map[jid] for jid in resolved_ids if jid in jur_map]
        active_rev = None
        if raw.get("active_published_revision_id"):
            rev_dict = next(
                (r for r in data["revisions"] if r["id"] == raw["active_published_revision_id"]),
                None,
            )
            if rev_dict:
                active_rev = DepartmentAgentRevisionRecord(**rev_dict)

        return DepartmentAgentRecord(
            id=UUID(raw["id"]),
            department_id=UUID(raw["department_id"]),
            department_name=dept.department_name,
            source_department_id=dept.source_department_id,
            template_id=UUID(raw["template_id"]) if raw.get("template_id") else None,
            template_version_id=(
                UUID(raw["template_version_id"]) if raw.get("template_version_id") else None
            ),
            employee_name=raw["employee_name"],
            purpose=raw["purpose"],
            instructions=raw["instructions"],
            model_provider=raw["model_provider"],
            model_name=raw["model_name"],
            temperature=raw["temperature"],
            scope_mode=raw["scope_mode"],
            jurisdiction_ids=[UUID(j) for j in raw["jurisdiction_ids"]],
            resolved_jurisdictions=resolved_jurs,
            enabled_capabilities=raw["enabled_capabilities"],
            tool_grants=[ToolGrantRecord(**g) for g in raw["tool_grants"]],
            connector_bindings=[ConnectorBindingRecord(**c) for c in raw["connector_bindings"]],
            operational_limits=OperationalLimits(**raw["operational_limits"]),
            escalation_policy=EscalationPolicy(**raw["escalation_policy"]),
            status=raw["status"],
            draft_version=raw["draft_version"],
            active_published_revision_id=(
                UUID(raw["active_published_revision_id"])
                if raw.get("active_published_revision_id")
                else None
            ),
            active_published_revision=active_rev,
            updated_by=UUID(raw["updated_by"]) if raw.get("updated_by") else None,
            created_at=datetime.fromisoformat(raw["created_at"]),
            updated_at=datetime.fromisoformat(raw["updated_at"]),
        )

    def list_employees(self, actor_user_id: UUID) -> list[DepartmentAgentRecord]:
        self.verify_platform_admin(actor_user_id)
        data = self._load()
        return [self._hydrate_employee(e, data) for e in data["employees"]]

    def get_employee_by_department(
        self, actor_user_id: UUID, department_id: UUID
    ) -> DepartmentAgentRecord | None:
        self.verify_platform_admin(actor_user_id)
        data = self._load()
        raw = next((e for e in data["employees"] if e["department_id"] == str(department_id)), None)
        return self._hydrate_employee(raw, data) if raw else None

    def upsert_employee_draft(
        self, actor_user_id: UUID, draft: DepartmentEmployeeDraftInput
    ) -> DepartmentAgentRecord:
        self.verify_platform_admin(actor_user_id)
        data = self._load()
        depts = [DepartmentReferenceOption(**d) for d in data["departments"]]
        jurs = [JurisdictionReferenceOption(**j) for j in data["jurisdictions"]]
        cats = [CategoryPolicySummary(**c) for c in data.get("categories", [])]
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

        now = datetime.now(UTC).isoformat()
        existing = next(
            (e for e in data["employees"] if e["department_id"] == str(draft.department_id)),
            None,
        )
        if draft.expected_draft_version is not None:
            current_ver = int(existing["draft_version"]) if existing else None
            if current_ver != draft.expected_draft_version:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Draft changed concurrently (expected draft_version "
                        f"{draft.expected_draft_version}, found {current_ver})."
                    ),
                )
        new_connectors = [
            {
                "id": str(uuid4()),
                "connector_key": c.connector_key.strip(),
                "connector_type": c.connector_type,
                "display_name": c.display_name.strip(),
                "endpoint_ref": c.endpoint_ref.strip(),
                "secret_ref": c.secret_ref.strip() if c.secret_ref else None,
                "scopes": list(c.scopes),
                "is_enabled": c.is_enabled,
                "verification_status": "unverified",
                "last_health_check_at": None,
                "last_health_detail": (
                    "Saved configuration has not been verified by a backend health check."
                ),
            }
            for c in draft.connector_bindings
        ]
        new_grants = [
            {
                "id": str(uuid4()),
                **g.model_dump(mode="json"),
            }
            for g in draft.tool_grants
        ]

        if existing is None:
            record = {
                "id": str(uuid4()),
                "department_id": str(draft.department_id),
                "template_id": str(draft.template_id) if draft.template_id else None,
                "template_version_id": (
                    str(draft.template_version_id) if draft.template_version_id else None
                ),
                "employee_name": draft.employee_name.strip(),
                "purpose": draft.purpose.strip(),
                "instructions": draft.instructions,
                "model_provider": draft.model_provider,
                "model_name": draft.model_name.strip(),
                "temperature": draft.temperature,
                "scope_mode": draft.scope_mode,
                "jurisdiction_ids": [str(j) for j in draft.jurisdiction_ids],
                "enabled_capabilities": list(draft.enabled_capabilities),
                "tool_grants": new_grants,
                "connector_bindings": new_connectors,
                "operational_limits": draft.operational_limits.model_dump(mode="json"),
                "escalation_policy": draft.escalation_policy.model_dump(mode="json"),
                "status": draft.status,
                "draft_version": 1,
                "active_published_revision_id": None,
                "updated_by": str(actor_user_id),
                "created_at": now,
                "updated_at": now,
            }
            data["employees"].append(record)
        else:
            existing.update(
                {
                    "template_id": str(draft.template_id) if draft.template_id else None,
                    "template_version_id": (
                        str(draft.template_version_id) if draft.template_version_id else None
                    ),
                    "employee_name": draft.employee_name.strip(),
                    "purpose": draft.purpose.strip(),
                    "instructions": draft.instructions,
                    "model_provider": draft.model_provider,
                    "model_name": draft.model_name.strip(),
                    "temperature": draft.temperature,
                    "scope_mode": draft.scope_mode,
                    "jurisdiction_ids": [str(j) for j in draft.jurisdiction_ids],
                    "enabled_capabilities": list(draft.enabled_capabilities),
                    "tool_grants": new_grants,
                    "connector_bindings": new_connectors,
                    "operational_limits": draft.operational_limits.model_dump(mode="json"),
                    "escalation_policy": draft.escalation_policy.model_dump(mode="json"),
                    "status": draft.status,
                    "draft_version": int(existing["draft_version"]) + 1,
                    "updated_by": str(actor_user_id),
                    "updated_at": now,
                }
            )
            record = existing

        self._save(data)
        return self._hydrate_employee(record, data)

    def publish_employee_revision(
        self,
        actor_user_id: UUID,
        actor_email: str | None,
        department_id: UUID,
        expected_draft_version: int | None,
        publish_note: str,
    ) -> tuple[DepartmentAgentRecord, DepartmentAgentRevisionRecord]:
        self.verify_platform_admin(actor_user_id)
        data = self._load()
        now = datetime.now(UTC).isoformat()
        emp = next((e for e in data["employees"] if e["department_id"] == str(department_id)), None)
        if emp is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Save a valid draft before publishing this department AI employee.",
            )

        locked_draft_version = int(emp["draft_version"])
        if expected_draft_version is not None and locked_draft_version != expected_draft_version:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Draft changed concurrently (expected draft_version "
                    f"{expected_draft_version}, found {locked_draft_version}). "
                    "Re-validate the latest draft before publishing."
                ),
            )

        depts = [DepartmentReferenceOption(**d) for d in data["departments"]]
        jurs = [JurisdictionReferenceOption(**j) for j in data["jurisdictions"]]
        cats = [CategoryPolicySummary(**c) for c in data.get("categories", [])]
        dept_map = {d.id: d for d in depts}
        jur_map = {j.id: j for j in jurs}
        hydrated = self._hydrate_employee(emp, data)
        snapshot, content_sha256 = build_and_validate_publish_snapshot(
            hydrated,
            department=dept_map.get(department_id),
            all_jurisdictions=jur_map,
            category_policies=cats,
        )

        prev_revs = [r for r in data["revisions"] if r["department_agent_id"] == emp["id"]]
        next_num = max((r["revision_number"] for r in prev_revs), default=0) + 1
        rev_id = str(uuid4())
        rev_dict = {
            "id": rev_id,
            "department_agent_id": emp["id"],
            "department_id": str(department_id),
            "revision_number": next_num,
            "source_draft_version": locked_draft_version,
            "config_snapshot": snapshot,
            "content_sha256": content_sha256,
            "publish_note": publish_note.strip(),
            "published_by": str(actor_user_id),
            "published_by_email": actor_email,
            "published_at": now,
        }
        data["revisions"].append(rev_dict)
        emp["active_published_revision_id"] = rev_id
        if emp["status"] == "draft":
            emp["status"] = "active"
        emp["updated_at"] = now
        self._save(data)
        return self._hydrate_employee(emp, data), DepartmentAgentRevisionRecord(**rev_dict)

    def list_revisions(
        self, actor_user_id: UUID, department_id: UUID
    ) -> list[DepartmentAgentRevisionRecord]:
        self.verify_platform_admin(actor_user_id)
        data = self._load()
        matching = [r for r in data["revisions"] if r["department_id"] == str(department_id)]
        matching.sort(key=lambda r: r["revision_number"], reverse=True)
        return [DepartmentAgentRevisionRecord(**r) for r in matching]

    def list_staff_published_capabilities(
        self, actor_user_id: UUID, department_id: UUID | None = None
    ) -> list[DepartmentCapabilityView]:
        data = self._load()
        scopes = [
            StaffScopeItem(**s)
            for s in data["staff_scopes"]
            if s["user_id"] == str(actor_user_id) and s["is_active"]
        ]
        if not scopes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Active department staff assignment is required.",
            )

        scopes_by_dept: dict[UUID, list[UUID | None]] = {}
        for sc in scopes:
            if sc.department_id is not None:
                scopes_by_dept.setdefault(sc.department_id, []).append(sc.jurisdiction_id)

        if department_id is not None:
            if department_id not in scopes_by_dept:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied: no active assignment in requested department.",
                )
            target_depts = [department_id]
        else:
            target_depts = list(scopes_by_dept.keys())

        views: list[DepartmentCapabilityView] = []
        for dep_id in target_depts:
            dept_raw = next((d for d in data["departments"] if d["id"] == str(dep_id)), None)
            dept = DepartmentReferenceOption(**dept_raw) if dept_raw else None
            emp = next((e for e in data["employees"] if e["department_id"] == str(dep_id)), None)
            rev_raw = (
                next(
                    (
                        r
                        for r in data["revisions"]
                        if r["id"] == emp.get("active_published_revision_id")
                    ),
                    None,
                )
                if emp and emp.get("active_published_revision_id")
                else None
            )
            if rev_raw is None:
                views.append(
                    DepartmentCapabilityView(
                        department_id=dep_id,
                        department_name=dept.department_name if dept else str(dep_id),
                        source_department_id=dept.source_department_id if dept else "",
                        published=False,
                        runtime_health=derive_staff_runtime_health([], published=False),
                    )
                )
                continue

            snap = rev_raw["config_snapshot"]
            staff_jurs = scopes_by_dept.get(dep_id, [])
            unrestricted = any(j is None for j in staff_jurs)
            scope_mode = snap.get("scope_mode", "department_all")
            snap_jur_ids = {str(x) for x in snap.get("jurisdiction_ids", [])}

            if (
                not unrestricted
                and scope_mode == "selected_jurisdictions"
                and not any(str(j) in snap_jur_ids for j in staff_jurs if j is not None)
            ):
                if department_id is not None:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=(
                            "Access denied: published AI employee scope does not cover "
                            "your assigned jurisdiction."
                        ),
                    )
                continue

            jurs = [
                JurisdictionReferenceOption(**j) for j in snap.get("resolved_jurisdictions", [])
            ]
            if not unrestricted and scope_mode == "selected_jurisdictions":
                allowed_jurs = {j for j in staff_jurs if j is not None}
                jurs = [j for j in jurs if j.id in allowed_jurs]

            esc_policy = EscalationPolicy(**(snap.get("escalation_policy") or {}))
            approval_set = set(esc_policy.require_human_approval_for)
            tools = []
            for g in snap.get("tool_grants", []):
                p_mode = g.get("permission_mode", "require_approval")
                if p_mode == "deny":
                    continue
                t_name = str(g.get("tool_name", ""))
                meta = TOOL_CATALOG.get(t_name)
                tools.append(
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
            conns = [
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
                for c in snap.get("connector_bindings", [])
            ]
            views.append(
                DepartmentCapabilityView(
                    department_id=dep_id,
                    department_name=str(snap.get("department_name") or ""),
                    source_department_id=str(snap.get("source_department_id") or ""),
                    published=True,
                    employee_name=str(snap.get("employee_name", "")),
                    purpose=str(snap.get("purpose", "")),
                    model_provider=snap.get("model_provider"),
                    model_name=snap.get("model_name"),
                    scope_mode=scope_mode,
                    jurisdictions=jurs,
                    enabled_capabilities=list(snap.get("enabled_capabilities") or []),
                    tool_grants=tools,
                    configured_connections=conns,
                    approval_requirements=esc_policy,
                    published_revision_id=UUID(rev_raw["id"]),
                    published_revision_number=int(rev_raw["revision_number"]),
                    published_at=datetime.fromisoformat(rev_raw["published_at"]),
                    runtime_health=derive_staff_runtime_health(conns, published=True),
                )
            )
        return views


@pytest.fixture
def env_fixture(tmp_path: Path):
    admin_id = uuid4()
    officer_a_id = uuid4()
    officer_a_ward2_id = uuid4()
    citizen_id = uuid4()

    dept_a_id = uuid4()
    dept_b_id = uuid4()
    jur_1_id = uuid4()
    jur_2_id = uuid4()
    jur_3_id = uuid4()

    state_file = tmp_path / "dept_ai_state.json"
    state_file.write_text(
        json.dumps(
            {
                "admins": [str(admin_id)],
                "departments": [
                    {
                        "id": str(dept_a_id),
                        "source_department_id": "DEPT-WATER",
                        "department_name": "Water Supply Department",
                        "service_scope": "Potable water distribution",
                        "jurisdiction_type": "TALUKA",
                        "is_exempt_24x7": True,
                        "jurisdiction_ids": [str(jur_1_id), str(jur_2_id)],
                    },
                    {
                        "id": str(dept_b_id),
                        "source_department_id": "DEPT-ROADS",
                        "department_name": "Public Works & Roads",
                        "service_scope": "Roads and drainage",
                        "jurisdiction_type": "TALUKA",
                        "is_exempt_24x7": False,
                        "jurisdiction_ids": [str(jur_3_id)],
                    },
                ],
                "jurisdictions": [
                    {
                        "id": str(jur_1_id),
                        "jurisdiction_code": "NANDED-NORTH",
                        "name": "Nanded North",
                        "jurisdiction_level": "TALUKA",
                    },
                    {
                        "id": str(jur_2_id),
                        "jurisdiction_code": "NANDED-SOUTH",
                        "name": "Nanded South",
                        "jurisdiction_level": "TALUKA",
                    },
                    {
                        "id": str(jur_3_id),
                        "jurisdiction_code": "LOHA",
                        "name": "Loha",
                        "jurisdiction_level": "TALUKA",
                    },
                ],
                "categories": [
                    {
                        "category_id": "CAT-WATER-CONTAM",
                        "category_name": "Severe Water Contamination",
                        "responsible_department_id": str(dept_a_id),
                        "sensitive": True,
                        "auto_resolution_allowed": False,
                    }
                ],
                "staff_scopes": [
                    {
                        "user_id": str(officer_a_id),
                        "assignment_id": str(uuid4()),
                        "role": "officer",
                        "department_id": str(dept_a_id),
                        "department_code": "DEPT-WATER",
                        "department_name": "Water Supply Department",
                        "jurisdiction_id": str(jur_1_id),
                        "jurisdiction_name": "Nanded North",
                        "is_active": True,
                    },
                    {
                        "user_id": str(officer_a_id),
                        "assignment_id": str(uuid4()),
                        "role": "officer",
                        "department_id": str(dept_b_id),
                        "department_code": "DEPT-ROADS",
                        "department_name": "Public Works & Roads",
                        "jurisdiction_id": str(jur_3_id),
                        "jurisdiction_name": "Loha",
                        "is_active": False,
                    },
                    {
                        "user_id": str(officer_a_ward2_id),
                        "assignment_id": str(uuid4()),
                        "role": "officer",
                        "department_id": str(dept_a_id),
                        "department_code": "DEPT-WATER",
                        "department_name": "Water Supply Department",
                        "jurisdiction_id": str(jur_2_id),
                        "jurisdiction_name": "Nanded South",
                        "is_active": True,
                    },
                ],
                "templates": [],
                "template_versions": [],
                "employees": [],
                "revisions": [],
            }
        ),
        encoding="utf-8",
    )

    def build_client(actor_id: UUID, email: str | None = None) -> TestClient:
        app = create_app()
        service = DepartmentAiService(FileBackedTestDepartmentAiRepository(state_file))
        app.dependency_overrides[get_department_ai_service] = lambda: service
        app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
            user_id=actor_id,
            email=email,
        )
        return TestClient(app)

    return {
        "admin_id": admin_id,
        "officer_a_id": officer_a_id,
        "officer_a_ward2_id": officer_a_ward2_id,
        "citizen_id": citizen_id,
        "dept_a_id": dept_a_id,
        "dept_b_id": dept_b_id,
        "jur_1_id": jur_1_id,
        "jur_2_id": jur_2_id,
        "jur_3_id": jur_3_id,
        "build_client": build_client,
    }


def _sample_draft(
    dept_id: UUID,
    *,
    name: str,
    instructions: str,
    scope_mode: str = "department_all",
    jurisdiction_ids: list[str] | None = None,
    tool_grants: list[dict[str, Any]] | None = None,
    connectors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "department_id": str(dept_id),
        "template_id": None,
        "template_version_id": None,
        "employee_name": name,
        "purpose": f"Coordinate {name} workflows under human supervision.",
        "instructions": instructions,
        "model_provider": "google_gemini",
        "model_name": "gemini-2.5-flash",
        "temperature": 0.2,
        "scope_mode": scope_mode,
        "jurisdiction_ids": jurisdiction_ids or [],
        "enabled_capabilities": ["grievance_triage", "policy_lookup"],
        "tool_grants": tool_grants
        if tool_grants is not None
        else [
            {
                "tool_name": "case.get",
                "permission_mode": "allow",
                "scope_patterns": [],
                "constraints": {},
            },
            {
                "tool_name": "status.propose",
                "permission_mode": "require_approval",
                "scope_patterns": [],
                "constraints": {},
            },
        ],
        "connector_bindings": connectors if connectors is not None else [],
        "operational_limits": {
            "max_steps_per_run": 8,
            "max_tool_calls_per_run": 10,
            "max_daily_runs": 150,
            "max_tokens_per_run": 8192,
            "timeout_seconds": 45,
        },
        "escalation_policy": {
            "approval_mode": "strict_human_approval",
            "require_human_approval_for": [
                "status.propose",
                "assignment.propose",
                "copilot_draft_reply",
            ],
            "escalation_role": "supervisor",
            "sla_breach_escalate_minutes": 90,
            "allow_auto_close_sensitive": False,
            "allow_auto_reject": False,
            "bypass_human_review_on_sensitive": False,
        },
        "status": "draft",
    }


def test_configure_publish_persist_across_restart_and_draft_isolation(env_fixture):
    admin_client = env_fixture["build_client"](env_fixture["admin_id"], "admin@loksuno.gov.in")
    dept_a = env_fixture["dept_a_id"]
    dept_b = env_fixture["dept_b_id"]

    # 1. Configure & publish two departments with distinct instructions & tool grants
    draft_a = _sample_draft(
        dept_a,
        name="Water Triage Coordinator",
        instructions="Prioritize pipeline contamination reports for immediate officer dispatch.",
        scope_mode="selected_jurisdictions",
        jurisdiction_ids=[str(env_fixture["jur_1_id"])],
        tool_grants=[
            {
                "tool_name": "case.get",
                "permission_mode": "allow",
                "scope_patterns": [],
                "constraints": {},
            },
            {
                "tool_name": "evaluate_sla_followup",
                "permission_mode": "allow",
                "scope_patterns": [],
                "constraints": {},
            },
            {
                "tool_name": "status.propose",
                "permission_mode": "require_approval",
                "scope_patterns": ["ward:north"],
                "constraints": {},
            },
        ],
        connectors=[
            {
                "connector_key": "water-gis-mcp",
                "connector_type": "mcp",
                "display_name": "Water Valve GIS MCP",
                "endpoint_ref": "mcp://water-gis.internal",
                "secret_ref": "secret-ref:water-gis-token",
                "scopes": ["valves.read"],
                "is_enabled": True,
            }
        ],
    )
    res_a = admin_client.put(f"/api/v1/admin/ai/employees/{dept_a}", json=draft_a)
    assert res_a.status_code == 200, res_a.text
    assert res_a.json()["connector_bindings"][0]["verification_status"] == "unverified"

    pub_a = admin_client.post(
        f"/api/v1/admin/ai/employees/{dept_a}/publish",
        json={"publish_note": "Initial Water Supply release"},
    )
    assert pub_a.status_code == 200, pub_a.text
    rev_a_v1_id = pub_a.json()["published_revision"]["id"]
    assert pub_a.json()["published_revision"]["revision_number"] == 1

    draft_b = _sample_draft(
        dept_b,
        name="Roads Assessment Assistant",
        instructions="Focus on pothole and culvert safety reports across Loha taluka.",
        tool_grants=[
            {
                "tool_name": "case.search",
                "permission_mode": "allow",
                "scope_patterns": ["category:ROADS"],
                "constraints": {},
            },
            {
                "tool_name": "copilot_draft_reply",
                "permission_mode": "require_approval",
                "scope_patterns": [],
                "constraints": {},
            },
        ],
    )
    assert admin_client.put(f"/api/v1/admin/ai/employees/{dept_b}", json=draft_b).status_code == 200
    pub_b = admin_client.post(
        f"/api/v1/admin/ai/employees/{dept_b}/publish",
        json={"publish_note": "Initial Roads release"},
    )
    assert pub_b.status_code == 200

    # 2. Mutate draft for Dept A AFTER publishing -> published revision must stay untouched
    draft_a_v2 = dict(draft_a)
    draft_a_v2["employee_name"] = "Water Draft V2 Unreleased"
    draft_a_v2["instructions"] = "Draft-only unreleased instruction edit."
    draft_a_v2["tool_grants"] = [
        {
            "tool_name": "case.get",
            "permission_mode": "allow",
            "scope_patterns": [],
            "constraints": {},
        },
    ]
    upd_a = admin_client.put(f"/api/v1/admin/ai/employees/{dept_a}", json=draft_a_v2)
    assert upd_a.status_code == 200
    assert upd_a.json()["draft_version"] == 2
    assert upd_a.json()["active_published_revision_id"] == rev_a_v1_id
    assert (
        upd_a.json()["active_published_revision"]["config_snapshot"]["employee_name"]
        == "Water Triage Coordinator"
    )

    # 3. Simulated application restart reading persisted store
    restarted_admin = env_fixture["build_client"](env_fixture["admin_id"], "admin@loksuno.gov.in")
    listed = restarted_admin.get("/api/v1/admin/ai/employees")
    assert listed.status_code == 200
    by_dept = {item["department_id"]: item for item in listed.json()}
    assert by_dept[str(dept_a)]["active_published_revision"]["revision_number"] == 1
    assert by_dept[str(dept_a)]["employee_name"] == "Water Draft V2 Unreleased"
    assert (
        by_dept[str(dept_b)]["active_published_revision"]["config_snapshot"]["employee_name"]
        == "Roads Assessment Assistant"
    )

    # 4. Officer in Dept A sees ONLY published revision v1 (never Draft V2)
    officer_client = env_fixture["build_client"](
        env_fixture["officer_a_id"], "officer.a@loksuno.gov.in"
    )
    cap_resp = officer_client.get("/api/v1/officer/ai/capabilities")
    assert cap_resp.status_code == 200, cap_resp.text
    caps = cap_resp.json()["staff_departments"]
    assert len(caps) == 1
    dept_a_cap = caps[0]
    assert dept_a_cap["published"] is True
    assert dept_a_cap["employee_name"] == "Water Triage Coordinator"
    assert dept_a_cap["published_revision_number"] == 1
    assert [t["tool_name"] for t in dept_a_cap["tool_grants"]] == [
        "case.get",
        "evaluate_sla_followup",
        "status.propose",
    ]
    assert dept_a_cap["configured_connections"][0]["verification_status"] == "unverified"
    assert "secret_ref" not in dept_a_cap["configured_connections"][0]
    assert "endpoint_ref" not in dept_a_cap["configured_connections"][0]
    assert "instructions" not in dept_a_cap
    assert dept_a_cap["runtime_health"]["status"] == "unverified"

    # 5. Cross-department (including inactive assignment in Dept B) & out-of-jurisdiction isolation
    cross_dept = officer_client.get(f"/api/v1/officer/ai/capabilities?department_id={dept_b}")
    assert cross_dept.status_code == 403

    out_of_jur_officer = env_fixture["build_client"](env_fixture["officer_a_ward2_id"])
    jur_denied = out_of_jur_officer.get(f"/api/v1/officer/ai/capabilities?department_id={dept_a}")
    assert jur_denied.status_code == 403

    # Officer with inactive-only assignment cannot access capabilities
    inactive_only_id = uuid4()
    inactive_client = env_fixture["build_client"](inactive_only_id)
    assert inactive_client.get("/api/v1/officer/ai/capabilities").status_code == 403


def test_concurrent_draft_change_conflicts_on_publish(env_fixture):
    admin_client = env_fixture["build_client"](env_fixture["admin_id"], "admin@loksuno.gov.in")
    dept_a = env_fixture["dept_a_id"]

    d1 = _sample_draft(dept_a, name="Water Coordinator v1", instructions="Initial instructions")
    res1 = admin_client.put(f"/api/v1/admin/ai/employees/{dept_a}", json=d1)
    assert res1.status_code == 200
    assert res1.json()["draft_version"] == 1

    # Another admin request modifies the draft to draft_version=2 before the first publishes
    d2 = _sample_draft(dept_a, name="Water Coordinator v2", instructions="Updated instructions")
    res2 = admin_client.put(f"/api/v1/admin/ai/employees/{dept_a}", json=d2)
    assert res2.status_code == 200
    assert res2.json()["draft_version"] == 2

    # Publishing with stale expected_draft_version=1 must fail cleanly with 409 Conflict
    stale_pub = admin_client.post(
        f"/api/v1/admin/ai/employees/{dept_a}/publish",
        json={"publish_note": "Stale publish", "expected_draft_version": 1},
    )
    assert stale_pub.status_code == 409

    # Publishing with current expected_draft_version=2 succeeds atomically
    fresh_pub = admin_client.post(
        f"/api/v1/admin/ai/employees/{dept_a}/publish",
        json={"publish_note": "Fresh publish", "expected_draft_version": 2},
    )
    assert fresh_pub.status_code == 200
    rev = fresh_pub.json()["published_revision"]
    assert rev["source_draft_version"] == 2
    assert rev["config_snapshot"]["employee_name"] == "Water Coordinator v2"


def test_validation_rejects_invalid_tools_secrets_scopes_and_policy_weakening(env_fixture):
    admin_client = env_fixture["build_client"](env_fixture["admin_id"])
    dept_a = env_fixture["dept_a_id"]

    # Unknown tool
    bad_tool = _sample_draft(
        dept_a,
        name="Water Bot",
        instructions="Valid",
        tool_grants=[
            {
                "tool_name": "shell.exec",
                "permission_mode": "allow",
                "scope_patterns": [],
                "constraints": {},
            }
        ],
    )
    assert (
        admin_client.put(f"/api/v1/admin/ai/employees/{dept_a}", json=bad_tool).status_code == 422
    )

    # Unmapped cross-department jurisdiction
    bad_scope = _sample_draft(
        dept_a,
        name="Water Bot",
        instructions="Valid",
        scope_mode="selected_jurisdictions",
        jurisdiction_ids=[str(env_fixture["jur_3_id"])],
    )
    assert (
        admin_client.put(f"/api/v1/admin/ai/employees/{dept_a}", json=bad_scope).status_code == 422
    )

    # Policy weakening flags
    for flag in (
        "allow_auto_close_sensitive",
        "allow_auto_reject",
        "bypass_human_review_on_sensitive",
    ):
        bad_policy = _sample_draft(dept_a, name="Water Bot", instructions="Valid")
        bad_policy["escalation_policy"][flag] = True
        assert (
            admin_client.put(f"/api/v1/admin/ai/employees/{dept_a}", json=bad_policy).status_code
            == 422
        )

    # Literal secret leaked into secret_ref
    bad_secret = _sample_draft(
        dept_a,
        name="Water Bot",
        instructions="Valid",
        connectors=[
            {
                "connector_key": "gmail-main",
                "connector_type": "gmail",
                "display_name": "Dept Gmail",
                "endpoint_ref": "gmail://water",
                "secret_ref": "sk-proj-supersecretkey1234567890",
                "scopes": ["gmail.readonly"],
                "is_enabled": True,
            }
        ],
    )
    assert (
        admin_client.put(f"/api/v1/admin/ai/employees/{dept_a}", json=bad_secret).status_code == 422
    )


def test_unauthorized_publish_and_admin_endpoints_fail_403(env_fixture):
    citizen_client = env_fixture["build_client"](env_fixture["citizen_id"], "citizen@example.com")
    officer_client = env_fixture["build_client"](
        env_fixture["officer_a_id"], "officer@loksuno.gov.in"
    )
    dept_a = env_fixture["dept_a_id"]

    assert citizen_client.get("/api/v1/admin/ai/catalog").status_code == 403
    assert (
        officer_client.post(
            f"/api/v1/admin/ai/employees/{dept_a}/publish",
            json={"publish_note": "Unauthorized attempt"},
        ).status_code
        == 403
    )
    assert citizen_client.get("/api/v1/officer/ai/capabilities").status_code == 403


def test_templates_and_versioning(env_fixture):
    admin_client = env_fixture["build_client"](env_fixture["admin_id"])
    created = admin_client.post(
        "/api/v1/admin/ai/templates",
        json={
            "template_key": "municipal_triage_base",
            "display_name": "Municipal Triage Base",
            "description": "Reusable starter configuration for municipal departments.",
            "category_scope": ["WATER", "SANITATION"],
            "initial_version": {
                "default_purpose": "Assist department staff with SLA-aware triage.",
                "default_instructions": "Summarize case history and cite applicable SLA timelines.",
                "default_provider": "google_gemini",
                "default_model": "gemini-2.5-flash",
                "default_capabilities": ["grievance_triage", "policy_lookup"],
                "default_tool_grants": [
                    {
                        "tool_name": "case.get",
                        "permission_mode": "allow",
                        "scope_patterns": [],
                        "constraints": {},
                    }
                ],
            },
        },
    )
    assert created.status_code == 201, created.text
    tid = created.json()["id"]
    assert created.json()["latest_version"]["version_number"] == 1

    v2 = admin_client.post(
        f"/api/v1/admin/ai/templates/{tid}/versions",
        json={
            "default_purpose": "Assist department staff with SLA-aware triage v2.",
            "default_instructions": "Always flag repeat incidents within 100m.",
            "default_provider": "google_gemini",
            "default_model": "gemini-2.5-pro",
            "default_capabilities": ["grievance_triage", "sla_monitoring"],
            "default_tool_grants": [],
        },
    )
    assert v2.status_code == 201
    assert v2.json()["version_number"] == 2


def test_tool_catalog_exposes_readonly_email_tools_and_blocks_email_send(env_fixture):
    admin_client = env_fixture["build_client"](env_fixture["admin_id"])
    dept_a = env_fixture["dept_a_id"]

    cat_resp = admin_client.get("/api/v1/admin/ai/catalog")
    assert cat_resp.status_code == 200
    tools_by_name = {item["tool_name"]: item for item in cat_resp.json()["tools"]}
    assert "email_send" not in tools_by_name
    for tool_id in ("email.search", "email.get"):
        assert tool_id in tools_by_name
        assert tools_by_name[tool_id]["is_read_only"] is True
        assert tools_by_name[tool_id]["requires_human_approval"] is False

    ro_draft = _sample_draft(
        dept_a,
        name="Water Mail Reader",
        instructions="Read inbound mailbox emails without sending replies.",
        tool_grants=[
            {
                "tool_name": "email.search",
                "permission_mode": "allow",
                "scope_patterns": [],
                "constraints": {},
            },
            {
                "tool_name": "email.get",
                "permission_mode": "allow",
                "scope_patterns": [],
                "constraints": {},
            },
        ],
    )
    put_resp = admin_client.put(f"/api/v1/admin/ai/employees/{dept_a}", json=ro_draft)
    assert put_resp.status_code == 200
    granted_names = {g["tool_name"] for g in put_resp.json()["tool_grants"]}
    assert {"email.search", "email.get"}.issubset(granted_names)

    blocked_send_draft = _sample_draft(
        dept_a,
        name="Water Mail Sender",
        instructions="Attempt send grant.",
        tool_grants=[
            {
                "tool_name": "email_send",
                "permission_mode": "require_approval",
                "scope_patterns": [],
                "constraints": {},
            }
        ],
    )
    bad_resp = admin_client.put(f"/api/v1/admin/ai/employees/{dept_a}", json=blocked_send_draft)
    assert bad_resp.status_code == 422
