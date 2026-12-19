import React, { useState } from 'react'
import { PublicCivicIllustration } from '../../components/PublicCivicIllustration'
import { PublicLayout } from '../../layouts/PublicLayout'
import { buildLoginUrlWithReturn } from '../../routes/routeRegistry'
import { navigateSpa } from '../ai-support/tourEngine'
import { SERVICE_CATALOG } from './serviceCatalog'
import { ServiceCategoryIcon } from './ServicesDirectoryPage'

export const HaldenLandingPage: React.FC = () => {
  const [quickRef, setQuickRef] = useState('')

  const handleQuickTrack = (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = quickRef.trim()
    if (!trimmed) {
      navigateSpa('/track')
      return
    }
    navigateSpa(`/track?ref=${encodeURIComponent(trimmed)}`)
  }

  const handleOpenGuestSahayak = () => {
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent('loksuno:open-sahayak'))
    }
  }

  return (
    <PublicLayout activePath="/">
      {/* Editorial Civic Hero */}
      <section className="mx-auto w-full max-w-[1440px] px-4 py-10 sm:px-6 sm:py-14 lg:px-8 lg:py-16">
        <div className="grid grid-cols-1 items-center gap-8 lg:grid-cols-12 lg:gap-12">
          <div className="space-y-5 lg:col-span-7">
            <p className="text-xs font-semibold uppercase tracking-wider text-[var(--ls-brand)]">
              Civic grievance services
            </p>
            <h1 className="text-3xl font-semibold tracking-tight text-[var(--ls-ink)] sm:text-5xl sm:leading-[1.12]">
              Your concerns deserve action.
            </h1>
            <p className="max-w-xl text-base leading-relaxed text-[var(--ls-ink-secondary)]">
              Report civic issues, connect with the responsible department and track your grievance
              from submission to resolution.
            </p>
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <a
                href={buildLoginUrlWithReturn('/portal/report')}
                className="inline-flex min-h-11 items-center gap-2 rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-5 py-2.5 text-sm font-semibold text-[var(--ls-on-brand)] transition-colors hover:bg-[var(--ls-brand-hover)]"
              >
                <span aria-hidden="true">-&gt;</span>
                <span>Report an issue</span>
              </a>
              <button
                type="button"
                onClick={handleOpenGuestSahayak}
                className="inline-flex min-h-11 items-center gap-2 rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-5 py-2.5 text-sm font-medium text-[var(--ls-ink)] transition-colors hover:bg-[var(--ls-hover)]"
              >
                <svg
                  viewBox="0 0 20 20"
                  className="h-4 w-4 text-[var(--ls-brand)]"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={1.6}
                  aria-hidden="true"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M10 3l1.6 4.4L16 9l-4.4 1.6L10 15l-1.6-4.4L4 9l4.4-1.6L10 3Z"
                  />
                </svg>
                <span>Ask Sahayak</span>
              </button>
            </div>
          </div>

          <div className="hidden justify-end lg:col-span-5 lg:flex">
            <PublicCivicIllustration />
          </div>
        </div>
      </section>

      {/* Inline Reference Status Lookup */}
      <section className="border-y border-[var(--ls-divider)] bg-[var(--ls-surface)]">
        <div className="mx-auto flex w-full max-w-[1440px] flex-col gap-4 px-4 py-6 sm:px-6 lg:flex-row lg:items-center lg:justify-between lg:px-8">
          <div className="space-y-1">
            <h2 className="text-base font-semibold text-[var(--ls-ink)]">
              Already reported an issue?
            </h2>
            <p className="text-sm text-[var(--ls-muted)]">
              Use your tracking reference to check progress.
            </p>
          </div>
          <form
            onSubmit={handleQuickTrack}
            className="flex w-full flex-col gap-2.5 sm:flex-row lg:max-w-lg"
          >
            <label htmlFor="home-track-ref" className="sr-only">
              Tracking reference
            </label>
            <input
              id="home-track-ref"
              type="text"
              value={quickRef}
              onChange={(e) => setQuickRef(e.target.value)}
              placeholder="e.g. LS-2026-1042"
              className="min-h-11 flex-1 rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3.5 py-2 font-mono text-sm text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] focus:border-[var(--ls-brand)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-focus)]/20"
            />
            <button
              type="submit"
              className="min-h-11 shrink-0 rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-5 py-2.5 text-sm font-semibold text-[var(--ls-on-brand)] transition-colors hover:bg-[var(--ls-brand-hover)]"
            >
              Check status
            </button>
          </form>
        </div>
      </section>

      {/* Civic Service Guide Directory Preview */}
      <section className="mx-auto w-full max-w-[1440px] space-y-4 px-4 py-10 sm:px-6 lg:px-8">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold text-[var(--ls-ink)]">Browse civic services</h2>
            <p className="mt-0.5 text-xs text-[var(--ls-muted)]">
              Reference category guide. Authoritative department routing and SLA targets confirm
              after sign-in.
            </p>
          </div>
          <a
            href="/services"
            className="text-sm font-medium text-[var(--ls-brand)] hover:underline"
          >
            View all -&gt;
          </a>
        </div>

        <div className="grid grid-cols-1 gap-x-8 divide-y divide-[var(--ls-divider)] border-y border-[var(--ls-divider)] md:grid-cols-2">
          {SERVICE_CATALOG.map((svc) => (
            <a
              key={svc.slug}
              href={`/services/${svc.slug}`}
              className="group flex min-h-12 items-center justify-between gap-4 py-3.5 transition-colors hover:bg-[var(--ls-hover)] md:px-2"
            >
              <span className="flex items-center gap-3">
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[var(--ls-radius-control)] text-[var(--ls-brand)]">
                  <ServiceCategoryIcon slug={svc.slug} />
                </span>
                <span className="text-sm font-medium text-[var(--ls-ink)] group-hover:text-[var(--ls-brand)]">
                  {svc.categoryName}
                </span>
              </span>
              <span
                aria-hidden="true"
                className="text-sm text-[var(--ls-muted)] transition-transform group-hover:translate-x-0.5"
              >
                &rsaquo;
              </span>
            </a>
          ))}
        </div>
      </section>

      {/* How It Works */}
      <section className="mx-auto w-full max-w-[1440px] px-4 pb-12 sm:px-6 lg:px-8">
        <h2 className="text-lg font-semibold text-[var(--ls-ink)]">How it works</h2>
        <div className="mt-4 grid grid-cols-1 gap-6 border-t border-[var(--ls-divider)] pt-5 md:grid-cols-3">
          {[
            {
              step: '01',
              title: 'Describe your issue',
              desc: 'Use Sahayak or a structured manual form in Marathi, Hindi or English.',
            },
            {
              step: '02',
              title: 'Department review',
              desc: 'Confirmed cases route to the responsible department and jurisdiction.',
            },
            {
              step: '03',
              title: 'Track the outcome',
              desc: 'Follow progress, review resolution notes and confirm or dispute closure.',
            },
          ].map((item) => (
            <div key={item.step} className="flex items-start gap-3">
              <span className="font-mono text-base font-medium ls-tabular text-[var(--ls-muted)]">
                {item.step}
              </span>
              <div className="space-y-1">
                <h3 className="text-sm font-semibold text-[var(--ls-ink)]">{item.title}</h3>
                <p className="text-xs leading-relaxed text-[var(--ls-muted)]">{item.desc}</p>
              </div>
            </div>
          ))}
        </div>
      </section>
    </PublicLayout>
  )
}
