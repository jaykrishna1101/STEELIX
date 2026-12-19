/*
 * Adapted from OpenMausBot / Ylar `src/components/EmailCard.tsx`
 * under Apache License 2.0 (Copyright 2026 Milind Soni and OpenMausBot contributors).
 */

import React, { useCallback, useEffect, useState } from 'react'
import {
  convertEmailIntakeToGrievance,
  draftDepartmentOutboundEmail,
  fetchStaffMailboxOverview,
  issueEmailIntakeClaimToken,
  reconcileUncertainDepartmentEmail,
  retryFailedEmailIntake,
  sendApprovedDepartmentEmail,
  syncDepartmentMailbox,
} from '../api'
import type { EmailIntakeItemView, OutboundEmailView, StaffMailboxOverviewResponse } from '../types'

interface DepartmentEmailIntakePanelProps {
  departmentId?: string
  grievanceId?: string
  onOpenGrievance?: (trackingRef: string) => void
  onRefreshOverview?: () => Promise<void> | void
}

const PROCESSING_BADGE: Record<EmailIntakeItemView['processing_status'], string> = {
  STAGED: 'border-slate-200 bg-slate-50 text-slate-700',
  TRIAGED: 'border-[#bfdbfe] bg-[#eff6ff] text-[#1d4ed8]',
  AWAITING_CLAIM: 'border-[#fde68a] bg-[#fffbeb] text-[#92400e]',
  NEEDS_IDENTITY_REVIEW: 'border-[#fed7aa] bg-[#fff7ed] text-[#9a3412]',
  CONVERTED_TO_GRIEVANCE: 'border-[#bbf7d0] bg-[#f0fdf4] text-[#166534]',
  IGNORED_AUTO_REPLY: 'border-slate-200 bg-slate-100 text-slate-600',
  NON_COMPLAINT: 'border-slate-200 bg-slate-50 text-slate-700',
  FAILED_PROVIDER: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
  FAILED_ATTACHMENT: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
}

const OUTBOUND_BADGE: Record<OutboundEmailView['send_status'], string> = {
  DRAFT: 'border-slate-200 bg-slate-50 text-slate-700',
  PENDING_APPROVAL: 'border-[#fde68a] bg-[#fffbeb] text-[#92400e]',
  APPROVED: 'border-[#bfdbfe] bg-[#eff6ff] text-[#1d4ed8]',
  SENDING: 'border-[#bfdbfe] bg-[#eff6ff] text-[#1d4ed8]',
  SENT: 'border-[#bbf7d0] bg-[#f0fdf4] text-[#166534]',
  RECONCILED_ALREADY_SENT: 'border-[#bbf7d0] bg-[#f0fdf4] text-[#166534]',
  UNCERTAIN: 'border-[#fed7aa] bg-[#fff7ed] text-[#9a3412]',
  FAILED: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
  REJECTED: 'border-slate-200 bg-slate-100 text-slate-600',
}

export const DepartmentEmailIntakePanel: React.FC<DepartmentEmailIntakePanelProps> = ({
  departmentId,
  grievanceId,
  onOpenGrievance,
  onRefreshOverview,
}) => {
  const [data, setData] = useState<StaffMailboxOverviewResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [issuedTokens, setIssuedTokens] = useState<Record<string, string>>({})
  const [citizenConvertIds, setCitizenConvertIds] = useState<Record<string, string>>({})
  const [replyTargetItem, setReplyTargetItem] = useState<EmailIntakeItemView | null>(null)
  const [replySubject, setReplySubject] = useState('')
  const [replyBody, setReplyBody] = useState('')

  const loadData = useCallback(async () => {
    try {
      const res = await fetchStaffMailboxOverview({
        department_id: departmentId,
        grievance_id: grievanceId,
      })
      setData(res)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load department email intake.')
    } finally {
      setLoading(false)
    }
  }, [departmentId, grievanceId])

  useEffect(() => {
    let active = true
    Promise.resolve(
      fetchStaffMailboxOverview({
        department_id: departmentId,
        grievance_id: grievanceId,
      }),
    )
      .then((res) => {
        if (!active) return
        setData(
          res ?? {
            mailbox: null,
            intake_items: [],
            outbound_emails: [],
          },
        )
        setError(null)
      })
      .catch((err) => {
        if (!active) return
        setError(err instanceof Error ? err.message : 'Unable to load department email intake.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [departmentId, grievanceId])

  const handleSyncNow = async () => {
    if (!data?.mailbox) return
    setBusyId('sync')
    setError(null)
    setNotice(null)
    try {
      const res = await syncDepartmentMailbox(data.mailbox.id)
      setNotice(
        `Mailbox sync complete: ${res.staged_count} new, ${res.deduplicated_count} deduplicated, ${res.ignored_auto_reply_count} auto-reply skipped${res.cursor_reset_triggered ? ' (historyId cursor reset)' : ''}.`,
      )
      await loadData()
      await onRefreshOverview?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Mailbox sync failed.')
    } finally {
      setBusyId(null)
    }
  }

  const handleRetryIntake = async (itemId: string) => {
    setBusyId(itemId)
    setError(null)
    try {
      await retryFailedEmailIntake(itemId)
      setNotice('Retried AI email analysis cleanly.')
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Intake retry failed.')
    } finally {
      setBusyId(null)
    }
  }

  const handleIssueClaim = async (itemId: string) => {
    setBusyId(itemId)
    setError(null)
    try {
      const res = await issueEmailIntakeClaimToken(itemId)
      setIssuedTokens((prev) => ({ ...prev, [itemId]: res.claim_token }))
      setNotice('Single-use cryptographic claim token issued.')
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to issue claim token.')
    } finally {
      setBusyId(null)
    }
  }

  const handleOfficerConvert = async (itemId: string) => {
    const citizenId = (citizenConvertIds[itemId] ?? '').trim()
    if (!citizenId) {
      setError('Enter the verified registered Citizen User UUID to convert an intake item.')
      return
    }
    setBusyId(itemId)
    setError(null)
    try {
      const res = await convertEmailIntakeToGrievance(itemId, { citizen_user_id: citizenId })
      setNotice(`Converted intake to grievance ${res.tracking_ref} and routed into workflow.`)
      await loadData()
      await onRefreshOverview?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Officer intake conversion failed.')
    } finally {
      setBusyId(null)
    }
  }

  const openReplyDraft = (item: EmailIntakeItemView) => {
    setReplyTargetItem(item)
    setReplySubject(item.subject.startsWith('Re:') ? item.subject : `Re: ${item.subject}`)
    setReplyBody(
      item.grievance_tracking_ref
        ? `Thank you for contacting our department regarding ${item.grievance_tracking_ref}. `
        : 'Thank you for contacting our department. Please verify ownership of your complaint in LokSuno using your claim token. ',
    )
  }

  const handleSubmitReplyDraft = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!replyTargetItem) return
    setBusyId('draft-reply')
    setError(null)
    try {
      const out = await draftDepartmentOutboundEmail({
        mailbox_connection_id: replyTargetItem.mailbox_connection_id,
        grievance_id: replyTargetItem.grievance_id,
        intake_item_id: replyTargetItem.id,
        recipient_email: replyTargetItem.reply_to_email || replyTargetItem.sender_email,
        subject: replySubject.trim(),
        body_text: replyBody.trim(),
        propose_for_approval: true,
      })
      setNotice(
        out.send_status === 'PENDING_APPROVAL'
          ? 'Reply drafted and submitted to Supervisor Approval Queue.'
          : 'Reply drafted cleanly.',
      )
      setReplyTargetItem(null)
      await loadData()
      await onRefreshOverview?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to draft outbound reply.')
    } finally {
      setBusyId(null)
    }
  }

  const handleSendOutbound = async (outboundId: string) => {
    setBusyId(outboundId)
    setError(null)
    try {
      const out = await sendApprovedDepartmentEmail(outboundId)
      setData((prev) =>
        prev
          ? {
              ...prev,
              outbound_emails: prev.outbound_emails.map((row) =>
                row.id === out.id ? out : row,
              ),
            }
          : prev,
      )
      setNotice(`Outbound email updated: ${out.send_status}`)
      await onRefreshOverview?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Outbound email delivery failed.')
    } finally {
      setBusyId(null)
    }
  }

  const handleReconcileOutbound = async (outboundId: string) => {
    setBusyId(outboundId)
    setError(null)
    try {
      const out = await reconcileUncertainDepartmentEmail(outboundId)
      setData((prev) =>
        prev
          ? {
              ...prev,
              outbound_emails: prev.outbound_emails.map((row) =>
                row.id === out.id ? out : row,
              ),
            }
          : prev,
      )
      setNotice(`Gmail reconciliation complete: ${out.send_status}`)
      await onRefreshOverview?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Gmail reconciliation failed.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <section className="rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-sm space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--ls-border)] pb-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ls-ink-muted)]">
            Department Email Intake &amp; Outbound Delivery
          </p>
          <h2 className="text-base font-semibold text-[var(--ls-ink)]">
            Authorized Gmail Mailbox &amp; Staged Complaints
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {data?.mailbox ? (
            <>
              <span className="rounded border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-mono text-[var(--ls-ink)]">
                {data.mailbox.email_address ?? 'Pending OAuth'} ({data.mailbox.status})
              </span>
              {data.mailbox.status === 'connected' && (
                <button
                  type="button"
                  disabled={busyId !== null}
                  onClick={() => void handleSyncNow()}
                  className="rounded bg-[#14213d] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#1e3159] disabled:opacity-50"
                >
                  {busyId === 'sync' ? 'Syncing...' : 'Sync Mailbox'}
                </button>
              )}
            </>
          ) : (
            <span className="text-xs text-[var(--ls-ink-muted)]">
              No department mailbox connected
            </span>
          )}
        </div>
      </div>

      {error && (
        <div className="rounded border border-[#fecaca] bg-[#fef2f2] px-3 py-2 text-xs text-[#991b1b]">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded border border-[#bbf7d0] bg-[#f0fdf4] px-3 py-2 text-xs text-[#166534]">
          {notice}
        </div>
      )}

      {loading ? (
        <p className="text-xs text-[var(--ls-ink-muted)]">Loading email intake and outbound queue...</p>
      ) : (
        <div className="space-y-4">
          <div className="space-y-2.5">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--ls-ink-muted)]">
              Staged Incoming Emails ({data?.intake_items.length ?? 0})
            </h3>
            {!data || data.intake_items.length === 0 ? (
              <p className="rounded border border-slate-200 bg-slate-50 p-3 text-xs text-[var(--ls-ink-muted)]">
                No incoming email intake items staged yet.
              </p>
            ) : (
              data.intake_items.map((item) => (
                <article
                  key={item.id}
                  className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 space-y-2"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="text-sm font-semibold text-[var(--ls-ink)]">
                        {item.subject}
                      </div>
                      <div className="text-xs text-[var(--ls-ink-muted)]">
                        From <span className="font-mono">{item.sender_email}</span>
                        {item.department_code ? ` · ${item.department_code}` : ''}
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className={`rounded border px-2 py-0.5 text-[11px] font-semibold ${PROCESSING_BADGE[item.processing_status]}`}
                      >
                        {item.processing_status}
                      </span>
                      {item.is_spoof_suspect && (
                        <span className="rounded border border-[#fecaca] bg-[#fef2f2] px-2 py-0.5 text-[11px] font-semibold text-[#991b1b]">
                          SPOOF SUSPECT ({item.auth_results_summary})
                        </span>
                      )}
                      {item.privacy_risk === 'HIGH' && (
                        <span className="rounded border border-[#fed7aa] bg-[#fff7ed] px-2 py-0.5 text-[11px] font-semibold text-[#9a3412]">
                          PRIVACY HIGH
                        </span>
                      )}
                    </div>
                  </div>

                  {item.safe_summary && (
                    <p className="rounded border border-slate-200 bg-white p-2 text-xs text-[var(--ls-ink)]">
                      {item.safe_summary}
                    </p>
                  )}

                  {item.error_detail && (
                    <div className="text-xs text-[#991b1b]">
                      Provider diagnostic: {item.error_detail}
                    </div>
                  )}

                  {item.attachments.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 text-[11px]">
                      {item.attachments.map((att) => (
                        <span
                          key={att.id}
                          className={`rounded border px-2 py-0.5 ${
                            att.validation_status === 'VALIDATED'
                              ? 'border-[#bbf7d0] bg-[#f0fdf4] text-[#166534]'
                              : 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]'
                          }`}
                        >
                          {att.filename} · {att.validation_status}
                          {att.exif_stripped ? ' (EXIF stripped)' : ''}
                          {att.rejection_reason ? ` — ${att.rejection_reason}` : ''}
                        </span>
                      ))}
                    </div>
                  )}

                  {issuedTokens[item.id] && (
                    <div className="rounded border border-[#fde68a] bg-[#fffbeb] p-2 text-xs text-[#92400e]">
                      Single-use claim token (copy cleanly for citizen delivery):{' '}
                      <code className="font-mono font-semibold">{issuedTokens[item.id]}</code>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    {item.grievance_tracking_ref && onOpenGrievance && (
                      <button
                        type="button"
                        onClick={() => onOpenGrievance(item.grievance_tracking_ref!)}
                        className="rounded border border-[#14213d] bg-white px-2.5 py-1 text-xs font-semibold text-[#14213d] hover:bg-slate-50"
                      >
                        Open {item.grievance_tracking_ref}
                      </button>
                    )}
                    {item.processing_status === 'FAILED_PROVIDER' && (
                      <button
                        type="button"
                        disabled={busyId !== null}
                        onClick={() => void handleRetryIntake(item.id)}
                        className="rounded border border-[#14213d] bg-white px-2.5 py-1 text-xs font-semibold text-[#14213d]"
                      >
                        Retry AI Analysis
                      </button>
                    )}
                    {!item.grievance_id && !item.is_auto_reply && !item.is_spoof_suspect && (
                      <button
                        type="button"
                        disabled={busyId !== null}
                        onClick={() => void handleIssueClaim(item.id)}
                        className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-100"
                      >
                        Issue Claim Token
                      </button>
                    )}
                    {!item.grievance_id && !item.is_auto_reply && (
                      <div className="flex items-center gap-1.5">
                        <input
                          type="text"
                          value={citizenConvertIds[item.id] ?? ''}
                          onChange={(e) =>
                            setCitizenConvertIds((prev) => ({
                              ...prev,
                              [item.id]: e.target.value,
                            }))
                          }
                          placeholder="Verified citizen UUID"
                          aria-label={`Verified citizen UUID for ${item.subject}`}
                          className="w-44 rounded border border-slate-300 bg-white px-2 py-1 font-mono text-[11px]"
                        />
                        <button
                          type="button"
                          disabled={busyId !== null}
                          onClick={() => void handleOfficerConvert(item.id)}
                          className="rounded bg-[#14213d] px-2.5 py-1 text-xs font-semibold text-white hover:bg-[#1e3159]"
                        >
                          Convert Case
                        </button>
                      </div>
                    )}
                    {!item.is_auto_reply && data.mailbox?.status === 'connected' && (
                      <button
                        type="button"
                        onClick={() => openReplyDraft(item)}
                        className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-100"
                      >
                        Draft Reply
                      </button>
                    )}
                  </div>
                </article>
              ))
            )}
          </div>

          {replyTargetItem && (
            <form
              onSubmit={(e) => void handleSubmitReplyDraft(e)}
              className="space-y-2.5 rounded-lg border border-[#14213d] bg-slate-50 p-3.5"
            >
              <div className="text-xs font-semibold text-[var(--ls-ink)]">
                Draft Outbound Email Reply to {replyTargetItem.reply_to_email || replyTargetItem.sender_email}
              </div>
              <input
                type="text"
                value={replySubject}
                onChange={(e) => setReplySubject(e.target.value)}
                className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                aria-label="Reply subject"
              />
              <textarea
                rows={4}
                value={replyBody}
                onChange={(e) => setReplyBody(e.target.value)}
                className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                aria-label="Reply body"
              />
              <div className="flex gap-2">
                <button
                  type="submit"
                  disabled={busyId !== null}
                  className="rounded bg-[#14213d] px-3 py-1.5 text-xs font-semibold text-white"
                >
                  Submit for Approval / Draft
                </button>
                <button
                  type="button"
                  onClick={() => setReplyTargetItem(null)}
                  className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs text-[var(--ls-ink)]"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          {data && data.outbound_emails.length > 0 && (
            <div className="space-y-2 border-t border-[var(--ls-border)] pt-3">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--ls-ink-muted)]">
                Outbound Email Audit &amp; Reconciliation ({data.outbound_emails.length})
              </h3>
              {data.outbound_emails.map((out) => (
                <div
                  key={out.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 bg-white p-3 text-xs"
                >
                  <div>
                    <div className="font-semibold text-[var(--ls-ink)]">
                      To <span className="font-mono">{out.recipient_email}</span> — {out.subject}
                    </div>
                    <div className="font-mono text-[11px] text-[var(--ls-ink-muted)]">
                      Message-ID: {out.rfc822_message_id}
                      {out.error_detail ? ` · ${out.error_detail}` : ''}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded border px-2 py-0.5 text-[11px] font-semibold ${OUTBOUND_BADGE[out.send_status]}`}
                    >
                      {out.send_status}
                    </span>
                    {out.send_status === 'APPROVED' && (
                      <button
                        type="button"
                        disabled={busyId !== null}
                        onClick={() => void handleSendOutbound(out.id)}
                        className="rounded bg-[#14213d] px-2.5 py-1 text-xs font-semibold text-white"
                      >
                        Deliver Now
                      </button>
                    )}
                    {out.send_status === 'UNCERTAIN' && (
                      <button
                        type="button"
                        disabled={busyId !== null}
                        onClick={() => void handleReconcileOutbound(out.id)}
                        className="rounded border border-[#8b1e24] bg-white px-2.5 py-1 text-xs font-semibold text-[#8b1e24]"
                      >
                        Reconcile Sent
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  )
}
