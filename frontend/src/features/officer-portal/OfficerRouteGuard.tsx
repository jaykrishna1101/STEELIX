import React, { useEffect, useState } from 'react'
import type { StaffRole } from '../officer-dashboard/types'
import { CitizenLoginPage } from '../public/AuthPages'
import { OfficerShellSkeleton } from './OfficerSkeleton'
import {
  processAuthCallbackAndRestoreSession,
  signOutAndRedirectToLogin,
  subscribeCitizenAuthState,
  type AuthActionError,
} from '../../services/authService'
import { fetchOfficerWorkQueue, LokSunoApiError } from '../../services/loksunoApi'
import {
  StaffScopeContext,
  useStaffScope,
  type StaffScopeValue,
} from '../../services/staffScopeContext'

type GuardState =
  | 'checking'
  | 'authorized'
  | 'unauthenticated'
  | 'forbidden'
  | 'network_error'
  | 'server_error'

function deriveStaffScope(
  actorUserId: string,
  staffRoles: string[] | undefined,
  permittedDepartments: StaffScopeValue['permittedDepartments'],
): StaffScopeValue {
  const roleSet = new Set<string>([
    ...(staffRoles ?? []).map((role) => role.toLowerCase()),
    ...(permittedDepartments ?? []).map((dept) => (dept.role ?? '').toLowerCase()),
  ])
  const isAdmin = roleSet.has('admin') || roleSet.has('platform_admin')
  const isSupervisor = isAdmin || roleSet.has('supervisor') || roleSet.has('dept_supervisor')
  const primaryRole: StaffRole = isAdmin ? 'admin' : isSupervisor ? 'supervisor' : 'officer'

  return {
    actorUserId,
    primaryRole,
    isSupervisor,
    isAdmin,
    assignments: (permittedDepartments ?? []).map((dept) => ({
      assignment_id: `${dept.department_id}:${dept.jurisdiction_id ?? 'all'}`,
      role: (dept.role?.toLowerCase() === 'admin'
        ? 'admin'
        : dept.role?.toLowerCase() === 'supervisor'
          ? 'supervisor'
          : 'officer') as StaffRole,
      department_id: dept.department_id,
      department_code: dept.department_code,
      department_name: dept.department_name,
      jurisdiction_id: dept.jurisdiction_id,
      jurisdiction_name: dept.jurisdiction_name,
      is_active: true,
    })),
    permittedDepartments: permittedDepartments ?? [],
  }
}

/**
 * Route-level RBAC guard for all `/officer/*` routes.
 * Blocks unauthenticated users and normal citizens BEFORE rendering any
 * Officer Workspace shell, navigation links, filters, or case content,
 * and distinguishes network/server failures from 403/401.
 */
export const OfficerRouteGuard: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [guardState, setGuardState] = useState<GuardState>('checking')
  const [errorDetail, setErrorDetail] = useState<string | null>(null)
  const [retryToken, setRetryToken] = useState(0)
  const [staffScope, setStaffScope] = useState<StaffScopeValue>({
    actorUserId: '',
    primaryRole: 'officer',
    isSupervisor: false,
    isAdmin: false,
    assignments: [],
    permittedDepartments: [],
  })
  const [, setAuthCallbackError] = useState<AuthActionError | null>(null)

  useEffect(() => {
    let active = true
    let requestEpoch = 0

    const checkAccess = async () => {
      const epoch = ++requestEpoch
      setGuardState('checking')
      setErrorDetail(null)

      const res = await processAuthCallbackAndRestoreSession()
      if (!active || epoch !== requestEpoch) return
      if (res.callbackOutcome === 'error' && res.error) {
        setAuthCallbackError(res.error)
      }
      if (!res.session?.isAuthenticated) {
        setGuardState('unauthenticated')
        return
      }
      try {
        const queue = await fetchOfficerWorkQueue({ limit: 1, offset: 0 })
        if (!active || epoch !== requestEpoch) return
        setStaffScope(
          deriveStaffScope(
            queue.actor_user_id || res.session.userId || '',
            queue.staff_roles,
            queue.permitted_departments,
          ),
        )
        setGuardState('authorized')
      } catch (err) {
        if (!active || epoch !== requestEpoch) return
        if (err instanceof LokSunoApiError) {
          if (err.status === 401) {
            setGuardState('unauthenticated')
          } else if (err.status === 403) {
            setGuardState('forbidden')
          } else if (err.status === 0) {
            setErrorDetail(err.message)
            setGuardState('network_error')
          } else {
            setErrorDetail(err.message)
            setGuardState('server_error')
          }
        } else {
          setErrorDetail(
            err instanceof Error ? err.message : 'Unable to verify officer authorization.',
          )
          setGuardState('network_error')
        }
      }
    }

    void checkAccess()
    const unsubscribe = subscribeCitizenAuthState((nextSession) => {
      if (!active) return
      if (!nextSession?.isAuthenticated) {
        requestEpoch += 1
        setGuardState('unauthenticated')
      } else {
        void checkAccess()
      }
    })
    return () => {
      active = false
      unsubscribe()
    }
  }, [retryToken])

  if (guardState === 'checking') {
    return <OfficerShellSkeleton label="Verifying officer access..." />
  }

  if (guardState === 'unauthenticated') {
    return (
      <div className="min-h-screen bg-[var(--ls-canvas)]">
        <div className="mx-auto max-w-md px-4 pt-6 text-center text-xs text-[var(--ls-muted)]">
          Officer sign-in required to access the Municipal Officer Portal.
        </div>
        <CitizenLoginPage initialMode="officer" />
      </div>
    )
  }

  if (guardState === 'network_error' || guardState === 'server_error') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--ls-canvas)] p-6">
        <section
          role="alert"
          className="w-full max-w-md space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-state-warning-border)] bg-[var(--ls-surface)] p-6 text-center shadow-xs"
        >
          <h1 className="text-lg font-semibold text-[var(--ls-ink)]">
            {guardState === 'network_error'
              ? 'Unable to Reach Officer Service'
              : 'Officer Verification Unavailable'}
          </h1>
          <p className="text-sm text-[var(--ls-muted)]">
            {errorDetail ||
              'We could not verify your municipal officer permissions right now. Your role was not downgraded.'}
          </p>
          <div className="flex justify-center gap-3">
            <button
              type="button"
              onClick={() => setRetryToken((prev) => prev + 1)}
              className="rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2 text-sm font-medium text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
            >
              Retry
            </button>
            <button
              type="button"
              onClick={() => void signOutAndRedirectToLogin()}
              className="rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-4 py-2 text-sm font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
            >
              Sign Out
            </button>
          </div>
        </section>
      </div>
    )
  }

  if (guardState === 'forbidden') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--ls-canvas)] p-6">
        <section
          role="alert"
          className="w-full max-w-md space-y-4 rounded-lg border border-red-300 bg-[var(--ls-surface)] p-6 text-center shadow-xs"
        >
          <h1 className="ls-serif text-xl font-bold text-[var(--ls-brand-800)]">
            Officer Access Denied
          </h1>
          <p className="text-sm text-[var(--ls-muted)]">
            Your account does not have an active municipal officer assignment. Normal citizen
            accounts cannot access the Officer Portal.
          </p>
          <div className="flex justify-center gap-3">
            <a
              href="/"
              className="rounded-md border border-[var(--ls-border)] bg-white px-4 py-2 text-sm font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-brand-50)]"
            >
              Return to Citizen Portal
            </a>
            <button
              type="button"
              onClick={() => void signOutAndRedirectToLogin()}
              className="rounded-md bg-[var(--ls-brand-800)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--ls-brand-700)]"
            >
              Sign Out
            </button>
          </div>
        </section>
      </div>
    )
  }

  return <StaffScopeContext.Provider value={staffScope}>{children}</StaffScopeContext.Provider>
}

export const SupervisorRouteGuard: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const scope = useStaffScope()

  if (!scope.isSupervisor) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--ls-canvas)] p-6">
        <section
          role="alert"
          className="w-full max-w-md space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-state-warning-border)] bg-[var(--ls-surface)] p-6 text-center shadow-xs"
        >
          <h1 className="text-lg font-semibold text-[var(--ls-ink)]">
            Supervisor Access Required
          </h1>
          <p className="text-sm text-[var(--ls-muted)]">
            This team management and orchestration view is restricted to verified department
            supervisors.
          </p>
          <div className="flex justify-center gap-3">
            <a
              href="/officer"
              className="rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2 text-sm font-medium text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
            >
              Return to Officer Inbox
            </a>
          </div>
        </section>
      </div>
    )
  }

  return <>{children}</>
}
