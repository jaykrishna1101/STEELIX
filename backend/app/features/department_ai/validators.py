"""Server-side validation and effective-settings preview for Department AI Employees.

Ported and adapted from OpenMausBot / Ylar (`server/bot-profile.ts`,
`shared/tool-scope.ts`, `server/mcp-bot-rules.ts`, `server/mcp-gate.ts`) under
the Apache License 2.0 (Copyright 2026 Milind Soni and OpenMausBot contributors),
extended with LokSuno platform policy invariants and secret-reference hygiene.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from typing import Any
from uuid import UUID

from app.features.department_ai.action_policy_and_execution import PHASE4_OPERATIONAL_TOOLS
from app.features.department_ai.catalog import (
    CAPABILITY_CATALOG,
    PROVIDER_CATALOG,
    TOOL_CATALOG,
)
from app.features.department_ai.schemas import (
    CategoryPolicySummary,
    ConnectorBindingInput,
    ConnectorBindingRecord,
    DepartmentAgentRecord,
    DepartmentEmployeeDraftInput,
    DepartmentReferenceOption,
    DraftValidationPreviewResponse,
    EffectivePermissionSummary,
    EscalationPolicy,
    JurisdictionReferenceOption,
    StaffConnectorCapabilityItem,
    StaffRuntimeHealthSummary,
    ToolGrantInput,
    ValidationIssue,
)

MAX_BOT_NAME_LEN = 100
MAX_MODEL_NAME_LEN = 120
MAX_SCOPE_PATTERN_LEN = 120

_TEMPLATE_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,62}$")
_CONNECTOR_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,78}$")
_SECRET_REF_RE = re.compile(r"^(secret-ref|vault|env):[A-Za-z0-9._:/-]+$")
_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$")
_SCOPE_PATTERN_RE = re.compile(r"^[A-Za-z0-9._:/@*?-]{1,120}$")

# Patterns that indicate raw credential material accidentally pasted into non-secret fields.
_RAW_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk[-_][A-Za-z0-9_-]{12,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{12,}"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{12,}", re.IGNORECASE),
    re.compile(r"-----BEGIN\s+[A-Z ]*PRIVATE KEY-----"),
    re.compile(r"://[^/\s:@]+:[^/\s:@]+@"),
    re.compile(
        r"\b(?:api_key|apikey|access_token|refresh_token|client_secret|password)\s*[:=]\s*['\"]?[A-Za-z0-9._~+/=-]{8,}",
        re.IGNORECASE,
    ),
)

_HIGH_RISK_PROPOSE_TOOLS = frozenset(
    {
        "assignment.propose",
        "status.propose",
        "copilot_draft_reply",
        "verify_resolution",
    }
)


def contains_literal_secret(value: str | None) -> bool:
    """Return True if value resembles raw credential material rather than a reference."""
    if not value:
        return False
    return any(pattern.search(value) for pattern in _RAW_SECRET_PATTERNS)


def validate_template_key(key: str) -> list[ValidationIssue]:
    if not _TEMPLATE_KEY_RE.fullmatch(key.strip()):
        return [
            ValidationIssue(
                field="template_key",
                code="INVALID_TEMPLATE_KEY",
                message=(
                    "Template key must use 2-63 lowercase letters, digits, hyphens, or underscores."
                ),
            )
        ]
    return []


def sanitize_single_line_name(
    value: str, field: str = "employee_name"
) -> tuple[str, list[ValidationIssue]]:
    """Ported from Ylar `validateBotName`: strip outer whitespace, enforce single line."""
    issues: list[ValidationIssue] = []
    if "\n" in value or "\r" in value:
        issues.append(
            ValidationIssue(
                field=field,
                code="MULTILINE_NAME_NOT_ALLOWED",
                message="Employee name must be a single line without line breaks.",
            )
        )
    cleaned = value.strip()
    if not cleaned:
        issues.append(
            ValidationIssue(
                field=field,
                code="EMPTY_NAME",
                message="Employee name is required.",
            )
        )
    elif len(cleaned) > MAX_BOT_NAME_LEN:
        issues.append(
            ValidationIssue(
                field=field,
                code="NAME_TOO_LONG",
                message=f"Employee name cannot exceed {MAX_BOT_NAME_LEN} characters.",
            )
        )
    return cleaned, issues


def validate_model_selection(provider: str, model_name: str) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    entry = PROVIDER_CATALOG.get(provider)  # type: ignore[arg-type]
    if entry is None:
        issues.append(
            ValidationIssue(
                field="model_provider",
                code="UNSUPPORTED_MODEL_PROVIDER",
                message=f"Model provider '{provider}' is not supported.",
            )
        )
        return issues

    cleaned_model = model_name.strip()
    if (
        not cleaned_model
        or len(cleaned_model) > MAX_MODEL_NAME_LEN
        or not _MODEL_NAME_RE.fullmatch(cleaned_model)
    ):
        issues.append(
            ValidationIssue(
                field="model_name",
                code="INVALID_MODEL_NAME",
                message=(
                    "Model name must be a valid single identifier without whitespace "
                    "or control characters."
                ),
            )
        )
        return issues

    if not entry.allows_custom_model_id and cleaned_model not in entry.supported_models:
        issues.append(
            ValidationIssue(
                field="model_name",
                code="UNSUPPORTED_MODEL_FOR_PROVIDER",
                message=f"Model '{cleaned_model}' is not allowlisted for provider '{provider}'.",
            )
        )
    elif cleaned_model not in entry.supported_models:
        issues.append(
            ValidationIssue(
                field="model_name",
                code="CUSTOM_MODEL_WARNING",
                message=(
                    f"Model '{cleaned_model}' is not in the default verified list for "
                    f"{entry.display_name}; runtime availability will depend on credentials."
                ),
                severity="warning",
            )
        )
    return issues


def validate_escalation_policy(
    policy: EscalationPolicy,
    tool_grants: Iterable[ToolGrantInput],
) -> list[ValidationIssue]:
    """Enforce non-weakening LokSuno platform safety & sensitive-case invariants."""
    issues: list[ValidationIssue] = []
    if policy.allow_auto_close_sensitive:
        issues.append(
            ValidationIssue(
                field="escalation_policy.allow_auto_close_sensitive",
                code="POLICY_WEAKENING_PROHIBITED",
                message="Platform policy forbids automatic closure of sensitive grievances.",
            )
        )
    if policy.allow_auto_reject:
        issues.append(
            ValidationIssue(
                field="escalation_policy.allow_auto_reject",
                code="POLICY_WEAKENING_PROHIBITED",
                message=(
                    "Platform policy forbids automatic rejection of citizen grievances "
                    "without human review."
                ),
            )
        )
    if policy.bypass_human_review_on_sensitive:
        issues.append(
            ValidationIssue(
                field="escalation_policy.bypass_human_review_on_sensitive",
                code="POLICY_WEAKENING_PROHIBITED",
                message="Platform policy prohibits bypassing human review on sensitive grievances.",
            )
        )

    for tool_name in policy.require_human_approval_for:
        if tool_name not in TOOL_CATALOG:
            issues.append(
                ValidationIssue(
                    field="escalation_policy.require_human_approval_for",
                    code="UNKNOWN_APPROVAL_TOOL",
                    message=f"Unknown tool '{tool_name}' referenced in approval policy.",
                )
            )

    approval_set = set(policy.require_human_approval_for)
    for grant in tool_grants:
        entry = TOOL_CATALOG.get(grant.tool_name)
        if not entry:
            continue
        if (
            grant.permission_mode == "allow"
            and entry.requires_human_approval
            and grant.tool_name not in approval_set
        ):
            issues.append(
                ValidationIssue(
                    field=f"tool_grants.{grant.tool_name}",
                    code="HIGH_RISK_TOOL_REQUIRES_APPROVAL_GATE",
                    message=(
                        f"High-impact tool '{grant.tool_name}' cannot have unconditional "
                        "'allow' without require_human_approval_for or require_approval mode."
                    ),
                )
            )
    return issues


def validate_tool_grants(
    tool_grants: list[ToolGrantInput],
    enabled_capabilities: list[str],
) -> list[ValidationIssue]:
    """Validate allowlisted tools, duplicates, capabilities, and Ylar-style scope selectors."""
    issues: list[ValidationIssue] = []
    seen: set[str] = set()

    for cap in enabled_capabilities:
        if cap not in CAPABILITY_CATALOG:
            issues.append(
                ValidationIssue(
                    field="enabled_capabilities",
                    code="UNKNOWN_CAPABILITY",
                    message=f"Unsupported capability '{cap}'.",
                )
            )

    for idx, grant in enumerate(tool_grants):
        field_prefix = f"tool_grants[{idx}]"
        if grant.tool_name not in TOOL_CATALOG:
            issues.append(
                ValidationIssue(
                    field=f"{field_prefix}.tool_name",
                    code="UNKNOWN_TOOL_GRANT",
                    message=(
                        f"Tool '{grant.tool_name}' is not in the registered LokSuno tool catalog."
                    ),
                )
            )
            continue

        if grant.tool_name in seen:
            issues.append(
                ValidationIssue(
                    field=f"{field_prefix}.tool_name",
                    code="DUPLICATE_TOOL_GRANT",
                    message=f"Duplicate grant specified for tool '{grant.tool_name}'.",
                )
            )
            continue
        seen.add(grant.tool_name)

        entry = TOOL_CATALOG[grant.tool_name]
        if (
            grant.permission_mode == "require_approval"
            and grant.tool_name not in PHASE4_OPERATIONAL_TOOLS
        ):
            issues.append(
                ValidationIssue(
                    field=f"{field_prefix}.permission_mode",
                    code="REQUIRE_APPROVAL_UNSUPPORTED_FOR_TOOL",
                    message=(
                        f"Tool '{grant.tool_name}' executes synchronously or read-only and does "
                        "not support 'require_approval' human queue pausing."
                    ),
                )
            )
        if grant.scope_patterns and not entry.supports_scope_patterns:
            issues.append(
                ValidationIssue(
                    field=f"{field_prefix}.scope_patterns",
                    code="SCOPE_PATTERNS_UNSUPPORTED",
                    message=f"Tool '{grant.tool_name}' does not support scope_patterns.",
                )
            )

        for pattern in grant.scope_patterns:
            cleaned = pattern.strip()
            if (
                not cleaned
                or len(cleaned) > MAX_SCOPE_PATTERN_LEN
                or not _SCOPE_PATTERN_RE.fullmatch(cleaned)
            ):
                issues.append(
                    ValidationIssue(
                        field=f"{field_prefix}.scope_patterns",
                        code="INVALID_SCOPE_PATTERN",
                        message=f"Invalid tool scope pattern '{pattern}'.",
                    )
                )
            elif (
                cleaned in {"*", "**"}
                and grant.tool_name in _HIGH_RISK_PROPOSE_TOOLS
                and grant.permission_mode == "allow"
            ):
                issues.append(
                    ValidationIssue(
                        field=f"{field_prefix}.scope_patterns",
                        code="WILDCARD_PROHIBITED_ON_HIGH_RISK_TOOL",
                        message=(
                            f"Unbounded wildcard '{cleaned}' cannot combine with 'allow' "
                            f"on '{grant.tool_name}'."
                        ),
                    )
                )

        if grant.constraints:
            supported_constraints = {
                "max_limit",
                "allowed_statuses",
                "allowed_priorities",
                "allowed_categories",
            }
            for c_key, c_val in grant.constraints.items():
                if c_key not in supported_constraints:
                    issues.append(
                        ValidationIssue(
                            field=f"{field_prefix}.constraints.{c_key}",
                            code="UNSUPPORTED_TOOL_CONSTRAINT",
                            message=(
                                f"Constraint '{c_key}' on tool '{grant.tool_name}' is not "
                                "enforced by runtime; supported constraints are: "
                                f"{', '.join(sorted(supported_constraints))}."
                            ),
                        )
                    )
                elif c_key == "max_limit":
                    if (
                        isinstance(c_val, bool)
                        or not isinstance(c_val, int)
                        or c_val < 1
                        or c_val > 50
                    ):
                        issues.append(
                            ValidationIssue(
                                field=f"{field_prefix}.constraints.max_limit",
                                code="INVALID_TOOL_CONSTRAINT",
                                message=(
                                    "Constraint 'max_limit' must be an integer between 1 and 50."
                                ),
                            )
                        )
                elif not isinstance(c_val, list) or not all(
                    isinstance(item, str) and bool(item.strip()) for item in c_val
                ):
                    issues.append(
                        ValidationIssue(
                            field=f"{field_prefix}.constraints.{c_key}",
                            code="INVALID_TOOL_CONSTRAINT",
                            message=f"Constraint '{c_key}' must be a non-empty list of strings.",
                        )
                    )

    if "external_connector_read" in enabled_capabilities and not any(
        g.tool_name in {"copilot_retrieve_sop", "case.search", "case.get"}
        and g.permission_mode != "deny"
        for g in tool_grants
    ):
        issues.append(
            ValidationIssue(
                field="enabled_capabilities",
                code="CAPABILITY_NO_ACTIVE_READ_TOOLS",
                message=(
                    "Capability 'external_connector_read' has no non-denied "
                    "read tool grant configured yet."
                ),
                severity="warning",
            )
        )

    return issues


def validate_connector_bindings(
    bindings: list[ConnectorBindingInput | ConnectorBindingRecord],
) -> list[ValidationIssue]:
    """Enforce reference-only secrets and scan all connector metadata for raw secret leakage."""
    issues: list[ValidationIssue] = []
    seen_keys: set[str] = set()

    for idx, binding in enumerate(bindings):
        prefix = f"connector_bindings[{idx}]"
        key = binding.connector_key.strip()
        if not _CONNECTOR_KEY_RE.fullmatch(key):
            issues.append(
                ValidationIssue(
                    field=f"{prefix}.connector_key",
                    code="INVALID_CONNECTOR_KEY",
                    message=(
                        "Connector key must use 2-80 lowercase letters, digits, "
                        "hyphens, or underscores."
                    ),
                )
            )
        elif key in seen_keys:
            issues.append(
                ValidationIssue(
                    field=f"{prefix}.connector_key",
                    code="DUPLICATE_CONNECTOR_KEY",
                    message=f"Duplicate connector key '{key}'.",
                )
            )
        seen_keys.add(key)

        for check_field, raw_val in (
            ("display_name", binding.display_name),
            ("endpoint_ref", binding.endpoint_ref),
        ):
            if contains_literal_secret(raw_val):
                issues.append(
                    ValidationIssue(
                        field=f"{prefix}.{check_field}",
                        code="LITERAL_SECRET_PROHIBITED",
                        message=(
                            f"Raw credentials or tokens are prohibited in '{check_field}'. "
                            "Use secret_ref instead."
                        ),
                    )
                )

        if binding.secret_ref is not None:
            ref = binding.secret_ref.strip()
            if ref:
                if contains_literal_secret(ref) or not _SECRET_REF_RE.fullmatch(ref):
                    issues.append(
                        ValidationIssue(
                            field=f"{prefix}.secret_ref",
                            code="INVALID_SECRET_REFERENCE",
                            message=(
                                "secret_ref must match 'secret-ref:<id>', 'vault:<path>', "
                                "or 'env:<VAR_NAME>' — never a literal key or token."
                            ),
                        )
                    )

        if binding.connector_type in {"mcp", "webhook", "database"}:
            issues.append(
                ValidationIssue(
                    field=f"{prefix}.connector_type",
                    code="CONNECTOR_TYPE_NOT_EXECUTABLE",
                    message=(
                        f"Connector '{binding.display_name}' ({binding.connector_type}) is stored "
                        "as non-operational metadata: only native 'gmail' and 'knowledge_base' "
                        "connectors execute in the current runtime."
                    ),
                    severity="warning",
                )
            )

        if binding.is_enabled:
            issues.append(
                ValidationIssue(
                    field=f"{prefix}.verification_status",
                    code="CONNECTOR_UNVERIFIED_WARNING",
                    message=(
                        f"Connector '{binding.display_name}' is saved as unverified; "
                        "it will remain non-operational until a backend health check verifies it."
                    ),
                    severity="warning",
                )
            )

    return issues


def validate_jurisdiction_scope(
    scope_mode: str,
    jurisdiction_ids: list[UUID],
    department: DepartmentReferenceOption,
    all_jurisdictions: dict[UUID, JurisdictionReferenceOption],
) -> tuple[list[JurisdictionReferenceOption], list[ValidationIssue]]:
    issues: list[ValidationIssue] = []
    allowed_dept_jurisdictions = set(department.jurisdiction_ids)

    if scope_mode == "department_all":
        if jurisdiction_ids:
            issues.append(
                ValidationIssue(
                    field="jurisdiction_ids",
                    code="INVALID_JURISDICTION_SCOPE",
                    message="jurisdiction_ids must be empty when scope_mode is 'department_all'.",
                )
            )
        resolved = [
            all_jurisdictions[jid]
            for jid in department.jurisdiction_ids
            if jid in all_jurisdictions
        ]
        return resolved, issues

    if scope_mode == "selected_jurisdictions":
        if not jurisdiction_ids:
            issues.append(
                ValidationIssue(
                    field="jurisdiction_ids",
                    code="EMPTY_JURISDICTION_SCOPE",
                    message=(
                        "Select at least one jurisdiction when scope_mode "
                        "is 'selected_jurisdictions'."
                    ),
                )
            )
            return [], issues

        seen: set[UUID] = set()
        resolved_selected: list[JurisdictionReferenceOption] = []
        for jid in jurisdiction_ids:
            if jid in seen:
                continue
            seen.add(jid)
            if jid not in all_jurisdictions:
                issues.append(
                    ValidationIssue(
                        field="jurisdiction_ids",
                        code="UNKNOWN_JURISDICTION",
                        message=f"Jurisdiction '{jid}' does not exist.",
                    )
                )
            elif allowed_dept_jurisdictions and jid not in allowed_dept_jurisdictions:
                issues.append(
                    ValidationIssue(
                        field="jurisdiction_ids",
                        code="JURISDICTION_OUTSIDE_DEPARTMENT_SCOPE",
                        message=(
                            f"Jurisdiction '{all_jurisdictions[jid].name}' is not assigned to "
                            f"department '{department.department_name}'."
                        ),
                    )
                )
            elif not allowed_dept_jurisdictions:
                issues.append(
                    ValidationIssue(
                        field="jurisdiction_ids",
                        code="DEPARTMENT_HAS_NO_JURISDICTIONS",
                        message=(
                            f"Department '{department.department_name}' has no mapped "
                            "jurisdictions; use scope_mode='department_all'."
                        ),
                    )
                )
            else:
                resolved_selected.append(all_jurisdictions[jid])
        return resolved_selected, issues

    issues.append(
        ValidationIssue(
            field="scope_mode",
            code="INVALID_SCOPE_MODE",
            message=f"Unsupported scope_mode '{scope_mode}'.",
        )
    )
    return [], issues


def compute_config_sha256(snapshot_payload: dict) -> str:
    canonical = json.dumps(snapshot_payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_effective_prompt_preview(
    *,
    employee_name: str,
    purpose: str,
    instructions: str,
    department: DepartmentReferenceOption,
    scope_mode: str,
    resolved_jurisdictions: list[JurisdictionReferenceOption],
    tool_grants: list[ToolGrantInput],
    connector_bindings: list[ConnectorBindingInput | ConnectorBindingRecord],
    escalation_policy: EscalationPolicy,
    category_policies: list[CategoryPolicySummary] | None = None,
) -> str:
    """Build deterministic prompt/policy preview inspired by Ylar PromptPreview."""
    jurisdiction_label = (
        f"All department jurisdictions ({len(resolved_jurisdictions)} mapped)"
        if scope_mode == "department_all"
        else ", ".join(f"{j.name} ({j.jurisdiction_code})" for j in resolved_jurisdictions)
        or "None selected"
    )
    allow_lines = [
        f"- {g.tool_name} [{g.permission_mode}]"
        + (f" scopes={','.join(g.scope_patterns)}" if g.scope_patterns else "")
        for g in tool_grants
        if g.permission_mode != "deny"
    ]
    deny_lines = [f"- {g.tool_name} [deny]" for g in tool_grants if g.permission_mode == "deny"]
    connector_lines = [
        f"- {c.display_name} ({c.connector_type}): "
        f"{getattr(c, 'verification_status', 'unverified')} "
        + (
            "[metadata-only / NOT executable at runtime]"
            if c.connector_type in {"mcp", "webhook", "database"}
            else f"[enabled={'yes' if c.is_enabled else 'no'}]"
        )
        for c in connector_bindings
    ]
    sensitive_cats = [
        c.category_name
        for c in (category_policies or [])
        if c.responsible_department_id == department.id and c.sensitive
    ]

    sections = [
        (
            f"[Identity]\nName: {employee_name}\n"
            f"Department: {department.department_name} ({department.source_department_id})\n"
            f"Purpose: {purpose}"
        ),
        (
            f"[Scope & Guardrails]\n"
            f"Jurisdiction Scope ({scope_mode}): {jurisdiction_label}\n"
            f"Approval Mode: {escalation_policy.approval_mode}\n"
            f"Escalation Role: {escalation_policy.escalation_role}\n"
            "Human Approval Required For: "
            f"{', '.join(escalation_policy.require_human_approval_for) or 'None specified'}\n"
            "Platform Policy Lock: Sensitive cases require human review; "
            "auto-close/auto-reject prohibited."
        ),
    ]
    if sensitive_cats:
        sections.append(f"[Department Sensitive Categories]\n{', '.join(sorted(sensitive_cats))}")
    sections.append(
        "[Tool Grants]\n"
        + ("\n".join(allow_lines) if allow_lines else "- No active tool grants configured")
        + ("\nDenied:\n" + "\n".join(deny_lines) if deny_lines else "")
    )
    sections.append(
        "[Configured Connections]\n"
        + ("\n".join(connector_lines) if connector_lines else "- No external connectors configured")
    )
    sections.append(
        "[Department Instructions]\n"
        + (
            instructions.strip()
            if instructions.strip()
            else "(No custom instructions provided yet)"
        )
    )
    return "\n\n".join(sections)


def validate_department_employee_draft(
    draft: DepartmentEmployeeDraftInput,
    *,
    department: DepartmentReferenceOption | None,
    all_jurisdictions: dict[UUID, JurisdictionReferenceOption],
    category_policies: list[CategoryPolicySummary] | None = None,
) -> DraftValidationPreviewResponse:
    """Validate complete draft configuration on server and build effective preview."""
    issues: list[ValidationIssue] = []

    if department is None:
        return DraftValidationPreviewResponse(
            valid=False,
            publish_ready=False,
            errors=[
                ValidationIssue(
                    field="department_id",
                    code="DEPARTMENT_NOT_FOUND",
                    message=(
                        f"Department '{draft.department_id}' does not exist in app.departments."
                    ),
                )
            ],
            warnings=[],
            department_id=draft.department_id,
            department_name="Unknown Department",
            resolved_jurisdictions=[],
            effective_prompt_preview="",
            effective_permissions=EffectivePermissionSummary(
                allowed_tools=[],
                approval_required_tools=[],
                denied_tools=[],
                configured_connectors=len(draft.connector_bindings),
                verified_connectors=0,
            ),
            content_sha256="",
        )

    cleaned_name, name_issues = sanitize_single_line_name(draft.employee_name)
    issues.extend(name_issues)

    if contains_literal_secret(draft.purpose) or contains_literal_secret(draft.instructions):
        issues.append(
            ValidationIssue(
                field="instructions",
                code="LITERAL_SECRET_PROHIBITED",
                message=(
                    "Raw API keys, tokens, or passwords must not be stored "
                    "in purpose or instructions."
                ),
            )
        )

    issues.extend(validate_model_selection(draft.model_provider, draft.model_name))
    issues.extend(validate_tool_grants(draft.tool_grants, list(draft.enabled_capabilities)))
    issues.extend(validate_escalation_policy(draft.escalation_policy, draft.tool_grants))
    issues.extend(validate_connector_bindings(list(draft.connector_bindings)))

    resolved_jurisdictions, scope_issues = validate_jurisdiction_scope(
        draft.scope_mode,
        draft.jurisdiction_ids,
        department,
        all_jurisdictions,
    )
    issues.extend(scope_issues)

    errors = [issue for issue in issues if issue.severity == "error"]
    warnings = [issue for issue in issues if issue.severity == "warning"]

    allowed_tools = [g.tool_name for g in draft.tool_grants if g.permission_mode == "allow"]
    approval_tools = [
        g.tool_name for g in draft.tool_grants if g.permission_mode == "require_approval"
    ]
    denied_tools = [g.tool_name for g in draft.tool_grants if g.permission_mode == "deny"]

    snapshot_basis = {
        "department_id": str(draft.department_id),
        "template_id": str(draft.template_id) if draft.template_id else None,
        "template_version_id": str(draft.template_version_id)
        if draft.template_version_id
        else None,
        "employee_name": cleaned_name,
        "purpose": draft.purpose.strip(),
        "instructions": draft.instructions,
        "model_provider": draft.model_provider,
        "model_name": draft.model_name.strip(),
        "temperature": round(draft.temperature, 2),
        "scope_mode": draft.scope_mode,
        "jurisdiction_ids": [str(j.id) for j in resolved_jurisdictions]
        if draft.scope_mode == "selected_jurisdictions"
        else [],
        "enabled_capabilities": list(draft.enabled_capabilities),
        "tool_grants": [g.model_dump(mode="json") for g in draft.tool_grants],
        "connector_bindings": [c.model_dump(mode="json") for c in draft.connector_bindings],
        "operational_limits": draft.operational_limits.model_dump(mode="json"),
        "escalation_policy": draft.escalation_policy.model_dump(mode="json"),
    }

    preview_text = build_effective_prompt_preview(
        employee_name=cleaned_name or draft.employee_name,
        purpose=draft.purpose.strip(),
        instructions=draft.instructions,
        department=department,
        scope_mode=draft.scope_mode,
        resolved_jurisdictions=resolved_jurisdictions,
        tool_grants=draft.tool_grants,
        connector_bindings=list(draft.connector_bindings),
        escalation_policy=draft.escalation_policy,
        category_policies=category_policies,
    )

    return DraftValidationPreviewResponse(
        valid=len(errors) == 0,
        publish_ready=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        department_id=department.id,
        department_name=department.department_name,
        resolved_jurisdictions=resolved_jurisdictions,
        effective_prompt_preview=preview_text,
        effective_permissions=EffectivePermissionSummary(
            allowed_tools=allowed_tools,
            approval_required_tools=approval_tools,
            denied_tools=denied_tools,
            configured_connectors=len(draft.connector_bindings),
            verified_connectors=0,
        ),
        content_sha256=compute_config_sha256(snapshot_basis),
    )


def build_and_validate_publish_snapshot(
    current: DepartmentAgentRecord,
    *,
    department: DepartmentReferenceOption | None,
    all_jurisdictions: dict[UUID, JurisdictionReferenceOption],
    category_policies: list[CategoryPolicySummary] | None = None,
) -> tuple[dict[str, Any], str]:
    """Validate the locked persisted draft and compile its immutable snapshot + SHA-256."""
    draft_equivalent = DepartmentEmployeeDraftInput(
        department_id=current.department_id,
        template_id=current.template_id,
        template_version_id=current.template_version_id,
        employee_name=current.employee_name,
        purpose=current.purpose,
        instructions=current.instructions,
        model_provider=current.model_provider,
        model_name=current.model_name,
        temperature=current.temperature,
        scope_mode=current.scope_mode,
        jurisdiction_ids=current.jurisdiction_ids,
        enabled_capabilities=current.enabled_capabilities,  # type: ignore[arg-type]
        tool_grants=[
            ToolGrantInput(
                tool_name=g.tool_name,
                permission_mode=g.permission_mode,
                scope_patterns=g.scope_patterns,
                constraints=g.constraints,
            )
            for g in current.tool_grants
        ],
        connector_bindings=[
            ConnectorBindingInput(
                connector_key=c.connector_key,
                connector_type=c.connector_type,
                display_name=c.display_name,
                endpoint_ref=c.endpoint_ref,
                secret_ref=c.secret_ref,
                scopes=c.scopes,
                is_enabled=c.is_enabled,
            )
            for c in current.connector_bindings
        ],
        operational_limits=current.operational_limits,
        escalation_policy=current.escalation_policy,
        status=current.status,
    )
    preview = validate_department_employee_draft(
        draft_equivalent,
        department=department,
        all_jurisdictions=all_jurisdictions,
        category_policies=category_policies,
    )
    if not preview.valid:
        raise ValueError(
            json.dumps([e.model_dump(mode="json") for e in preview.errors]),
        )

    snapshot: dict[str, Any] = {
        "department_id": str(current.department_id),
        "department_name": current.department_name,
        "source_department_id": current.source_department_id,
        "source_draft_version": current.draft_version,
        "template_id": str(current.template_id) if current.template_id else None,
        "template_version_id": str(current.template_version_id)
        if current.template_version_id
        else None,
        "employee_name": current.employee_name,
        "purpose": current.purpose,
        "instructions": current.instructions,
        "model_provider": current.model_provider,
        "model_name": current.model_name,
        "temperature": current.temperature,
        "scope_mode": current.scope_mode,
        "jurisdiction_ids": [str(j.id) for j in preview.resolved_jurisdictions]
        if current.scope_mode == "selected_jurisdictions"
        else [],
        "resolved_jurisdictions": [
            j.model_dump(mode="json") for j in preview.resolved_jurisdictions
        ],
        "enabled_capabilities": list(current.enabled_capabilities),
        "tool_grants": [
            {
                "tool_name": g.tool_name,
                "permission_mode": g.permission_mode,
                "scope_patterns": list(g.scope_patterns),
                "constraints": dict(g.constraints),
            }
            for g in current.tool_grants
        ],
        "connector_bindings": [
            {
                "connector_key": c.connector_key,
                "connector_type": c.connector_type,
                "display_name": c.display_name,
                "endpoint_ref": c.endpoint_ref,
                "scopes": list(c.scopes),
                "is_enabled": c.is_enabled,
                "verification_status": c.verification_status,
                "last_health_check_at": c.last_health_check_at.isoformat()
                if c.last_health_check_at
                else None,
                "last_health_detail": c.last_health_detail,
            }
            for c in current.connector_bindings
        ],
        "operational_limits": current.operational_limits.model_dump(mode="json"),
        "escalation_policy": current.escalation_policy.model_dump(mode="json"),
        "effective_prompt_preview": preview.effective_prompt_preview,
    }
    return snapshot, compute_config_sha256(snapshot)


def derive_staff_runtime_health(
    connectors: list[StaffConnectorCapabilityItem],
    published: bool,
) -> StaffRuntimeHealthSummary:
    if not published:
        return StaffRuntimeHealthSummary(
            status="unavailable",
            detail="No published AI employee revision exists for this department yet.",
            source="no_runtime_telemetry",
            checked_at=None,
        )
    checked = [c for c in connectors if c.last_health_check_at is not None]
    if not connectors:
        return StaffRuntimeHealthSummary(
            status="unavailable",
            detail=(
                "No external connectors configured and live task runtime telemetry "
                "is not active in Phase 1."
            ),
            source="no_runtime_telemetry",
            checked_at=None,
        )
    if not checked:
        has_non_exec = any(
            c.is_enabled and c.connector_type in {"mcp", "webhook", "database"} for c in connectors
        )
        suffix = (
            " External MCP/webhook/database connectors are metadata-only without a runtime client."
            if has_non_exec
            else ""
        )
        return StaffRuntimeHealthSummary(
            status="unverified",
            detail=(
                f"{len(connectors)} connector binding(s) configured but none have "
                f"passed a backend verification check.{suffix}"
            ),
            source="unverified_configuration",
            checked_at=None,
        )
    latest = max(checked, key=lambda item: item.last_health_check_at)  # type: ignore[arg-type,return-value]
    if any(c.verification_status in {"failed", "unavailable"} for c in connectors if c.is_enabled):
        return StaffRuntimeHealthSummary(
            status="degraded",
            detail=(
                "One or more enabled connectors reported verification failure or unavailability."
            ),
            source="persisted_health_check",
            checked_at=latest.last_health_check_at,
        )
    if all(c.verification_status == "verified" for c in connectors if c.is_enabled):
        return StaffRuntimeHealthSummary(
            status="healthy",
            detail="All enabled connectors have persisted verification checks.",
            source="persisted_health_check",
            checked_at=latest.last_health_check_at,
        )
    return StaffRuntimeHealthSummary(
        status="unverified",
        detail="Some enabled connectors remain unverified.",
        source="unverified_configuration",
        checked_at=latest.last_health_check_at,
    )
