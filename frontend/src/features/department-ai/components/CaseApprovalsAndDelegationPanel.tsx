import React, { useCallback, useEffect, useState } from 'react'
import { fetchStaffAiOverview } from '../api'
import type { StaffSupervisorOverviewResponse } from '../types'
import { AiApprovalCard } from './AiApprovalCard'
import { DelegationTreePanel } from './DelegationTreePanel'

export interface CaseApprovalsAndDelegationPanelProps {
  grievanceRefOrId: string
  onActionExecuted?: () => void
}

export const CaseApprovalsAndDelegationPanel: React.FC<CaseApprovalsAndDelegationPanelProps> = ({
  grievanceRefOrId,
  onActionExecuted,
}) => {
  const [data, setData] = useState<StaffSupervisorOverviewResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const reload = useCallback(async () => {
    try {
      const resp = await fetchStaffAiOverview(grievanceRefOrId)
      setData(resp)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load case AI approvals & delegations.')
    } finally {
      setLoading(false)
    }
  }, [grievanceRefOrId])

  useEffect(() => {
    let active = true
    fetchStaffAiOverview(grievanceRefOrId)
      .then((resp) => {
        if (!active) return
        setData(resp)
        setError(null)
      })
      .catch((err) => {
        if (!active) return
        setError(err instanceof Error ? err.message : 'Unable to load case AI approvals & delegations.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [grievanceRefOrId])

  const hasItems = Boolean(
    data && ((data.approvals?.length ?? 0) > 0 || (data.assignments?.length ?? 0) > 0),
  )

  if (loading || error || !hasItems) {
    return null
  }

  return (
    <section
      aria-label="Case AI Action Approvals and Delegations"
      className="lg:col-span-2 rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-sm space-y-4"
    >
      <div className="border-b border-[var(--ls-border)] pb-3">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ls-ink-muted)]">
          Phase 4 Supervisor &amp; Action Gates
        </p>
        <h3 className="text-base font-semibold text-[var(--ls-ink)]">
          AI Action Approvals &amp; Delegated Subtasks
        </h3>
      </div>

      {data!.approvals.length > 0 && (
        <div className="space-y-3">
          {data!.approvals.map((approval) => (
            <AiApprovalCard
              key={approval.id}
              approval={approval}
              onDecided={() => {
                void reload()
                onActionExecuted?.()
              }}
            />
          ))}
        </div>
      )}

      {data!.assignments.length > 0 && (
        <div className="space-y-2 pt-1">
          <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--ls-ink-muted)]">
            Delegated Tasks ({data!.assignments.length})
          </h4>
          <DelegationTreePanel assignments={data!.assignments} />
        </div>
      )}
    </section>
  )
}
