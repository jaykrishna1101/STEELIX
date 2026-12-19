import React, { useEffect, useRef, useState } from 'react'
import { AuthSplitShell } from '../../components/AuthSplitShell'
import { validateSafeReturnPath } from '../../routes/routeRegistry'
import {
  processAuthCallbackAndRestoreSession,
  signInWithEmailPassword,
  signInWithGoogle,
  signUpWithEmailPassword,
  subscribeCitizenAuthState,
} from '../../services/authService'
import {
  classifyRoleLookupError,
  resolveAuthenticatedPortalRole,
} from '../../services/roleResolution'

export { CitizenRegisterPage, EmailConfirmPage, ForgotPasswordPage } from './RegisterAndRecoveryPages'

const PENDING_RETURN_STORAGE_KEY = 'loksuno_pending_auth_return_to'

function savePendingReturnPath(candidate: string | null | undefined): void {
  if (typeof window === 'undefined') return
  const safe = validateSafeReturnPath(candidate)
  try {
    if (safe) {
      window.sessionStorage.setItem(PENDING_RETURN_STORAGE_KEY, safe)
    } else {
      window.sessionStorage.removeItem(PENDING_RETURN_STORAGE_KEY)
    }
  } catch {
    // ignore storage access issues
  }
}

function readPendingReturnPath(): string | null {
  if (typeof window === 'undefined') return null
  try {
    return window.sessionStorage.getItem(PENDING_RETURN_STORAGE_KEY)
  } catch {
    return null
  }
}

function clearPendingReturnPath(): void {
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.removeItem(PENDING_RETURN_STORAGE_KEY)
  } catch {
    // ignore
  }
}

export interface CitizenLoginPageProps {
  onRedirect?: (path: string) => void
  initialMode?: 'citizen' | 'officer'
  returnTo?: string
}

export const CitizenLoginPage: React.FC<CitizenLoginPageProps> = ({
  onRedirect,
  returnTo,
}) => {
  const [isSignUp, setIsSignUp] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [googleSubmitting, setGoogleSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [infoMsg, setInfoMsg] = useState<string | null>(null)
  const [needsVerificationPending, setNeedsVerificationPending] = useState(false)
  const manualSubmitInFlightRef = useRef(false)

  const navigateToDashboard = (path: string) => {
    if (onRedirect) {
      onRedirect(path)
    } else if (typeof window !== 'undefined') {
      window.location.assign(path)
    }
  }

  const resolvePostLoginRoute = async (): Promise<string | null> => {
    try {
      const role = await resolveAuthenticatedPortalRole()
      const searchCandidate =
        typeof window !== 'undefined'
          ? new URLSearchParams(window.location.search).get('returnTo')
          : null
      const storedCandidate = readPendingReturnPath()
      const safeReturn = validateSafeReturnPath(
        returnTo ?? searchCandidate ?? storedCandidate,
        role,
      )
      clearPendingReturnPath()
      if (safeReturn) {
        return safeReturn
      }
      if (role === 'admin') return '/admin'
      if (role === 'officer') return '/officer'
      return '/portal'
    } catch (err) {
      const classified = classifyRoleLookupError(err)
      setErrorMsg(
        `${classified.message} Please try signing in again instead of assuming citizen access.`,
      )
      return null
    }
  }

  useEffect(() => {
    let active = true

    const redirectAuthenticatedUser = async () => {
      const target = await resolvePostLoginRoute()
      if (!active || !target) return
      navigateToDashboard(target)
    }

    void processAuthCallbackAndRestoreSession().then((res) => {
      if (!active) return
      if (res.error) {
        setErrorMsg(res.error.message)
      }
      if (res.session?.isAuthenticated) {
        void redirectAuthenticatedUser()
      }
    })

    const unsubscribe = subscribeCitizenAuthState((nextSession) => {
      if (!active || manualSubmitInFlightRef.current) return
      if (nextSession?.isAuthenticated) {
        void redirectAuthenticatedUser()
      }
    })

    return () => {
      active = false
      unsubscribe()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErrorMsg(null)
    setInfoMsg(null)
    setNeedsVerificationPending(false)

    if (!email.trim() || !password) {
      setErrorMsg('Please enter both your email address and password.')
      return
    }

    if (isSignUp) {
      if (password.length < 6) {
        setErrorMsg('Password must be at least 6 characters long to meet account requirements.')
        return
      }
      if (password !== confirmPassword) {
        setErrorMsg('Passwords do not match. Please re-enter carefully.')
        return
      }
    }

    manualSubmitInFlightRef.current = true
    setSubmitting(true)
    try {
      if (isSignUp) {
        const res = await signUpWithEmailPassword(email, password)
        if (res.error) {
          setErrorMsg(res.error.message)
          return
        }
        if (res.needsConfirmation) {
          setNeedsVerificationPending(true)
          setInfoMsg(
            'Account created. Check your inbox and open the confirmation link in this browser to verify your email before signing in.',
          )
          setIsSignUp(false)
          setConfirmPassword('')
          return
        }
        if (res.session?.isAuthenticated) {
          const target = await resolvePostLoginRoute()
          if (target) {
            navigateToDashboard(target)
          }
        }
        return
      }

      const { session, error } = await signInWithEmailPassword(email, password)
      if (error || !session) {
        setErrorMsg(error?.message ?? 'Invalid email or password.')
        return
      }

      const target = await resolvePostLoginRoute()
      if (target) {
        navigateToDashboard(target)
      }
    } finally {
      manualSubmitInFlightRef.current = false
      setSubmitting(false)
    }
  }

  const handleGoogleLogin = async () => {
    setErrorMsg(null)
    setInfoMsg(null)
    setNeedsVerificationPending(false)
    setGoogleSubmitting(true)
    try {
      const searchCandidate =
        typeof window !== 'undefined'
          ? new URLSearchParams(window.location.search).get('returnTo')
          : null
      savePendingReturnPath(returnTo ?? searchCandidate)
      const res = await signInWithGoogle()
      if (!res.ok) {
        clearPendingReturnPath()
        setErrorMsg(res.error?.message ?? 'Unable to start Google sign-in.')
      }
    } finally {
      setGoogleSubmitting(false)
    }
  }

  return (
    <AuthSplitShell
      activePath="/login"
      asideTitle="Public services, made simpler."
      asideDescription="Report civic concerns and follow their progress in one place."
    >
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight text-[var(--ls-ink)]">
          {isSignUp ? 'Create Citizen Account' : 'Citizen Sign In'}
        </h1>
        <p className="text-sm text-[var(--ls-muted)]">
          {isSignUp
            ? 'Public sign-up creates citizen accounts only.'
            : 'Access your LokSuno citizen or department account.'}
        </p>
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="rounded-[var(--ls-radius-control)] border border-[var(--ls-state-danger-border)] bg-[var(--ls-state-danger-bg)] px-3.5 py-2.5 text-xs font-medium text-[var(--ls-state-danger-fg)]"
        >
          {errorMsg}
        </div>
      )}

      {infoMsg && (
        <div
          role="status"
          className="space-y-2 rounded-[var(--ls-radius-control)] border border-[var(--ls-state-info-border)] bg-[var(--ls-state-info-bg)] px-3.5 py-2.5 text-xs text-[var(--ls-state-info-fg)]"
        >
          <p className="font-medium">{infoMsg}</p>
          {needsVerificationPending ? (
            <a href="/auth/confirm?pending=1" className="inline-flex font-semibold underline">
              View email verification instructions →
            </a>
          ) : null}
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        <div className="space-y-1.5">
          <label htmlFor="auth-email" className="block text-sm font-medium text-[var(--ls-ink)]">
            Email address
          </label>
          <input
            id="auth-email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Enter your email"
            className="min-h-11 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3.5 py-2.5 text-sm text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] focus:border-[var(--ls-brand)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-focus)]/20"
          />
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label
              htmlFor="auth-password"
              className="block text-sm font-medium text-[var(--ls-ink)]"
            >
              Password
            </label>
            {!isSignUp ? (
              <a
                href="/forgot-password"
                className="text-xs font-medium text-[var(--ls-brand)] hover:underline"
              >
                Forgot password?
              </a>
            ) : null}
          </div>
          <div className="relative">
            <input
              id="auth-password"
              type={showPassword ? 'text' : 'password'}
              autoComplete={isSignUp ? 'new-password' : 'current-password'}
              required
              minLength={isSignUp ? 6 : undefined}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={isSignUp ? 'Create a password (min 6 characters)' : 'Enter your password'}
              className="min-h-11 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3.5 py-2.5 pr-16 text-sm text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] focus:border-[var(--ls-brand)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-focus)]/20"
            />
            <button
              type="button"
              onClick={() => setShowPassword((prev) => !prev)}
              aria-label={showPassword ? 'Hide password' : 'Show password'}
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded px-2 py-1 text-xs font-medium text-[var(--ls-muted)] hover:text-[var(--ls-ink)]"
            >
              {showPassword ? 'Hide' : 'Show'}
            </button>
          </div>
        </div>

        {isSignUp ? (
          <div className="space-y-1.5">
            <label
              htmlFor="auth-confirm-password"
              className="block text-sm font-medium text-[var(--ls-ink)]"
            >
              Confirm password
            </label>
            <input
              id="auth-confirm-password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="new-password"
              required
              minLength={6}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Repeat your password"
              className="min-h-11 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3.5 py-2.5 text-sm text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] focus:border-[var(--ls-brand)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-focus)]/20"
            />
            <p className="text-xs text-[var(--ls-muted)]">
              Use at least 6 characters matching your authentication policy.
            </p>
          </div>
        ) : null}

        <button
          type="submit"
          disabled={submitting || googleSubmitting}
          className="min-h-11 w-full rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2.5 text-sm font-semibold text-[var(--ls-on-brand)] transition-colors hover:bg-[var(--ls-brand-hover)] disabled:opacity-60"
        >
          {submitting
            ? 'Please wait...'
            : isSignUp
              ? 'Create Citizen Account'
              : 'Sign In'}
        </button>
      </form>

      <div className="flex items-center gap-3 text-xs text-[var(--ls-muted)]">
        <span className="h-px flex-1 bg-[var(--ls-divider)]" aria-hidden="true" />
        <span>or</span>
        <span className="h-px flex-1 bg-[var(--ls-divider)]" aria-hidden="true" />
      </div>

      <button
        type="button"
        disabled={googleSubmitting || submitting}
        onClick={() => void handleGoogleLogin()}
        className="flex min-h-11 w-full items-center justify-center gap-2.5 rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-4 py-2.5 text-sm font-medium text-[var(--ls-ink)] transition-colors hover:bg-[var(--ls-hover)] disabled:opacity-60"
      >
        <svg viewBox="0 0 48 48" className="h-4.5 w-4.5" aria-hidden="true">
          <path
            fill="#EA4335"
            d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"
          />
          <path
            fill="#4285F4"
            d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"
          />
          <path
            fill="#FBBC05"
            d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"
          />
          <path
            fill="#34A853"
            d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"
          />
        </svg>
        <span>{googleSubmitting ? 'Connecting to Google...' : 'Continue with Google'}</span>
      </button>

      <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs text-[var(--ls-muted)]">
        <p>
          {isSignUp ? 'Already have an account?' : 'New to LokSuno?'}{' '}
          <button
            type="button"
            onClick={() => {
              setIsSignUp((prev) => !prev)
              setErrorMsg(null)
              setInfoMsg(null)
              setNeedsVerificationPending(false)
            }}
            className="font-semibold text-[var(--ls-brand)] hover:underline"
          >
            {isSignUp ? 'Sign In' : 'Create account'}
          </button>
        </p>
        <a href="/admin/login" className="font-medium text-[var(--ls-ink-secondary)] hover:underline">
          Administrator sign-in
        </a>
      </div>
    </AuthSplitShell>
  )
}
