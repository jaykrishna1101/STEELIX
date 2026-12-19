import React, { useEffect, useState } from 'react'
import { AuthSplitShell } from '../../components/AuthSplitShell'
import { getSupabaseClient } from '../../lib/supabaseClient'
import {
  processAuthCallbackAndRestoreSession,
  signUpWithEmailPassword,
  updateRecoveredPassword,
} from '../../services/authService'

export const CitizenRegisterPage: React.FC = () => {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [createdMsg, setCreatedMsg] = useState<string | null>(null)
  const [needsConfirmation, setNeedsConfirmation] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErrorMsg(null)
    setCreatedMsg(null)
    setNeedsConfirmation(false)
    if (!email.trim() || !password) {
      setErrorMsg('Please enter both your email address and a password.')
      return
    }
    if (password.length < 6) {
      setErrorMsg('Password must be at least 6 characters long to meet account requirements.')
      return
    }
    if (password !== confirmPassword) {
      setErrorMsg('Passwords do not match. Please re-enter carefully.')
      return
    }
    setSubmitting(true)
    try {
      const res = await signUpWithEmailPassword(email, password)
      if (res.error) {
        setErrorMsg(res.error.message)
        return
      }
      if (res.session?.isAuthenticated && typeof window !== 'undefined') {
        window.location.assign('/portal')
        return
      }
      setNeedsConfirmation(Boolean(res.needsConfirmation))
      setCreatedMsg(
        res.needsConfirmation
          ? 'Check your email and open the confirmation link in this browser to verify your account.'
          : 'Account created. You can now sign in with your email and password.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthSplitShell
      activePath="/register"
      asideTitle="Public services, made simpler."
      asideDescription="Report civic concerns and follow their progress in one place."
    >
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight text-[var(--ls-ink)]">
          Create Citizen Account
        </h1>
        <p className="text-sm text-[var(--ls-muted)]">
          Public registration creates citizen accounts only and never grants officer or
          administrator roles.
        </p>
      </div>

      {createdMsg ? (
        <div
          role="status"
          className="space-y-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-state-info-border)] bg-[var(--ls-state-info-bg)] p-4 text-sm text-[var(--ls-state-info-fg)]"
        >
          <p className="font-semibold">
            {needsConfirmation ? 'Email verification pending' : 'Account created'}
          </p>
          <p className="text-xs leading-relaxed">{createdMsg}</p>
          <div className="flex flex-wrap gap-3 pt-1 text-xs">
            <a href="/login" className="font-semibold underline">
              Go to Sign In →
            </a>
            {needsConfirmation ? (
              <a href="/auth/confirm?pending=1" className="font-medium underline">
                Verification guidance
              </a>
            ) : null}
          </div>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          {errorMsg && (
            <div
              role="alert"
              className="rounded-[var(--ls-radius-control)] border border-[var(--ls-state-danger-border)] bg-[var(--ls-state-danger-bg)] px-3.5 py-2.5 text-xs font-medium text-[var(--ls-state-danger-fg)]"
            >
              {errorMsg}
            </div>
          )}

          <div className="space-y-1.5">
            <label
              htmlFor="register-email"
              className="block text-sm font-medium text-[var(--ls-ink)]"
            >
              Email address
            </label>
            <input
              id="register-email"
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
            <label
              htmlFor="register-password"
              className="block text-sm font-medium text-[var(--ls-ink)]"
            >
              Password
            </label>
            <div className="relative">
              <input
                id="register-password"
                type={showPassword ? 'text' : 'password'}
                required
                minLength={6}
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Create a password (min 6 characters)"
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

          <div className="space-y-1.5">
            <label
              htmlFor="register-confirm-password"
              className="block text-sm font-medium text-[var(--ls-ink)]"
            >
              Confirm password
            </label>
            <input
              id="register-confirm-password"
              type={showPassword ? 'text' : 'password'}
              required
              minLength={6}
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Repeat your password"
              className="min-h-11 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3.5 py-2.5 text-sm text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] focus:border-[var(--ls-brand)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-focus)]/20"
            />
            <p className="text-xs text-[var(--ls-muted)]">
              Use a password that meets the current account policy (at least 6 characters).
            </p>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="min-h-11 w-full rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2.5 text-sm font-semibold text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)] disabled:opacity-60"
          >
            {submitting ? 'Creating account...' : 'Create account'}
          </button>
        </form>
      )}

      <p className="text-xs text-[var(--ls-muted)]">
        Already registered?{' '}
        <a href="/login" className="font-semibold text-[var(--ls-brand)] hover:underline">
          Sign in
        </a>
      </p>
    </AuthSplitShell>
  )
}

export const EmailConfirmPage: React.FC = () => {
  const [confirmState, setConfirmState] = useState<'verifying' | 'confirmed' | 'pending' | 'error'>(
    () => {
      if (typeof window === 'undefined') return 'pending'
      const params = new URLSearchParams(window.location.search)
      const hash = window.location.hash
      const hasTokenOrError =
        params.has('code') ||
        params.has('token_hash') ||
        params.has('error') ||
        params.has('error_code') ||
        hash.includes('access_token=') ||
        hash.includes('error=')
      return hasTokenOrError ? 'verifying' : 'pending'
    },
  )
  const [statusMessage, setStatusMessage] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    const hasPendingOnly =
      typeof window !== 'undefined' &&
      new URLSearchParams(window.location.search).get('pending') === '1' &&
      !new URLSearchParams(window.location.search).has('code') &&
      !new URLSearchParams(window.location.search).has('token_hash') &&
      !window.location.hash.includes('access_token=')

    if (hasPendingOnly) {
      return undefined
    }

    void processAuthCallbackAndRestoreSession().then((res) => {
      if (!active) return
      if (res.error) {
        setConfirmState('error')
        setStatusMessage(res.error.message)
        return
      }
      if (res.session?.isAuthenticated) {
        setConfirmState('confirmed')
        setStatusMessage('Your email verification succeeded and your session is active.')
        return
      }
      setConfirmState('pending')
      setStatusMessage(
        'Open the confirmation link sent to your email address in this browser to complete verification.',
      )
    })

    return () => {
      active = false
    }
  }, [])

  return (
    <AuthSplitShell
      activePath="/auth/confirm"
      asideTitle="Public services, made simpler."
      asideDescription="Verify your email address to activate citizen grievance tracking and notifications."
    >
      <div className="space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6">
        <p className="text-xs font-medium uppercase tracking-wider text-[var(--ls-muted)]">
          Email verification
        </p>

        {confirmState === 'verifying' && (
          <div role="status" className="space-y-2">
            <h1 className="text-2xl font-semibold text-[var(--ls-ink)]">
              Verifying confirmation link...
            </h1>
            <p className="text-sm text-[var(--ls-muted)]">
              Checking your verification token with the authentication service.
            </p>
          </div>
        )}

        {confirmState === 'confirmed' && (
          <div role="status" className="space-y-3">
            <h1 className="text-2xl font-semibold text-[var(--ls-ink)]">Email confirmed</h1>
            <p className="text-sm text-[var(--ls-muted)]">
              {statusMessage ??
                'Your account is verified. Continue to your portal to report or track grievances.'}
            </p>
            <div className="pt-1">
              <a
                href="/portal"
                className="inline-flex min-h-10 items-center rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2 text-sm font-semibold text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
              >
                Continue to LokSuno →
              </a>
            </div>
          </div>
        )}

        {confirmState === 'pending' && (
          <div className="space-y-3">
            <h1 className="text-2xl font-semibold text-[var(--ls-ink)]">Verification pending</h1>
            <p className="text-sm text-[var(--ls-muted)]">
              {statusMessage ??
                'Open the verification link sent to your email address in the same browser to confirm your account.'}
            </p>
            <div className="flex flex-wrap gap-3 pt-1 text-xs">
              <a
                href="/login"
                className="font-semibold text-[var(--ls-brand)] hover:underline"
              >
                Return to Sign In →
              </a>
              <a href="/register" className="font-medium text-[var(--ls-muted)] hover:underline">
                Register a different email
              </a>
            </div>
          </div>
        )}

        {confirmState === 'error' && (
          <div role="alert" className="space-y-3">
            <h1 className="text-2xl font-semibold text-[var(--ls-state-danger-fg)]">
              Verification link expired or invalid
            </h1>
            <p className="text-sm text-[var(--ls-muted)]">
              {statusMessage ??
                'This confirmation link is invalid or has expired. Sign in or register again to request a fresh confirmation email.'}
            </p>
            <div className="flex flex-wrap gap-3 pt-1">
              <a
                href="/login"
                className="inline-flex min-h-10 items-center rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2 text-sm font-semibold text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
              >
                Back to Sign In
              </a>
              <a
                href="/register"
                className="inline-flex min-h-10 items-center rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] px-4 py-2 text-sm font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
              >
                Create account
              </a>
            </div>
          </div>
        )}
      </div>
    </AuthSplitShell>
  )
}

export const ForgotPasswordPage: React.FC = () => {
  const [email, setEmail] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showNewPassword, setShowNewPassword] = useState(false)
  const [recoveryReady, setRecoveryReady] = useState(false)
  const [isInviteFlow] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false
    return (
      window.location.search.includes('type=invite') || window.location.hash.includes('type=invite')
    )
  })
  const [passwordUpdated, setPasswordUpdated] = useState(false)
  const [sending, setSending] = useState(false)
  const [statusMsg, setStatusMsg] = useState<string | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    const hasResetSignal =
      typeof window !== 'undefined' &&
      (window.location.search.includes('mode=reset') ||
        window.location.search.includes('recovery=1') ||
        window.location.search.includes('type=recovery') ||
        window.location.hash.includes('type=recovery') ||
        window.location.search.includes('type=invite') ||
        window.location.hash.includes('type=invite') ||
        window.location.pathname.startsWith('/reset-password'))

    void processAuthCallbackAndRestoreSession().then((res) => {
      if (!active) return
      if (res.error) {
        setErrorMsg(res.error.message)
        return
      }
      if (
        res.callbackOutcome === 'password_recovery' ||
        (hasResetSignal && res.session?.isAuthenticated)
      ) {
        setRecoveryReady(true)
        setErrorMsg(null)
      }
    })

    const client = getSupabaseClient()
    const sub = client?.auth.onAuthStateChange((event) => {
      if (!active) return
      if (event === 'PASSWORD_RECOVERY') {
        setRecoveryReady(true)
        setErrorMsg(null)
      }
    })

    return () => {
      active = false
      sub?.data.subscription.unsubscribe()
    }
  }, [])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setStatusMsg(null)
    setErrorMsg(null)
    const client = getSupabaseClient()
    if (!client) {
      setErrorMsg('Supabase authentication is not configured in this environment.')
      return
    }
    if (!email.trim()) {
      setErrorMsg('Please enter your email address.')
      return
    }
    setSending(true)
    try {
      const { error } = await client.auth.resetPasswordForEmail(email.trim().toLowerCase(), {
        redirectTo: `${window.location.origin}/auth/callback?recovery=1`,
      })
      if (error) {
        setErrorMsg(error.message)
      } else {
        setStatusMsg('If an account exists for that email, a recovery link has been sent.')
      }
    } finally {
      setSending(false)
    }
  }

  const handlePasswordUpdate = async (e: React.FormEvent) => {
    e.preventDefault()
    setErrorMsg(null)
    setStatusMsg(null)
    if (newPassword.length < 8) {
      setErrorMsg('New password must be at least 8 characters long.')
      return
    }
    if (newPassword !== confirmPassword) {
      setErrorMsg('Passwords do not match. Please re-enter carefully.')
      return
    }
    setSending(true)
    try {
      const res = await updateRecoveredPassword(newPassword)
      if (!res.ok) {
        setErrorMsg(
          res.error?.message ?? 'Unable to update password. Please request a fresh recovery link.',
        )
        return
      }
      setPasswordUpdated(true)
      setStatusMsg('Your password has been updated. You can now sign in with your new password.')
    } finally {
      setSending(false)
    }
  }

  const headingText = recoveryReady
    ? 'Set New Password'
    : 'Reset Password / Account Recovery'

  return (
    <AuthSplitShell
      activePath="/forgot-password"
      asideTitle={isInviteFlow ? 'Staff invitation onboarding' : 'Account recovery'}
      asideDescription={
        isInviteFlow
          ? 'Set a password for your invited LokSuno staff account to access your assigned department workspace.'
          : 'Recover access to your registered citizen, officer, or administrator account.'
      }
    >
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight text-[var(--ls-ink)]">
          {headingText}
        </h1>
        {recoveryReady && isInviteFlow ? (
          <p className="text-sm text-[var(--ls-muted)]">
            Complete your invited officer onboarding by choosing an 8+ character password.
          </p>
        ) : null}
      </div>

      <div className="space-y-4">
        {recoveryReady ? (
          passwordUpdated ? (
            <div className="space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-state-success-border)] bg-[var(--ls-state-success-bg)] p-5">
              <p role="status" className="text-sm font-medium text-[var(--ls-state-success-fg)]">
                {statusMsg}
              </p>
              <a
                href="/login"
                className="inline-flex min-h-10 items-center rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-5 py-2 text-sm font-semibold text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
              >
                Continue to Sign In
              </a>
            </div>
          ) : (
            <form onSubmit={handlePasswordUpdate} className="space-y-4">
              <div className="space-y-1.5">
                <label
                  htmlFor="recovery-new-password"
                  className="block text-sm font-medium text-[var(--ls-ink)]"
                >
                  New password
                </label>
                <div className="relative">
                  <input
                    id="recovery-new-password"
                    type={showNewPassword ? 'text' : 'password'}
                    required
                    minLength={8}
                    autoComplete="new-password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Minimum 8 characters"
                    className="min-h-11 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3.5 py-2.5 pr-16 text-sm text-[var(--ls-ink)] focus:border-[var(--ls-brand)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-focus)]/20"
                  />
                  <button
                    type="button"
                    onClick={() => setShowNewPassword((prev) => !prev)}
                    aria-label={showNewPassword ? 'Hide password' : 'Show password'}
                    className="absolute right-2 top-1/2 -translate-y-1/2 rounded px-2 py-1 text-xs font-medium text-[var(--ls-muted)] hover:text-[var(--ls-ink)]"
                  >
                    {showNewPassword ? 'Hide' : 'Show'}
                  </button>
                </div>
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="recovery-confirm-password"
                  className="block text-sm font-medium text-[var(--ls-ink)]"
                >
                  Confirm new password
                </label>
                <input
                  id="recovery-confirm-password"
                  type={showNewPassword ? 'text' : 'password'}
                  required
                  minLength={8}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter your new password"
                  className="min-h-11 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3.5 py-2.5 text-sm text-[var(--ls-ink)] focus:border-[var(--ls-brand)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-focus)]/20"
                />
              </div>

              {errorMsg && (
                <p role="alert" className="text-xs font-medium text-[var(--ls-state-danger-fg)]">
                  {errorMsg}
                </p>
              )}

              <button
                type="submit"
                disabled={sending}
                className="min-h-11 w-full rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2.5 text-sm font-semibold text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)] disabled:opacity-60"
              >
                {sending
                  ? 'Updating password...'
                  : isInviteFlow
                    ? 'Activate Account'
                    : 'Update Password'}
              </button>
            </form>
          )
        ) : (
          <>
            <div className="space-y-1.5 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-4 text-xs leading-relaxed text-[var(--ls-muted)]">
              <p className="font-semibold text-[var(--ls-ink)]">Account recovery guidance:</p>
              <ul className="list-disc space-y-1 pl-5">
                <li>
                  <strong className="text-[var(--ls-ink)]">Citizens:</strong> Enter your registered
                  email to request a password reset link.
                </li>
                <li>
                  <strong className="text-[var(--ls-ink)]">Staff / Admin:</strong> Use the recovery
                  form below or contact the Municipal IT Helpdesk if your invite expired.
                </li>
              </ul>
            </div>

            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-1.5">
                <label
                  htmlFor="recovery-email"
                  className="block text-sm font-medium text-[var(--ls-ink)]"
                >
                  Email address
                </label>
                <input
                  id="recovery-email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="Enter your registered email address"
                  className="min-h-11 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3.5 py-2.5 text-sm text-[var(--ls-ink)] focus:border-[var(--ls-brand)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-focus)]/20"
                />
              </div>

              {errorMsg && (
                <p role="alert" className="text-xs font-medium text-[var(--ls-state-danger-fg)]">
                  {errorMsg}
                </p>
              )}

              {statusMsg && (
                <p role="status" className="text-xs font-medium text-[var(--ls-state-success-fg)]">
                  {statusMsg}
                </p>
              )}

              <button
                type="submit"
                disabled={sending}
                className="min-h-11 w-full rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2.5 text-sm font-semibold text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)] disabled:opacity-60"
              >
                {sending ? 'Sending...' : 'Send Recovery Link'}
              </button>
            </form>
          </>
        )}

        <div className="pt-1 text-center">
          <a
            href="/login"
            className="text-xs font-semibold text-[var(--ls-brand)] hover:underline"
          >
            ← Back to Sign In
          </a>
        </div>
      </div>
    </AuthSplitShell>
  )
}
