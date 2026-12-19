import React, { useEffect, useId, useRef, useState } from 'react'
import { EmergencyCallButton } from '../components/EmergencyCallButton'
import { NandedSkylineArtwork } from '../components/NandedSkylineArtwork'
import { useLocale } from '../i18n/localeContextState'
import { PublicLayout } from '../layouts/PublicLayout'
import {
  isAuthServiceAvailable,
  sendCitizenMagicLink,
  type AuthActionError,
} from '../services/authService'
import { MailIcon } from './Icons'

interface CitizenAuthPanelProps {
  isVerifyingCallback: boolean
  callbackError: AuthActionError | null
  onClearAuthFeedback: () => void
  compactAuthOnly?: boolean
}

const FEATURED_SERVICES = [
  {
    slug: 'water-supply',
    title: 'Water Supply',
    desc: 'Report water supply disruptions, low pressure, leakages, or damaged pipelines.',
  },
  {
    slug: 'roads-transport',
    title: 'Roads & Potholes',
    desc: 'Report potholes, road damage, or unsafe stretches within city wards.',
  },
  {
    slug: 'sanitation',
    title: 'Garbage & Cleanliness',
    desc: 'Report garbage accumulation, missed collection, or cleanliness issues in public areas.',
  },
  {
    slug: 'street-lighting',
    title: 'Street Lighting',
    desc: 'Report non-working street lights, dark stretches, or lighting maintenance needs.',
  },
  {
    slug: 'environment',
    title: 'Parks & Public Spaces',
    desc: 'Report issues in parks, gardens, and other public spaces like maintenance or damage.',
  },
]

const renderServiceIcon = (slug: string) => {
  switch (slug) {
    case 'roads-transport':
      return (
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth={1.75} aria-hidden="true">
          <path d="M4 20 8 4M20 20l-4-16M12 6v3M12 12v3M12 18v2" strokeLinecap="round" />
        </svg>
      )
    case 'sanitation':
      return (
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth={1.75} aria-hidden="true">
          <path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14M10 10v6M14 10v6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      )
    case 'water-supply':
      return (
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth={1.75} aria-hidden="true">
          <path d="M12 3s6 6.8 6 11a6 6 0 1 1-12 0c0-4.2 6-11 6-11z" />
        </svg>
      )
    case 'street-lighting':
      return (
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth={1.75} aria-hidden="true">
          <path d="M9 21V7a4 4 0 0 1 8 0v1h-3" strokeLinecap="round" />
          <path d="M6 21h6" strokeLinecap="round" />
        </svg>
      )
    default:
      return (
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth={1.75} aria-hidden="true">
          <path d="M12 21v-6M12 15a5 5 0 0 1-5-5c0-2.5 2-4.5 5-6 3 1.5 5 3.5 5 6a5 5 0 0 1-5 5z" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      )
  }
}

export const CitizenAuthPanel: React.FC<CitizenAuthPanelProps> = ({
  isVerifyingCallback,
  callbackError,
  onClearAuthFeedback,
  compactAuthOnly = false,
}) => {
  const { t, tDynamic, isGoogleTranslated, googleTranslateUnavailable } = useLocale()
  const [email, setEmail] = useState('')
  const [sentToEmail, setSentToEmail] = useState<string | null>(null)
  const [isSending, setIsSending] = useState(false)
  const [localError, setLocalError] = useState<AuthActionError | null>(null)
  const [cooldownSeconds, setCooldownSeconds] = useState(0)

  const emailId = useId()
  const introId = useId()
  const errorId = useId()
  const emailInputRef = useRef<HTMLInputElement | null>(null)

  const authConfigured = isAuthServiceAvailable()
  const activeError = localError ?? callbackError

  useEffect(() => {
    if (cooldownSeconds <= 0) return
    const timer = window.setInterval(() => {
      setCooldownSeconds((prev) => (prev <= 1 ? 0 : prev - 1))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [cooldownSeconds])

  const formatAuthError = (error: AuthActionError): string => {
    const vars =
      error.code === 'rate_limited'
        ? { seconds: error.cooldownSeconds ?? 60 }
        : undefined
    return tDynamic(`auth.errors.${error.code}`, vars, error.message)
  }

  const triggerMagicLink = async (targetEmail: string) => {
    onClearAuthFeedback()
    setLocalError(null)
    setIsSending(true)
    try {
      const result = await sendCitizenMagicLink(targetEmail)
      if (!result.ok) {
        setLocalError(result.error ?? null)
        if (result.error?.code === 'rate_limited' && result.error.cooldownSeconds) {
          setCooldownSeconds(result.error.cooldownSeconds)
        }
        emailInputRef.current?.focus()
        return
      }
      setSentToEmail(result.normalizedEmail)
      setCooldownSeconds(60)
    } finally {
      setIsSending(false)
    }
  }

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    await triggerMagicLink(email)
  }

  const renderCheckEmailPrompt = (address: string) => {
    const template = t('auth.checkEmailPrompt', { email: '__EMAIL__' })
    const [before, after = ''] = template.split('__EMAIL__')
    return (
      <>
        {before}
        <span translate="no" className="notranslate font-semibold text-[var(--ls-ink)]">
          {address}
        </span>
        {after}
      </>
    )
  }

  const describedByIds = [introId, activeError ? errorId : null].filter(Boolean).join(' ')

  const authCard = (
    <div className="w-full rounded-lg border border-[var(--ls-border-strong)]/45 bg-[var(--ls-surface)] p-6 shadow-xs sm:p-7">
      <div className="border-b border-[var(--ls-border)] pb-3.5">
        <h1
          translate="no"
          className="notranslate ls-serif text-2xl font-bold tracking-tight text-[var(--ls-brand-800)]"
        >
          {t('brand.name')}
        </h1>
        <p className="mt-0.5 text-sm font-medium text-[var(--ls-muted)]">{t('brand.subtitle')}</p>
      </div>

      <div className="mt-4 space-y-4">
        {isGoogleTranslated ? (
          <p
            role="status"
            aria-live="polite"
            className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-brand-50)] px-3 py-2 text-xs text-[var(--ls-muted)]"
          >
            {googleTranslateUnavailable
              ? t('languageSelector.googleTranslateUnavailable')
              : t('languageSelector.googleTranslateActive')}
          </p>
        ) : null}

        {isVerifyingCallback && !activeError ? (
          <div role="status" aria-live="polite" className="flex items-start gap-3 py-2">
            <MailIcon className="mt-0.5 h-5 w-5 shrink-0 text-[var(--ls-brand-800)]" />
            <div>
              <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
                {t('auth.verifyingTitle')}
              </h2>
              <p className="mt-1 text-sm text-[var(--ls-muted)]">{t('auth.verifyingDescription')}</p>
            </div>
          </div>
        ) : sentToEmail ? (
          <div className="space-y-4">
            <div
              role="status"
              aria-live="polite"
              className="flex items-start gap-3 rounded-md border border-emerald-200 bg-[#EEF5EC] p-3.5"
            >
              <MailIcon className="mt-0.5 h-5 w-5 shrink-0 text-emerald-800" />
              <div>
                <h2 className="text-base font-semibold text-[var(--ls-ink)]">
                  {t('auth.checkEmailTitle')}
                </h2>
                <p className="mt-1 text-sm leading-relaxed text-[var(--ls-muted)]">
                  {renderCheckEmailPrompt(sentToEmail)}
                </p>
              </div>
            </div>

            {activeError ? (
              <p
                id={errorId}
                role="alert"
                className="rounded-md border border-red-300 bg-[#FDECEC] px-3 py-2 text-xs text-red-900"
              >
                {formatAuthError(activeError)}
              </p>
            ) : null}

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <button
                type="button"
                disabled={isSending || cooldownSeconds > 0}
                onClick={() => void triggerMagicLink(sentToEmail)}
                className="rounded-md border border-[var(--ls-border)] bg-white px-3.5 py-2 text-sm font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-brand-50)] disabled:opacity-50"
              >
                {cooldownSeconds > 0
                  ? t('auth.resendInSeconds', { seconds: cooldownSeconds })
                  : t('auth.resendLink')}
              </button>
              <button
                type="button"
                onClick={() => {
                  setSentToEmail(null)
                  setLocalError(null)
                  onClearAuthFeedback()
                }}
                className="px-2 py-2 text-sm font-semibold text-[var(--ls-brand-800)] underline hover:text-[var(--ls-brand-700)]"
              >
                {t('auth.useDifferentEmail')}
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            <p id={introId} className="text-sm leading-relaxed text-[var(--ls-muted)]">
              {t('auth.intro')}
            </p>

            {!authConfigured ? (
              <p
                role="alert"
                className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900"
              >
                {t('auth.missingConfig')}
              </p>
            ) : null}

            {activeError ? (
              <p
                id={errorId}
                role="alert"
                className="rounded-md border border-red-300 bg-[#FDECEC] px-3 py-2 text-xs text-red-900"
              >
                {formatAuthError(activeError)}
              </p>
            ) : null}

            <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4" noValidate>
              <div>
                <label
                  htmlFor={emailId}
                  className="block text-sm font-semibold text-[var(--ls-ink)]"
                >
                  {t('auth.emailLabel')}{' '}
                  <span aria-hidden="true" className="text-[var(--ls-danger)]">
                    {t('common.requiredMark')}
                  </span>
                  <span className="sr-only"> ({t('common.required')})</span>
                </label>
                <input
                  ref={emailInputRef}
                  id={emailId}
                  type="email"
                  translate="no"
                  autoComplete="email"
                  required
                  aria-required="true"
                  aria-invalid={Boolean(activeError)}
                  aria-describedby={describedByIds}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder={t('auth.emailPlaceholder')}
                  className="notranslate mt-1.5 w-full rounded-md border border-[var(--ls-border-strong)]/45 bg-white px-3.5 py-2.5 text-sm text-[var(--ls-ink)] placeholder:text-stone-400 focus:border-[var(--ls-brand-800)] focus:outline-none"
                />
              </div>

              <button
                type="submit"
                disabled={isSending || !authConfigured}
                aria-busy={isSending}
                className="w-full rounded-md bg-[var(--ls-brand-800)] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-50"
              >
                {isSending ? t('auth.sendingLink') : t('auth.sendLoginLink')}
              </button>
            </form>
          </div>
        )}
      </div>
    </div>
  )

  if (compactAuthOnly) {
    return (
      <PublicLayout activePath="/login" showAuthActions={false} showFooterArtwork={true}>
        <div className="mx-auto max-w-lg px-4 py-10 space-y-6">
          <div className="text-center space-y-2">
            <p className="text-[11px] font-bold uppercase tracking-widest text-[var(--ls-muted)]">
              {'— Nanded Municipal Corporation —'}
            </p>
            <h2 className="ls-serif text-3xl font-bold text-[var(--ls-ink)]">
              {'Citizen Sign In'}
            </h2>
            <p className="text-sm text-[var(--ls-muted)]">
              {'Access your LokSuno account to raise civic requests, track progress, and stay updated.'}
            </p>
          </div>
          {authCard}
        </div>
      </PublicLayout>
    )
  }

  return (
    <PublicLayout activePath="/" showAuthActions={false}>
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded focus:bg-[var(--ls-brand-800)] focus:px-3 focus:py-2 focus:text-xs focus:font-medium focus:text-white"
      >
        {t('nav.skipToContent')}
      </a>

      <div className="mx-auto max-w-[1360px] space-y-8 px-4 py-8 sm:px-6 lg:px-8">
        {/* Hero + Auth Split */}
        <section className="space-y-6 border-b border-[var(--ls-border-strong)] pb-6">
          <div className="grid grid-cols-1 gap-8 lg:grid-cols-12 lg:items-center">
            <div className="space-y-4 lg:col-span-7">
              <span className="inline-flex rounded-full bg-[var(--ls-brand-100)] px-3.5 py-1 text-xs font-semibold text-[var(--ls-brand-800)]">
                {'A clearer way to resolve civic issues'}
              </span>
              <h2 className="ls-serif text-4xl font-bold leading-tight tracking-tight text-[var(--ls-ink)] sm:text-5xl">
                {'Your voice. Better public services.'}
              </h2>
              <p className="max-w-xl text-base leading-relaxed text-[var(--ls-muted)]">
                {'Report local problems, track progress, and stay informed as your grievance moves through the right department.'}
              </p>
              <div className="flex flex-wrap items-center gap-3 pt-1">
                <button
                  type="button"
                  onClick={() => emailInputRef.current?.focus()}
                  className="rounded-md bg-[var(--ls-brand-800)] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[var(--ls-brand-700)]"
                >
                  {'Report a problem'}
                </button>
                <a
                  href="/track"
                  className="rounded-md px-3 py-2 text-sm font-semibold text-[var(--ls-ink)] underline underline-offset-4 hover:text-[var(--ls-brand-800)]"
                >
                  {'Track a request'}
                </a>
                <span className="hidden h-5 w-px bg-[var(--ls-border)] sm:inline-block" aria-hidden="true" />
                <EmergencyCallButton variant="outline" />
              </div>
              <p className="text-xs italic text-[var(--ls-muted)]">
                {'Emergency calling opens your phone dialler directly. It does not use the AI assistant.'}
              </p>
            </div>

            <div className="lg:col-span-5">{authCard}</div>
          </div>

          <NandedSkylineArtwork />
        </section>

        {/* What can we help with? */}
        <section className="space-y-4 border-b border-[var(--ls-border)] pb-8">
          <div className="flex flex-wrap items-end justify-between gap-2">
            <div>
              <h2 className="ls-serif text-2xl font-bold text-[var(--ls-ink)]">
                {t('landing.whatCanWeHelp')}
              </h2>
              <p className="text-sm text-[var(--ls-muted)]">
                {'Choose a service area to see the right way to report an issue.'}
              </p>
            </div>
            <a
              href="/services"
              className="text-sm font-semibold text-[var(--ls-brand-800)] underline underline-offset-4 hover:text-[var(--ls-brand-700)]"
            >
              {'View all services →'}
            </a>
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
            {FEATURED_SERVICES.map((svc) => (
              <a
                key={svc.slug}
                href={`/services/${svc.slug}`}
                className="group rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface)] p-4 transition-colors hover:border-[var(--ls-brand-800)]"
              >
                <span className="inline-flex h-10 w-10 items-center justify-center rounded-full bg-[var(--ls-brand-100)] text-[var(--ls-brand-800)]">
                  {renderServiceIcon(svc.slug)}
                </span>
                <h3 className="mt-3 text-sm font-bold text-[var(--ls-ink)] group-hover:text-[var(--ls-brand-800)]">
                  {svc.title}
                </h3>
                <p className="mt-1 text-xs leading-relaxed text-[var(--ls-muted)]">{svc.desc}</p>
              </a>
            ))}
          </div>
        </section>

        {/* How LokSuno works */}
        <section className="space-y-4">
          <h2 className="ls-serif text-2xl font-bold text-[var(--ls-ink)]">
            {t('landing.howItWorks')}
          </h2>
          <div className="grid grid-cols-1 gap-5 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface)] p-6 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { n: '1', title: 'Report', desc: 'Tell us about the issue with a few details, like location and a short description.' },
              { n: '2', title: 'Review', desc: 'Your grievance is reviewed and routed to the right department for resolution.' },
              { n: '3', title: 'Track', desc: 'Check the status of your request anytime using your tracking reference number.' },
              { n: '4', title: 'Respond', desc: 'The department takes action and updates you until the issue is resolved.' },
            ].map((step) => (
              <div key={step.n} className="space-y-1.5">
                <div className="flex items-center gap-2.5">
                  <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[var(--ls-brand-800)] text-xs font-bold text-white">
                    {step.n}
                  </span>
                  <h3 className="text-base font-bold text-[var(--ls-ink)]">{step.title}</h3>
                </div>
                <p className="pl-9 text-xs leading-relaxed text-[var(--ls-muted)]">{step.desc}</p>
              </div>
            ))}
          </div>
        </section>

        {/* Assistant Intro & Public Transparency */}
        <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="flex items-start gap-4 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-brand-50)] p-6">
            <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-[var(--ls-brand-800)] text-white">
              <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth={1.75} aria-hidden="true">
                <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
              </svg>
            </span>
            <div className="space-y-2.5">
              <h2 className="ls-serif text-xl font-bold text-[var(--ls-ink)]">
                {t('landing.meetAssistant')}
              </h2>
              <p className="text-sm text-[var(--ls-muted)]">
                {'Draft a structured grievance in English, Hindi, or Marathi, or sign in to use standard registration at any time.'}
              </p>
              <button
                type="button"
                onClick={() => emailInputRef.current?.focus()}
                className="rounded-md bg-[var(--ls-brand-800)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--ls-brand-700)]"
              >
                {'Sign in to start'}
              </button>
            </div>
          </div>

          <div className="flex items-start gap-4 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface)] p-6">
            <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] text-[var(--ls-brand-800)]">
              <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth={1.75} aria-hidden="true">
                <circle cx="11" cy="11" r="7" />
                <path d="m20 20-3.5-3.5" strokeLinecap="round" />
              </svg>
            </span>
            <div className="space-y-2.5">
              <h2 className="ls-serif text-xl font-bold text-[var(--ls-ink)]">
                {t('landing.publicLookup')}
              </h2>
              <p className="text-sm text-[var(--ls-muted)]">
                {'Already submitted a grievance? Look up public-safe status information by reference number without signing in.'}
              </p>
              <a
                href="/track"
                className="inline-flex text-sm font-semibold text-[var(--ls-brand-800)] underline underline-offset-4 hover:text-[var(--ls-brand-700)]"
              >
                {'Track a request →'}
              </a>
            </div>
          </div>
        </section>
      </div>
    </PublicLayout>
  )
}
