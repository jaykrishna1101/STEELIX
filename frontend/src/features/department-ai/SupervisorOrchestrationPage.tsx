import React, { useCallback, useEffect, useState } from 'react'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { navigateSpa } from '../ai-support/tourEngine'
import { getOfficerNavItems } from '../officer-portal/officerNav'
import { fetchStaffAiOverview } from './api'
import { DepartmentEmailIntakePanel } from './components/DepartmentEmailIntakePanel'
import { OperationsControlPanel } from './components/OperationsControlPanel'
import { RelatedIncidentsReviewPanel } from './components/RelatedIncidentsReviewPanel'
import {
  SupervisorApprovalsSection,
  SupervisorWorkAndDelegationSection,
} from './components/SupervisorOverviewPanels'
import type { StaffSupervisorOverviewResponse } from './types'

const SupervisorOrchestrationContent: React.FC = () => {
  const [overview, setOverview] = useState<StaffSupervisorOverviewResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const refreshOverview = useCallback(async () => {
    try {
      const data = await fetchStaffAiOverview()
      setOverview(data)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load AI supervisor workspace.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    fetchStaffAiOverview()
      .then((data) => {
        if (!active) return
        setOverview(data)
        setError(null)
      })
      .catch((err) => {
        if (!active) return
        setError(err instanceof Error ? err.message : 'Unable to load AI supervisor workspace.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  const openGrievance = (ref: string) => {
    navigateSpa(`/officer/grievances/${encodeURIComponent(ref)}`)
  }

  return (
    <WorkspaceShell
      workspaceLabel="DEPARTMENT SUPERVISOR WORKSPACE"
      breadcrumb="LOKSUNO / OFFICER / SUPERVISOR AI"
      title="Supervisor AI, Approvals & Task Orchestration"
      subtitle="Authorize approval-gated AI proposals, delegate cross-department verification tasks, and audit every execution step."
      navItems={getOfficerNavItems('/officer/team', { isSupervisor: true })}
      showEmergencyCall={false}
    >
      <div className="space-y-6">
        {error ? (
          <div role="alert" className="rounded-lg border border-rose-300 bg-rose-50 px-4 py-3 text-xs text-rose-900">
            {error}
          </div>
        ) : null}

        {notice ? (
          <div role="status" className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-xs text-emerald-900">
            {notice}
          </div>
        ) : null}

        <SupervisorApprovalsSection
          overview={overview}
          loading={loading}
          onRefresh={refreshOverview}
          onOpenGrievance={openGrievance}
        />

        <SupervisorWorkAndDelegationSection
          overview={overview}
          loading={loading}
          onRefresh={refreshOverview}
          onOpenGrievance={openGrievance}
          onFeedback={(msg) => {
            if (msg.kind === 'error') {
              setError(msg.text)
              setNotice(null)
            } else {
              setNotice(msg.text)
              setError(null)
            }
          }}
        />

        <DepartmentEmailIntakePanel
          onOpenGrievance={openGrievance}
          onRefreshOverview={refreshOverview}
        />

        <RelatedIncidentsReviewPanel onOpenGrievance={openGrievance} />

        <OperationsControlPanel
          scope="department_staff"
          onOpenGrievance={openGrievance}
          onChanged={refreshOverview}
        />

        {overview && overview.execution_events.length > 0 && (
          <section className="rounded-lg border border-[var(--ls-border)] bg-white p-5 space-y-3">
            <h2 className="text-sm font-semibold text-[var(--ls-ink)] tabular-nums">
              Persisted Execution Events ({overview.execution_events.length})
            </h2>
            <ol className="space-y-1.5 text-xs text-[var(--ls-muted)]">
              {overview.execution_events.slice(-15).map((ev) => (
                <li
                  key={ev.seq_id}
                  className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-1 last:border-b-0"
                >
                  <span>
                    <strong className="text-[var(--ls-ink)]">{ev.event_type}</strong> ({ev.actor_kind})
                  </span>
                  <span className="tabular-nums">{new Date(ev.occurred_at).toLocaleString()}</span>
                </li>
              ))}
            </ol>
          </section>
        )}
      </div>
    </WorkspaceShell>
  )
}

export const SupervisorOrchestrationPage: React.FC = () => (
  <AccessibilityProvider>
    <LocaleProvider>
      <SupervisorOrchestrationContent />
    </LocaleProvider>
  </AccessibilityProvider>
)
