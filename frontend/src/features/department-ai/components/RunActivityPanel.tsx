/**
 * Persisted run-activity panel for officer conversations with a department AI employee.
 * Adapted from OpenMausBot / Ylar (`src/components/ActivityPanel.tsx`, Apache-2.0 License).
 */

import type { DepartmentAiRunRecord, ExecutionEventItem } from '../types'
import { ActivityRunCard } from './ActivityRunCard'

interface RunActivityPanelProps {
  runs: DepartmentAiRunRecord[]
  executionEvents: ExecutionEventItem[]
  refreshing: boolean
  resumingRunId?: string | null
  onRefresh: () => void
  onResumeRun?: (runId: string) => void
}

export function RunActivityPanel({
  runs,
  executionEvents,
  refreshing,
  resumingRunId = null,
  onRefresh,
  onResumeRun,
}: RunActivityPanelProps) {
  const orderedRuns = [...runs].reverse()

  return (
    <section
      className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface)] p-4"
      aria-label="Run Activity Panel"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
            Run Status &amp; Tool Activity ({runs.length})
          </h3>
          <p className="text-xs text-[var(--ls-muted)]">
            Every model turn, tool authorization check, and persisted outcome recorded for this thread.
          </p>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={refreshing}
          className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1 text-xs font-medium text-[#14213d] hover:bg-[#f8fafc] disabled:opacity-50"
        >
          {refreshing ? 'Refreshing…' : 'Refresh Run State'}
        </button>
      </div>

      <div className="mt-3 space-y-2.5">
        {orderedRuns.length > 0 ? (
          orderedRuns.map((run) => (
            <ActivityRunCard
              key={run.id}
              run={run}
              events={executionEvents}
              resumingRunId={resumingRunId}
              onResumeRun={onResumeRun}
            />
          ))
        ) : (
          <div className="rounded border border-dashed border-[var(--ls-border)] bg-white p-4 text-xs text-[var(--ls-muted)]">
            No runs executed in this thread yet. Send a question to start a model run.
          </div>
        )}
      </div>
    </section>
  )
}
