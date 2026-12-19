/**
 * Adapted from OpenMausBot / Ylar `src/components/ApprovalCard.tsx` & `PendingApproval.tsx`
 * under Apache License 2.0 (Copyright 2026 Milind Soni and OpenMausBot contributors).
 * Adapted for LokSuno's PostgreSQL-backed Department AI action approval queue & React 19 UI.
 */
import React, { useState } from 'react'
import { decideAiApproval } from '../api'
import type { AiActionApprovalRecord, ApprovalDecisionResponse } from '../types'

const IconShield = () => (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true" className="shrink-0 text-[#14213d]">
    <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
  </svg>
)
const IconCheck = () => (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true" className="shrink-0 text-[#166534]">
    <polyline points="20 6 9 17 4 12" />
  </svg>
)
const IconClock = () => (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true" className="shrink-0 text-[#9a3412]">
    <circle cx="12" cy="12" r="10" />
    <polyline points="12 6 12 12 16 14" />
  </svg>
)
const IconX = () => (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true" className="shrink-0 text-[#991b1b]">
    <line x1="18" y1="6" x2="6" y2="18" />
    <line x1="6" y1="6" x2="18" y2="18" />
  </svg>
)

export interface AiApprovalCardProps {
  approval: AiActionApprovalRecord
  onDecided?: (response: ApprovalDecisionResponse) => void
  onOpenGrievance?: (trackingRef: string) => void
}

const ACTION_LABELS: Record<AiActionApprovalRecord['action_type'], string> = {
  PROPOSE_STATUS_TRANSITION: 'Propose Status Transition',
  PROPOSE_ASSIGNMENT: 'Propose Officer Assignment',
  DRAFT_CITIZEN_REPLY: 'Draft Citizen Response',
  VERIFY_RESOLUTION: 'Verify Case Resolution',
  CROSS_DEPT_DELEGATION: 'Cross-Department Delegation',
  SEND_DEPARTMENT_EMAIL: 'Send Department Email Reply',
}

const STATUS_STYLE: Record<AiActionApprovalRecord['status'], string> = {
  PENDING: 'border-[#fde68a] bg-[#fffbeb] text-[#92400e]',
  APPROVED: 'border-[#bbf7d0] bg-[#f0fdf4] text-[#166534]',
  EXECUTED: 'border-[#bbf7d0] bg-[#f0fdf4] text-[#166534]',
  REJECTED: 'border-[#e2e8f0] bg-[#f8fafc] text-[#475569]',
  EXPIRED: 'border-[#fed7aa] bg-[#fff7ed] text-[#9a3412]',
  FAILED: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
}

export const AiApprovalCard: React.FC<AiApprovalCardProps> = ({
  approval,
  onDecided,
  onOpenGrievance,
}) => {
  const [detailsOpen, setDetailsOpen] = useState(false)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState<'approve' | 'reject' | null>(null)
  const [error, setError] = useState<string | null>(null)

  const isPending = approval.status === 'PENDING'
  const detailsId = `ai-approval-details-${approval.id}`
  const trackingLabel = approval.tracking_ref || approval.target_id

  const handleDecision = async (decision: 'approve' | 'reject') => {
    const trimmed = note.trim()
    if (trimmed.length < 3) {
      setError('Enter a short supervisor rationale note (at least 3 characters).')
      return
    }
    setBusy(decision)
    setError(null)
    try {
      const response = await decideAiApproval(approval.id, {
        decision,
        decision_note: trimmed,
        expected_case_version: approval.expected_case_version,
      })
      setNote('')
      onDecided?.(response)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to apply supervisor decision.')
    } finally {
      setBusy(null)
    }
  }

  return (
    <article
      aria-label={`Approval request ${ACTION_LABELS[approval.action_type]} for ${trackingLabel}`}
      data-approval-status={approval.status}
      className={`rounded-lg border p-4 bg-white ${
        isPending ? 'border-[#14213d]/35 shadow-sm' : 'border-[var(--ls-border)] opacity-90'
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {isPending ? (
              <IconShield />
            ) : approval.status === 'EXECUTED' || approval.status === 'APPROVED' ? (
              <IconCheck />
            ) : approval.status === 'EXPIRED' ? (
              <IconClock />
            ) : (
              <IconX />
            )}
            <span className="font-semibold text-[var(--ls-ink)]">
              {ACTION_LABELS[approval.action_type]}
            </span>
            <span className="font-mono text-[11px] text-[var(--ls-ink-muted)]">
              {approval.tool_name}
            </span>
            <span
              className={`rounded border px-1.5 py-0.5 text-[11px] font-semibold ${STATUS_STYLE[approval.status]}`}
            >
              {approval.status}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--ls-ink-muted)]">
            <span>
              Case:{' '}
              {onOpenGrievance ? (
                <button
                  type="button"
                  onClick={() => onOpenGrievance(trackingLabel)}
                  className="font-semibold text-[#14213d] underline underline-offset-2 hover:text-[#8b1e24]"
                >
                  {trackingLabel}
                </button>
              ) : (
                <strong className="text-[var(--ls-ink)]">{trackingLabel}</strong>
              )}
            </span>
            <span>Dept: {approval.department_name || approval.department_id}</span>
            {approval.requesting_employee_name && (
              <span>Employee: {approval.requesting_employee_name}</span>
            )}
            <span className="tabular-nums">Case v{approval.expected_case_version}</span>
            <span className="tabular-nums">
              Expires: {new Date(approval.expires_at).toLocaleString()}
            </span>
          </div>
        </div>

        <button
          type="button"
          aria-expanded={detailsOpen}
          aria-controls={detailsId}
          onClick={() => setDetailsOpen((prev) => !prev)}
          className="inline-flex items-center gap-1 rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-2.5 py-1 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-100"
        >
          <span>{detailsOpen ? 'Hide Payload' : 'Inspect Action'}</span>
          <span aria-hidden="true" className="text-[10px]">
            {detailsOpen ? '▲' : '▼'}
          </span>
        </button>
      </div>

      {approval.rationale && (
        <p className="mt-2.5 text-xs leading-relaxed text-[var(--ls-ink)]">{approval.rationale}</p>
      )}

      {detailsOpen && (
        <div id={detailsId} className="mt-3 space-y-2">
          <div className="text-[11px] font-mono text-[var(--ls-ink-muted)] break-all">
            Action Digest: {approval.action_digest}
          </div>
          <pre
            tabIndex={0}
            aria-label="Serialized action proposal payload"
            className="max-h-44 overflow-auto whitespace-pre-wrap break-words rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3 font-mono text-xs text-[var(--ls-ink)]"
          >
            {JSON.stringify(
              {
                target: `${approval.target_table}:${approval.target_id}`,
                payload: approval.action_payload,
                scope: approval.scope_snapshot,
              },
              null,
              2,
            )}
          </pre>
        </div>
      )}

      {!isPending && approval.decision_note && (
        <div className="mt-2.5 rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-3 py-2 text-xs text-[var(--ls-ink-muted)]">
          <strong>Decision Note:</strong> {approval.decision_note}
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="mt-2.5 rounded border border-[#fecaca] bg-[#fef2f2] px-3 py-2 text-xs text-[#991b1b]"
        >
          {error}
        </div>
      )}

      {isPending && (
        <div className="mt-3 flex flex-col gap-2 border-t border-[var(--ls-border)] pt-3 sm:flex-row sm:items-center">
          <input
            type="text"
            aria-label={`Approval note for ${trackingLabel}`}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Supervisor decision rationale (required)..."
            className="flex-1 rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs text-[var(--ls-ink)]"
          />
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy !== null}
              onClick={() => void handleDecision('reject')}
              className="rounded-md border border-[#8b1e24] bg-white px-3 py-1.5 text-xs font-semibold text-[#8b1e24] hover:bg-[#fef2f2] disabled:opacity-50"
            >
              {busy === 'reject' ? 'Rejecting...' : 'Reject'}
            </button>
            <button
              type="button"
              disabled={busy !== null}
              onClick={() => void handleDecision('approve')}
              className="rounded-md bg-[#14213d] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#1d2e54] disabled:opacity-50"
            >
              {busy === 'approve' ? 'Executing...' : 'Approve & Execute'}
            </button>
          </div>
        </div>
      )}
    </article>
  )
}
