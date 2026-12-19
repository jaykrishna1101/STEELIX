import React from 'react'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import { Button, InlineNotice, StatusBadge } from '../../components/ui'
import { navigateSpa } from '../ai-support/tourEngine'
import { AdminAuthStateView } from './AdminAuthGate'
import { getAdminNavItems } from './adminNav'
import { useAdminSessionGate } from './useAdminSessionGate'

export const AdminSettingsPage: React.FC = () => {
  const auth = useAdminSessionGate()

  if (auth.status !== 'authorized') {
    return <AdminAuthStateView auth={auth} />
  }

  return (
    <WorkspaceShell
      workspaceLabel="LokSuno Administration"
      navAriaLabel="Administration navigation"
      navItems={getAdminNavItems('/admin/settings')}
      title="Administrator Settings"
      subtitle="Session scope, appearance, language, and account utilities."
      userLabel={auth.email}
      onSignOut={() => void auth.signOutToLogin()}
      showEmergencyCall={false}
    >
      <div className="space-y-4">
        <section className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-[var(--ls-ink)]">Active Session Scope</h2>
              <p className="text-xs text-[var(--ls-muted)]">{auth.email || auth.userId}</p>
            </div>
            <StatusBadge label="Platform Administrator" tone="info" />
          </div>

          <InlineNotice
            tone="info"
            description="Platform administrator access covers People, Departments, AI Employees, Operations, and Governance. Individual grievance case workflows require a separate active departmental staff assignment."
          />

          <div className="flex flex-wrap gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => navigateSpa('/admin/operations')}>
              Go to Operations
            </Button>
            <Button variant="danger" size="sm" onClick={() => void auth.signOutToLogin()}>
              Sign out
            </Button>
          </div>
        </section>
      </div>
    </WorkspaceShell>
  )
}

