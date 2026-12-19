import React, { useState } from 'react'
import { AuthSplitShell } from '../../components/AuthSplitShell'
import { verifyAdminMe } from '../../services/adminApi'
import { signInWithEmailPassword, signOutCitizenSession } from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'

export interface AdminLoginPageProps {
  onSuccessNavigate?: (path: string) => void
}

export const AdminLoginPage: React.FC<AdminLoginPageProps> = ({ onSuccessNavigate }) => {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErrorMessage(null)

    if (!email.trim() || !password) {
      setErrorMessage('Please enter both your administrator email and password.')
      return
    }

    setSubmitting(true)
    try {
      const { session, error } = await signInWithEmailPassword(email, password)
      if (error || !session) {
        setErrorMessage(error?.message ?? 'Invalid email or password.')
        return
      }

      try {
        await verifyAdminMe()
      } catch (err) {
        await signOutCitizenSession()
        if (err instanceof LokSunoApiError && err.status === 403) {
          setErrorMessage('This account does not have active platform administrator privileges.')
          return
        }
        setErrorMessage(
          err instanceof Error ? err.message : 'Unable to verify administrator privileges.',
        )
        return
      }

      if (onSuccessNavigate) {
        onSuccessNavigate('/admin')
      } else if (typeof window !== 'undefined') {
        window.location.assign('/admin')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthSplitShell
      activePath="/admin/login"
      showShieldBadge={true}
      asideTitle="Platform administration"
      asideDescription="Manage LokSuno securely. Access is restricted to authorised platform administrators."
    >
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight text-[var(--ls-ink)]">Admin Login</h1>
        <p className="text-sm text-[var(--ls-muted)]">
          For authorised platform administrators. Public accounts cannot register here.
        </p>
      </div>

      <form className="space-y-4" onSubmit={handleSubmit} noValidate>
        {errorMessage && (
          <div
            role="alert"
            className="rounded-[var(--ls-radius-control)] border border-[var(--ls-state-danger-border)] bg-[var(--ls-state-danger-bg)] px-3.5 py-2.5 text-xs font-medium text-[var(--ls-state-danger-fg)]"
          >
            {errorMessage}
          </div>
        )}

        <div className="space-y-1.5">
          <label htmlFor="admin-email" className="block text-sm font-medium text-[var(--ls-ink)]">
            Email address
          </label>
          <input
            id="admin-email"
            name="email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Administrator email"
            className="min-h-11 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3.5 py-2.5 text-sm text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] focus:border-[var(--ls-brand)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-focus)]/20"
          />
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label
              htmlFor="admin-password"
              className="block text-sm font-medium text-[var(--ls-ink)]"
            >
              Password
            </label>
            <a
              href="/forgot-password"
              className="text-xs font-medium text-[var(--ls-brand)] hover:underline"
            >
              Forgot password?
            </a>
          </div>
          <div className="relative">
            <input
              id="admin-password"
              name="password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              className="min-h-11 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3.5 py-2.5 pr-16 text-sm text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] focus:border-[var(--ls-brand)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-focus)]/20"
            />
            <button
              type="button"
              onClick={() => setShowPassword((prev) => !prev)}
              aria-pressed={showPassword}
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded px-2 py-1 text-xs font-medium text-[var(--ls-muted)] hover:text-[var(--ls-ink)]"
            >
              {showPassword ? 'Hide' : 'Show'}
            </button>
          </div>
        </div>

        <button
          type="submit"
          disabled={submitting}
          className="min-h-11 w-full rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2.5 text-sm font-semibold text-[var(--ls-on-brand)] transition-colors hover:bg-[var(--ls-brand-hover)] disabled:opacity-60"
        >
          {submitting ? 'Signing in...' : 'Login'}
        </button>
      </form>

      <div className="pt-1">
        <a href="/" className="text-xs font-medium text-[var(--ls-brand)] hover:underline">
          ← Return to public website
        </a>
      </div>
    </AuthSplitShell>
  )
}
