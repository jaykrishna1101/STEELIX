import React, { useState } from 'react'
import { Button, ConfirmDialog, InlineNotice, Select, StatusBadge } from '../../components/ui'
import { useLocale } from '../../i18n/localeContextState'
import type {
  DataCategory,
  RetentionExecutionResponse,
  RetentionPoliciesListResponse,
  RetentionSimulationResponse,
  StagedCleanupExecutionResponse,
} from './types'

interface RetentionPolicyDashboardProps {
  initialData: RetentionPoliciesListResponse | null
  onClose?: () => void
  onChanged?: () => void | Promise<void>
}

export const RetentionPolicyDashboard: React.FC<RetentionPolicyDashboardProps> = ({
  initialData,
  onClose,
  onChanged,
}) => {
  const { t } = useLocale()
  const [selectedCategory, setSelectedCategory] = useState<DataCategory>('EVIDENCE_ATTACHMENTS')
  const [simulationResult, setSimulationResult] = useState<RetentionSimulationResponse | null>(null)
  const [executionResult, setExecutionResult] = useState<RetentionExecutionResponse | null>(null)
  const [stagedCleanupResult, setStagedCleanupResult] =
    useState<StagedCleanupExecutionResponse | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [confirmExecuteOpen, setConfirmExecuteOpen] = useState(false)
  const [confirmCleanupOpen, setConfirmCleanupOpen] = useState(false)

  const handleSimulate = async () => {
    setIsLoading(true)
    setExecutionResult(null)
    setActionError(null)
    try {
      const { simulateRetentionRun } = await import('./api')
      const res = await simulateRetentionRun({ data_category: selectedCategory })
      setSimulationResult(res)
    } catch (err) {
      setSimulationResult(null)
      setActionError(
        err instanceof Error ? err.message : 'Unable to run retention simulation against backend.',
      )
    } finally {
      setIsLoading(false)
    }
  }

  const handleExecute = async () => {
    setConfirmExecuteOpen(false)
    setIsLoading(true)
    setActionError(null)
    try {
      const { executeRetentionRun } = await import('./api')
      const res = await executeRetentionRun({ data_category: selectedCategory })
      setExecutionResult(res)
      if (onChanged) await onChanged()
    } catch (err) {
      setExecutionResult(null)
      setActionError(
        err instanceof Error
          ? err.message
          : 'Retention execution failed or is unsupported for this category.',
      )
    } finally {
      setIsLoading(false)
    }
  }

  const handleRunStagedCleanup = async () => {
    setConfirmCleanupOpen(false)
    setIsLoading(true)
    setActionError(null)
    try {
      const { triggerStagedEvidenceCleanup } = await import('./api')
      const res = await triggerStagedEvidenceCleanup()
      setStagedCleanupResult(res)
      if (onChanged) await onChanged()
    } catch (err) {
      setStagedCleanupResult(null)
      setActionError(err instanceof Error ? err.message : 'Staged cleanup sweep failed.')
    } finally {
      setIsLoading(false)
    }
  }

  if (!initialData) {
    return (
      <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4 text-sm text-[var(--ls-muted)]">
        {t('retention.noData')}
      </div>
    )
  }

  const isSimulatedForCurrentCategory =
    simulationResult !== null && simulationResult.data_category === selectedCategory

  return (
    <div
      data-testid="retention-policy-dashboard"
      className="w-full space-y-5 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ls-divider)] pb-3">
        <div>
          <h2 className="text-base font-semibold text-[var(--ls-ink)]">
            {t('retention.dashboardTitle')}
          </h2>
          <p className="text-xs text-[var(--ls-muted)]">{t('retention.dashboardSubtitle')}</p>
        </div>
        {onClose && (
          <Button variant="ghost" size="sm" onClick={onClose}>
            {t('common.close')}
          </Button>
        )}
      </div>

      <InlineNotice
        tone="info"
        description="Automated execution currently supports EVIDENCE_ATTACHMENTS only and performs database soft-deletion (deleted_at) while enforcing active legal holds. It does not permanently purge Supabase Storage binaries or alter finalized resolution and dispute evidence."
      />

      {actionError && <InlineNotice tone="danger" description={actionError} />}

      {/* Quiet hairline summary strip */}
      <div className="grid grid-cols-2 divide-x divide-[var(--ls-divider)] rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] sm:grid-cols-4">
        <div className="px-4 py-3">
          <div className="text-[11px] font-medium text-[var(--ls-muted)]">
            {t('retention.activePoliciesTitle')}
          </div>
          <div className="mt-0.5 text-lg font-semibold ls-tabular text-[var(--ls-ink)]">
            {initialData.policies.length}
          </div>
        </div>
        <div className="px-4 py-3">
          <div className="text-[11px] font-medium text-[var(--ls-muted)]">
            {t('retention.activeHoldsTitle')}
          </div>
          <div className="mt-0.5 text-lg font-semibold ls-tabular text-[var(--ls-ink)]">
            {initialData.active_holds_count}
          </div>
        </div>
        <div className="px-4 py-3">
          <div className="text-[11px] font-medium text-[var(--ls-muted)]">
            {t('retention.dpdpComplianceTitle')}
          </div>
          <div className="mt-1 text-xs font-semibold text-[var(--ls-ink)]">Section 8(7)</div>
        </div>
        <div className="px-4 py-3">
          <div className="text-[11px] font-medium text-[var(--ls-muted)]">
            {t('retention.auditPreserveTitle')}
          </div>
          <div className="mt-1 text-xs font-semibold text-[var(--ls-ink)]">10 Years</div>
        </div>
      </div>

      {/* Statutory Schedules Table */}
      <div className="space-y-2">
        <h3 className="text-xs font-semibold text-[var(--ls-ink)]">
          {t('retention.schedulesTitle')}
        </h3>
        <div className="overflow-x-auto rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)]">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] font-medium text-[var(--ls-muted)]">
              <tr>
                <th className="p-2.5">Category</th>
                <th className="p-2.5">Retention</th>
                <th className="p-2.5">Action on Expiry</th>
                <th className="p-2.5">Legal Basis</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--ls-divider)]">
              {initialData.policies.map((p) => (
                <tr key={p.data_category} className="hover:bg-[var(--ls-hover)]">
                  <td className="p-2.5 font-mono text-[11px] font-semibold text-[var(--ls-ink)]">
                    {p.data_category}
                  </td>
                  <td className="p-2.5 ls-tabular text-[var(--ls-ink-secondary)]">
                    {p.retention_years_approx} yrs ({p.retention_days} d)
                  </td>
                  <td className="p-2.5">
                    <StatusBadge label={p.action_on_expiry} tone="neutral" />
                  </td>
                  <td className="p-2.5 text-[11px] text-[var(--ls-muted)]">{p.legal_basis}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Simulation / Execution Action Panel */}
      <div className="space-y-3 border-t border-[var(--ls-divider)] pt-4">
        <h3 className="text-xs font-semibold text-[var(--ls-ink)]">
          {t('retention.runSimulationTitle')}
        </h3>
        <div className="flex flex-wrap items-center gap-3">
          <Select
            aria-label="Retention category"
            value={selectedCategory}
            onChange={(e) => {
              setSelectedCategory(e.target.value as DataCategory)
              setSimulationResult(null)
              setExecutionResult(null)
            }}
            className="w-auto min-w-[240px] font-mono text-xs"
          >
            <option value="EVIDENCE_ATTACHMENTS">EVIDENCE_ATTACHMENTS</option>
            <option value="GRIEVANCE_CASE_DATA" disabled>
              GRIEVANCE_CASE_DATA (Manual review only)
            </option>
            <option value="CITIZEN_PII_PRIVATE_DETAILS" disabled>
              CITIZEN_PII_PRIVATE_DETAILS (Manual review only)
            </option>
          </Select>

          <Button
            variant="secondary"
            size="sm"
            disabled={isLoading}
            onClick={() => void handleSimulate()}
          >
            {t('retention.simulateButton')}
          </Button>

          <Button
            variant="danger"
            size="sm"
            disabled={isLoading}
            onClick={() => {
              if (!isSimulatedForCurrentCategory) {
                setActionError(
                  'Run dry-run simulation first to inspect live hold protections before executing soft-deletion.',
                )
                return
              }
              setConfirmExecuteOpen(true)
            }}
          >
            {t('retention.executeButton')}
          </Button>

          <Button
            variant="secondary"
            size="sm"
            disabled={isLoading}
            onClick={() => setConfirmCleanupOpen(true)}
          >
            Run Staged Upload Cleanup
          </Button>
        </div>

        {/* Dry-run simulation preview */}
        {simulationResult && (
          <div className="space-y-2 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-[var(--ls-ink)]">
                Simulation Preview: {simulationResult.data_category}
              </span>
              <span className="text-[11px] text-[var(--ls-muted)]">
                {new Date(simulationResult.simulation_timestamp).toLocaleString()}
              </span>
            </div>
            <div className="grid grid-cols-3 gap-2 pt-1 text-center">
              <div className="rounded border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-2">
                <div className="text-[11px] text-[var(--ls-muted)]">Total Evaluated</div>
                <div className="text-sm font-semibold ls-tabular text-[var(--ls-ink)]">
                  {simulationResult.items_evaluated}
                </div>
              </div>
              <div className="rounded border border-[var(--ls-state-warning-border)] bg-[var(--ls-state-warning-bg)] p-2">
                <div className="text-[11px] text-[var(--ls-state-warning-fg)]">
                  Eligible for DB Soft-Delete
                </div>
                <div className="text-sm font-semibold ls-tabular text-[var(--ls-state-warning-fg)]">
                  {simulationResult.items_eligible_for_archival}
                </div>
              </div>
              <div className="rounded border border-[var(--ls-state-info-border)] bg-[var(--ls-state-info-bg)] p-2">
                <div className="text-[11px] text-[var(--ls-state-info-fg)]">
                  Protected by Legal Hold
                </div>
                <div className="text-sm font-semibold ls-tabular text-[var(--ls-state-info-fg)]">
                  {simulationResult.items_protected_by_hold}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Execution outcome */}
        {executionResult && (
          <InlineNotice
            tone="success"
            title="Soft-Delete Run Completed"
            description={`${executionResult.items_archived} expired attachment row(s) soft-deleted (${executionResult.items_held} protected by live legal holds · storage mode: ${executionResult.audit_storage_mode}). Storage binaries remain untouched.`}
          />
        )}

        {stagedCleanupResult && (
          <InlineNotice
            tone="info"
            title="Expired Staged Lifecycle Upload Sweep"
            description={`Cleaned ${stagedCleanupResult.cleaned_count} abandoned staged item(s), skipped ${stagedCleanupResult.skipped_hold_count} under legal hold (${stagedCleanupResult.storage_errors} storage error(s)). Finalized evidence untouched.`}
          />
        )}
      </div>

      <ConfirmDialog
        open={confirmExecuteOpen}
        onClose={() => setConfirmExecuteOpen(false)}
        onConfirm={() => void handleExecute()}
        title="Confirm Attachment Soft-Delete Retention"
        description={`Soft-delete eligible expired complaint attachment database rows (${simulationResult?.items_eligible_for_archival ?? 0} estimated in preview)? Server re-checks active legal holds before writing. Finalized resolution evidence and storage binaries are not purged.`}
        confirmLabel="Confirm Soft-Delete"
        confirmVariant="danger"
        loading={isLoading}
      />

      <ConfirmDialog
        open={confirmCleanupOpen}
        onClose={() => setConfirmCleanupOpen(false)}
        onConfirm={() => void handleRunStagedCleanup()}
        title="Run Expired Staged Evidence Cleanup"
        description="Clean only expired ABANDONED/STAGED lifecycle evidence uploads while skipping any item under active legal hold and preserving all finalized resolution/dispute evidence?"
        confirmLabel="Run Sweep"
        confirmVariant="primary"
        loading={isLoading}
      />
    </div>
  )
}
