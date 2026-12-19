import React from 'react'
import { Button, InlineNotice } from '../../components/ui'
import type { AdminSessionState } from './useAdminSessionGate'

export const AdminAuthStateView: React.FC<{
  auth: AdminSessionState
}> = ({ auth }) => {
  if (auth.status === 'checking') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--ls-canvas)] p-6">
        <p className="text-sm text-[var(--ls-muted)]">Verifying administrator session…</p>
      </div>
    )
  }

  if (auth.status === 'unauthenticated') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--ls-canvas)] p-6">
        <div className="w-full max-w-md space-y-4 rounded-[var(--ls-radius-lg)] border border-[var(--ls-border)] bg-[var(--ls-surface)] p-6 text-center">
          <h1 className="text-lg font-semibold text-[var(--ls-ink)]">
            Administrator Sign-In Required
          </h1>
          <p className="text-sm text-[var(--ls-muted)]">
            Sign in with a verified platform administrator account to open this workspace.
          </p>
          <a
            href="/admin/login"
            className="inline-flex items-center justify-center rounded-[var(--ls-radius-md)] bg-[var(--ls-brand-800)] px-4 py-2 text-xs font-medium text-white hover:bg-[var(--ls-brand-700)]"
          >
            Go to Admin Login
          </a>
        </div>
      </div>
    )
  }

  if (auth.status === 'forbidden') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--ls-canvas)] p-6">
        <div className="w-full max-w-md space-y-4 rounded-[var(--ls-radius-lg)] border border-[var(--ls-border)] bg-[var(--ls-surface)] p-6 text-center">
          <h1 className="text-lg font-semibold text-[var(--ls-danger)]">Access Denied</h1>
          <p className="text-sm text-[var(--ls-muted)]">
            {auth.errorMessage || 'This account does not have active platform administrator access.'}
          </p>
          <div className="flex flex-wrap justify-center gap-2">
            <Button variant="primary" size="sm" onClick={() => void auth.signOutToLogin()}>
              Sign out to Admin Login
            </Button>
            <a
              href="/portal"
              className="inline-flex items-center rounded-[var(--ls-radius-md)] border border-[var(--ls-border)] bg-[var(--ls-surface)] px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-alt)]"
            >
              Return to Citizen Portal
            </a>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[var(--ls-canvas)] p-6">
      <div className="w-full max-w-md space-y-4 rounded-[var(--ls-radius-lg)] border border-[var(--ls-border)] bg-[var(--ls-surface)] p-6">
        <h1 className="text-lg font-semibold text-[var(--ls-ink)]">
          Unable to Verify Administrator Session
        </h1>
        <InlineNotice
          tone="warning"
          title="Verification service unavailable"
          description={
            auth.errorMessage || 'A temporary connection or server error prevented verification.'
          }
        />
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" size="sm" onClick={auth.retry}>
            Retry verification
          </Button>
          <a
            href="/admin/login"
            className="inline-flex items-center rounded-[var(--ls-radius-md)] border border-[var(--ls-border)] bg-[var(--ls-surface)] px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-alt)]"
          >
            Admin Login
          </a>
        </div>
      </div>
    </div>
  )
}
