import React, { useEffect, useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import { validateSafeReturnPath } from '../../routes/routeRegistry'
import {
  processAuthCallbackAndRestoreSession,
  signOutAndRedirectToLogin,
  subscribeCitizenAuthState,
} from '../../services/authService'
import { fetchMyProfile, LokSunoApiError } from '../../services/loksunoApi'
import {
  classifyRoleLookupError,
  resolveAuthenticatedPortalRole,
} from '../../services/roleResolution'
import { navigateSpa } from '../ai-support/tourEngine'
import { CitizenLoginPage } from '../public/AuthPages'

type CitizenGuardState =
  | 'checking'
  | 'authorized'
  | 'unauthenticated'
  | 'incomplete_profile'
  | 'wrong_portal'
  | 'error'

export interface CitizenRouteGuardProps {
  children: React.ReactNode
  currentPath?: string
}

export const CitizenRouteGuard: React.FC<CitizenRouteGuardProps> = ({
  children,
  currentPath,
}) => {
  const { t } = useLocale()
  const [guardState, setGuardState] = useState<CitizenGuardState>('checking')
  const [redirectTarget, setRedirectTarget] = useState<'/admin' | '/officer'>('/officer')
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [retryToken, setRetryToken] = useState(0)

  const resolvedReturnTo = (() => {
    if (currentPath) {
      return validateSafeReturnPath(currentPath, 'citizen') ?? '/portal'
    }
    if (typeof window !== 'undefined') {
      return (
        validateSafeReturnPath(`${window.location.pathname}${window.location.search}`, 'citizen') ??
        '/portal'
      )
    }
    return '/portal'
  })()

  useEffect(() => {
    let active = true
    let requestEpoch = 0

    const verifyCitizenAccess = async () => {
      const epoch = ++requestEpoch
      setGuardState('checking')
      setErrorMessage(null)

      const res = await processAuthCallbackAndRestoreSession()
      if (!active || epoch !== requestEpoch) return
      if (!res.session?.isAuthenticated) {
        setGuardState('unauthenticated')
        return
      }

      const params =
        typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : null
      const citizenViewIntent = params?.get('view') === 'citizen'

      try {
        const portalRole = await resolveAuthenticatedPortalRole()
        if (!active || epoch !== requestEpoch) return

        if (portalRole === 'admin' && !citizenViewIntent) {
          setRedirectTarget('/admin')
          setGuardState('wrong_portal')
          navigateSpa('/admin')
          return
        }
        if (portalRole === 'officer' && !citizenViewIntent) {
          setRedirectTarget('/officer')
          setGuardState('wrong_portal')
          navigateSpa('/officer')
          return
        }

        const profile = await fetchMyProfile()
        if (!active || epoch !== requestEpoch) return

        if (!profile.profile_complete) {
          setGuardState('incomplete_profile')
          return
        }

        setGuardState('authorized')
      } catch (err) {
        if (!active || epoch !== requestEpoch) return
        if (err instanceof LokSunoApiError && err.status === 401) {
          setGuardState('unauthenticated')
          return
        }
        const classified = classifyRoleLookupError(err)
        if (classified.kind === 'unauthenticated') {
          setGuardState('unauthenticated')
          return
        }
        setErrorMessage(classified.message)
        setGuardState('error')
      }
    }

    void verifyCitizenAccess()
    const unsubscribe = subscribeCitizenAuthState((nextSession) => {
      if (!active) return
      if (!nextSession?.isAuthenticated) {
        requestEpoch += 1
        setGuardState('unauthenticated')
      } else {
        void verifyCitizenAccess()
      }
    })

    return () => {
      active = false
      unsubscribe()
    }
  }, [retryToken])

  if (guardState === 'checking' || guardState === 'wrong_portal') {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex min-h-screen items-center justify-center bg-[var(--ls-canvas)] p-6 text-sm text-[var(--ls-muted)]"
      >
        {guardState === 'wrong_portal'
          ? `Redirecting to ${redirectTarget === '/admin' ? 'Admin' : 'Officer'} workspace...`
          : 'Verifying citizen portal session...'}
      </div>
    )
  }

  if (guardState === 'unauthenticated') {
    return (
      <div className="min-h-screen bg-[var(--ls-canvas)]">
        <div className="mx-auto max-w-md px-4 pt-6 text-center text-xs text-[var(--ls-muted)]">
          {'Sign in required to access private citizen grievance tools and settings.'}
        </div>
        <CitizenLoginPage
          returnTo={resolvedReturnTo}
          onRedirect={(target) => {
            navigateSpa(target)
          }}
        />
      </div>
    )
  }

  if (guardState === 'incomplete_profile') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--ls-canvas)] p-6">
        <section
          role="region"
          aria-label={t('profile.firstTimeTitle')}
          className="w-full max-w-md space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6 text-center shadow-xs"
        >
          <h1 className="text-lg font-semibold text-[var(--ls-ink)]">
            {'Complete Your Citizen Profile First'}
          </h1>
          <p className="text-sm text-[var(--ls-muted)]">
            {'Please finish required citizen onboarding before opening assistant tools, grievance maps, or account privacy settings.'}
          </p>
          <div className="flex justify-center gap-3">
            <a
              href="/portal/setup"
              onClick={(e) => {
                e.preventDefault()
                navigateSpa('/portal/setup')
              }}
              className="rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2 text-sm font-medium text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
            >
              {'Complete Profile Setup'}
            </a>
            <button
              type="button"
              onClick={() => void signOutAndRedirectToLogin()}
              className="rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-4 py-2 text-sm font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
            >
              {t('nav.signOut')}
            </button>
          </div>
        </section>
      </div>
    )
  }

  if (guardState === 'error') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--ls-canvas)] p-6">
        <section
          role="alert"
          className="w-full max-w-md space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-state-warning-border)] bg-[var(--ls-surface)] p-6 text-center shadow-xs"
        >
          <h1 className="text-lg font-semibold text-[var(--ls-ink)]">
            {'Unable to Verify Citizen Access'}
          </h1>
          <p className="text-sm text-[var(--ls-muted)]">
            {errorMessage || 'Authorization service did not respond cleanly. Please retry.'}
          </p>
          <div className="flex justify-center gap-3">
            <button
              type="button"
              onClick={() => setRetryToken((prev) => prev + 1)}
              className="rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2 text-sm font-medium text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
            >
              {t('common.retry')}
            </button>
            <button
              type="button"
              onClick={() => void signOutAndRedirectToLogin()}
              className="rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-4 py-2 text-sm font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
            >
              {t('nav.signOut')}
            </button>
          </div>
        </section>
      </div>
    )
  }

  return <>{children}</>
}
