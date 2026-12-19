import React, { useCallback, useEffect, useState } from 'react'
import { ConfirmDialog } from '../../../components/ui'
import {
  cancelAiRun,
  deadLetterWorkflowJob,
  fetchAdminOperations,
  fetchOfficerOperations,
  retryWorkflowJob,
} from '../api'
import type { OperationsDashboardResponse } from '../types'

interface OperationsControlPanelProps {
  scope: 'platform_admin' | 'department_staff'
  departmentId?: string
  onOpenGrievance?: (trackingRefOrId: string) => void
  onChanged?: () => void | Promise<void>
}

export const OperationsControlPanel: React.FC<OperationsControlPanelProps> = ({
  scope,
  departmentId,
  onOpenGrievance,
  onChanged,
}) => {
  const [data, setData] = useState<OperationsDashboardResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [banner, setBanner] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [reasonInput, setReasonInput] = useState('Operator intervention')
  const [pendingAction, setPendingAction] = useState<{
    kind: 'retry_dlq' | 'retry' | 'dead_letter' | 'cancel_run'
    targetId: string
    label: string
  } | null>(null)

  const loadDashboard = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const fetcher = scope === 'platform_admin' ? fetchAdminOperations : fetchOfficerOperations
      if (typeof fetcher !== 'function') {
        setData(null)
        return
      }
      const res = await fetcher(departmentId)
      setData(res ?? null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load persisted operations telemetry.')
    } finally {
      setLoading(false)
    }
  }, [scope, departmentId])

  useEffect(() => {
    let active = true
    const fetcher = scope === 'platform_admin' ? fetchAdminOperations : fetchOfficerOperations
    if (typeof fetcher !== 'function') {
      return () => {
        active = false
      }
    }
    Promise.resolve(fetcher(departmentId))
      .then((res) => {
        if (!active) return
        setData(res ?? null)
        setError(null)
        setLoading(false)
      })
      .catch((err) => {
        if (!active) return
        setError(
          err instanceof Error ? err.message : 'Unable to load persisted operations telemetry.',
        )
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [scope, departmentId])

  const handleRetryJob = async (jobId: string, force: boolean) => {
    setBusyId(jobId)
    setError(null)
    setBanner(null)
    try {
      await retryWorkflowJob(jobId, {
        force,
        reason: reasonInput.trim() || 'Manual operator retry',
      })
      setBanner(force ? `Re-queued dead-letter job ${jobId.slice(0, 8)}.` : `Re-queued job ${jobId.slice(0, 8)}.`)
      await loadDashboard()
      if (onChanged) await onChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to retry workflow job.')
    } finally {
      setBusyId(null)
    }
  }

  const handleDeadLetterJob = async (jobId: string) => {
    setBusyId(jobId)
    setError(null)
    setBanner(null)
    try {
      await deadLetterWorkflowJob(jobId, reasonInput.trim() || 'Moved to dead-letter by operator')
      setBanner(`Moved job ${jobId.slice(0, 8)} to DEAD_LETTER.`)
      await loadDashboard()
      if (onChanged) await onChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to move job to dead-letter.')
    } finally {
      setBusyId(null)
    }
  }

  const handleCancelRun = async (runId: string) => {
    setBusyId(runId)
    setError(null)
    setBanner(null)
    try {
      await cancelAiRun(runId, reasonInput.trim() || 'Cancelled by operator')
      setBanner(`Cancelled run ${runId.slice(0, 8)} and recorded persisted audit entry.`)
      await loadDashboard()
      if (onChanged) await onChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to cancel active run.')
    } finally {
      setBusyId(null)
    }
  }

  const handleConfirmPendingAction = async () => {
    if (!pendingAction) return
    const action = pendingAction
    setPendingAction(null)
    if (action.kind === 'retry_dlq') {
      await handleRetryJob(action.targetId, true)
    } else if (action.kind === 'retry') {
      await handleRetryJob(action.targetId, false)
    } else if (action.kind === 'dead_letter') {
      await handleDeadLetterJob(action.targetId)
    } else if (action.kind === 'cancel_run') {
      await handleCancelRun(action.targetId)
    }
  }

  return (
    <section className="space-y-4 rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--ls-border)] pb-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-600">
            Persisted Runtime &amp; Queue Telemetry
          </p>
          <h3 className="text-base font-semibold text-[#14213d]">
            Operations Health, Budgets &amp; Dead-Letter Recovery
          </h3>
          <p className="mt-0.5 text-xs text-slate-600">
            Every metric below reflects persisted database rows and environment configuration checks. Missing credentials or idle subsystems display honestly as unconfigured or unavailable.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="text"
            aria-label="Operator action reason"
            value={reasonInput}
            onChange={(e) => setReasonInput(e.target.value)}
            placeholder="Audited operator reason"
            className="w-52 rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[#14213d]"
          />
          <button
            type="button"
            onClick={() => void loadDashboard()}
            disabled={loading}
            className="rounded-lg border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-semibold text-[#14213d] hover:bg-slate-50 disabled:opacity-50"
          >
            {loading ? 'Refreshing…' : 'Refresh Health'}
          </button>
        </div>
      </div>

      {error ? (
        <div
          role="alert"
          className="rounded border border-rose-300 bg-rose-50 px-3 py-2 text-xs text-rose-900"
        >
          {error}
        </div>
      ) : null}

      {banner ? (
        <div className="rounded border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
          {banner}
        </div>
      ) : null}

      {!data && !loading && !error ? (
        <p className="text-xs text-slate-600">
          Operations telemetry unavailable in the current response context.
        </p>
      ) : null}

      {data ? (
        <div className="space-y-5">
          {/* Health cards */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-lg border border-[var(--ls-border)] bg-slate-50 p-3">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-600">
                Queue &amp; Dead Letters
              </p>
              <p className="mt-1 text-sm font-semibold text-[#14213d] tabular-nums">
                Status: {data.queue_health.status.toUpperCase()}
              </p>
              <p className="mt-1 text-xs text-slate-600 tabular-nums">
                Pending {data.queue_health.pending_jobs} · Leased {data.queue_health.leased_jobs} (Stale{' '}
                {data.queue_health.stale_leased_jobs}) · Failed {data.queue_health.failed_jobs} · Dead Letter{' '}
                {data.queue_health.dead_letter_jobs}
              </p>
            </div>

            <div className="rounded-lg border border-[var(--ls-border)] bg-slate-50 p-3">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-600">
                Knowledge Index Health
              </p>
              <p className="mt-1 text-sm font-semibold text-[#14213d] tabular-nums">
                Status: {data.knowledge_health.status.toUpperCase()}
              </p>
              <p className="mt-1 text-xs text-slate-600 tabular-nums">
                Indexed {data.knowledge_health.indexed_sources}/{data.knowledge_health.total_sources} · Stale{' '}
                {data.knowledge_health.stale_sources} · Failed {data.knowledge_health.failed_sources} · Revoked{' '}
                {data.knowledge_health.revoked_sources}
              </p>
            </div>

            <div className="rounded-lg border border-[var(--ls-border)] bg-slate-50 p-3">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-600">
                Connectors &amp; Mailboxes
              </p>
              <p className="mt-1 text-sm font-semibold text-[#14213d] tabular-nums">
                {data.connector_health.verified_connectors}/{data.connector_health.total_connectors} Verified
              </p>
              <p className="mt-1 text-xs text-slate-600 tabular-nums">
                Failed {data.connector_health.failed_connectors} · Mailboxes {data.connector_health.mailboxes_connected}{' '}
                connected ({data.connector_health.mailboxes_error} error)
              </p>
            </div>

            <div className="rounded-lg border border-[var(--ls-border)] bg-slate-50 p-3">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-600">
                Pending Human Approvals
              </p>
              <p className="mt-1 text-xl font-semibold text-[#14213d] tabular-nums">
                {data.pending_approvals_count}
              </p>
              <p className="mt-1 text-xs text-slate-600">
                Persisted PENDING approval gates
              </p>
            </div>
          </div>

          {/* Providers */}
          <div className="rounded-lg border border-[var(--ls-border)] p-3">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
              Model &amp; Embedding Provider Readiness
            </h4>
            <div className="mt-2 grid grid-cols-1 gap-2 md:grid-cols-3">
              {data.providers.map((p) => (
                <div
                  key={p.provider_id}
                  className="rounded border border-[var(--ls-border)] bg-slate-50 px-3 py-2 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[#14213d]">{p.provider_id}</span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                        p.configured
                          ? 'border border-emerald-300 bg-emerald-50 text-emerald-800'
                          : 'border border-amber-300 bg-amber-50 text-amber-900'
                      }`}
                    >
                      {p.status}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-600">{p.detail}</p>
                  {p.model_name ? (
                    <p className="mt-0.5 font-mono text-[10px] text-slate-500">{p.model_name}</p>
                  ) : null}
                </div>
              ))}
            </div>
          </div>

          {/* Employee Budgets */}
          {data.employees.length > 0 ? (
            <div className="space-y-2">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                Employee Revisions &amp; Daily Execution Budgets
              </h4>
              <div className="overflow-x-auto rounded border border-[var(--ls-border)]">
                <table className="min-w-full divide-y divide-[var(--ls-border)] text-left text-xs">
                  <thead className="bg-slate-50 text-[11px] uppercase text-slate-600">
                    <tr>
                      <th className="px-3 py-2">Department</th>
                      <th className="px-3 py-2">Employee Status</th>
                      <th className="px-3 py-2">Pinned Revision</th>
                      <th className="px-3 py-2">Daily Runs</th>
                      <th className="px-3 py-2">Caps (Steps / Tools / Timeout)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.employees.map((emp) => (
                      <tr key={emp.department_id}>
                        <td className="px-3 py-2 font-medium text-[#14213d]">
                          {emp.department_name}{' '}
                          <span className="font-mono text-[11px] text-slate-500">
                            ({emp.source_department_id})
                          </span>
                          {emp.lifecycle_status !== 'active' ? (
                            <span className="ml-1.5 rounded border border-slate-300 bg-slate-100 px-1.5 py-0.5 text-[10px] uppercase text-slate-700">
                              {emp.lifecycle_status}
                            </span>
                          ) : null}
                        </td>
                        <td className="px-3 py-2">{emp.status}</td>
                        <td className="px-3 py-2 tabular-nums">
                          {emp.active_published_revision_number
                            ? `v${emp.active_published_revision_number}`
                            : 'Unpublished'}
                        </td>
                        <td className="px-3 py-2 tabular-nums">
                          {emp.daily_runs_used}
                          {emp.max_daily_runs ? ` / ${emp.max_daily_runs}` : ''}
                        </td>
                        <td className="px-3 py-2 tabular-nums text-slate-600">
                          {emp.max_steps_per_run ?? '—'} steps · {emp.max_tool_calls_per_run ?? '—'} tools ·{' '}
                          {emp.timeout_seconds ?? '—'}s
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          {/* Failed / Dead-Letter Jobs */}
          <div className="space-y-2">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
              Failed &amp; Dead-Letter Workflow Jobs ({data.failed_or_dead_letter_jobs.length})
            </h4>
            {data.failed_or_dead_letter_jobs.length === 0 ? (
              <p className="text-xs text-slate-600">
                No failed or dead-letter jobs recorded.
              </p>
            ) : (
              <div className="space-y-2">
                {data.failed_or_dead_letter_jobs.map((job) => (
                  <div
                    key={job.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded border border-[var(--ls-border)] bg-slate-50 px-3 py-2 text-xs"
                  >
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono font-semibold text-[#14213d]">{job.job_type}</span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                            job.status === 'DEAD_LETTER'
                              ? 'border border-rose-300 bg-rose-50 text-rose-900'
                              : 'border border-amber-300 bg-amber-50 text-amber-900'
                          }`}
                        >
                          {job.status}
                        </span>
                        <span className="text-slate-600 tabular-nums">
                          Attempts: {job.attempt_count}
                        </span>
                        {job.tracking_ref ? (
                          onOpenGrievance ? (
                            <button
                              type="button"
                              onClick={() => onOpenGrievance(job.tracking_ref!)}
                              className="font-mono text-[11px] text-[#14213d] underline"
                            >
                              {job.tracking_ref}
                            </button>
                          ) : (
                            <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-[#14213d]">
                              {job.tracking_ref}
                            </code>
                          )
                        ) : null}
                      </div>
                      <p className="mt-0.5 text-[11px] text-slate-600">
                        {job.department_name ?? 'Platform'} · Error: {job.last_error_code ?? 'UNKNOWN'}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      {job.status === 'DEAD_LETTER' ? (
                        <button
                          type="button"
                          disabled={busyId === job.id}
                          onClick={() =>
                            setPendingAction({
                              kind: 'retry_dlq',
                              targetId: job.id,
                              label: job.tracking_ref || job.job_type,
                            })
                          }
                          className="rounded border border-[#14213d] bg-[#14213d] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#1e2f56] disabled:opacity-50"
                        >
                          {busyId === job.id ? 'Working…' : 'Force Retry DLQ'}
                        </button>
                      ) : (
                        <>
                          <button
                            type="button"
                            disabled={busyId === job.id}
                            onClick={() =>
                              setPendingAction({
                                kind: 'retry',
                                targetId: job.id,
                                label: job.tracking_ref || job.job_type,
                              })
                            }
                            className="rounded border border-[#14213d] bg-[#14213d] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#1e2f56] disabled:opacity-50"
                          >
                            Retry Job
                          </button>
                          <button
                            type="button"
                            disabled={busyId === job.id}
                            onClick={() =>
                              setPendingAction({
                                kind: 'dead_letter',
                                targetId: job.id,
                                label: job.tracking_ref || job.job_type,
                              })
                            }
                            className="rounded border border-[#8b1e24] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#8b1e24] hover:bg-rose-50 disabled:opacity-50"
                          >
                            Move to DLQ
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Active or Blocked Runs */}
          <div className="space-y-2">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
              Active &amp; Blocked AI Runs ({data.active_or_blocked_runs.length})
            </h4>
            {data.active_or_blocked_runs.length === 0 ? (
              <p className="text-xs text-slate-600">No active, waiting, or blocked runs.</p>
            ) : (
              <div className="space-y-2">
                {data.active_or_blocked_runs.map((run) => (
                  <div
                    key={run.run_id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded border border-[var(--ls-border)] bg-white px-3 py-2 text-xs"
                  >
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-[#14213d]">
                          {run.department_name ?? run.department_id}
                        </span>
                        <span className="rounded border border-slate-300 bg-slate-50 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-700">
                          {run.status}
                        </span>
                        <span className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] tabular-nums text-slate-600">
                          Pinned v{run.pinned_revision_number}
                        </span>
                        {run.tracking_ref ? (
                          onOpenGrievance ? (
                            <button
                              type="button"
                              onClick={() => onOpenGrievance(run.tracking_ref!)}
                              className="font-mono text-[11px] text-[#14213d] underline"
                            >
                              {run.tracking_ref}
                            </button>
                          ) : (
                            <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-[#14213d]">
                              {run.tracking_ref}
                            </code>
                          )
                        ) : null}
                      </div>
                      <p className="mt-0.5 text-[11px] text-slate-600 tabular-nums">
                        {run.run_kind} · {run.steps_used} steps · {run.tool_calls_used} tool calls
                        {run.error_code ? ` · ${run.error_code}` : ''}
                      </p>
                    </div>
                    {['QUEUED', 'RUNNING', 'WAITING_FOR_APPROVAL'].includes(run.status) ? (
                      <button
                        type="button"
                        disabled={busyId === run.run_id}
                        onClick={() =>
                          setPendingAction({
                            kind: 'cancel_run',
                            targetId: run.run_id,
                            label: run.tracking_ref || run.department_name || run.run_kind,
                          })
                        }
                        className="rounded border border-[#8b1e24] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#8b1e24] hover:bg-rose-50 disabled:opacity-50"
                      >
                        {busyId === run.run_id ? 'Cancelling…' : 'Cancel Run'}
                      </button>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Persisted Audit Trail */}
          {data.recent_audit_events.length > 0 ? (
            <div className="space-y-1.5 border-t border-[var(--ls-border)] pt-3">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                Recent Persisted Audit Events ({data.recent_audit_events.length})
              </h4>
              <ul className="space-y-1 text-[11px] text-slate-600">
                {data.recent_audit_events.slice(0, 8).map((ev) => (
                  <li
                    key={ev.id}
                    className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-1 last:border-b-0"
                  >
                    <span>
                      <strong className="text-[#14213d]">{ev.action}</strong> ({ev.target_table}) —{' '}
                      {ev.outcome}
                    </span>
                    <span className="tabular-nums">{new Date(ev.created_at).toLocaleString()}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}

      <ConfirmDialog
        open={Boolean(pendingAction)}
        onClose={() => setPendingAction(null)}
        onConfirm={() => void handleConfirmPendingAction()}
        title={
          pendingAction?.kind === 'retry_dlq'
            ? `Confirm Force Retry DLQ (${pendingAction.label})`
            : pendingAction?.kind === 'retry'
              ? `Confirm Job Retry (${pendingAction.label})`
              : pendingAction?.kind === 'dead_letter'
                ? `Confirm Move to Dead Letter (${pendingAction?.label ?? ''})`
                : `Confirm AI Run Cancellation (${pendingAction?.label ?? ''})`
        }
        description={
          pendingAction?.kind === 'retry_dlq'
            ? `Resets attempt_count to 0 and re-queues this dead-letter job for immediate worker execution (reason: "${reasonInput.trim() || 'Operator intervention'}"). Side effects from external tools/connectors may re-run if not idempotent.`
            : pendingAction?.kind === 'retry'
              ? `Re-queues workflow job for another worker attempt under its remaining retry budget (reason: "${reasonInput.trim() || 'Operator intervention'}").`
              : pendingAction?.kind === 'dead_letter'
                ? `Halts automatic worker retries and moves this job into DEAD_LETTER until an operator explicitly force-retries it.`
                : `Terminates this active AI run immediately, records CANCELLED_BY_OPERATOR in immutable execution audit logs, and cannot be resumed.`
        }
        confirmLabel={
          pendingAction?.kind === 'retry_dlq'
            ? 'Confirm Force Retry'
            : pendingAction?.kind === 'retry'
              ? 'Confirm Retry'
              : pendingAction?.kind === 'dead_letter'
                ? 'Confirm Move to DLQ'
                : 'Confirm Cancel Run'
        }
        confirmVariant={
          pendingAction?.kind === 'dead_letter' || pendingAction?.kind === 'cancel_run'
            ? 'danger'
            : 'primary'
        }
        loading={Boolean(pendingAction && busyId === pendingAction.targetId)}
      />
    </section>
  )
}
