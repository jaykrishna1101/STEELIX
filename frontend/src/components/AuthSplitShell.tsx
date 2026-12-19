import React from 'react'
import { useLocale } from '../i18n/localeContextState'
import { PublicLayout } from '../layouts/PublicLayout'
import { PublicCivicIllustration } from './PublicCivicIllustration'

export interface AuthSplitShellProps {
  activePath: string
  asideTitle: string
  asideDescription: string
  showShieldBadge?: boolean
  children: React.ReactNode
}

/**
 * Shared two-pane authentication layout wrapping PublicLayout(variant="auth")
 * so Sign In, Create Account, Email Confirm, Password Recovery, Invite Activation,
 * and Admin Login share consistent tokens, minimal utility chrome, and responsive clarity.
 */
export const AuthSplitShell: React.FC<AuthSplitShellProps> = ({
  activePath,
  asideTitle,
  asideDescription,
  showShieldBadge = false,
  children,
}) => {
  const { t } = useLocale()
  return (
  <PublicLayout activePath={activePath} variant="auth" showAuthActions={false}>
    <div className="mx-auto grid w-full max-w-[1440px] flex-1 grid-cols-1 lg:grid-cols-12">
      {/* Left context illustration panel (desktop only) */}
      <aside
        aria-label={t('publicNav.serviceOverviewAria')}
        className="hidden flex-col justify-center border-r border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] px-10 py-12 lg:col-span-6 lg:flex"
      >
        <div className="mx-auto w-full max-w-md space-y-6">
          <PublicCivicIllustration />
          <div className="space-y-2">
            <h2 className="text-2xl font-semibold tracking-tight text-[var(--ls-ink)]">
              {asideTitle}
            </h2>
            <p className="text-sm leading-relaxed text-[var(--ls-muted)]">{asideDescription}</p>
          </div>
        </div>
      </aside>

      {/* Right focused form column */}
      <div className="flex items-center justify-center px-4 py-8 sm:px-8 lg:col-span-6 lg:py-12">
        <div className="w-full max-w-[440px] space-y-5">
          {showShieldBadge ? (
            <div className="inline-flex h-10 w-10 items-center justify-center rounded-full border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] text-[var(--ls-brand)]">
              <svg
                viewBox="0 0 24 24"
                className="h-5 w-5"
                fill="none"
                stroke="currentColor"
                strokeWidth={1.75}
                aria-hidden="true"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M12 3l7 3v5c0 5-3 8.5-7 10-4-1.5-7-5-7-10V6l7-3Z"
                />
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M9.5 12l1.8 1.8L15 10"
                />
              </svg>
            </div>
          ) : null}
          {children}
        </div>
      </div>
    </div>
  </PublicLayout>
  )
}
