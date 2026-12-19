import React, { useEffect, useState } from 'react'
import { InlineNotice } from '../../components/ui'
import { ErrorStateCard, LoadingStateCard } from '../../components/SystemStates'
import { PublicLayout } from '../../layouts/PublicLayout'
import { buildLoginUrlWithReturn } from '../../routes/routeRegistry'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() ?? ''
const SAFE_TRACKING_REF_PATTERN = /^[A-Za-z0-9_-]{3,40}$/

interface PublicTrackResult {
  public_reference: string
  title?: string
  public_summary?: string
  department_name?: string
  broad_taluka?: string | null
  canonical_status?: string
  created_at?: string
}

function readPrefilledRefFromWindow(): string {
  if (typeof window === 'undefined') return ''
  const params = new URLSearchParams(window.location.search)
  const candidate = (params.get('ref') ?? params.get('trackingRef') ?? '').trim()
  return SAFE_TRACKING_REF_PATTERN.test(candidate) ? candidate : ''
}

export const PublicTrackPage: React.FC = () => {
  const [reference, setReference] = useState(() => readPrefilledRefFromWindow())
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<PublicTrackResult | null>(null)
  const [errorCode, setErrorCode] = useState<404 | 429 | 503 | 500 | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  useEffect(() => {
    const syncRef = () => {
      const next = readPrefilledRefFromWindow()
      if (next) setReference(next)
    }
    window.addEventListener('popstate', syncRef)
    return () => window.removeEventListener('popstate', syncRef)
  }, [])

  const signInToTrackHref = buildLoginUrlWithReturn('/portal/grievances')

  const handleTrack = async (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = reference.trim()
    if (!trimmed || !SAFE_TRACKING_REF_PATTERN.test(trimmed)) {
      setErrorMessage('Please enter a valid grievance tracking reference (e.g. LS-2026-1042).')
      return
    }
    setLoading(true)
    setErrorCode(null)
    setErrorMessage(null)
    setResult(null)
    try {
      const resp = await fetch(
        `${API_BASE_URL}/api/v1/public/grievances/${encodeURIComponent(trimmed)}`,
      )
      if (!resp.ok) {
        if (resp.status === 404) {
          setErrorCode(404)
          setErrorMessage(
            'No public record matched that reference, or the case is restricted to authenticated participants.',
          )
        } else if (resp.status === 429) {
          setErrorCode(429)
          setErrorMessage('Too many lookup attempts. Please wait a moment or sign in to view your account grievances.')
        } else if (resp.status === 503) {
          setErrorCode(503)
        } else {
          setErrorCode(500)
        }
        try {
          const body = (await resp.json()) as { detail?: string }
          if (body?.detail && resp.status !== 404 && resp.status !== 429) {
            setErrorMessage(body.detail)
          }
        } catch {
          // retain clean default
        }
        return
      }
      const data = (await resp.json()) as PublicTrackResult
      setResult(data)
    } catch {
      setErrorCode(503)
      setErrorMessage('Unable to reach the public tracking service.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <PublicLayout activePath="/track">
      <div className="mx-auto w-full max-w-[1440px] px-4 py-8 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-12">
          {/* Primary Lookup Column */}
          <div className="space-y-6 lg:col-span-8">
            <div className="space-y-1.5">
              <h1 className="text-3xl font-semibold tracking-tight text-[var(--ls-ink)]">
                Track a Grievance
              </h1>
              <p className="text-sm text-[var(--ls-muted)]">
                Enter the reference provided when you registered your grievance. Only privacy-safe,
                non-sensitive status information appears in public lookup when public disclosure is
                enabled.
              </p>
            </div>

            <form onSubmit={handleTrack} className="space-y-2.5">
              <label
                htmlFor="track-ref-input"
                className="block text-sm font-medium text-[var(--ls-ink)]"
              >
                Tracking reference
              </label>
              <div className="flex flex-col gap-2.5 sm:flex-row">
                <input
                  id="track-ref-input"
                  type="text"
                  value={reference}
                  onChange={(e) => setReference(e.target.value)}
                  placeholder="e.g. LS-2026-1042"
                  className="min-h-11 flex-1 rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3.5 py-2.5 font-mono text-sm text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] focus:border-[var(--ls-brand)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-focus)]/20"
                />
                <button
                  type="submit"
                  disabled={loading}
                  className="min-h-11 shrink-0 rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-6 py-2.5 text-sm font-semibold text-[var(--ls-on-brand)] transition-colors hover:bg-[var(--ls-brand-hover)] disabled:opacity-60"
                >
                  {loading ? 'Searching...' : 'Check status'}
                </button>
              </div>
              {errorMessage && !errorCode && (
                <p role="alert" className="text-xs font-medium text-[var(--ls-state-danger-fg)]">
                  {errorMessage}
                </p>
              )}
            </form>

            {loading && <LoadingStateCard title="Looking up reference" />}

            {errorCode === 503 && (
              <div className="space-y-4">
                <InlineNotice
                  tone="warning"
                  title="Public tracking is unavailable"
                  description={
                    errorMessage ||
                    'Public reference disclosure is disabled by default. Sign in to check grievances associated with your account.'
                  }
                />
                <a
                  href={signInToTrackHref}
                  className="inline-flex min-h-11 items-center gap-2 rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-5 py-2.5 text-sm font-semibold text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
                >
                  → Sign in to track
                </a>
              </div>
            )}

            {errorCode && errorCode !== 503 && (
              <ErrorStateCard
                code={errorCode}
                description={errorMessage ?? undefined}
                primaryAction={{ label: 'Sign in for full case view', href: signInToTrackHref }}
                secondaryAction={{
                  label: 'Clear search',
                  onClick: () => {
                    setErrorCode(null)
                    setErrorMessage(null)
                  },
                }}
              />
            )}

            {result && (
              <section className="space-y-5 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ls-divider)] pb-4">
                  <span className="rounded bg-[var(--ls-state-info-bg)] px-2.5 py-1 font-mono text-xs font-semibold ls-tabular text-[var(--ls-state-info-fg)]">
                    {result.public_reference}
                  </span>
                  {result.canonical_status && (
                    <span className="rounded-full bg-[var(--ls-state-success-bg)] px-3 py-0.5 text-xs font-medium text-[var(--ls-state-success-fg)]">
                      {result.canonical_status}
                    </span>
                  )}
                </div>

                {result.title && (
                  <h2 className="text-xl font-semibold text-[var(--ls-ink)]">{result.title}</h2>
                )}
                {result.public_summary && (
                  <p className="text-sm text-[var(--ls-muted)]">{result.public_summary}</p>
                )}

                <dl className="grid grid-cols-1 gap-4 border-y border-[var(--ls-divider)] py-4 text-xs sm:grid-cols-3">
                  {result.department_name && (
                    <div>
                      <dt className="font-medium text-[var(--ls-muted)]">Department</dt>
                      <dd className="mt-1 text-sm font-medium text-[var(--ls-ink)]">
                        {result.department_name}
                      </dd>
                    </div>
                  )}
                  {result.broad_taluka && (
                    <div>
                      <dt className="font-medium text-[var(--ls-muted)]">Jurisdiction</dt>
                      <dd className="mt-1 text-sm font-medium text-[var(--ls-ink)]">
                        {result.broad_taluka}
                      </dd>
                    </div>
                  )}
                  {result.created_at && (
                    <div>
                      <dt className="font-medium text-[var(--ls-muted)]">Submitted on</dt>
                      <dd className="mt-1 text-sm font-medium ls-tabular text-[var(--ls-ink)]">
                        {new Date(result.created_at).toLocaleDateString('en-IN')}
                      </dd>
                    </div>
                  )}
                </dl>

                <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
                  <a
                    href={signInToTrackHref}
                    className="font-semibold text-[var(--ls-brand)] hover:underline"
                  >
                    Sign in for full details →
                  </a>
                  <span className="text-[var(--ls-muted)]">
                    Sign in to view detailed updates, timeline messages, or provide follow-up
                    information.
                  </span>
                </div>
              </section>
            )}
          </div>

          {/* Authenticated Alternative Panel */}
          <aside className="lg:col-span-4">
            <div className="space-y-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-5">
              <h2 className="text-base font-semibold text-[var(--ls-ink)]">
                Missing your reference?
              </h2>
              <p className="text-sm text-[var(--ls-muted)]">
                Sign in to view grievances linked to your account.
              </p>
              <a
                href={signInToTrackHref}
                className="inline-flex min-h-10 w-full items-center justify-center rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-4 py-2 text-sm font-semibold text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
              >
                Sign in
              </a>
            </div>
          </aside>
        </div>
      </div>
    </PublicLayout>
  )
}
