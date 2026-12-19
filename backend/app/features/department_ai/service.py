"""Application service layer for Department AI Employees & Officer Capability Views."""

from __future__ import annotations

from dataclasses import asdict
from uuid import UUID

from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.features.department_ai.catalog import (
    CAPABILITY_CATALOG,
    PROVIDER_CATALOG,
    TOOL_CATALOG,
)
from app.features.department_ai.repository import (
    DepartmentAiRepository,
    PostgresDepartmentAiRepository,
)
from app.features.department_ai.schemas import (
    AdminAiCatalogResponse,
    AgentTemplateCreateInput,
    AgentTemplateSummary,
    AgentTemplateVersionCreateInput,
    AgentTemplateVersionRecord,
    DepartmentAgentRecord,
    DepartmentAgentRevisionRecord,
    DepartmentEmployeeDraftInput,
    DraftValidationPreviewResponse,
    OfficerAiCapabilitiesResponse,
    PublishEmployeeRequest,
    PublishEmployeeResponse,
)
from app.features.department_ai.validators import (
    compute_config_sha256,
    sanitize_single_line_name,
    validate_department_employee_draft,
    validate_escalation_policy,
    validate_model_selection,
    validate_template_key,
    validate_tool_grants,
)


class DepartmentAiService:
    """Coordinates validation, atomic immutable publishing, auditability, and staff capabilities."""

    def __init__(self, repo: DepartmentAiRepository) -> None:
        self._repo = repo

    def get_admin_catalog(self, actor: AuthenticatedCitizen) -> AdminAiCatalogResponse:
        self._repo.verify_platform_admin(actor.user_id)
        departments, jurisdictions, categories = self._repo.list_reference_data(actor.user_id)
        return AdminAiCatalogResponse(
            providers=[asdict(entry) for entry in PROVIDER_CATALOG.values()],
            capabilities=[asdict(entry) for entry in CAPABILITY_CATALOG.values()],
            tools=[asdict(entry) for entry in TOOL_CATALOG.values()],
            departments=departments,
            jurisdictions=jurisdictions,
            category_policies=categories,
        )

    def list_templates(self, actor: AuthenticatedCitizen) -> list[AgentTemplateSummary]:
        return self._repo.list_templates(actor.user_id)

    def _validate_template_version(self, payload: AgentTemplateVersionCreateInput) -> str:
        issues = []
        issues.extend(validate_model_selection(payload.default_provider, payload.default_model))
        issues.extend(
            validate_tool_grants(payload.default_tool_grants, list(payload.default_capabilities))
        )
        issues.extend(
            validate_escalation_policy(
                payload.default_escalation_policy, payload.default_tool_grants
            )
        )
        errors = [i for i in issues if i.severity == "error"]
        if errors:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={
                    "message": "Template validation failed.",
                    "errors": [e.model_dump(mode="json") for e in errors],
                },
            )
        return compute_config_sha256(payload.model_dump(mode="json"))

    def create_template(
        self, actor: AuthenticatedCitizen, payload: AgentTemplateCreateInput
    ) -> AgentTemplateSummary:
        self._repo.verify_platform_admin(actor.user_id)
        _, name_issues = sanitize_single_line_name(payload.display_name, field="display_name")
        key_issues = validate_template_key(payload.template_key)
        all_errors = [i for i in (name_issues + key_issues) if i.severity == "error"]
        if all_errors:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={
                    "message": "Template metadata invalid.",
                    "errors": [e.model_dump(mode="json") for e in all_errors],
                },
            )
        version_sha = self._validate_template_version(payload.initial_version)
        return self._repo.create_template(actor.user_id, payload, version_sha)

    def create_template_version(
        self,
        actor: AuthenticatedCitizen,
        template_id: UUID,
        payload: AgentTemplateVersionCreateInput,
    ) -> AgentTemplateVersionRecord:
        self._repo.verify_platform_admin(actor.user_id)
        version_sha = self._validate_template_version(payload)
        return self._repo.create_template_version(actor.user_id, template_id, payload, version_sha)

    def list_employees(self, actor: AuthenticatedCitizen) -> list[DepartmentAgentRecord]:
        return self._repo.list_employees(actor.user_id)

    def get_employee_by_department(
        self, actor: AuthenticatedCitizen, department_id: UUID
    ) -> DepartmentAgentRecord:
        record = self._repo.get_employee_by_department(actor.user_id, department_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No AI employee configured for this department yet.",
            )
        return record

    def validate_draft(
        self, actor: AuthenticatedCitizen, draft: DepartmentEmployeeDraftInput
    ) -> DraftValidationPreviewResponse:
        self._repo.verify_platform_admin(actor.user_id)
        departments, jurisdictions, categories = self._repo.list_reference_data(actor.user_id)
        dept_map = {d.id: d for d in departments}
        jur_map = {j.id: j for j in jurisdictions}
        return validate_department_employee_draft(
            draft,
            department=dept_map.get(draft.department_id),
            all_jurisdictions=jur_map,
            category_policies=categories,
        )

    def save_employee_draft(
        self,
        actor: AuthenticatedCitizen,
        department_id: UUID,
        draft: DepartmentEmployeeDraftInput,
    ) -> DepartmentAgentRecord:
        if draft.department_id != department_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Payload department_id must match path department_id.",
            )
        return self._repo.upsert_employee_draft(actor.user_id, draft)

    def publish_employee(
        self,
        actor: AuthenticatedCitizen,
        department_id: UUID,
        payload: PublishEmployeeRequest,
    ) -> PublishEmployeeResponse:
        updated, rev = self._repo.publish_employee_revision(
            actor.user_id,
            actor.email,
            department_id,
            payload.expected_draft_version,
            payload.publish_note,
        )
        return PublishEmployeeResponse(employee=updated, published_revision=rev)

    def list_revisions(
        self, actor: AuthenticatedCitizen, department_id: UUID
    ) -> list[DepartmentAgentRevisionRecord]:
        self._repo.verify_platform_admin(actor.user_id)
        return self._repo.list_revisions(actor.user_id, department_id)

    def get_officer_capabilities(
        self,
        actor: AuthenticatedCitizen,
        department_id: UUID | None = None,
    ) -> OfficerAiCapabilitiesResponse:
        views = self._repo.list_staff_published_capabilities(
            actor.user_id,
            department_id=department_id,
        )
        return OfficerAiCapabilitiesResponse(
            actor_user_id=actor.user_id,
            staff_departments=views,
        )


def build_department_ai_service() -> DepartmentAiService:
    return DepartmentAiService(PostgresDepartmentAiRepository())
