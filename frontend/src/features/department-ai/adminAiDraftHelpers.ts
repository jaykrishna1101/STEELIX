import type {
  AdminAiCatalogResponse,
  AgentTemplateSummary,
  DepartmentAgentRecord,
  DepartmentEmployeeDraftInput,
  DepartmentReferenceOption,
} from './types'

export const PENDING_GMAIL_OAUTH_STORAGE_KEY = 'loksuno_gmail_oauth_pending_v1'

export function getDefaultGmailOAuthRedirectUri(): string {
  if (typeof window === 'undefined') return ''
  return `${window.location.origin}/admin/ai-employees/gmail/callback`
}

export function buildEmptyDraftForDepartment(
  dept: DepartmentReferenceOption,
  catalog: AdminAiCatalogResponse,
): DepartmentEmployeeDraftInput {
  const defaultProvider = catalog.providers[0]?.provider_id ?? 'google_gemini'
  const defaultModel = catalog.providers[0]?.supported_models[0] ?? 'gemini-2.5-flash'
  return {
    department_id: dept.id,
    template_id: null,
    template_version_id: null,
    employee_name: `${dept.department_name} AI Coordinator`,
    purpose: `Assist authorized ${dept.department_name} officers with scoped triage, policy lookup, and draft preparation.`,
    instructions: '',
    model_provider: defaultProvider,
    model_name: defaultModel,
    temperature: 0.2,
    scope_mode: 'department_all',
    jurisdiction_ids: [],
    enabled_capabilities: ['grievance_triage', 'policy_lookup'],
    tool_grants: [
      {
        tool_name: 'case.get',
        permission_mode: 'allow',
        scope_patterns: [],
        constraints: {},
      },
      {
        tool_name: 'copilot_retrieve_sop',
        permission_mode: 'allow',
        scope_patterns: [],
        constraints: {},
      },
    ],
    connector_bindings: [],
    operational_limits: {
      max_steps_per_run: 8,
      max_tool_calls_per_run: 12,
      max_daily_runs: 200,
      max_tokens_per_run: 8192,
      timeout_seconds: 45,
    },
    escalation_policy: {
      approval_mode: 'strict_human_approval',
      require_human_approval_for: ['status.propose', 'assignment.propose', 'copilot_draft_reply'],
      escalation_role: 'supervisor',
      sla_breach_escalate_minutes: 120,
      allow_auto_close_sensitive: false,
      allow_auto_reject: false,
      bypass_human_review_on_sensitive: false,
    },
    status: 'draft',
  }
}

export function recordToDraft(record: DepartmentAgentRecord): DepartmentEmployeeDraftInput {
  return {
    department_id: record.department_id,
    template_id: record.template_id,
    template_version_id: record.template_version_id,
    employee_name: record.employee_name,
    purpose: record.purpose,
    instructions: record.instructions,
    model_provider: record.model_provider,
    model_name: record.model_name,
    temperature: record.temperature,
    scope_mode: record.scope_mode,
    jurisdiction_ids: [...record.jurisdiction_ids],
    enabled_capabilities: [...record.enabled_capabilities],
    tool_grants: record.tool_grants.map((g) => ({
      tool_name: g.tool_name,
      permission_mode: g.permission_mode,
      scope_patterns: [...g.scope_patterns],
      constraints: { ...g.constraints },
    })),
    connector_bindings: record.connector_bindings.map((c) => ({
      connector_key: c.connector_key,
      connector_type: c.connector_type,
      display_name: c.display_name,
      endpoint_ref: c.endpoint_ref,
      secret_ref: c.secret_ref,
      scopes: [...c.scopes],
      is_enabled: c.is_enabled,
    })),
    operational_limits: { ...record.operational_limits },
    escalation_policy: {
      ...record.escalation_policy,
      require_human_approval_for: [...record.escalation_policy.require_human_approval_for],
    },
    status: record.status,
  }
}

export function applyTemplateToDraft(
  draft: DepartmentEmployeeDraftInput,
  tmpl: AgentTemplateSummary,
): DepartmentEmployeeDraftInput {
  const ver = tmpl.latest_version
  if (!ver) return draft
  return {
    ...draft,
    template_id: tmpl.id,
    template_version_id: ver.id,
    purpose: ver.default_purpose,
    instructions: ver.default_instructions,
    model_provider: ver.default_provider,
    model_name: ver.default_model,
    enabled_capabilities: [...ver.default_capabilities],
    tool_grants: ver.default_tool_grants.map((g) => ({
      tool_name: g.tool_name,
      permission_mode: g.permission_mode,
      scope_patterns: [...g.scope_patterns],
      constraints: { ...g.constraints },
    })),
    operational_limits: { ...ver.default_operational_limits },
    escalation_policy: {
      ...ver.default_escalation_policy,
      require_human_approval_for: [...ver.default_escalation_policy.require_human_approval_for],
    },
  }
}
