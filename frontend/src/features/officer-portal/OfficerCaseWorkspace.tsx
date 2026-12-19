import React, { useContext, useEffect, useState } from 'react'
import { StatusBadge } from '../../components/ui'
import { useLocale } from '../../i18n/localeContextState'
import { StaffScopeContext } from '../../services/staffScopeContext'
import type { ConversationPageResponse, GrievanceAttachmentItem } from '../../types/citizen'
import type { OfficerQueueCaseCardItem } from '../../types/officer'
import {
  EvidenceAnalysisCard,
  generateOfficerCopilotBrief,
  OfficerCopilotPanel,
  type EvidenceAnalysisResult,
  type OfficerCopilotBrief,
} from '../ai-case'
import { AssignmentControlPanel } from '../assignments'
import { fetchDepartmentStaff } from '../assignments/api'
import { CaseApprovalsAndDelegationPanel } from '../department-ai/components/CaseApprovalsAndDelegationPanel'
import { RelatedIncidentsReviewPanel } from '../department-ai/components/RelatedIncidentsReviewPanel'
import { TriageRoutingReviewCard } from '../department-ai/components/TriageRoutingReviewCard'
import { fetchOperationalTimeline } from '../event-replay/api'
import { OperationalReplayStudio } from '../event-replay/OperationalReplayStudio'
import type { OperationalReplayResponse } from '../event-replay/types'
import { EvidenceDerivativeGallery } from '../evidence-derivatives/EvidenceDerivativeGallery'
import { validateAndDeriveEvidence } from '../evidence-derivatives/api'
import type { EvidenceValidationResponse } from '../evidence-derivatives/types'
import { RedactionEditor } from '../evidence-redaction/RedactionEditor'
import { AnonymisationInspector } from '../identity-anonymisation/AnonymisationInspector'
import { fetchAnonymisedGrievance } from '../identity-anonymisation/api'
import type { AnonymisedGrievanceProjection, DisclosureAudience } from '../identity-anonymisation/types'
import { InternalOfficerNotesPanel } from '../internal-notes'
import { ReassignmentPanel, type OfficerOption } from '../reassignment'
import { featureAuthFetch } from '../sharedAuthFetch'
import { SlaBreakdownCard } from '../sla-monitoring'
import { StatusTransitionPanel } from '../status-transitions'
import { AuditComparisonSection } from './AuditComparisonPanel'

export interface OfficerCaseWorkspaceProps {
  item: OfficerQueueCaseCardItem
  onClose: () => void
  onCaseUpdated?: () => void
}

interface OfficerCaseDetailMetadata {
  incident_date?: string | null
  incident_duration?: string | null
  reference_number?: string | null
  desired_outcome?: string | null
}

type WorkspaceTab =
  | 'operations'
  | 'communication'
  | 'privacy_evidence'
  | 'replay_ai'
  | 'audit_diff'

export const OfficerCaseWorkspace: React.FC<OfficerCaseWorkspaceProps> = ({
  item,
  onClose,
  onCaseUpdated,
}) => {
  const { t, formatDateTime } = useLocale()
  const staffScope = useContext(StaffScopeContext)
  const isSupervisor = Boolean(staffScope?.isSupervisor)
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('operations')
  const [commChannel, setCommChannel] = useState<'citizen' | 'internal'>('citizen')
  const [staffOptions, setStaffOptions] = useState<OfficerOption[]>([])
  const [caseDetailMeta, setCaseDetailMeta] = useState<OfficerCaseDetailMetadata | null>(null)

  // C8 Citizen-Department thread
  const [messagesPage, setMessagesPage] = useState<ConversationPageResponse | null>(null)
  const [replyText, setReplyText] = useState('')
  const [replyBusy, setReplyBusy] = useState(false)
  const [replyError, setReplyError] = useState<string | null>(null)

  // P4 Anonymisation & C2/P5 Evidence
  const [audience, setAudience] = useState<DisclosureAudience>('PUBLIC')
  const [projection, setProjection] = useState<AnonymisedGrievanceProjection | null>(null)
  const [caseAttachments, setCaseAttachments] = useState<GrievanceAttachmentItem[]>([])
  const [evidenceAnalysis, setEvidenceAnalysis] = useState<EvidenceAnalysisResult | null>(null)
  const [evidenceBusyId, setEvidenceBusyId] = useState<string | null>(null)
  const [evidenceError, setEvidenceError] = useState<string | null>(null)
  const [attachmentIdInput, setAttachmentIdInput] = useState('')
  const [derivativeFile, setDerivativeFile] = useState<File | null>(null)
  const [derivativeRes, setDerivativeRes] = useState<EvidenceValidationResponse | null>(null)
  const [showRedactor, setShowRedactor] = useState(false)

  // V10 Replay & B06 Copilot
  const [replayTimeline, setReplayTimeline] = useState<OperationalReplayResponse | null>(null)
  const [copilotBrief, setCopilotBrief] = useState<OfficerCopilotBrief | null>(null)
  const [copilotBusy, setCopilotBusy] = useState(false)

  useEffect(() => {
    let active = true
    void fetchDepartmentStaff(item.department_id, item.jurisdiction_id)
      .then((res) => {
        if (!active) return
        setStaffOptions(
          res.staff.map((s) => ({
            userId: s.user_id,
            label: s.display_name || s.role,
          })),
        )
      })
      .catch(() => {
        if (active) setStaffOptions([])
      })
    return () => {
      active = false
    }
  }, [item.department_id, item.jurisdiction_id])

  useEffect(() => {
    let active = true
    void featureAuthFetch(`/officer/grievances/${encodeURIComponent(item.tracking_ref)}`)
      .then(async (r) => (r.ok ? ((await r.json()) as OfficerCaseDetailMetadata) : null))
      .then((detail) => {
        if (active && detail) setCaseDetailMeta(detail)
      })
      .catch(() => undefined)
    return () => {
      active = false
    }
  }, [item.tracking_ref])

  useEffect(() => {
    let active = true
    if (activeTab === 'communication') {
      void featureAuthFetch(`/officer/grievances/${encodeURIComponent(item.tracking_ref)}/messages`)
        .then(async (r) => (r.ok ? ((await r.json()) as ConversationPageResponse) : null))
        .then((data) => {
          if (active && data) setMessagesPage(data)
        })
        .catch(() => undefined)
    } else if (activeTab === 'privacy_evidence') {
      void fetchAnonymisedGrievance(item.tracking_ref, audience)
        .then((proj) => {
          if (active) setProjection(proj)
        })
        .catch(() => undefined)
      void featureAuthFetch(`/officer/grievances/${encodeURIComponent(item.tracking_ref)}/attachments`)
        .then(async (r) => (r.ok ? ((await r.json()) as GrievanceAttachmentItem[]) : []))
        .then((atts) => {
          if (active) setCaseAttachments(Array.isArray(atts) ? atts : [])
        })
        .catch(() => {
          if (active) setCaseAttachments([])
        })
    } else if (activeTab === 'replay_ai') {
      void fetchOperationalTimeline(item.id)
        .then((tl) => {
          if (active) setReplayTimeline(tl)
        })
        .catch(() => undefined)
    }
    return () => {
      active = false
    }
  }, [activeTab, audience, item.id, item.tracking_ref])

  const handleSendOfficerReply = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!replyText.trim()) return
    setReplyBusy(true)
    setReplyError(null)
    try {
      const res = await featureAuthFetch(
        `/officer/grievances/${encodeURIComponent(item.tracking_ref)}/messages`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ message_body: replyText.trim(), message_kind: 'REPLY' }),
        },
      )
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || `Failed to send reply (${res.status})`)
      }
      setReplyText('')
      const refreshed = await featureAuthFetch(
        `/officer/grievances/${encodeURIComponent(item.tracking_ref)}/messages`,
      )
      if (refreshed.ok) {
        setMessagesPage((await refreshed.json()) as ConversationPageResponse)
      }
    } catch (err) {
      setReplyError(err instanceof Error ? err.message : String(err))
    } finally {
      setReplyBusy(false)
    }
  }

  const handleRunCopilot = async () => {
    setCopilotBusy(true)
    try {
      const brief = await generateOfficerCopilotBrief({
        grievance_id: item.id,
        department_code: item.department_name || 'DEPT-ROADS',
        title: item.title,
        description: item.public_summary,
      })
      setCopilotBrief(brief)
    } finally {
      setCopilotBusy(false)
    }
  }

  const handleInspectAttachment = async (attachmentId: string) => {
    setAttachmentIdInput(attachmentId)
    setEvidenceBusyId(attachmentId)
    setEvidenceError(null)
    try {
      const res = await featureAuthFetch(
        `/officer/grievances/${encodeURIComponent(item.tracking_ref)}/attachments/${encodeURIComponent(attachmentId)}/analyse`,
        { method: 'POST' },
      )
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || `Server-side evidence inspection failed (${res.status})`)
      }
      setEvidenceAnalysis((await res.json()) as EvidenceAnalysisResult)
    } catch (err) {
      setEvidenceError(err instanceof Error ? err.message : String(err))
    } finally {
      setEvidenceBusyId(null)
    }
  }

  const handleValidateSampleDerivative = async () => {
    if (!derivativeFile) return
    try {
      const contentBase64 = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => {
          const raw = typeof reader.result === 'string' ? reader.result : ''
          resolve(raw.includes(',') ? raw.split(',')[1] : raw)
        }
        reader.onerror = () => reject(new Error('Failed to read selected file'))
        reader.readAsDataURL(derivativeFile)
      })
      const res = await validateAndDeriveEvidence({
        attachment_id: attachmentIdInput.trim() || null,
        filename: derivativeFile.name,
        declared_mime_type: derivativeFile.type || 'image/jpeg',
        content_base64: contentBase64,
      })
      setDerivativeRes(res)
    } catch {
      setDerivativeRes(null)
    }
  }

  return (
    <section
      aria-label={t('officerQueue.casePreviewHeading')}
      className="space-y-5 rounded-xl border border-[var(--ls-brand-800)]/35 bg-white p-6 shadow-sm"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--ls-border)] pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span
              translate="no"
              className="notranslate font-mono text-xs font-bold text-[var(--ls-brand-900)]"
            >
              {item.tracking_ref}
            </span>
            <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
              {item.department_name}
            </span>
            <span className="font-mono text-[11px] text-[var(--ls-muted)]">
              {formatDateTime(item.created_at)}
            </span>
          </div>
          <h2
            translate="no"
            data-private-content="true"
            className="notranslate mt-1.5 text-base font-bold text-[var(--ls-ink)]"
          >
            {item.title}
          </h2>
          <p
            translate="no"
            data-private-content="true"
            className="notranslate mt-1 text-xs text-[var(--ls-muted)]"
          >
            {item.public_summary}
          </p>
          {(caseDetailMeta?.incident_date ||
            caseDetailMeta?.incident_duration ||
            caseDetailMeta?.reference_number ||
            caseDetailMeta?.desired_outcome) ? (
            <dl className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1.5 rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)]/70 px-3 py-2 text-[11px] text-[var(--ls-ink)]">
              {caseDetailMeta.incident_date ? (
                <div>
                  <dt className="inline font-semibold text-[var(--ls-muted)]">
                    {t('grievanceDetail.incidentDate')}:{' '}
                  </dt>
                  <dd translate="no" className="notranslate inline font-mono">
                    {caseDetailMeta.incident_date}
                  </dd>
                </div>
              ) : null}
              {caseDetailMeta.incident_duration ? (
                <div>
                  <dt className="inline font-semibold text-[var(--ls-muted)]">
                    {t('grievanceDetail.incidentDuration')}:{' '}
                  </dt>
                  <dd className="inline">
                    {t(
                      `newGrievance.durationOptions.${caseDetailMeta.incident_duration.toLowerCase()}` as Parameters<
                        typeof t
                      >[0],
                      { defaultValue: caseDetailMeta.incident_duration },
                    )}
                  </dd>
                </div>
              ) : null}
              {caseDetailMeta.reference_number ? (
                <div>
                  <dt className="inline font-semibold text-[var(--ls-muted)]">
                    {t('grievanceDetail.referenceNumber')}:{' '}
                  </dt>
                  <dd translate="no" className="notranslate inline font-mono">
                    {caseDetailMeta.reference_number}
                  </dd>
                </div>
              ) : null}
              {caseDetailMeta.desired_outcome ? (
                <div className="w-full">
                  <dt className="inline font-semibold text-[var(--ls-muted)]">
                    {t('grievanceDetail.desiredOutcome')}:{' '}
                  </dt>
                  <dd translate="no" className="notranslate inline">
                    {caseDetailMeta.desired_outcome}
                  </dd>
                </div>
              ) : null}
            </dl>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <a
            href={`/officer/ai?trackingRef=${encodeURIComponent(item.tracking_ref)}`}
            className="rounded-md border border-[var(--ls-brand-800)] bg-[var(--ls-brand-800)] px-3 py-1.5 text-xs font-medium text-white hover:opacity-95"
          >
            Ask AI Companion
          </a>
          <button
            type="button"
            onClick={() => setActiveTab('audit_diff')}
            className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-semibold text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
          >
            Audit History
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-semibold text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
          >
            {t('officerQueue.closePreview')}
          </button>
        </div>
      </div>

      {/* Unified Officer Case Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-[var(--ls-border)] pb-2" role="tablist">
        {(
          [
            ['operations', 'Overview & Actions'],
            ['communication', 'Communication'],
            ['privacy_evidence', 'Evidence & Privacy'],
            ['replay_ai', 'Activity & Copilot'],
            ['audit_diff', 'Audit History'],
          ] as Array<[WorkspaceTab, string]>
        ).map(([tabKey, label]) => (
          <button
            key={tabKey}
            type="button"
            role="tab"
            aria-selected={activeTab === tabKey}
            onClick={() => setActiveTab(tabKey)}
            className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === tabKey
                ? 'bg-[var(--ls-brand-800)] text-white'
                : 'border border-[var(--ls-border)] bg-white text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {activeTab === 'operations' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <AssignmentControlPanel
            grievanceRefOrId={item.tracking_ref}
            departmentId={item.department_id}
            jurisdictionId={item.jurisdiction_id}
            currentAssigneeId={item.assigned_officer_id}
            onAssigned={() => onCaseUpdated?.()}
          />
          <StatusTransitionPanel
            grievanceRefOrId={item.tracking_ref}
            onTransitioned={() => onCaseUpdated?.()}
            onConflictRefreshed={() => onCaseUpdated?.()}
          />
          <SlaBreakdownCard grievanceRefOrId={item.tracking_ref} />
          <TriageRoutingReviewCard
            grievanceRefOrId={item.tracking_ref}
            onRoutingUpdated={() => onCaseUpdated?.()}
          />
          {isSupervisor && (
            <>
              <ReassignmentPanel
                grievanceRefOrId={item.tracking_ref}
                officerOptions={staffOptions}
                onReassigned={() => onCaseUpdated?.()}
              />
              <CaseApprovalsAndDelegationPanel
                grievanceRefOrId={item.tracking_ref}
                onActionExecuted={() => onCaseUpdated?.()}
              />
            </>
          )}
        </div>
      )}

      {activeTab === 'communication' && (
        <div className="space-y-4">
          <div
            role="tablist"
            aria-label="Communication channel"
            className="inline-flex flex-wrap gap-1.5 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-1"
          >
            <button
              type="button"
              role="tab"
              aria-selected={commChannel === 'citizen'}
              onClick={() => setCommChannel('citizen')}
              className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                commChannel === 'citizen'
                  ? 'bg-white text-[var(--ls-ink)] shadow-xs'
                  : 'text-[var(--ls-muted)] hover:text-[var(--ls-ink)]'
              }`}
            >
              Citizen–Department Thread (Public to complainant)
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={commChannel === 'internal'}
              onClick={() => setCommChannel('internal')}
              className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                commChannel === 'internal'
                  ? 'bg-white text-[var(--ls-ink)] shadow-xs'
                  : 'text-[var(--ls-muted)] hover:text-[var(--ls-ink)]'
              }`}
            >
              Private Internal Staff Notes (Staff only)
            </button>
          </div>

          {commChannel === 'internal' ? (
            <section className="rounded-lg border border-[var(--ls-border)] bg-white p-4 shadow-sm space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
                  Private Internal Staff Notes
                </h3>
                <StatusBadge label="Staff only" tone="neutral" />
              </div>
              <p className="text-[11px] text-[var(--ls-muted)]">
                Internal coordination notes are never shown to citizens.
              </p>
              <InternalOfficerNotesPanel grievanceRefOrId={item.tracking_ref} />
            </section>
          ) : (
            <section className="rounded-lg border border-[var(--ls-border)] bg-white p-4 shadow-sm space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
                  Citizen–Department Thread
                </h3>
                <StatusBadge label="Visible to complainant" tone="info" />
              </div>
              <p className="text-[11px] text-[var(--ls-muted)]">
                Replies sent here are shared directly with the complainant and stored immutably.
              </p>
              {replyError && (
                <div role="alert" className="rounded border border-red-200 bg-red-50 p-2 text-xs text-red-900">
                  {replyError}
                </div>
              )}
              <div className="max-h-72 space-y-2 overflow-y-auto rounded border border-slate-100 bg-slate-50 p-3 text-xs">
                {!messagesPage || !Array.isArray(messagesPage.items) || messagesPage.items.length === 0 ? (
                  <p className="text-[var(--ls-muted)]">No messages recorded on this thread yet.</p>
                ) : (
                  messagesPage.items.map((msg) => (
                    <div key={msg.id} className="rounded border border-slate-200 bg-white p-2.5">
                      <div className="flex justify-between gap-2 text-[11px] font-semibold text-slate-600">
                        <span>{msg.sender_label || msg.sender_type}</span>
                        <span>{formatDateTime(msg.created_at)}</span>
                      </div>
                      <p className="mt-1 whitespace-pre-wrap text-slate-800">{msg.message_body}</p>
                    </div>
                  ))
                )}
            </div>
            <form onSubmit={(e) => void handleSendOfficerReply(e)} className="space-y-2">
              <textarea
                rows={2}
                value={replyText}
                onChange={(e) => setReplyText(e.target.value)}
                placeholder="Write a citizen-visible update or clarification request..."
                className="w-full rounded-md border border-[var(--ls-border)] p-2 text-xs"
              />
              <button
                type="submit"
                disabled={replyBusy || !replyText.trim()}
                className="rounded-md bg-[var(--ls-brand-800)] px-3.5 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
              >
                {replyBusy ? 'Sending...' : 'Send Reply to Citizen'}
              </button>
              </form>
            </section>
          )}
        </div>
      )}

      {activeTab === 'privacy_evidence' && (
        <div className="space-y-5">
          <div className="space-y-3 rounded-lg border border-[var(--ls-border)] bg-white p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
                  Uploaded Evidence &amp; Server-Side Visual AI Inspection
                </h3>
                <p className="text-xs text-[var(--ls-muted)]">
                  Visual inspection runs server-side strictly for authorized officers and department AI.
                </p>
              </div>
              <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                {caseAttachments.length} attachment{caseAttachments.length === 1 ? '' : 's'}
              </span>
            </div>

            {caseAttachments.length === 0 ? (
              <p className="text-xs text-[var(--ls-muted)]">
                No uploaded citizen evidence attachments found for this grievance.
              </p>
            ) : (
              <ul className="divide-y divide-slate-100 rounded-md border border-[var(--ls-border)] bg-slate-50/50">
                {caseAttachments.map((att) => (
                  <li
                    key={att.id}
                    className="flex flex-wrap items-center justify-between gap-3 px-3 py-2.5 text-xs"
                  >
                    <div className="min-w-0">
                      <p translate="no" className="notranslate truncate font-medium text-[var(--ls-ink)]">
                        {att.original_filename}
                      </p>
                      <p className="font-mono text-[11px] text-[var(--ls-muted)]">
                        {att.verified_mime_type} · {Math.max(1, Math.round(att.file_size_bytes / 1024))} KB
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        disabled={evidenceBusyId === att.id}
                        onClick={() => void handleInspectAttachment(att.id)}
                        className="rounded-md bg-[#14213d] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#1e2f56] disabled:opacity-50"
                      >
                        {evidenceBusyId === att.id ? 'Inspecting…' : 'Inspect with Visual AI'}
                      </button>
                      {(att.verified_mime_type || '').startsWith('image/') && (
                        <button
                          type="button"
                          onClick={() => {
                            setAttachmentIdInput(att.id)
                            setShowRedactor(true)
                          }}
                          className="rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-50"
                        >
                          Redact Image
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}

            {(evidenceBusyId !== null || evidenceError !== null || evidenceAnalysis !== null) && (
              <EvidenceAnalysisCard
                analysis={evidenceAnalysis}
                isLoading={evidenceBusyId !== null}
                error={evidenceError}
              />
            )}
          </div>

          <AnonymisationInspector
            projection={projection}
            onAudienceChange={(nextAud) => setAudience(nextAud)}
          />

          <div className="rounded-lg border border-[var(--ls-border)] bg-slate-50 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
                Stored Attachment Redaction
              </h3>
              <div className="flex flex-wrap items-center gap-2">
                {caseAttachments.length > 0 ? (
                  <select
                    aria-label="Select stored attachment for redaction"
                    value={attachmentIdInput || caseAttachments[0]?.id || ''}
                    onChange={(e) => setAttachmentIdInput(e.target.value)}
                    className="max-w-xs rounded border border-slate-300 bg-white px-2.5 py-1 text-xs text-[var(--ls-ink)]"
                  >
                    {caseAttachments.map((att) => (
                      <option key={att.id} value={att.id}>
                        {att.original_filename} ({att.verified_mime_type})
                      </option>
                    ))}
                  </select>
                ) : (
                  <span className="text-xs text-[var(--ls-muted)]">
                    No stored case attachments available.
                  </span>
                )}
                <button
                  type="button"
                  disabled={!(attachmentIdInput.trim() || caseAttachments[0]?.id)}
                  onClick={() => {
                    if (!attachmentIdInput.trim() && caseAttachments[0]?.id) {
                      setAttachmentIdInput(caseAttachments[0].id)
                    }
                    setShowRedactor((s) => !s)
                  }}
                  className="rounded border border-slate-300 bg-white px-3 py-1 text-xs font-semibold text-slate-800 disabled:opacity-50"
                >
                  {showRedactor ? 'Hide Redaction Editor' : 'Open Redaction Editor'}
                </button>
              </div>
            </div>

            {showRedactor && (attachmentIdInput.trim() || caseAttachments[0]?.id) && (
              <RedactionEditor
                attachmentId={attachmentIdInput.trim() || caseAttachments[0]?.id || ''}
                onClose={() => setShowRedactor(false)}
              />
            )}

            <details className="rounded border border-[var(--ls-border)] bg-white p-3">
              <summary className="cursor-pointer text-xs font-medium text-[var(--ls-ink)]">
                Pre-upload sample derivative check (optional)
              </summary>
              <div className="mt-2.5 flex flex-wrap items-center gap-2">
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  aria-label="Select image file for derivative generation"
                  onChange={(e) => setDerivativeFile(e.target.files?.[0] ?? null)}
                  className="text-xs text-slate-700"
                />
                <button
                  type="button"
                  disabled={!derivativeFile}
                  onClick={() => void handleValidateSampleDerivative()}
                  className="rounded bg-slate-800 px-3 py-1 text-xs font-semibold text-white disabled:opacity-50"
                >
                  Generate Safe Derivatives
                </button>
              </div>
              {derivativeRes ? (
                <div className="mt-3">
                  <EvidenceDerivativeGallery validationResult={derivativeRes} />
                </div>
              ) : null}
            </details>
          </div>
        </div>
      )}

      {activeTab === 'replay_ai' && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 p-4">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                Officer Investigation Copilot
              </h3>
              <p className="text-xs text-slate-600">
                Generate SOP-grounded investigation checklist &amp; draft citizen reply for this case.
              </p>
            </div>
            <button
              type="button"
              disabled={copilotBusy}
              onClick={() => void handleRunCopilot()}
              className="rounded-md bg-[var(--ls-brand-800)] px-3.5 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
            >
              {copilotBusy ? 'Generating Brief...' : 'Run Officer Copilot'}
            </button>
          </div>
          <OfficerCopilotPanel brief={copilotBrief} isLoading={copilotBusy} />

          <RelatedIncidentsReviewPanel
            initialGrievanceRef={item.tracking_ref}
            grievanceId={item.id}
            departmentId={item.department_id}
          />

          <OperationalReplayStudio timeline={replayTimeline} />
        </div>
      )}

      {activeTab === 'audit_diff' && (
        <AuditComparisonSection initialRefOrId={item.tracking_ref} embedded />
      )}
    </section>
  )
}
