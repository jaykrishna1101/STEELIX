import React, { useCallback, useContext, useEffect, useState } from 'react'
import { StaffScopeContext } from '../../../services/staffScopeContext'
import {
  coordinateSupervisorTask,
  executeDepartmentWorkItem,
  fetchStaffAiOverview,
} from '../api'
import type { StaffSupervisorOverviewResponse } from '../types'
import { AiApprovalCard } from './AiApprovalCard'
import { DelegationTreePanel } from './DelegationTreePanel'

const WORK_STATUS_BADGE: Record<string, string> = {
  QUEUED_FOR_EMPLOYEE: 'border-slate-200 bg-slate-50 text-slate-700',
  RUNNING: 'border-[#bfdbfe] bg-[#eff6ff] text-[#1d4ed8]',
  WAITING_FOR_REVIEW: 'border-[#fed7aa] bg-[#fff7ed] text-[#9a3412]',
  COMPLETED: 'border-[#bbf7d0] bg-[#f0fdf4] text-[#166534]',
  HANDLED: 'border-[#bbf7d0] bg-[#f0fdf4] text-[#166534]',
  FAILED: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
  BLOCKED_EMPLOYEE_UNAVAILABLE: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
  ACKNOWLEDGED_BY_STAFF: 'border-slate-200 bg-slate-50 text-slate-700',
}

function useOptionalStaffOverview(
  externalOverview?: StaffSupervisorOverviewResponse | null,
  externalLoading?: boolean,
  onExternalRefresh?: () => Promise<void> | void,
) {
  const [internalOverview, setInternalOverview] = useState<StaffSupervisorOverviewResponse | null>(
    null,
  )
  const [internalLoading, setInternalLoading] = useState(externalOverview === undefined)
  const [internalError, setInternalError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    if (onExternalRefresh) {
      await onExternalRefresh()
      return
    }
    setInternalLoading(true)
    try {
      const data = await fetchStaffAiOverview()
      setInternalOverview(data)
      setInternalError(null)
    } catch (err) {
      setInternalError(err instanceof Error ? err.message : 'Unable to load AI supervisor data.')
    } finally {
      setInternalLoading(false)
    }
  }, [onExternalRefresh])

  useEffect(() => {
    if (externalOverview !== undefined) return
    let active = true
    fetchStaffAiOverview()
      .then((data) => {
        if (!active) return
        setInternalOverview(data)
        setInternalError(null)
      })
      .catch((err) => {
        if (!active) return
        setInternalError(err instanceof Error ? err.message : 'Unable to load AI supervisor data.')
      })
      .finally(() => {
        if (active) setInternalLoading(false)
      })
    return () => {
      active = false
    }
  }, [externalOverview])

  return {
    overview: externalOverview !== undefined ? externalOverview : internalOverview,
    loading: externalLoading !== undefined ? externalLoading : internalLoading,
    error: internalError,
    refresh,
  }
}

export interface SupervisorApprovalsSectionProps {
  overview?: StaffSupervisorOverviewResponse | null
  loading?: boolean
  onRefresh?: () => Promise<void> | void
  onOpenGrievance: (ref: string) => void
}

export const SupervisorApprovalsSection: React.FC<SupervisorApprovalsSectionProps> = ({
  overview: externalOverview,
  loading: externalLoading,
  onRefresh,
  onOpenGrievance,
}) => {
  const { overview, loading, error, refresh } = useOptionalStaffOverview(
    externalOverview,
    externalLoading,
    onRefresh,
  )
  const [approvalFilter, setApprovalFilter] = useState<'PENDING' | 'all'>('PENDING')

  const approvals = overview?.approvals ?? []
  const filteredApprovals =
    approvalFilter === 'PENDING' ? approvals.filter((a) => a.status === 'PENDING') : approvals

  return (
    <section className="rounded-lg border border-[var(--ls-border)] bg-white p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ls-border)] pb-3">
        <div>
          <p className="text-xs font-medium text-[var(--ls-muted)]">Supervisor approval gate</p>
          <h2 className="text-base font-semibold text-[var(--ls-ink)] tabular-nums">
            Pending &amp; Recorded AI Action Approvals ({filteredApprovals.length})
          </h2>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setApprovalFilter('PENDING')}
            className={`rounded-md px-3 py-1.5 text-xs font-medium tabular-nums transition-colors ${
              approvalFilter === 'PENDING'
                ? 'bg-[#14213d] text-white'
                : 'border border-[var(--ls-border)] bg-white text-[var(--ls-ink)] hover:bg-slate-50'
            }`}
          >
            Pending ({approvals.filter((a) => a.status === 'PENDING').length})
          </button>
          <button
            type="button"
            onClick={() => setApprovalFilter('all')}
            className={`rounded-md px-3 py-1.5 text-xs font-medium tabular-nums transition-colors ${
              approvalFilter === 'all'
                ? 'bg-[#14213d] text-white'
                : 'border border-[var(--ls-border)] bg-white text-[var(--ls-ink)] hover:bg-slate-50'
            }`}
          >
            All ({approvals.length})
          </button>
        </div>
      </div>

      {error ? (
        <div role="alert" className="rounded-md border border-rose-300 bg-rose-50 px-3 py-2 text-xs text-rose-900">
          {error}
        </div>
      ) : null}

      {loading ? (
        <p className="text-xs text-[var(--ls-muted)]">Loading approval items...</p>
      ) : filteredApprovals.length === 0 ? (
        <p className="text-xs text-[var(--ls-muted)]">No matching approval items.</p>
      ) : (
        <div className="space-y-3">
          {filteredApprovals.map((approval) => (
            <AiApprovalCard
              key={approval.id}
              approval={approval}
              onOpenGrievance={onOpenGrievance}
              onDecided={() => void refresh()}
            />
          ))}
        </div>
      )}
    </section>
  )
}

export interface SupervisorWorkAndDelegationSectionProps {
  overview?: StaffSupervisorOverviewResponse | null
  loading?: boolean
  onRefresh?: () => Promise<void> | void
  onOpenGrievance: (ref: string) => void
  onFeedback?: (msg: { kind: 'notice' | 'error'; text: string }) => void
}

export const SupervisorWorkAndDelegationSection: React.FC<
  SupervisorWorkAndDelegationSectionProps
> = ({
  overview: externalOverview,
  loading: externalLoading,
  onRefresh,
  onOpenGrievance,
  onFeedback,
}) => {
  const { overview, loading, error, refresh } = useOptionalStaffOverview(
    externalOverview,
    externalLoading,
    onRefresh,
  )

  const staffScope = useContext(StaffScopeContext)
  const authorizedDepts = staffScope?.permittedDepartments ?? []

  const [grievanceRef, setGrievanceRef] = useState('')
  const [objective, setObjective] = useState('')
  const [targetDeptCode, setTargetDeptCode] = useState('')
  const [coordinating, setCoordinating] = useState(false)
  const [runningWorkId, setRunningWorkId] = useState<string | null>(null)
  const [localError, setLocalError] = useState<string | null>(null)
  const [localNotice, setLocalNotice] = useState<string | null>(null)

  const emitError = (text: string) => {
    setLocalError(text)
    setLocalNotice(null)
    onFeedback?.({ kind: 'error', text })
  }

  const emitNotice = (text: string) => {
    setLocalNotice(text)
    setLocalError(null)
    onFeedback?.({ kind: 'notice', text })
  }

  const handleCoordinate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (grievanceRef.trim().length < 2 || objective.trim().length < 5) {
      emitError('Enter a grievance reference and a coordination objective (5+ characters).')
      return
    }
    setCoordinating(true)
    setLocalError(null)
    setLocalNotice(null)
    try {
      const res = await coordinateSupervisorTask({
        grievance_ref_or_id: grievanceRef.trim(),
        objective: objective.trim(),
        target_department_code: targetDeptCode.trim() || null,
      })
      emitNotice(
        `Supervisor coordination ${res.root_assignment.status} (${res.child_assignments.length} child delegation(s)).`,
      )
      setObjective('')
      await refresh()
    } catch (err) {
      emitError(err instanceof Error ? err.message : 'Supervisor coordination failed.')
    } finally {
      setCoordinating(false)
    }
  }

  const handleRunWorkItem = async (workItemId: string, forceRetry: boolean) => {
    setRunningWorkId(workItemId)
    setLocalError(null)
    setLocalNotice(null)
    try {
      const res = await executeDepartmentWorkItem(workItemId, forceRetry)
      emitNotice(
        `Department employee ${res.employee_name || ''} work item -> ${res.work_item.status}.`,
      )
      await refresh()
    } catch (err) {
      emitError(err instanceof Error ? err.message : 'Work execution failed.')
    } finally {
      setRunningWorkId(null)
    }
  }

  return (
    <div className="space-y-5">
      {localError || error ? (
        <div role="alert" className="rounded-lg border border-rose-300 bg-rose-50 px-4 py-2.5 text-xs text-rose-900">
          {localError || error}
        </div>
      ) : null}

      {localNotice ? (
        <div role="status" className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-900">
          {localNotice}
        </div>
      ) : null}

      <section className="rounded-lg border border-[var(--ls-border)] bg-white p-5 space-y-4">
        <div className="border-b border-[var(--ls-border)] pb-3">
          <p className="text-xs font-medium text-[var(--ls-muted)]">Supervisor delegation</p>
          <h2 className="text-base font-semibold text-[var(--ls-ink)]">
            Coordinate Grievance &amp; Delegate Across Departments
          </h2>
        </div>

        <form onSubmit={handleCoordinate} className="grid grid-cols-1 gap-3 md:grid-cols-12">
          <label className="md:col-span-3 text-xs">
            <span className="font-medium text-[var(--ls-ink)]">Grievance Tracking Ref / ID</span>
            <input
              type="text"
              aria-label="Grievance Tracking Ref"
              value={grievanceRef}
              onChange={(e) => setGrievanceRef(e.target.value)}
              placeholder="e.g. LS-2026-W001"
              className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs text-[var(--ls-ink)]"
            />
          </label>
          <label className="md:col-span-3 text-xs">
            <span className="font-medium text-[var(--ls-ink)]">Target Department (Optional)</span>
            {authorizedDepts.length > 0 ? (
              <select
                aria-label="Target Department Code"
                value={targetDeptCode}
                onChange={(e) => setTargetDeptCode(e.target.value)}
                className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs text-[var(--ls-ink)]"
              >
                <option value="">Auto-resolve from case / scope</option>
                {authorizedDepts.map((dept) => (
                  <option
                    key={`${dept.department_id}:${dept.jurisdiction_id ?? 'all'}`}
                    value={dept.department_code}
                  >
                    {dept.department_name} ({dept.department_code})
                  </option>
                ))}
              </select>
            ) : (
              <input
                type="text"
                aria-label="Target Department Code"
                value={targetDeptCode}
                onChange={(e) => setTargetDeptCode(e.target.value)}
                placeholder="e.g. DEPT-WATER"
                className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs text-[var(--ls-ink)]"
              />
            )}
          </label>
          <label className="md:col-span-4 text-xs">
            <span className="font-medium text-[var(--ls-ink)]">Coordination Objective</span>
            <input
              type="text"
              aria-label="Coordination Objective"
              value={objective}
              onChange={(e) => setObjective(e.target.value)}
              placeholder="Verify field drainage impact and confirm SLA..."
              className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs text-[var(--ls-ink)]"
            />
          </label>
          <div className="md:col-span-2 flex items-end">
            <button
              type="submit"
              disabled={coordinating}
              className="w-full rounded-md bg-[#14213d] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#1d2e54] disabled:opacity-50"
            >
              {coordinating ? 'Coordinating...' : 'Run Supervisor'}
            </button>
          </div>
        </form>
      </section>

      <section className="rounded-lg border border-[var(--ls-border)] bg-white p-5 space-y-4">
        <div className="border-b border-[var(--ls-border)] pb-3">
          <p className="text-xs font-medium text-[var(--ls-muted)]">Automated case queue</p>
          <h2 className="text-base font-semibold text-[var(--ls-ink)] tabular-nums">
            Assigned Department AI Work Items ({overview?.work_items.length ?? 0})
          </h2>
        </div>

        {!loading && (!overview || overview.work_items.length === 0) ? (
          <p className="text-xs text-[var(--ls-muted)]">
            No department AI work items are currently in your authorized scope.
          </p>
        ) : (
          <div className="overflow-x-auto rounded-md border border-[var(--ls-border)]">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="bg-[var(--ls-surface-paper)] text-xs font-medium text-[var(--ls-muted)]">
                <tr className="border-b border-[var(--ls-border)]">
                  <th className="px-3 py-2">Case</th>
                  <th className="px-3 py-2">Department Employee</th>
                  <th className="px-3 py-2">Execution State</th>
                  <th className="px-3 py-2">Result / Block</th>
                  <th className="px-3 py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {overview?.work_items.map((item) => {
                  const wi = item.work_item
                  const ref = item.tracking_ref || wi.grievance_id
                  const canRun =
                    wi.status === 'QUEUED_FOR_EMPLOYEE' ||
                    wi.status === 'FAILED' ||
                    wi.status === 'BLOCKED_EMPLOYEE_UNAVAILABLE'
                  return (
                    <tr key={wi.id} className="border-b border-[var(--ls-border)] bg-white">
                      <td className="px-3 py-2.5">
                        <button
                          type="button"
                          onClick={() => onOpenGrievance(ref)}
                          className="font-semibold text-[#14213d] underline underline-offset-2 hover:text-[#8b1e24] tabular-nums"
                        >
                          {ref}
                        </button>
                        <div className="text-[11px] text-[var(--ls-muted)] truncate max-w-[200px]">
                          {item.grievance_title || wi.safe_summary}
                        </div>
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="font-medium text-[var(--ls-ink)]">
                          {item.employee_name || item.department_name || wi.department_id}
                        </div>
                        <div className="text-[11px] text-[var(--ls-muted)] tabular-nums">
                          {item.pinned_revision_number != null
                            ? `Pinned Rev #${item.pinned_revision_number}`
                            : 'Unpinned'}
                        </div>
                      </td>
                      <td className="px-3 py-2.5">
                        <span
                          className={`inline-block rounded border px-2 py-0.5 text-[11px] font-medium ${
                            WORK_STATUS_BADGE[wi.status] || 'border-slate-200 bg-slate-50'
                          }`}
                        >
                          {wi.status}
                        </span>
                        <div className="mt-0.5 text-[11px] text-[var(--ls-muted)] tabular-nums">
                          Attempts: {item.attempt_count}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 max-w-[260px]">
                        <div className="text-[var(--ls-ink)] break-words">
                          {item.result_summary || wi.blocked_reason || item.error_detail || 'Queued'}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        {canRun && (
                          <button
                            type="button"
                            disabled={runningWorkId !== null}
                            onClick={() =>
                              void handleRunWorkItem(wi.id, wi.status !== 'QUEUED_FOR_EMPLOYEE')
                            }
                            className="rounded border border-[#14213d] bg-white px-2.5 py-1 text-xs font-medium text-[#14213d] hover:bg-slate-50 disabled:opacity-50"
                          >
                            {runningWorkId === wi.id
                              ? 'Running...'
                              : wi.status === 'QUEUED_FOR_EMPLOYEE'
                                ? 'Run Employee'
                                : 'Retry Execution'}
                          </button>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="rounded-lg border border-[var(--ls-border)] bg-white p-5 space-y-4">
        <div className="border-b border-[var(--ls-border)] pb-3">
          <p className="text-xs font-medium text-[var(--ls-muted)]">Assignment tree</p>
          <h2 className="text-base font-semibold text-[var(--ls-ink)]">
            Supervisor &amp; Department Delegation Tree
          </h2>
        </div>
        <DelegationTreePanel
          assignments={overview?.assignments ?? []}
          onOpenGrievance={onOpenGrievance}
        />
      </section>
    </div>
  )
}

