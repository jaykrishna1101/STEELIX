import React from 'react'
import type { AiTaskAssignmentRecord } from '../types'

export interface DelegationTreePanelProps {
  assignments: AiTaskAssignmentRecord[]
  onOpenGrievance?: (trackingRef: string) => void
}

const ASSIGNMENT_BADGE: Record<AiTaskAssignmentRecord['status'], string> = {
  queued: 'border-slate-200 bg-slate-50 text-slate-700',
  running: 'border-[#bfdbfe] bg-[#eff6ff] text-[#1d4ed8]',
  waiting_children: 'border-[#fde68a] bg-[#fffbeb] text-[#92400e]',
  waiting_approval: 'border-[#fed7aa] bg-[#fff7ed] text-[#9a3412]',
  resume_due: 'border-[#fde68a] bg-[#fffbeb] text-[#92400e]',
  completed: 'border-[#bbf7d0] bg-[#f0fdf4] text-[#166534]',
  failed: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
  cancelled: 'border-slate-200 bg-slate-50 text-slate-600',
  blocked: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
}

export const DelegationTreePanel: React.FC<DelegationTreePanelProps> = ({
  assignments,
  onOpenGrievance,
}) => {
  if (assignments.length === 0) {
    return (
      <p className="text-xs text-[var(--ls-ink-muted)]">
        No supervisor task delegations have been recorded yet.
      </p>
    )
  }

  return (
    <div className="space-y-2.5">
      {assignments.map((node) => {
        const ref = node.tracking_ref || node.grievance_id || 'Unscoped'
        return (
          <div
            key={node.id}
            style={{ marginLeft: `${Math.min(node.depth, 3) * 20}px` }}
            className="rounded-md border border-[var(--ls-border)] bg-white p-3.5 space-y-1.5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-[11px] font-semibold text-[var(--ls-ink-muted)]">
                  L{node.depth} · {node.assignment_kind}
                </span>
                <strong className="text-[var(--ls-ink)]">
                  {node.target_department_name || node.target_department_code || node.target_department_id}
                </strong>
                <span
                  className={`rounded border px-1.5 py-0.5 text-[11px] font-semibold ${ASSIGNMENT_BADGE[node.status]}`}
                >
                  {node.status}
                </span>
                {node.outcome && (
                  <span className="text-[11px] font-medium text-[var(--ls-ink-muted)]">
                    outcome: {node.outcome}
                  </span>
                )}
              </div>

              <div className="flex items-center gap-3 text-[11px] text-[var(--ls-ink-muted)] tabular-nums">
                {node.pinned_revision_number != null && (
                  <span>Rev #{node.pinned_revision_number}</span>
                )}
                <span>
                  Children {node.children_spawned}/{node.max_children}
                </span>
                {onOpenGrievance && node.grievance_id ? (
                  <button
                    type="button"
                    onClick={() => onOpenGrievance(ref)}
                    className="font-semibold text-[#14213d] underline underline-offset-2 hover:text-[#8b1e24]"
                  >
                    Open {ref}
                  </button>
                ) : (
                  <span>{ref}</span>
                )}
              </div>
            </div>

            <p className="text-xs text-[var(--ls-ink)]">{node.brief}</p>

            {node.result_summary && (
              <div className="rounded border border-slate-200 bg-[var(--ls-surface-paper)] px-2.5 py-1.5 text-xs text-[var(--ls-ink)]">
                <strong>Result:</strong> {node.result_summary}
              </div>
            )}

            {node.outcome_detail && (
              <div className="rounded border border-[#fecaca] bg-[#fef2f2] px-2.5 py-1.5 text-xs text-[#991b1b]">
                {node.outcome_detail}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
