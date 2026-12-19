import React, { useCallback, useEffect, useState } from 'react'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import {
  ContextualSelector,
  Drawer,
  InlineNotice,
  Toolbar,
  type ContextualOption,
} from '../../components/ui'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import { LocaleProvider } from '../../i18n/LocaleContext'
import {
  getCurrentCitizenSession,
  signOutAndRedirectToLogin,
  subscribeCitizenAuthState,
} from '../../services/authService'
import { fetchOfficerGrievanceDetail } from '../../services/loksunoApi'
import type { OfficerQueueCaseCardItem } from '../../types/officer'
import { navigateSpa } from '../ai-support/tourEngine'
import { fetchStaffAiOverview } from '../department-ai/api'
import { OperationsControlPanel } from '../department-ai/components/OperationsControlPanel'
import { RelatedIncidentsReviewPanel } from '../department-ai/components/RelatedIncidentsReviewPanel'
import {
  SupervisorApprovalsSection,
  SupervisorWorkAndDelegationSection,
} from '../department-ai/components/SupervisorOverviewPanels'
import type { StaffSupervisorOverviewResponse } from '../department-ai/types'
import { SupervisorDisputesPanel, SupervisorReviewQueue } from '../supervisor-review'
import { OfficerCaseWorkspace } from './OfficerCaseWorkspace'
import { getOfficerNavItems } from './officerNav'
import { OfficerWorkloadDashboard } from './OfficerWorkloadDashboard'

export type TeamSectionKey = 'workload' | 'reviews' | 'approvals' | 'operations'

const TEAM_OPTIONS: ContextualOption[] = [
  { value: 'workload', label: 'Workload & Assignments' },
  { value: 'reviews', label: 'Closure, Disputes & Links' },
  { value: 'approvals', label: 'AI Approvals & Delegations' },
  { value: 'operations', label: 'Run & Job Recovery' },
]

function mapSectionFromUrl(initialSection: TeamSectionKey): TeamSectionKey {
  if (typeof window === 'undefined') return initialSection
  const params = new URLSearchParams(window.location.search)
  const raw = (params.get('view') ?? params.get('tab') ?? '').trim().toLowerCase()
  if (raw === 'reviews' || raw === 'disputes' || raw === 'incidents') return 'reviews'
  if (raw === 'approvals' || raw === 'delegation' || raw === 'ai') return 'approvals'
  if (raw === 'operations' || raw === 'jobs') return 'operations'
  if (raw === 'workload') return 'workload'
  if (window.location.pathname.startsWith('/officer/ai-supervisor')) return 'approvals'
  return initialSection
}

export interface OfficerTeamPageProps {
  initialSection?: TeamSectionKey
}

const OfficerTeamContent: React.FC<OfficerTeamPageProps> = ({
  initialSection = 'workload',
}) => {
  const [section, setSection] = useState<TeamSectionKey>(() => mapSectionFromUrl(initialSection))
  const [userEmail, setUserEmail] = useState<string | null>(null)
  const [overview, setOverview] = useState<StaffSupervisorOverviewResponse | null>(null)
  const [overviewLoading, setOverviewLoading] = useState(false)
  const [feedback, setFeedback] = useState<{ kind: 'error' | 'notice'; text: string } | null>(null)

  const [drawerOpen, setDrawerOpen] = useState(false)
  const [drawerLoading, setDrawerLoading] = useState(false)
  const [drawerError, setDrawerError] = useState<string | null>(null)
  const [selectedCase, setSelectedCase] = useState<OfficerQueueCaseCardItem | null>(null)

  useEffect(() => {
    let active = true
    void Promise.resolve(getCurrentCitizenSession()).then((s) => {
      if (active) setUserEmail(s?.email ?? null)
    })
    const unsub = subscribeCitizenAuthState((s) => {
      if (active) setUserEmail(s?.email ?? null)
    })
    return () => {
      active = false
      if (typeof unsub === 'function') unsub()
    }
  }, [])

  const loadApprovalsOverview = useCallback(async () => {
    setOverviewLoading(true)
    try {
      const data = await fetchStaffAiOverview()
      setOverview(data)
    } catch (err) {
      setFeedback({
        kind: 'error',
        text: err instanceof Error ? err.message : 'Unable to load supervisor approvals.',
      })
    } finally {
      setOverviewLoading(false)
    }
  }, [])

  useEffect(() => {
    if (section !== 'approvals') return
    const timer = window.setTimeout(() => {
      void loadApprovalsOverview()
    }, 0)
    return () => window.clearTimeout(timer)
  }, [section, loadApprovalsOverview])

  const openGrievance = useCallback(async (trackingRefOrId: string) => {
    setDrawerOpen(true)
    setDrawerLoading(true)
    setDrawerError(null)
    try {
      const detail = await fetchOfficerGrievanceDetail(trackingRefOrId)
      setSelectedCase({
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
      })
    } catch (err) {
      setSelectedCase(null)
      setDrawerError(err instanceof Error ? err.message : 'Unable to load case detail.')
    } finally {
      setDrawerLoading(false)
    }
  }, [])

  return (
    <WorkspaceShell
      workspaceLabel="DEPARTMENT SUPERVISOR WORKSPACE"
      breadcrumb="LOKSUNO / OFFICER / TEAM"
      title="Team"
      subtitle="Department workload distribution, closure and dispute reviews, AI action approvals, cross-department delegations, and workflow recovery."
      navItems={getOfficerNavItems('/officer/team', { isSupervisor: true })}
      userLabel={userEmail}
      onSignOut={() => void signOutAndRedirectToLogin()}
      showEmergencyCall={false}
    >
      <div className="space-y-4">
        <Toolbar
          leading={
            <ContextualSelector
              label="Supervisor Team view"
              value={section}
              options={TEAM_OPTIONS}
              onChange={(next) => setSection(next as TeamSectionKey)}
            />
          }
        />

        {feedback && (
          <InlineNotice
            tone={feedback.kind === 'error' ? 'danger' : 'success'}
            title={feedback.kind === 'error' ? 'Action failed' : 'Updated'}
            description={feedback.text}
            onDismiss={() => setFeedback(null)}
          />
        )}

        {section === 'workload' && (
          <OfficerWorkloadDashboard embedded activeNavPath="/officer/team" />
        )}

        {section === 'reviews' && (
          <div className="space-y-6">
            <SupervisorReviewQueue />
            <SupervisorDisputesPanel />
            <RelatedIncidentsReviewPanel
              onOpenGrievance={(ref) => {
                void openGrievance(ref)
              }}
            />
          </div>
        )}

        {section === 'approvals' && (
          <div className="space-y-6">
            <SupervisorApprovalsSection
              overview={overview}
              loading={overviewLoading}
              onRefresh={loadApprovalsOverview}
              onOpenGrievance={(ref) => {
                void openGrievance(ref)
              }}
            />
            <SupervisorWorkAndDelegationSection
              overview={overview}
              loading={overviewLoading}
              onRefresh={loadApprovalsOverview}
              onOpenGrievance={(ref) => {
                void openGrievance(ref)
              }}
              onFeedback={setFeedback}
            />
          </div>
        )}

        {section === 'operations' && (
          <OperationsControlPanel
            scope="department_staff"
            onOpenGrievance={(ref) => {
              void openGrievance(ref)
            }}
            onChanged={loadApprovalsOverview}
          />
        )}
      </div>

      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        size="xl"
        title={selectedCase ? `${selectedCase.tracking_ref} · ${selectedCase.title}` : 'Case Review'}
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
              <button
                type="button"
                onClick={() =>
                  navigateSpa(
                    `/officer/grievances/${encodeURIComponent(selectedCase.tracking_ref)}`,
                  )
                }
                className="rounded border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)]"
              >
                Open Full Case Page
              </button>
            </div>
            <OfficerCaseWorkspace
              item={selectedCase}
              onClose={() => setDrawerOpen(false)}
              onCaseUpdated={() => {
                if (section === 'approvals') void loadApprovalsOverview()
              }}
            />
          </div>
        )}
      </Drawer>
    </WorkspaceShell>
  )
}

export const OfficerTeamPage: React.FC<OfficerTeamPageProps> = ({ initialSection = 'workload' }) => (
  <AccessibilityProvider>
    <LocaleProvider>
      <OfficerTeamContent initialSection={initialSection} />
    </LocaleProvider>
  </AccessibilityProvider>
)
