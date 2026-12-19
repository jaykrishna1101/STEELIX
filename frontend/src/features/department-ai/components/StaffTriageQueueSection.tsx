import React, { useEffect, useState } from 'react'
import { fetchStaffTriageQueue } from '../api'
import type { GrievanceTriageRunRecord, StaffTriageQueueResponse } from '../types'
import { TriageRoutingReviewCard } from './TriageRoutingReviewCard'

type TriageFilterMode = 'all' | 'needs_review' | 'dispatched' | 'failed'

export const StaffTriageQueueSection: React.FC = () => {
  const [filterMode, setFilterMode] = useState<TriageFilterMode>('needs_review')
  const [data, setData] = useState<StaffTriageQueueResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedRef, setSelectedRef] = useState<string | null>(null)

  const reloadQueue = (mode: TriageFilterMode) => {
    setFilterMode(mode)
    setLoading(true)
    setError(null)
    fetchStaffTriageQueue(mode)
      .then((resp) => {
        setData(resp)
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : 'Unable to load triage review queue.')
      })
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    let active = true
    fetchStaffTriageQueue(filterMode)
      .then((resp) => {
        if (!active) return
        setData(resp)
        setError(null)
      })
      .catch((err) => {
        if (!active) return
        setError(err instanceof Error ? err.message : 'Unable to load triage review queue.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [filterMode])

  const renderRow = (item: GrievanceTriageRunRecord) => (
    <tr
      key={item.id}
      className={`border-b border-[var(--ls-border)] text-xs ${
        selectedRef === item.tracking_ref ? 'bg-slate-50' : 'bg-white'
      }`}
    >
      <td className="px-3 py-2.5 font-semibold text-[var(--ls-ink)] tabular-nums">
        {item.tracking_ref}
        <div className="text-[11px] font-normal text-[var(--ls-ink-muted)] truncate max-w-[220px]">
          {item.grievance_title}
        </div>
      </td>
      <td className="px-3 py-2.5">
        <div className="font-medium text-[var(--ls-ink)]">
          {item.recommended_category_id || item.current_category_id}
        </div>
        <div className="text-[11px] text-[var(--ls-ink-muted)]">
          {item.recommended_department_code || item.current_department_code || 'Unmapped'}
        </div>
      </td>
      <td className="px-3 py-2.5">
        <span className="font-semibold text-[var(--ls-ink)]">{item.validation_outcome}</span>
        {item.review_reasons.length > 0 && (
          <div className="text-[11px] text-[#92400e]">{item.review_reasons.join(', ')}</div>
        )}
      </td>
      <td className="px-3 py-2.5 text-[var(--ls-ink)]">{item.dispatch_status}</td>
      <td className="px-3 py-2.5 text-right">
        <button
          type="button"
          onClick={() =>
            setSelectedRef((prev) => (prev === item.tracking_ref ? null : item.tracking_ref))
          }
          className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1 text-xs font-semibold text-[var(--ls-ink)] hover:bg-slate-100"
        >
          {selectedRef === item.tracking_ref ? 'Hide Review' : 'Review & Route'}
        </button>
      </td>
    </tr>
  )

  return (
    <section className="rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-sm space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--ls-border)] pb-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ls-ink-muted)]">
            AI Classification &amp; Employee Dispatch Queue
          </p>
          <h2 className="text-base font-semibold text-[var(--ls-ink)]">
            Department Routing Review &amp; Work Item Dispatch
          </h2>
        </div>

        <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Triage queue filter">
          {(
            [
              ['needs_review', 'Needs Human Review'],
              ['dispatched', 'Dispatched'],
              ['failed', 'Failed / Blocked'],
              ['all', 'All Runs'],
            ] as Array<[TriageFilterMode, string]>
          ).map(([mode, label]) => (
            <button
              key={mode}
              type="button"
              role="tab"
              aria-selected={filterMode === mode}
              onClick={() => reloadQueue(mode)}
              className={`rounded-md px-3 py-1.5 text-xs font-semibold ${
                filterMode === mode
                  ? 'bg-[#14213d] text-white'
                  : 'border border-[var(--ls-border)] bg-white text-[var(--ls-ink)] hover:bg-slate-50'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-md border border-[#fecaca] bg-[#fef2f2] p-3 text-xs text-[#991b1b]">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-xs text-[var(--ls-ink-muted)]">Loading classification queue...</p>
      ) : data && data.items.length > 0 ? (
        <div className="overflow-x-auto rounded-md border border-[var(--ls-border)]">
          <table className="w-full text-left border-collapse">
            <thead className="bg-[var(--ls-surface-paper)] text-[11px] font-semibold uppercase text-[var(--ls-ink-muted)]">
              <tr className="border-b border-[var(--ls-border)]">
                <th className="px-3 py-2">Grievance</th>
                <th className="px-3 py-2">Recommended Route</th>
                <th className="px-3 py-2">Policy Validation</th>
                <th className="px-3 py-2">Dispatch Status</th>
                <th className="px-3 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody>{data.items.map(renderRow)}</tbody>
          </table>
        </div>
      ) : !error ? (
        <p className="text-xs text-[var(--ls-ink-muted)]">
          No triage runs match the selected filter.
        </p>
      ) : null}

      {data && data.work_items.length > 0 && (
        <div className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3 text-xs">
          <span className="font-semibold text-[var(--ls-ink)]">
            Active Department AI Work Items ({data.work_items.length}):
          </span>{' '}
          <span className="text-[var(--ls-ink-muted)]">
            {data.work_items.filter((w) => w.status === 'QUEUED_FOR_EMPLOYEE').length} queued,{' '}
            {data.work_items.filter((w) => w.status === 'BLOCKED_EMPLOYEE_UNAVAILABLE').length}{' '}
            blocked on unpublished/paused employee
          </span>
        </div>
      )}

      {selectedRef && (
        <TriageRoutingReviewCard
          grievanceRefOrId={selectedRef}
          onRoutingUpdated={() => reloadQueue(filterMode)}
        />
      )}
    </section>
  )
}
