import React, { useMemo, useState } from 'react'
import { EmergencyCallButton } from '../../components/EmergencyCallButton'
import { InlineNotice } from '../../components/ui'
import { PublicLayout } from '../../layouts/PublicLayout'
import { buildLoginUrlWithReturn } from '../../routes/routeRegistry'
import {
  SERVICE_CATALOG,
  resolveServiceSlugFromCatalog,
} from './serviceCatalog'

export const ServiceCategoryIcon: React.FC<{ slug: string }> = ({ slug }) => {
  switch (slug) {
    case 'water-supply':
      return (
        <svg viewBox="0 0 20 20" className="h-4.5 w-4.5" fill="none" stroke="currentColor" strokeWidth={1.6} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M10 3.2c2.8 3.6 4.8 6 4.8 8.3a4.8 4.8 0 1 1-9.6 0c0-2.3 2-4.7 4.8-8.3Z" />
        </svg>
      )
    case 'roads-transport':
      return (
        <svg viewBox="0 0 20 20" className="h-4.5 w-4.5" fill="none" stroke="currentColor" strokeWidth={1.6} aria-hidden="true">
          <path strokeLinecap="round" d="M6.2 3.5L3.8 16.5M13.8 3.5l2.4 13M10 4.5v2.2M10 9.1v2.2M10 13.7v2.3" />
        </svg>
      )
    case 'sanitation':
      return (
        <svg viewBox="0 0 20 20" className="h-4.5 w-4.5" fill="none" stroke="currentColor" strokeWidth={1.6} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M4.5 6h11M7.5 6V4.2h5V6M6.2 6l.7 10.2h6.2L13.8 6" />
        </svg>
      )
    case 'street-lighting':
      return (
        <svg viewBox="0 0 20 20" className="h-4.5 w-4.5" fill="none" stroke="currentColor" strokeWidth={1.6} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M10 3.2a4.6 4.6 0 0 0-2.8 8.2c.5.4.8 1 .8 1.6v.8h4v-.8c0-.6.3-1.2.8-1.6A4.6 4.6 0 0 0 10 3.2ZM8.3 16.5h3.4" />
        </svg>
      )
    case 'environment':
      return (
        <svg viewBox="0 0 20 20" className="h-4.5 w-4.5" fill="none" stroke="currentColor" strokeWidth={1.6} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M4.5 14.5C4.5 9.5 8.5 5 15.5 4.5c-.5 7-5 11-10 11-.4 0-.7 0-1-.1ZM4.5 15.5L11 9" />
        </svg>
      )
    default:
      return (
        <svg viewBox="0 0 20 20" className="h-4.5 w-4.5" fill="none" stroke="currentColor" strokeWidth={1.6} aria-hidden="true">
          <circle cx="6.2" cy="7" r="1.3" />
          <circle cx="10" cy="5.5" r="1.3" />
          <circle cx="13.8" cy="7" r="1.3" />
          <path strokeLinecap="round" strokeLinejoin="round" d="M10 10c2.2 0 3.8 1.6 3.8 3.6 0 1.3-.9 2.2-2.2 2.2-.8 0-1.1-.3-1.6-.3s-.8.3-1.6.3c-1.3 0-2.2-.9-2.2-2.2C6.2 11.6 7.8 10 10 10Z" />
        </svg>
      )
  }
}

export const ServicesDirectoryPage: React.FC<{ slug?: string }> = ({ slug }) => {
  const [search, setSearch] = useState('')
  const normalizedSlug = slug?.trim() ?? ''
  const selectedService = useMemo(
    () => (normalizedSlug ? resolveServiceSlugFromCatalog(normalizedSlug) : null),
    [normalizedSlug],
  )

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return SERVICE_CATALOG
    return SERVICE_CATALOG.filter(
      (item) =>
        item.categoryName.toLowerCase().includes(q) ||
        item.departmentName.toLowerCase().includes(q) ||
        item.summary.toLowerCase().includes(q),
    )
  }, [search])

  // Explicit unknown-slug handling (F-22)
  if (normalizedSlug && !selectedService) {
    return (
      <PublicLayout activePath="/services">
        <div className="mx-auto w-full max-w-3xl space-y-6 px-4 py-10 sm:px-6 lg:px-8">
          <a
            href="/services"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-[var(--ls-brand)] hover:underline"
          >
            <span aria-hidden="true">←</span>
            <span>All services</span>
          </a>

          <section className="space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6">
            <h1 className="text-2xl font-semibold text-[var(--ls-ink)]">
              Service category not found
            </h1>
            <p className="text-sm text-[var(--ls-muted)]">
              No public reference service matched{' '}
              <code className="rounded bg-[var(--ls-surface-subtle)] px-1.5 py-0.5 font-mono text-xs text-[var(--ls-ink)]">
                {normalizedSlug}
              </code>
              . Browse the available categories or sign in to select from the live municipal catalog.
            </p>
            <div className="flex flex-wrap gap-3 pt-1">
              <a
                href="/services"
                className="rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2 text-sm font-semibold text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
              >
                Browse all services
              </a>
              <a
                href={buildLoginUrlWithReturn('/portal/report')}
                className="rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-4 py-2 text-sm font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
              >
                Sign in to report
              </a>
            </div>
          </section>
        </div>
      </PublicLayout>
    )
  }

  if (selectedService) {
    const reportReturnHref = buildLoginUrlWithReturn(
      `/portal/report?category=${encodeURIComponent(selectedService.slug)}`,
    )
    return (
      <PublicLayout activePath="/services">
        <div className="mx-auto w-full max-w-4xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
          <a
            href="/services"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-[var(--ls-brand)] hover:underline"
          >
            <span aria-hidden="true">←</span>
            <span>All services</span>
          </a>

          <section className="space-y-6 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6 sm:p-8">
            <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[var(--ls-divider)] pb-5">
              <div className="flex items-start gap-4">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[var(--ls-radius-control)] bg-[var(--ls-selected)] text-[var(--ls-brand)]">
                  <ServiceCategoryIcon slug={selectedService.slug} />
                </div>
                <div>
                  <h1 className="text-2xl font-semibold text-[var(--ls-ink)] sm:text-3xl">
                    {selectedService.categoryName}
                  </h1>
                  <div className="mt-2 flex flex-wrap items-center gap-3 text-xs">
                    <span className="text-[var(--ls-muted)]">
                      <strong className="text-[var(--ls-ink)]">Illustrative department:</strong>{' '}
                      {selectedService.departmentName}
                    </span>
                    <span className="rounded-full bg-[var(--ls-state-info-bg)] px-2.5 py-0.5 font-medium text-[var(--ls-state-info-fg)]">
                      Typical target: {selectedService.slaDays} working days (not a guarantee)
                    </span>
                  </div>
                </div>
              </div>
            </div>

            <p className="text-sm leading-relaxed text-[var(--ls-ink)]">{selectedService.summary}</p>

            <InlineNotice
              tone="neutral"
              description="This preview uses the approved static municipal guide. Exact department assignment, subcategories, and official SLA deadlines are confirmed against the live catalog after sign-in."
            />

            <div className="border-t border-[var(--ls-divider)] pt-5">
              <h2 className="text-base font-semibold text-[var(--ls-ink)]">Example issues</h2>
              <ul className="mt-2.5 list-disc space-y-1.5 pl-5 text-sm text-[var(--ls-muted)]">
                {selectedService.examples.map((ex) => (
                  <li key={ex}>{ex}</li>
                ))}
              </ul>
            </div>

            <div className="flex flex-wrap items-center gap-3 border-t border-[var(--ls-divider)] pt-5">
              <a
                href={reportReturnHref}
                className="rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-5 py-2.5 text-sm font-semibold text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
              >
                → Start this grievance
              </a>
              <a
                href="/track"
                className="rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-4 py-2.5 text-sm font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
              >
                Track existing request
              </a>
              <EmergencyCallButton variant="outline" />
            </div>
          </section>
        </div>
      </PublicLayout>
    )
  }

  return (
    <PublicLayout activePath="/services">
      <div className="mx-auto w-full max-w-[1440px] space-y-6 px-4 py-8 sm:px-6 lg:px-8">
        <div className="space-y-2 border-b border-[var(--ls-divider)] pb-5">
          <h1 className="text-3xl font-semibold tracking-tight text-[var(--ls-ink)]">
            Services &amp; Departments
          </h1>
          <p className="max-w-2xl text-sm text-[var(--ls-muted)]">
            Find the right category for your civic concern. Authoritative department routing and SLA
            targets load from the live catalog once you sign in.
          </p>
        </div>

        <InlineNotice
          tone="neutral"
          title="Public reference guide"
          description="Public catalog browsing uses approved illustrative categories without exposing live citizen data. Selecting any category carries your intent to the authenticated reporting form."
        />

        <div className="w-full max-w-xl">
          <label htmlFor="service-search" className="sr-only">
            Find a civic service
          </label>
          <input
            id="service-search"
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Find a civic service..."
            className="min-h-11 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-4 py-2.5 text-sm text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] focus:border-[var(--ls-brand)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-focus)]/20"
          />
        </div>

        {filtered.length === 0 ? (
          <div className="rounded-[var(--ls-radius-panel)] border border-dashed border-[var(--ls-divider)] bg-[var(--ls-surface)] p-8 text-center text-sm text-[var(--ls-muted)]">
            No matching service categories found.
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-x-8 divide-y divide-[var(--ls-divider)] border-y border-[var(--ls-divider)] md:grid-cols-2">
            {filtered.map((svc) => (
              <a
                key={svc.slug}
                href={`/services/${svc.slug}`}
                className="group flex items-center justify-between gap-4 py-4 transition-colors hover:bg-[var(--ls-hover)] md:px-3"
              >
                <div className="flex items-start gap-3">
                  <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-[var(--ls-radius-control)] bg-[var(--ls-surface-subtle)] text-[var(--ls-brand)]">
                    <ServiceCategoryIcon slug={svc.slug} />
                  </span>
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-sm font-semibold text-[var(--ls-ink)] group-hover:text-[var(--ls-brand)]">
                        {svc.categoryName}
                      </h2>
                      <span className="text-xs ls-tabular text-[var(--ls-muted)]">
                        · ~{svc.slaDays} working days
                      </span>
                    </div>
                    <p className="text-xs leading-relaxed text-[var(--ls-muted)]">{svc.summary}</p>
                  </div>
                </div>
                <span
                  aria-hidden="true"
                  className="text-sm text-[var(--ls-muted)] transition-transform group-hover:translate-x-0.5"
                >
                  &rsaquo;
                </span>
              </a>
            ))}
          </div>
        )}

        <section className="flex flex-wrap items-center justify-between gap-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-5">
          <div className="space-y-0.5">
            <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
              Not sure which service applies?
            </h2>
            <p className="text-xs text-[var(--ls-muted)]">
              Describe your issue to Sahayak for guided category selection without submitting
              automatically.
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              if (typeof window !== 'undefined') {
                window.dispatchEvent(new CustomEvent('loksuno:open-sahayak'))
              }
            }}
            className="rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-4 py-2 text-xs font-semibold text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
          >
            Ask Sahayak
          </button>
        </section>
      </div>
    </PublicLayout>
  )
}
