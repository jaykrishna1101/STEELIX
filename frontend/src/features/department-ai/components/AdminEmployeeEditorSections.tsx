import { useMemo, useState } from 'react'
import { Button, ConfirmDialog, StatusBadge } from '../../../components/ui'
import type {
  AdminAiCatalogResponse,
  AgentStatus,
  AgentTemplateSummary,
  ApprovalMode,
  DepartmentAgentRecord,
  DepartmentAgentRevisionRecord,
  DepartmentEmployeeDraftInput,
  DepartmentReferenceOption,
  DraftValidationPreviewResponse,
  EscalationRole,
  JurisdictionReferenceOption,
  ModelProviderId,
  ScopeMode,
} from '../types'
import { AdminKnowledgePanel } from './AdminKnowledgePanel'
import { ConnectorBindingsPanel } from './ConnectorBindingsPanel'
import { DepartmentMailboxAdminPanel } from './DepartmentMailboxAdminPanel'
import { DepartmentProvisioningAndSplitPanel } from './DepartmentProvisioningAndSplitPanel'
import { OperationsControlPanel } from './OperationsControlPanel'
import { PromptPreview } from './PromptPreview'
import { ToolSelectionCard } from './ToolSelectionCard'
import { RevisionHistoryPanel } from './ValidationBanner'
import type { DepartmentAiSectionId } from './sections'

interface AdminEmployeeEditorSectionsProps {
  activeSection: DepartmentAiSectionId
  draft: DepartmentEmployeeDraftInput
  setDraft: (next: DepartmentEmployeeDraftInput) => void
  catalog: AdminAiCatalogResponse
  templates: AgentTemplateSummary[]
  selectedDept: DepartmentReferenceOption
  selectedPersistedEmployee: DepartmentAgentRecord | null
  selectedProviderMeta: AdminAiCatalogResponse['providers'][number] | undefined
  departmentJurisdictions: JurisdictionReferenceOption[]
  preview: DraftValidationPreviewResponse | null
  isValidating: boolean
  isPublishing: boolean
  publishNote: string
  setPublishNote: (note: string) => void
  revisions: DepartmentAgentRevisionRecord[]
  rollingBackId: string | null
  showTemplateCreator: boolean
  setShowTemplateCreator: (updater: (prev: boolean) => boolean) => void
  templateKeyInput: string
  setTemplateKeyInput: (value: string) => void
  templateNameInput: string
  setTemplateNameInput: (value: string) => void
  templateDescInput: string
  setTemplateDescInput: (value: string) => void
  onApplyTemplate: (templateId: string) => void
  onSaveNewTemplateVersion: () => Promise<void>
  onSaveCurrentAsTemplate: () => Promise<void>
  onPublish: () => Promise<void>
  onRollbackRevision: (revisionId: string) => Promise<void>
  onCatalogChanged: () => Promise<void>
  mailboxRefreshKey?: number
  onBeforeGmailOAuthRedirect?: () => void
}

interface DiffField {
  label: string
  before: string
  after: string
}

function computeDraftDiffs(
  draft: DepartmentEmployeeDraftInput,
  activeRevision: DepartmentAgentRevisionRecord | null | undefined,
  persistedEmployee: DepartmentAgentRecord | null,
): DiffField[] {
  const snap = (activeRevision?.config_snapshot ?? {}) as Record<string, unknown>
  const baseName = String(
    snap.employee_name ?? persistedEmployee?.employee_name ?? '(not yet published)',
  )
  const baseProvider = String(
    snap.model_provider ?? persistedEmployee?.model_provider ?? '(not set)',
  )
  const baseModel = String(snap.model_name ?? persistedEmployee?.model_name ?? '(not set)')
  const baseScope = String(snap.scope_mode ?? persistedEmployee?.scope_mode ?? 'department_all')
  const baseCaps = Array.isArray(snap.enabled_capabilities)
    ? (snap.enabled_capabilities as string[]).join(', ') || 'none'
    : persistedEmployee?.enabled_capabilities.join(', ') || 'none'
  const baseTools = Array.isArray(snap.tool_grants)
    ? `${(snap.tool_grants as unknown[]).length} grant(s)`
    : `${persistedEmployee?.tool_grants.length ?? 0} grant(s)`

  const diffs: DiffField[] = []
  const pushIfChanged = (label: string, before: string, after: string) => {
    if (before !== after) diffs.push({ label, before, after })
  }

  pushIfChanged('Employee name', baseName, draft.employee_name || '(empty)')
  pushIfChanged(
    'Model & provider',
    `${baseProvider} / ${baseModel}`,
    `${draft.model_provider} / ${draft.model_name}`,
  )
  pushIfChanged('Jurisdiction scope mode', baseScope, draft.scope_mode)
  pushIfChanged(
    'Enabled capabilities',
    baseCaps,
    draft.enabled_capabilities.join(', ') || 'none',
  )
  pushIfChanged('Explicit tool grants', baseTools, `${draft.tool_grants.length} grant(s)`)
  const baseInst = String(snap.instructions ?? persistedEmployee?.instructions ?? '')
  if (baseInst !== draft.instructions) {
    diffs.push({
      label: 'System instructions',
      before: baseInst || '(empty)',
      after: draft.instructions || '(empty)',
    })
  }
  const basePolicy = (snap.escalation_policy ?? persistedEmployee?.escalation_policy ?? {}) as {
    escalation_role?: string
    approval_mode?: string
  }
  const baseEscalation = String(basePolicy.escalation_role ?? 'supervisor')
  pushIfChanged('Escalation role', baseEscalation, draft.escalation_policy.escalation_role)
  const baseApproval = String(basePolicy.approval_mode ?? 'strict_human_approval')
  pushIfChanged('Approval mode', baseApproval, draft.escalation_policy.approval_mode)
  const baseLimits = (snap.operational_limits ?? persistedEmployee?.operational_limits ?? {}) as {
    max_daily_runs?: number
  }
  const baseMaxRuns = String(baseLimits.max_daily_runs ?? 100)
  pushIfChanged('Max daily runs', baseMaxRuns, String(draft.operational_limits.max_daily_runs))
  return diffs
}

export function AdminEmployeeEditorSections({
  activeSection,
  draft,
  setDraft,
  catalog,
  templates,
  selectedDept,
  selectedPersistedEmployee,
  selectedProviderMeta,
  departmentJurisdictions,
  preview,
  isValidating,
  isPublishing,
  publishNote,
  setPublishNote,
  revisions,
  rollingBackId,
  showTemplateCreator,
  setShowTemplateCreator,
  templateKeyInput,
  setTemplateKeyInput,
  templateNameInput,
  setTemplateNameInput,
  templateDescInput,
  setTemplateDescInput,
  onApplyTemplate,
  onSaveNewTemplateVersion,
  onSaveCurrentAsTemplate,
  onPublish,
  onRollbackRevision,
  onCatalogChanged,
  mailboxRefreshKey = 0,
}: AdminEmployeeEditorSectionsProps) {
  const [showInlineInstructionsPreview, setShowInlineInstructionsPreview] = useState(false)
  const [pendingRollbackRev, setPendingRollbackRev] = useState<DepartmentAgentRevisionRecord | null>(
    null,
  )

  const diffs = useMemo(
    () =>
      computeDraftDiffs(
        draft,
        selectedPersistedEmployee?.active_published_revision ?? null,
        selectedPersistedEmployee,
      ),
    [draft, selectedPersistedEmployee],
  )

  const showCapabilities = activeSection === 'capabilities' || activeSection === 'tools'
  const showScope = activeSection === 'scope' || activeSection === 'safety'
  const showLimits = activeSection === 'limits' || activeSection === 'model'
  const showVersions =
    activeSection === 'versions' || activeSection === 'preview' || activeSection === 'revisions'

  return (
    <>
      {activeSection === 'identity' ? (
        <section className="space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4">
          <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
            Identity &amp; Reusable Template
          </h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="employee-name" className="block text-xs font-medium text-[var(--ls-ink)]">
                Employee Name
              </label>
              <input
                id="employee-name"
                type="text"
                value={draft.employee_name}
                onChange={(e) => setDraft({ ...draft, employee_name: e.target.value })}
                className="mt-1 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3 py-2 text-xs text-[var(--ls-ink)]"
              />
            </div>
            <div>
              <label htmlFor="employee-status" className="block text-xs font-medium text-[var(--ls-ink)]">
                Employee Status
              </label>
              <select
                id="employee-status"
                value={draft.status}
                onChange={(e) => setDraft({ ...draft, status: e.target.value as AgentStatus })}
                className="mt-1 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3 py-2 text-xs text-[var(--ls-ink)]"
              >
                <option value="draft">Draft</option>
                <option value="active">Active</option>
                <option value="paused">Paused</option>
              </select>
            </div>
          </div>

          <div>
            <label htmlFor="employee-purpose" className="block text-xs font-medium text-[var(--ls-ink)]">
              Purpose Statement
            </label>
            <textarea
              id="employee-purpose"
              rows={2}
              value={draft.purpose}
              onChange={(e) => setDraft({ ...draft, purpose: e.target.value })}
              className="mt-1 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3 py-2 text-xs text-[var(--ls-ink)]"
            />
          </div>

          <div className="border-t border-[var(--ls-divider)] pt-3">
            <div className="flex flex-wrap items-end justify-between gap-2">
              <div className="min-w-[240px] flex-1">
                <label htmlFor="template-select" className="block text-xs font-medium text-[var(--ls-ink)]">
                  Apply Reusable Template ({templates.length} available)
                </label>
                <select
                  id="template-select"
                  value={draft.template_id ?? ''}
                  onChange={(e) => onApplyTemplate(e.target.value)}
                  className="mt-1 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3 py-1.5 text-xs text-[var(--ls-ink)]"
                >
                  <option value="">— Select template to load defaults —</option>
                  {templates.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.display_name} ({t.template_key} · v{t.latest_version?.version_number ?? 1})
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {draft.template_id ? (
                  <Button variant="secondary" size="sm" onClick={() => void onSaveNewTemplateVersion()}>
                    New Template Version
                  </Button>
                ) : null}
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setShowTemplateCreator((v) => !v)}
                >
                  {showTemplateCreator ? 'Cancel Template' : 'Save Draft as Template'}
                </Button>
              </div>
            </div>

            {showTemplateCreator ? (
              <div className="mt-3 grid grid-cols-1 gap-2 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-3 sm:grid-cols-3">
                <input
                  type="text"
                  placeholder="template_key (e.g. civic_field_ops)"
                  value={templateKeyInput}
                  onChange={(e) => setTemplateKeyInput(e.target.value)}
                  className="rounded border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-2.5 py-1.5 font-mono text-xs"
                />
                <input
                  type="text"
                  placeholder="Template display name"
                  value={templateNameInput}
                  onChange={(e) => setTemplateNameInput(e.target.value)}
                  className="rounded border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-2.5 py-1.5 text-xs"
                />
                <div className="flex gap-2">
                  <input
                    type="text"
                    placeholder="Short description"
                    value={templateDescInput}
                    onChange={(e) => setTemplateDescInput(e.target.value)}
                    className="min-w-0 flex-1 rounded border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-2.5 py-1.5 text-xs"
                  />
                  <Button variant="primary" size="sm" onClick={() => void onSaveCurrentAsTemplate()}>
                    Create
                  </Button>
                </div>
              </div>
            ) : null}
          </div>
        </section>
      ) : null}

      {activeSection === 'instructions' ? (
        <section className="space-y-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
                Department System Instructions
              </h3>
              <p className="text-xs text-[var(--ls-muted)]">
                Specify department triage conventions, escalation criteria, and domain reminders. Do not paste API keys or secrets.
              </p>
            </div>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setShowInlineInstructionsPreview((v) => !v)}
            >
              {showInlineInstructionsPreview ? 'Hide Compiled Preview' : 'Show Compiled Preview'}
            </Button>
          </div>
          <textarea
            aria-label="Department system instructions"
            rows={10}
            value={draft.instructions}
            onChange={(e) => setDraft({ ...draft, instructions: e.target.value })}
            placeholder="Enter role-specific operational guidance for this department…"
            className="w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3 py-2 font-mono text-xs leading-relaxed text-[var(--ls-ink)]"
          />
          {showInlineInstructionsPreview && (
            <PromptPreview preview={preview} isValidating={isValidating} />
          )}
        </section>
      ) : null}

      {showLimits ? (
        <section className="space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
                Model Selection &amp; Operational Limits
              </h3>
              <p className="text-xs text-[var(--ls-muted)]">
                Listing a provider indicates supported integration schema; live credential readiness is verified separately under Operations.
              </p>
            </div>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor="model-provider" className="block text-xs font-medium text-[var(--ls-ink)]">
                Model Provider
              </label>
              <select
                id="model-provider"
                value={draft.model_provider}
                onChange={(e) => {
                  const nextProvider = e.target.value as ModelProviderId
                  const nextMeta = catalog.providers.find((p) => p.provider_id === nextProvider)
                  setDraft({
                    ...draft,
                    model_provider: nextProvider,
                    model_name: nextMeta?.supported_models[0] ?? draft.model_name,
                  })
                }}
                className="mt-1 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3 py-2 text-xs text-[var(--ls-ink)]"
              >
                {catalog.providers.map((p) => (
                  <option key={p.provider_id} value={p.provider_id}>
                    {p.display_name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="model-name" className="block text-xs font-medium text-[var(--ls-ink)]">
                Model Name
              </label>
              <input
                id="model-name"
                list="provider-model-options"
                type="text"
                value={draft.model_name}
                onChange={(e) => setDraft({ ...draft, model_name: e.target.value })}
                className="mt-1 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3 py-2 font-mono text-xs text-[var(--ls-ink)]"
              />
              <datalist id="provider-model-options">
                {(selectedProviderMeta?.supported_models ?? []).map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
            </div>
            <div>
              <label htmlFor="model-temp" className="block text-xs font-medium text-[var(--ls-ink)]">
                Temperature ({draft.temperature.toFixed(2)})
              </label>
              <input
                id="model-temp"
                type="number"
                min={0}
                max={1}
                step={0.05}
                value={draft.temperature}
                onChange={(e) => setDraft({ ...draft, temperature: Number(e.target.value) || 0 })}
                className="mt-1 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3 py-2 text-xs text-[var(--ls-ink)]"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 border-t border-[var(--ls-divider)] pt-3 sm:grid-cols-5">
            <div>
              <label htmlFor="lim-steps" className="block text-xs text-[var(--ls-muted)]">
                Max Steps / Run
              </label>
              <input
                id="lim-steps"
                type="number"
                min={1}
                max={25}
                value={draft.operational_limits.max_steps_per_run}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    operational_limits: {
                      ...draft.operational_limits,
                      max_steps_per_run: Number(e.target.value) || 1,
                    },
                  })
                }
                className="mt-1 w-full rounded border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-2.5 py-1.5 text-xs"
              />
            </div>
            <div>
              <label htmlFor="lim-tools" className="block text-xs text-[var(--ls-muted)]">
                Max Tool Calls
              </label>
              <input
                id="lim-tools"
                type="number"
                min={1}
                max={50}
                value={draft.operational_limits.max_tool_calls_per_run}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    operational_limits: {
                      ...draft.operational_limits,
                      max_tool_calls_per_run: Number(e.target.value) || 1,
                    },
                  })
                }
                className="mt-1 w-full rounded border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-2.5 py-1.5 text-xs"
              />
            </div>
            <div>
              <label htmlFor="lim-daily" className="block text-xs text-[var(--ls-muted)]">
                Max Daily Runs
              </label>
              <input
                id="lim-daily"
                type="number"
                min={1}
                max={5000}
                value={draft.operational_limits.max_daily_runs}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    operational_limits: {
                      ...draft.operational_limits,
                      max_daily_runs: Number(e.target.value) || 1,
                    },
                  })
                }
                className="mt-1 w-full rounded border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-2.5 py-1.5 text-xs"
              />
            </div>
            <div>
              <label htmlFor="lim-tokens" className="block text-xs text-[var(--ls-muted)]">
                Max Tokens
              </label>
              <input
                id="lim-tokens"
                type="number"
                min={512}
                max={64000}
                step={512}
                value={draft.operational_limits.max_tokens_per_run}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    operational_limits: {
                      ...draft.operational_limits,
                      max_tokens_per_run: Number(e.target.value) || 512,
                    },
                  })
                }
                className="mt-1 w-full rounded border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-2.5 py-1.5 text-xs"
              />
            </div>
            <div>
              <label htmlFor="lim-timeout" className="block text-xs text-[var(--ls-muted)]">
                Timeout (sec)
              </label>
              <input
                id="lim-timeout"
                type="number"
                min={5}
                max={300}
                value={draft.operational_limits.timeout_seconds}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    operational_limits: {
                      ...draft.operational_limits,
                      timeout_seconds: Number(e.target.value) || 5,
                    },
                  })
                }
                className="mt-1 w-full rounded border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-2.5 py-1.5 text-xs"
              />
            </div>
          </div>
        </section>
      ) : null}

      {showScope ? (
        <section className="space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4">
          <div className="space-y-3">
            <h3 className="text-sm font-semibold text-[var(--ls-ink)]">Jurisdiction Scope</h3>
            <div className="flex flex-wrap gap-3 text-xs">
              {(
                [
                  ['department_all', 'All jurisdictions mapped to this department'],
                  ['selected_jurisdictions', 'Restrict to selected department jurisdictions'],
                ] as Array<[ScopeMode, string]>
              ).map(([mode, label]) => (
                <label key={mode} className="flex items-center gap-2">
                  <input
                    type="radio"
                    name="scope-mode"
                    checked={draft.scope_mode === mode}
                    onChange={() =>
                      setDraft({
                        ...draft,
                        scope_mode: mode,
                        jurisdiction_ids: mode === 'department_all' ? [] : draft.jurisdiction_ids,
                      })
                    }
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>

            {draft.scope_mode === 'selected_jurisdictions' ? (
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {departmentJurisdictions.length > 0 ? (
                  departmentJurisdictions.map((jur) => {
                    const checked = draft.jurisdiction_ids.includes(jur.id)
                    return (
                      <label
                        key={jur.id}
                        className="flex items-center gap-2 rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] px-3 py-2 text-xs"
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            const next = e.target.checked
                              ? [...draft.jurisdiction_ids, jur.id]
                              : draft.jurisdiction_ids.filter((id) => id !== jur.id)
                            setDraft({ ...draft, jurisdiction_ids: next })
                          }}
                        />
                        <span>
                          {jur.name}{' '}
                          <span className="font-mono text-[11px] text-[var(--ls-muted)]">
                            ({jur.jurisdiction_code})
                          </span>
                        </span>
                      </label>
                    )
                  })
                ) : (
                  <p className="text-xs text-[var(--ls-state-danger-fg)]">
                    This department has no mapped jurisdictions in the database. Use &ldquo;All jurisdictions mapped to this department&rdquo; or map jurisdictions first.
                  </p>
                )}
              </div>
            ) : (
              <p className="text-xs text-[var(--ls-muted)]">
                Covers all {departmentJurisdictions.length} jurisdiction(s) mapped to{' '}
                {selectedDept.department_name}.
              </p>
            )}
          </div>

          <div className="space-y-3 border-t border-[var(--ls-divider)] pt-4">
            <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
              Approval &amp; Escalation Settings
            </h3>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="esc-mode" className="block text-xs font-medium text-[var(--ls-ink)]">
                  Approval Mode
                </label>
                <select
                  id="esc-mode"
                  value={draft.escalation_policy.approval_mode}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      escalation_policy: {
                        ...draft.escalation_policy,
                        approval_mode: e.target.value as ApprovalMode,
                      },
                    })
                  }
                  className="mt-1 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3 py-2 text-xs"
                >
                  <option value="strict_human_approval">Strict Human Approval</option>
                  <option value="low_risk_auto_propose">Low-Risk Auto Propose</option>
                </select>
              </div>
              <div>
                <label htmlFor="esc-role" className="block text-xs font-medium text-[var(--ls-ink)]">
                  Escalation Target Role
                </label>
                <select
                  id="esc-role"
                  value={draft.escalation_policy.escalation_role}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      escalation_policy: {
                        ...draft.escalation_policy,
                        escalation_role: e.target.value as EscalationRole,
                      },
                    })
                  }
                  className="mt-1 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3 py-2 text-xs"
                >
                  <option value="supervisor">Department Supervisor</option>
                  <option value="admin">Platform Admin</option>
                </select>
              </div>
              <div>
                <label htmlFor="esc-sla" className="block text-xs font-medium text-[var(--ls-ink)]">
                  SLA Escalation Window (min)
                </label>
                <input
                  id="esc-sla"
                  type="number"
                  min={5}
                  max={1440}
                  value={draft.escalation_policy.sla_breach_escalate_minutes}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      escalation_policy: {
                        ...draft.escalation_policy,
                        sla_breach_escalate_minutes: Number(e.target.value) || 60,
                      },
                    })
                  }
                  className="mt-1 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3 py-2 text-xs"
                />
              </div>
            </div>

            <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-3 text-xs text-[var(--ls-ink)]">
              <p className="font-semibold">Immutable Platform Policy Locks (Read-Only)</p>
              <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[var(--ls-muted)]">
                <li>
                  <code className="font-mono text-[var(--ls-ink)]">EMAIL_SEND_DISABLED</code> — AI
                  employees may only read mailboxes or draft recommendations; all outbound sends require human officer approval.
                </li>
                <li>
                  <code className="font-mono text-[var(--ls-ink)]">AUTO_REJECT_FORBIDDEN</code> —
                  Automated rejection of citizen grievances is prohibited.
                </li>
                <li>
                  <code className="font-mono text-[var(--ls-ink)]">SENSITIVE_AUTO_CLOSE_FORBIDDEN</code>{' '}
                  — Sensitive grievances cannot be closed or resolved without human supervisor review.
                </li>
              </ul>
            </div>
          </div>
        </section>
      ) : null}

      {showCapabilities ? (
        <section className="space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4">
          <div>
            <h3 className="text-sm font-semibold text-[var(--ls-ink)]">Enabled Capabilities</h3>
            <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
              {catalog.capabilities.map((cap) => {
                const checked = draft.enabled_capabilities.includes(cap.capability_id)
                return (
                  <label
                    key={cap.capability_id}
                    className="flex items-start gap-2 rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-2.5 text-xs"
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={(e) => {
                        const next = e.target.checked
                          ? [...draft.enabled_capabilities, cap.capability_id]
                          : draft.enabled_capabilities.filter((id) => id !== cap.capability_id)
                        setDraft({ ...draft, enabled_capabilities: next })
                      }}
                    />
                    <div>
                      <div className="font-medium text-[var(--ls-ink)]">{cap.label}</div>
                      <div className="text-[11px] text-[var(--ls-muted)]">{cap.description}</div>
                    </div>
                  </label>
                )
              })}
            </div>
          </div>

          <div className="border-t border-[var(--ls-divider)] pt-3">
            <h3 className="mb-2 text-sm font-semibold text-[var(--ls-ink)]">
              Department Tool Grants
            </h3>
            <ToolSelectionCard
              tools={catalog.tools}
              grants={draft.tool_grants}
              approvalTools={draft.escalation_policy.require_human_approval_for}
              onChange={(nextGrants) => setDraft({ ...draft, tool_grants: nextGrants })}
            />
          </div>
        </section>
      ) : null}

      {activeSection === 'connectors' ? (
        <section className="space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4">
          <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
            Integrations, Mailbox &amp; External Connector Metadata
          </h3>
          <DepartmentMailboxAdminPanel
            departmentId={draft.department_id}
            departmentAgentId={selectedPersistedEmployee?.id}
            refreshKey={mailboxRefreshKey}
          />
          <div className="border-t border-[var(--ls-divider)] pt-3">
            <ConnectorBindingsPanel
              bindings={draft.connector_bindings}
              persistedBindings={selectedPersistedEmployee?.connector_bindings}
              onChange={(nextBindings) => setDraft({ ...draft, connector_bindings: nextBindings })}
            />
          </div>
        </section>
      ) : null}

      {activeSection === 'knowledge' ? (
        <AdminKnowledgePanel departmentId={draft.department_id} jurisdictions={departmentJurisdictions} />
      ) : null}

      {showVersions ? (
        <div className="space-y-4">
          {/* Before / After Diff Summary against Active Published Revision */}
          <section className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
                Before / After Draft Changes
              </h3>
              <StatusBadge
                label={diffs.length === 0 ? 'Matches published/saved baseline' : `${diffs.length} changed field(s)`}
                tone={diffs.length === 0 ? 'neutral' : 'warning'}
              />
            </div>
            {diffs.length > 0 ? (
              <div className="mt-2.5 divide-y divide-[var(--ls-divider)] rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] text-xs">
                {diffs.map((d) => (
                  <div key={d.label} className="grid grid-cols-1 gap-2 px-3 py-2.5 sm:grid-cols-12">
                    <span className="font-medium text-[var(--ls-ink)] sm:col-span-3">{d.label}</span>
                    <pre className="m-0 whitespace-pre-wrap break-words font-sans text-[var(--ls-muted)] line-through sm:col-span-4">
                      {d.before}
                    </pre>
                    <pre className="m-0 whitespace-pre-wrap break-words font-sans font-medium text-[var(--ls-brand-800)] sm:col-span-5">
                      {d.after}
                    </pre>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-2 text-xs text-[var(--ls-muted)]">
                Current draft matches the active baseline configuration.
              </p>
            )}
          </section>

          <PromptPreview preview={preview} isValidating={isValidating} />

          <section className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4">
            <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
              Publish Immutable Revision
            </h3>
            <p className="mt-1 text-xs text-[var(--ls-muted)]">
              Publishing saves the validated draft and creates a permanent immutable snapshot that future department AI runs will pin to.
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <input
                type="text"
                aria-label="Publish change note"
                value={publishNote}
                onChange={(e) => setPublishNote(e.target.value)}
                placeholder="Optional release note (e.g. Enabled jurisdiction scope)"
                className="min-w-[260px] flex-1 rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3 py-2 text-xs"
              />
              <Button
                variant="primary"
                size="sm"
                onClick={() => void onPublish()}
                disabled={isPublishing}
              >
                {isPublishing ? 'Publishing…' : 'Publish Revision'}
              </Button>
            </div>
          </section>

          <section className="space-y-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4">
            <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
              Published Revision History
            </h3>
            <RevisionHistoryPanel
              revisions={revisions}
              activeRevisionId={selectedPersistedEmployee?.active_published_revision_id ?? null}
              onRollback={(revId) => {
                const found = revisions.find((r) => r.id === revId) ?? null
                setPendingRollbackRev(found)
              }}
              rollingBackId={rollingBackId}
            />
          </section>
        </div>
      ) : null}

      {activeSection === 'operations' ? (
        <OperationsControlPanel scope="platform_admin" onChanged={onCatalogChanged} />
      ) : null}

      {activeSection === 'departments' ? (
        <DepartmentProvisioningAndSplitPanel
          departments={catalog.departments}
          jurisdictions={catalog.jurisdictions}
          categories={catalog.category_policies}
          templates={templates}
          onCatalogChanged={onCatalogChanged}
          mode="split"
          lockedSourceDepartmentId={selectedDept.id}
        />
      ) : null}

      <ConfirmDialog
        open={Boolean(pendingRollbackRev)}
        onClose={() => setPendingRollbackRev(null)}
        onConfirm={() => {
          if (!pendingRollbackRev) return
          const id = pendingRollbackRev.id
          setPendingRollbackRev(null)
          void onRollbackRevision(id)
        }}
        title="Confirm Revision Rollback"
        description={
          pendingRollbackRev
            ? `Roll back active published configuration of ${selectedDept.department_name} to immutable revision v${pendingRollbackRev.revision_number}? Historical runs remain pinned to their recorded revisions.`
            : ''
        }
        confirmLabel="Confirm Rollback"
        confirmVariant="danger"
      />
    </>
  )
}
