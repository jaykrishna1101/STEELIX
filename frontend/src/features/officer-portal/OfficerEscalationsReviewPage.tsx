import React, { useContext, useState } from 'react'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { mapOfficerReviewTab } from '../../routes/routeRegistry'
import { StaffScopeContext } from '../../services/staffScopeContext'
import { navigateSpa } from '../ai-support/tourEngine'
import { RelatedIncidentsReviewPanel } from '../department-ai/components/RelatedIncidentsReviewPanel'
import { StaffTriageQueueSection } from '../department-ai/components/StaffTriageQueueSection'
import { SupervisorApprovalsSection } from '../department-ai/components/SupervisorOverviewPanels'
import { SlaEscalationPanel } from '../sla-escalation'
import { SupervisorDisputesPanel, SupervisorReviewQueue } from '../supervisor-review'
import { OfficerCorrectionQueueSection } from './OfficerCorrectionQueuePage'
import { getOfficerNavItems } from './officerNav'

export type ReviewTab =
  | 'triage'
  | 'escalations'
  | 'closure_disputes'
  | 'corrections'
  | 'ai_approvals'
  | 'related_incidents'

const REVIEW_TABS: Array<[ReviewTab, string]> = [
  ['triage', 'Triage & Routing'],
  ['escalations', 'SLA Escalations'],
  ['closure_disputes', 'Closure & Disputes'],
  ['corrections', 'Citizen Corrections'],
  ['ai_approvals', 'AI Approvals'],
  ['related_incidents', 'Related Incidents'],
]

export interface OfficerEscalationsReviewPageProps {
  initialTab?: ReviewTab
}

const OfficerEscalationsReviewContent: React.FC<OfficerEscalationsReviewPageProps> = ({
  initialTab = 'triage',
}) => {
  const staffScope = useContext(StaffScopeContext)
  const showSupervisorTabs = staffScope === null || staffScope.isSupervisor
  const visibleTabs = showSupervisorTabs
    ? REVIEW_TABS
    : REVIEW_TABS.filter(([key]) => key !== 'closure_disputes' && key !== 'ai_approvals')

  const navItems = getOfficerNavItems('/officer')
  const [activeTab, setActiveTab] = useState<ReviewTab>(() => {
    if (typeof window === 'undefined') return initialTab
    const params = new URLSearchParams(window.location.search)
    const tabParam = params.get('tab') ?? params.get('view')
    const mapped = tabParam ? mapOfficerReviewTab(tabParam) : initialTab
    if (!showSupervisorTabs && (mapped === 'closure_disputes' || mapped === 'ai_approvals')) {
      return 'triage'
    }
    return mapped
  })

  const openGrievance = (ref: string) => {
    navigateSpa(`/officer/grievances/${encodeURIComponent(ref)}`)
  }

  return (
    <WorkspaceShell
      workspaceLabel="OFFICER & SUPERVISOR WORKSPACE"
      breadcrumb="LOKSUNO / OFFICER / REVIEWS & ESCALATIONS"
      title="Reviews, Approvals & SLA Escalations"
      subtitle="Unified queue for classification triage, SLA breach escalations, closure/dispute reviews, citizen record corrections, AI action approvals, and related incident links."
      navItems={navItems}
      showEmergencyCall={false}
    >
      <div className="space-y-5">
        <div
          className="flex flex-wrap gap-2 border-b border-[var(--ls-border)] pb-3"
          role="tablist"
          aria-label="Review queue sections"
        >
          {visibleTabs.map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={activeTab === key}
              onClick={() => setActiveTab(key)}
              className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                activeTab === key
                  ? 'bg-[#14213d] text-white'
                  : 'border border-[var(--ls-border)] bg-white text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {activeTab === 'triage' && <StaffTriageQueueSection />}
        {activeTab === 'escalations' && <SlaEscalationPanel />}
        {activeTab === 'closure_disputes' && (
          <div className="space-y-6">
            <SupervisorReviewQueue />
            <SupervisorDisputesPanel />
          </div>
        )}
        {activeTab === 'corrections' && <OfficerCorrectionQueueSection />}
        {activeTab === 'ai_approvals' && (
          <SupervisorApprovalsSection onOpenGrievance={openGrievance} />
        )}
        {activeTab === 'related_incidents' && (
          <RelatedIncidentsReviewPanel onOpenGrievance={openGrievance} />
        )}
      </div>
    </WorkspaceShell>
  )
}

export const OfficerEscalationsReviewPage: React.FC<OfficerEscalationsReviewPageProps> = ({
  initialTab,
}) => {
  return (
    <AccessibilityProvider>
      <LocaleProvider>
        <OfficerEscalationsReviewContent initialTab={initialTab} />
      </LocaleProvider>
    </AccessibilityProvider>
  )
}
