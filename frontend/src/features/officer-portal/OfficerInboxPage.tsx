import React, { useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import {
  Button,
  ContextualSelector,
  DataTable,
  Drawer,
  InlineNotice,
  StatusBadge,
  Toolbar,
  type BadgeTone,
  type ContextualOption,
  type DataTableColumn,
} from '../../components/ui'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { useLocale } from '../../i18n/localeContextState'
import { resolveOfficerTrackingRef } from '../../routes/routeRegistry'
import {
  signOutAndRedirectToLogin,
  subscribeCitizenAuthState,
  getCurrentCitizenSession,
} from '../../services/authService'
import {
  fetchOfficerCorrectionRequests,
  fetchOfficerGrievanceDetail,
  fetchOfficerWorkQueue,
} from '../../services/loksunoApi'
import { StaffScopeContext } from '../../services/staffScopeContext'
import type { OfficerQueueCaseCardItem } from '../../types/officer'
import { fetchOfficerContext } from '../officer-dashboard/api'
import type { OfficerContextResponse } from '../officer-dashboard/types'
import { navigateSpa } from '../ai-support/tourEngine'
import {
  fetchOfficerOperations,
  fetchStaffAiOverview,
  fetchStaffIncidentsOverview,
  fetchStaffMailboxOverview,
  fetchStaffTriageQueue,
} from '../department-ai/api'
import { DepartmentEmailIntakePanel } from '../department-ai/components/DepartmentEmailIntakePanel'
import { OperationsControlPanel } from '../department-ai/components/OperationsControlPanel'
import { RelatedIncidentsReviewPanel } from '../department-ai/components/RelatedIncidentsReviewPanel'
import { StaffTriageQueueSection } from '../department-ai/components/StaffTriageQueueSection'
import { SupervisorApprovalsSection } from '../department-ai/components/SupervisorOverviewPanels'
import { fetchEscalations, SlaEscalationPanel } from '../sla-escalation'
import {
  fetchSupervisorDisputes,
  fetchSupervisorReviewQueue,
  SupervisorDisputesPanel,
  SupervisorReviewQueue,
} from '../supervisor-review'
import { OfficerCaseWorkspace } from './OfficerCaseWorkspace'
import { OfficerCorrectionQueueSection } from './OfficerCorrectionQueuePage'
import { getOfficerNavItems } from './officerNav'

export type InboxSectionKey =
  | 'all'
  | 'replies'
  | 'triage'
  | 'escalations'
  | 'corrections'
  | 'mail'
  | 'jobs'
  | 'approvals'
  | 'disputes'

type InboxItemKind =
  | 'triage'
  | 'escalation'
  | 'correction'
  | 'incident'
  | 'mail'
  | 'case_reply'
  | 'job'
  | 'closure_review'
  | 'dispute'
  | 'ai_approval'

interface InboxActionItem {
  key: string
  kind: InboxItemKind
  kindLabel: string
  tone: BadgeTone
  reference: string
  title: string
  detail: string
  statusLabel: string
  timestamp?: string | null
  trackingRef?: string | null
  targetSection: InboxSectionKey
}

interface FeedFailure {
  source: string
  reason: string
}

function mapUrlToInboxSection(rawView: string | null, isSupervisor: boolean): InboxSectionKey {
  const key = (rawView ?? '').trim().toLowerCase()
  if (key === 'messages' || key === 'replies' || key === 'citizen_replies') return 'replies'
  if (key === 'mail' || key === 'email' || key === 'email_inbox') return 'mail'
  if (key === 'escalations' || key === 'sla') return 'escalations'
  if (key === 'corrections') return 'corrections'
  if (key === 'triage' || key === 'incidents' || key === 'reviews') return 'triage'
  if (key === 'jobs' || key === 'operations') return 'jobs'
  if (isSupervisor && (key === 'approvals' || key === 'ai_approvals' || key === 'closure_disputes')) {
    return 'approvals'
  }
  if (isSupervisor && key === 'disputes') {
    return 'disputes'
  }
  return 'all'
}

function mapDetailToQueueCard(detail: Awaited<ReturnType<typeof fetchOfficerGrievanceDetail>>): OfficerQueueCaseCardItem {
  return {
    id: detail.id,
    tracking_ref: detail.tracking_ref,
    title: detail.title,
    public_summary: detail.public_summary,
    category_id: detail.category_id,
    category_name: detail.category_name,
    subcategory: detail.subcategory,
    department_id: detail.department_id,
    department_name: detail.department_name,
    jurisdiction_id: detail.jurisdiction_id,
    taluka_name: detail.taluka_name,
    locality: detail.locality,
    canonical_status: detail.canonical_status,
    status_label: detail.status_label,
    priority: detail.priority,
    sla_due_at: detail.sla_due_at,
    assigned_officer_id: detail.assigned_officer_id,
    is_assigned_to_me: detail.is_assigned_to_me,
    is_sensitive: detail.is_sensitive,
    created_at: detail.created_at,
    updated_at: detail.updated_at,
  }
}

export interface OfficerInboxPageProps {
  initialSection?: InboxSectionKey
}

const OfficerInboxContent: React.FC<OfficerInboxPageProps> = ({ initialSection = 'all' }) => {
  const { t, formatDateTime } = useLocale()
  const staffScope = useContext(StaffScopeContext)
  const isSupervisor = Boolean(staffScope?.isSupervisor)
  const [userEmail, setUserEmail] = useState<string | null>(null)

  const [section, setSection] = useState<InboxSectionKey>(() => {
    if (typeof window === 'undefined') return initialSection
    const path = window.location.pathname
    if (path.startsWith('/officer/corrections')) return 'corrections'
    if (path.startsWith('/officer/escalations')) {
      const p = new URLSearchParams(window.location.search)
      return mapUrlToInboxSection(p.get('tab') ?? p.get('view') ?? 'escalations', isSupervisor)
    }
    const params = new URLSearchParams(window.location.search)
    const explicit = params.get('tab') ?? params.get('view')
    return explicit ? mapUrlToInboxSection(explicit, isSupervisor) : initialSection
  })

  const [feedItems, setFeedItems] = useState<InboxActionItem[]>([])
  const [feedLoading, setFeedLoading] = useState(true)
  const [feedFailures, setFeedFailures] = useState<FeedFailure[]>([])
  const [officerContext, setOfficerContext] = useState<OfficerContextResponse | null>(null)

  const [drawerOpen, setDrawerOpen] = useState(false)
  const [drawerLoading, setDrawerLoading] = useState(false)
  const [drawerError, setDrawerError] = useState<string | null>(null)
  const [selectedCase, setSelectedCase] = useState<OfficerQueueCaseCardItem | null>(null)

  useEffect(() => {
    let active = true
    void Promise.resolve(getCurrentCitizenSession()).then((s) => {
      if (active) setUserEmail(s?.email ?? null)
    })
    void fetchOfficerContext()
      .then((ctx) => {
        if (active) setOfficerContext(ctx)
      })
      .catch(() => undefined)
    const unsub = subscribeCitizenAuthState((s) => {
      if (active) setUserEmail(s?.email ?? null)
    })
    return () => {
      active = false
      if (typeof unsub === 'function') unsub()
    }
  }, [])

  const openGrievanceCase = useCallback(async (trackingRefOrId: string) => {
    setDrawerOpen(true)
    setDrawerLoading(true)
    setDrawerError(null)
    try {
      const detail = await fetchOfficerGrievanceDetail(trackingRefOrId)
      setSelectedCase(mapDetailToQueueCard(detail))
    } catch (err) {
      setSelectedCase(null)
      setDrawerError(err instanceof Error ? err.message : 'Unable to load authorized case detail.')
    } finally {
      setDrawerLoading(false)
    }
  }, [])

  useEffect(() => {
    if (typeof window === 'undefined') return
    const refParam = resolveOfficerTrackingRef(window.location.pathname, window.location.search)
    if (!refParam) return
    const timer = window.setTimeout(() => {
      void openGrievanceCase(refParam)
    }, 0)
    return () => window.clearTimeout(timer)
  }, [openGrievanceCase])

  const loadUnifiedInboxFeeds = useCallback(async () => {
    setFeedLoading(true)
    const collected: InboxActionItem[] = []
    const failures: FeedFailure[] = []

    const tasks: Array<{ name: string; run: () => Promise<InboxActionItem[]> }> = [
      {
        name: 'Triage Review',
        run: async () => {
          const res = await fetchStaffTriageQueue('needs_review')
          return (res.items ?? []).map((item) => ({
            key: `triage:${item.id}`,
            kind: 'triage' as const,
            kindLabel: 'Triage',
            tone: 'warning' as const,
            reference: item.tracking_ref,
            title: item.grievance_title,
            detail:
              item.review_reasons.join(', ') ||
              `Suggested: ${item.recommended_category_id || item.current_category_id}`,
            statusLabel: item.validation_outcome,
            timestamp: item.updated_at,
            trackingRef: item.tracking_ref,
            targetSection: 'triage' as const,
          }))
        },
      },
      {
        name: 'SLA Escalations',
        run: async () => {
          const res = await fetchEscalations()
          return (res.items ?? []).map((item) => {
            const hrs = typeof item.hours_remaining === 'number' && Number.isFinite(item.hours_remaining)
              ? item.hours_remaining
              : null
            return {
              key: `escalation:${item.grievance_id}:${item.escalation_tier ?? 'alert'}`,
              kind: 'escalation' as const,
              kindLabel: 'SLA Alert',
              tone: hrs !== null && hrs <= 0 ? ('danger' as const) : ('warning' as const),
              reference: item.tracking_ref,
              title: item.title,
              detail: [item.escalation_tier, item.trigger_kind].filter(Boolean).join(' · ') || 'SLA escalation window',
              statusLabel:
                hrs === null
                  ? 'Active'
                  : hrs <= 0
                    ? 'Overdue'
                    : `${Math.max(1, Math.round(hrs))}h left`,
              trackingRef: item.tracking_ref,
              targetSection: 'escalations' as const,
            }
          })
        },
      },
      {
        name: 'Citizen Corrections',
        run: async () => {
          const res = await fetchOfficerCorrectionRequests()
          return (res.requests ?? [])
            .filter((item) => item.status === 'PENDING')
            .map((item) => ({
              key: `correction:${item.id}`,
              kind: 'correction' as const,
              kindLabel: 'Correction',
              tone: 'info' as const,
              reference: item.tracking_ref,
              title: item.correction_reason,
              detail: `${item.changes.length} field update(s) requested`,
              statusLabel: 'Pending review',
              timestamp: item.created_at,
              trackingRef: item.tracking_ref,
              targetSection: 'corrections' as const,
            }))
        },
      },
      {
        name: 'Related Incidents',
        run: async () => {
          const res = await fetchStaffIncidentsOverview()
          return (res.links ?? [])
            .filter((l) => l.link_status === 'PROPOSED')
            .map((l) => ({
              key: `incident:${l.id}`,
              kind: 'incident' as const,
              kindLabel: 'Related Link',
              tone: 'info' as const,
              reference: l.tracking_ref,
              title: l.incident_title || `Potential link (${l.incident_ref})`,
              detail: l.explanation || l.match_type || 'Related incident candidate',
              statusLabel: 'Proposed',
              timestamp: l.reviewed_at,
              trackingRef: l.tracking_ref,
              targetSection: 'triage' as const,
            }))
        },
      },
      {
        name: 'Department Mail',
        run: async () => {
          const res = await fetchStaffMailboxOverview()
          const actionableInbound = (res.intake_items ?? [])
            .filter((m) =>
              ['STAGED', 'TRIAGED', 'NEEDS_IDENTITY_REVIEW', 'FAILED_PROVIDER', 'FAILED_ATTACHMENT'].includes(
                m.processing_status,
              ),
            )
            .map((m) => ({
              key: `mail_in:${m.id}`,
              kind: 'mail' as const,
              kindLabel: 'Mail Intake',
              tone: m.processing_status.startsWith('FAILED') ? ('danger' as const) : ('info' as const),
              reference: m.grievance_tracking_ref || 'MAIL',
              title: m.subject,
              detail: `From ${m.sender_email}`,
              statusLabel: m.processing_status.replaceAll('_', ' '),
              timestamp: m.received_at,
              trackingRef: m.grievance_tracking_ref,
              targetSection: 'mail' as const,
            }))
          const actionableOutbound = (res.outbound_emails ?? [])
            .filter((o) => ['UNCERTAIN', 'FAILED', 'APPROVED'].includes(o.send_status))
            .map((o) => ({
              key: `mail_out:${o.id}`,
              kind: 'mail' as const,
              kindLabel: 'Outbound Mail',
              tone: o.send_status === 'FAILED' ? ('danger' as const) : ('warning' as const),
              reference: o.tracking_ref || 'OUTBOX',
              title: o.subject,
              detail: `To ${o.recipient_email}`,
              statusLabel: o.send_status,
              timestamp: o.created_at,
              trackingRef: o.tracking_ref,
              targetSection: 'mail' as const,
            }))
          return [...actionableInbound, ...actionableOutbound]
        },
      },
      {
        name: 'Assigned Replies',
        run: async () => {
          const res = await fetchOfficerWorkQueue({
            assigned_scope: 'assigned_to_me',
            sort: 'recently_updated',
            limit: 8,
          })
          return (res.items ?? [])
            .filter((c) => !['CLOSED', 'RESOLVED', 'REJECTED'].includes(c.canonical_status))
            .slice(0, 6)
            .map((c) => ({
              key: `case:${c.id}`,
              kind: 'case_reply' as const,
              kindLabel: 'Assigned Case',
              tone: 'neutral' as const,
              reference: c.tracking_ref,
              title: c.title,
              detail: `${c.department_name} · ${c.locality}`,
              statusLabel: c.status_label,
              timestamp: c.updated_at,
              trackingRef: c.tracking_ref,
              targetSection: 'all' as const,
            }))
        },
      },
      {
        name: 'Job Recovery',
        run: async () => {
          const res = await fetchOfficerOperations()
          return (res.failed_or_dead_letter_jobs ?? []).map((j) => ({
            key: `job:${j.id}`,
            kind: 'job' as const,
            kindLabel: 'Workflow Job',
            tone: j.status === 'DEAD_LETTER' ? ('danger' as const) : ('warning' as const),
            reference: j.tracking_ref || j.id.slice(0, 8),
            title: j.job_type,
            detail: j.last_error_code ? `Error: ${j.last_error_code}` : `${j.attempt_count} attempts`,
            statusLabel: j.status,
            timestamp: j.updated_at,
            trackingRef: j.tracking_ref,
            targetSection: 'jobs' as const,
          }))
        },
      },
    ]

    if (isSupervisor) {
      tasks.push(
        {
          name: 'Closure Reviews',
          run: async () => {
            const res = await fetchSupervisorReviewQueue('pending_review')
            return (res.items ?? []).map((item) => ({
              key: `closure:${item.id}`,
              kind: 'closure_review' as const,
              kindLabel: 'Closure Review',
              tone: 'warning' as const,
              reference: item.tracking_ref,
              title: item.title,
              detail: `${item.department_name || 'Department'} · ${item.priority}`,
              statusLabel: item.status_label,
              timestamp: item.updated_at,
              trackingRef: item.tracking_ref,
              targetSection: 'approvals' as const,
            }))
          },
        },
        {
          name: 'Citizen Disputes',
          run: async () => {
            const res = await fetchSupervisorDisputes('pending')
            return (res.items ?? []).map((item) => ({
              key: `dispute:${item.dispute_id}`,
              kind: 'dispute' as const,
              kindLabel: 'Dispute',
              tone: 'danger' as const,
              reference: item.tracking_ref,
              title: item.title,
              detail: item.dispute_reason,
              statusLabel: item.review_status,
              timestamp: item.created_at,
              trackingRef: item.tracking_ref,
              targetSection: 'disputes' as const,
            }))
          },
        },
        {
          name: 'AI Approvals',
          run: async () => {
            const res = await fetchStaffAiOverview()
            return (res.approvals ?? [])
              .filter((a) => a.status === 'PENDING')
              .map((a) => ({
                key: `approval:${a.id}`,
                kind: 'ai_approval' as const,
                kindLabel: 'AI Approval',
                tone: 'warning' as const,
                reference: a.tracking_ref || a.action_type,
                title: a.rationale || a.tool_name || a.action_type || 'Pending AI approval',
                detail: [a.department_name || a.department_id, a.action_type].filter(Boolean).join(' · ') || 'Supervisor approval required',
                statusLabel: a.status,
                timestamp: a.created_at,
                trackingRef: a.tracking_ref,
                targetSection: 'approvals' as const,
              }))
          },
        },
      )
    }

    const results = await Promise.allSettled(tasks.map((task) => task.run()))
    const seenKeys = new Set<string>()

    results.forEach((result, idx) => {
      if (result.status === 'fulfilled') {
        for (const item of result.value) {
          if (!seenKeys.has(item.key)) {
            seenKeys.add(item.key)
            collected.push(item)
          }
        }
      } else {
        failures.push({
          source: tasks[idx].name,
          reason: result.reason instanceof Error ? result.reason.message : 'Source unavailable',
        })
      }
    })

    collected.sort((a, b) => {
      const ta = a.timestamp ? Date.parse(a.timestamp) : 0
      const tb = b.timestamp ? Date.parse(b.timestamp) : 0
      return tb - ta
    })

    setFeedItems(collected)
    setFeedFailures(failures)
    setFeedLoading(false)
  }, [isSupervisor])

  useEffect(() => {
    if (section !== 'all') return
    const timer = window.setTimeout(() => {
      void loadUnifiedInboxFeeds()
    }, 0)
    return () => window.clearTimeout(timer)
  }, [section, loadUnifiedInboxFeeds])

  const selectorOptions = useMemo<ContextualOption[]>(() => {
    const base: ContextualOption[] = [
      { value: 'all', label: 'All Actionable' },
      { value: 'replies', label: 'Assigned & Citizen Replies' },
      { value: 'triage', label: 'Triage & Related Incidents' },
      { value: 'escalations', label: 'SLA Escalations' },
      { value: 'corrections', label: 'Corrections' },
      { value: 'mail', label: 'Department Mail' },
      { value: 'jobs', label: 'Job Recovery' },
    ]
    if (isSupervisor) {
      base.push(
        { value: 'approvals', label: 'Closure & AI Approvals' },
        { value: 'disputes', label: 'Citizen Disputes' },
      )
    }
    return base
  }, [isSupervisor])

  const columns: DataTableColumn<InboxActionItem>[] = useMemo(
    () => [
      {
        id: 'type',
        header: 'Work Type',
        renderCell: (row) => <StatusBadge label={row.kindLabel} tone={row.tone} />,
      },
      {
        id: 'ref',
        header: 'Reference',
        renderCell: (row) => (
          <span className="font-mono text-xs font-medium text-[var(--ls-ink)]">
            {row.reference}
          </span>
        ),
      },
      {
        id: 'subject',
        header: 'Summary',
        renderCell: (row) => (
          <div className="min-w-0 max-w-xl">
            <div className="truncate text-sm font-medium text-[var(--ls-ink)]">{row.title}</div>
            <div className="truncate text-xs text-[var(--ls-muted)]">{row.detail}</div>
          </div>
        ),
      },
      {
        id: 'status',
        header: 'State',
        renderCell: (row) => <StatusBadge label={row.statusLabel} tone={row.tone} />,
      },
      {
        id: 'updated',
        header: 'Activity',
        renderCell: (row) => (
          <span className="whitespace-nowrap text-xs text-[var(--ls-muted)] tabular-nums">
            {row.timestamp ? formatDateTime(row.timestamp) : 'Active'}
          </span>
        ),
      },
    ],
    [formatDateTime],
  )

  const handleRowActivate = (row: InboxActionItem) => {
    if (row.kind === 'mail') {
      setSection('mail')
      return
    }
    if (row.kind === 'job') {
      setSection('jobs')
      return
    }
    if (row.trackingRef) {
      void openGrievanceCase(row.trackingRef)
      return
    }
    setSection(row.targetSection)
  }

  return (
    <WorkspaceShell
      workspaceLabel={isSupervisor ? 'OFFICER & SUPERVISOR WORKSPACE' : 'OFFICER WORKSPACE'}
      breadcrumb="LOKSUNO / OFFICER / INBOX"
      title="Inbox"
      subtitle="Actionable items across your authorized queues. Select a source view or open any item."
      navItems={getOfficerNavItems('/officer', { isSupervisor })}
      userLabel={userEmail}
      onSignOut={() => void signOutAndRedirectToLogin()}
      showEmergencyCall={false}
      headerAction={
        section === 'all' ? (
          <Button
            size="sm"
            variant="secondary"
            loading={feedLoading}
            onClick={() => void loadUnifiedInboxFeeds()}
          >
            Refresh
          </Button>
        ) : undefined
      }
    >
      <div className="space-y-4">
        {officerContext ? (
          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3" aria-label={t('officerDashboard.metricsLabel')}>
            <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-4 py-3">
              <dt className="text-xs text-[var(--ls-muted)]">{t('officerDashboard.openAssignedCount')}</dt>
              <dd className="mt-1 text-xl font-bold text-[var(--ls-ink)]">
                {officerContext.assigned_open_count}
              </dd>
            </div>
            <div className="rounded-[var(--ls-radius-panel)] border border-amber-200 bg-amber-50 px-4 py-3">
              <dt className="text-xs text-amber-800">{t('officerDashboard.overdueAssignedCount')}</dt>
              <dd className="mt-1 text-xl font-bold text-amber-900">
                {officerContext.assigned_overdue_count}
              </dd>
            </div>
            <div className="rounded-[var(--ls-radius-panel)] border border-indigo-200 bg-indigo-50 px-4 py-3">
              <dt className="text-xs text-indigo-800">
                {t('officerDashboard.duplicateCoordinateCount')}
              </dt>
              <dd className="mt-1 text-xl font-bold text-indigo-900">
                {officerContext.duplicate_coordinate_count ?? 0}
              </dd>
            </div>
          </dl>
        ) : null}
        <Toolbar
          leading={
            <ContextualSelector
              label="Inbox source filter"
              value={section}
              options={selectorOptions}
              onChange={(next) => setSection(next as InboxSectionKey)}
            />
          }
          actions={
            <Button
              size="sm"
              variant="ghost"
              onClick={() => navigateSpa('/officer/grievances')}
            >
              Browse All Grievances
            </Button>
          }
        />

        {(section === 'all' || section === 'replies') && (
          <div className="space-y-3">
            {feedFailures.length > 0 && (
              <InlineNotice
                tone="warning"
                title="Some sources could not load"
                description={feedFailures.map((f) => `${f.source}: ${f.reason}`).join(' · ')}
              />
            )}

            {/* Mobile stacked card presentation preventing horizontal cutoff on 320px-430px */}
            {!feedLoading &&
            (section === 'replies'
              ? feedItems.filter((item) => item.kind === 'case_reply')
              : feedItems
            ).length > 0 ? (
              <ul
                aria-label="Unified actionable officer inbox cards"
                className="space-y-2 md:hidden"
              >
                {(section === 'replies'
                  ? feedItems.filter((item) => item.kind === 'case_reply')
                  : feedItems
                ).map((row) => (
                  <li key={`m-${row.key}`}>
                    <button
                      type="button"
                      onClick={() => handleRowActivate(row)}
                      className="w-full space-y-1.5 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-3 text-left transition-colors hover:bg-[var(--ls-hover)]"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <StatusBadge label={row.kindLabel} tone={row.tone} />
                        <StatusBadge label={row.statusLabel} tone={row.tone} />
                      </div>
                      <p className="text-sm font-medium text-[var(--ls-ink)] break-words">
                        {row.title}
                      </p>
                      <p className="text-xs text-[var(--ls-muted)] break-words">{row.detail}</p>
                      <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] text-[var(--ls-muted)]">
                        <span className="font-mono font-medium text-[var(--ls-ink)]">
                          {row.reference}
                        </span>
                        <span className="tabular-nums">
                          {row.timestamp ? formatDateTime(row.timestamp) : 'Active'}
                        </span>
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}

            <div
              className={
                !feedLoading &&
                (section === 'replies'
                  ? feedItems.filter((item) => item.kind === 'case_reply')
                  : feedItems
                ).length > 0
                  ? 'hidden md:block'
                  : 'block'
              }
            >
              <DataTable
                ariaLabel="Unified actionable officer inbox"
                columns={columns}
                rows={
                  section === 'replies'
                    ? feedItems.filter((item) => item.kind === 'case_reply')
                    : feedItems
                }
                getRowKey={(r) => r.key}
                onRowActivate={handleRowActivate}
                loading={feedLoading}
                loadingState={
                  <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6 text-xs text-[var(--ls-muted)]">
                    Checking authorized queues, escalations, corrections, and mail…
                  </div>
                }
                emptyState={
                  <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-8 text-center">
                    <p className="text-sm font-medium text-[var(--ls-ink)]">
                      No pending items in your inbox
                    </p>
                    <p className="mt-1 text-xs text-[var(--ls-muted)]">
                      Authorized triage items, SLA alerts, citizen corrections, and inbound emails appear here when action is needed.
                    </p>
                  </div>
                }
              />
            </div>
          </div>
        )}

        {section === 'triage' && (
          <div className="space-y-6">
            <StaffTriageQueueSection />
            <RelatedIncidentsReviewPanel
              onOpenGrievance={(ref) => {
                void openGrievanceCase(ref)
              }}
            />
          </div>
        )}

        {section === 'escalations' && <SlaEscalationPanel />}

        {section === 'corrections' && <OfficerCorrectionQueueSection />}

        {section === 'mail' && (
          <DepartmentEmailIntakePanel
            onOpenGrievance={(ref) => {
              void openGrievanceCase(ref)
            }}
          />
        )}

        {section === 'jobs' && (
          <OperationsControlPanel
            scope="department_staff"
            onOpenGrievance={(ref) => {
              void openGrievanceCase(ref)
            }}
          />
        )}

        {isSupervisor && section === 'approvals' && (
          <div className="space-y-6">
            <SupervisorReviewQueue />
            <SupervisorApprovalsSection
              onOpenGrievance={(ref) => {
                void openGrievanceCase(ref)
              }}
            />
          </div>
        )}

        {isSupervisor && section === 'disputes' && <SupervisorDisputesPanel />}
      </div>

      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        size="xl"
        title={selectedCase ? `${selectedCase.tracking_ref} · ${selectedCase.title}` : 'Case Review'}
        description="Inspect details, update status, reply to the citizen, or open full-screen case view."
      >
        {drawerLoading && (
          <div className="p-4 text-xs text-[var(--ls-muted)]">Loading grievance record…</div>
        )}
        {drawerError && (
          <InlineNotice tone="danger" title="Unable to open grievance" description={drawerError} />
        )}
        {!drawerLoading && !drawerError && selectedCase && (
          <div className="space-y-4">
            <div className="flex justify-end">
              <Button
                size="sm"
                variant="secondary"
                onClick={() =>
                  navigateSpa(
                    `/officer/grievances/${encodeURIComponent(selectedCase.tracking_ref)}`,
                  )
                }
              >
                Open Persistent Case URL
              </Button>
            </div>
            <OfficerCaseWorkspace
              item={selectedCase}
              onClose={() => setDrawerOpen(false)}
              onCaseUpdated={() => void loadUnifiedInboxFeeds()}
            />
          </div>
        )}
      </Drawer>
    </WorkspaceShell>
  )
}

export const OfficerInboxPage: React.FC<OfficerInboxPageProps> = ({ initialSection = 'all' }) => {
  return (
    <AccessibilityProvider>
      <LocaleProvider>
        <OfficerInboxContent initialSection={initialSection} />
      </LocaleProvider>
    </AccessibilityProvider>
  )
}
