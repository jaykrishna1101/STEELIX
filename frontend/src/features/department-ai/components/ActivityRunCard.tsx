/**
 * Single department AI run summary card with persisted status, pinned revision, tool activity,
 * and execution event audit log.
 * Adapted from OpenMausBot / Ylar (`src/components/ActivityRun.tsx`, Apache-2.0 License).
 */

import type { DepartmentAiRunRecord, ExecutionEventItem, RunStatus } from '../types'
import { ToolActivityList } from './ToolActivityList'

interface ActivityRunCardProps {
  run: DepartmentAiRunRecord
  events: ExecutionEventItem[]
  resumingRunId?: string | null
  onResumeRun?: (runId: string) => void
}

function getRunStatusPresentation(status: RunStatus): { label: string; classes: string } {
  switch (status) {
    case 'completed':
      return {
        label: 'Confirmed Success',
        classes: 'border-emerald-300 bg-emerald-50 text-emerald-800',
      }
    case 'running':
      return {
        label: 'Running Execution',
        classes: 'border-slate-300 bg-slate-100 text-[#14213d]',
      }
    case 'queued':
      return {
        label: 'Proposed / Queued',
        classes: 'border-slate-300 bg-slate-100 text-[#14213d]',
      }
    case 'waiting_for_input':
      return {
        label: 'Waiting for Approval / Input',
        classes: 'border-amber-300 bg-amber-50 text-amber-800',
      }
    case 'interrupted':
      return {
        label: 'Paused for Review',
        classes: 'border-amber-300 bg-amber-50 text-amber-800',
      }
    case 'cancelled':
      return {
        label: 'Cancelled',
        classes: 'border-slate-300 bg-slate-100 text-[var(--ls-muted)]',
      }
    case 'failed':
    default:
      return {
        label: 'Failed / Blocked Execution',
        classes: 'border-rose-300 bg-rose-50 text-[#8b1e24]',
      }
  }
}

export function ActivityRunCard({
  run,
  events,
  resumingRunId = null,
  onResumeRun,
}: ActivityRunCardProps) {
  const statusBadge = getRunStatusPresentation(run.status)
  const runEvents = events.filter(
    (ev) =>
      ev.safe_payload.run_id === run.id ||
      ev.safe_payload.workflow_run_id === run.workflow_run_id,
  )
  const isResuming = resumingRunId === run.id

  return (
    <div
      className="rounded-md border border-[var(--ls-border)] bg-white p-3 text-xs"
      data-testid={`activity-run-${run.id}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded border px-2 py-0.5 text-[11px] font-semibold ${statusBadge.classes}`}>
            {statusBadge.label}
          </span>
          <span className="font-mono text-[11px] text-[var(--ls-muted)]">
            Pinned Rev v{run.published_revision_number}
          </span>
          <span className="font-mono text-[11px] text-[var(--ls-muted)]">
            {run.model_provider} · {run.model_name}
          </span>
        </div>
        <div className="font-mono text-[11px] text-[var(--ls-muted)]">
          {run.steps_used} step{run.steps_used === 1 ? '' : 's'} · {run.tool_calls_used} tool call
          {run.tool_calls_used === 1 ? '' : 's'}
          {run.duration_ms !== null ? ` · ${run.duration_ms}ms` : ''}
        </div>
      </div>

      {run.status === 'interrupted' ? (
        <div
          role="status"
          className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-900"
        >
          <div>
            <span className="font-mono font-semibold">{run.error_code ?? 'INTERRUPTED_RESUMABLE'}</span>
            {run.error_detail ? `: ${run.error_detail}` : ''}
          </div>
          {run.resumable && onResumeRun ? (
            <button
              type="button"
              disabled={isResuming}
              onClick={() => onResumeRun(run.id)}
              className="rounded bg-[#14213d] px-2.5 py-1 text-[11px] font-medium text-white hover:opacity-95 disabled:opacity-50"
            >
              {isResuming ? 'Resuming…' : 'Resume Run'}
            </button>
          ) : null}
        </div>
      ) : null}

      {run.status === 'failed' && (run.error_code || run.error_detail) ? (
        <div
          role="alert"
          className="mt-2 rounded border border-rose-300 bg-rose-50 p-2.5 text-xs text-[#8b1e24]"
        >
          <span className="font-mono font-semibold">{run.error_code ?? 'RUN_FAILED'}</span>
          {run.error_detail ? `: ${run.error_detail}` : ''}
        </div>
      ) : null}

      {run.tool_summary.length > 0 ? (
        <div className="mt-2.5">
          <ToolActivityList items={run.tool_summary} />
        </div>
      ) : (
        <p className="mt-2 text-[11px] text-[var(--ls-muted)]">
          No tools were invoked in this run.
        </p>
      )}

      {runEvents.length > 0 ? (
        <details className="mt-2.5 border-t border-[var(--ls-border)] pt-2">
          <summary className="cursor-pointer text-[11px] font-medium text-[var(--ls-muted)] hover:text-[var(--ls-ink)]">
            Technical execution trace ({runEvents.length} events)
          </summary>
          <ul className="mt-2 space-y-1 font-mono text-[11px] text-[var(--ls-muted)]">
            {runEvents.map((ev) => (
              <li key={ev.seq_id} className="flex items-start justify-between gap-2">
                <span className="text-[var(--ls-ink)]">{ev.event_type}</span>
                <span>{new Date(ev.occurred_at).toLocaleTimeString()}</span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  )
}
