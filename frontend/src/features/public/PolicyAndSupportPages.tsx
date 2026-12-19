import React, { useMemo, useState } from 'react'
import { AccessibilitySettingsPanel } from '../../components/AccessibilitySettingsPanel'
import { EmergencyCallButton } from '../../components/EmergencyCallButton'
import { HumanSupportQueueCard } from '../../components/SystemStates'
import { PublicLayout } from '../../layouts/PublicLayout'
import { buildLoginUrlWithReturn } from '../../routes/routeRegistry'

const FAQ_ITEMS = [
  {
    q: 'How do I submit a grievance on LokSuno?',
    a: 'Go to Services or sign in to open the guided grievance form. Choose the category, enter details and locality, attach optional photos or documents, and submit to receive your tracking ID.',
  },
  {
    q: 'How can I track my request?',
    a: 'Use the Track page with your reference code (e.g. LS-2026-...) if public disclosure is enabled, or sign in to view your full timeline and department messages.',
  },
  {
    q: 'Can I report an issue without using AI?',
    a: 'Yes. Standard manual reporting is always available inside the citizen portal with identical validation, location selection, and evidence uploads.',
  },
  {
    q: 'What if my issue is still unresolved?',
    a: 'Once a resolution is submitted, you can review the officer notes and evidence, provide feedback, or lodge a formal dispute for supervisor review.',
  },
  {
    q: 'How is my information kept private?',
    a: 'Sensitive complaints and personal contact details are isolated in restricted tables and never displayed on public maps or public tracking views.',
  },
]

export const HelpAndSupportPage: React.FC = () => {
  const [openIndex, setOpenIndex] = useState<number>(0)
  const [faqQuery, setFaqQuery] = useState('')

  const filteredFaqs = useMemo(() => {
    const q = faqQuery.trim().toLowerCase()
    if (!q) return FAQ_ITEMS
    return FAQ_ITEMS.filter(
      (item) => item.q.toLowerCase().includes(q) || item.a.toLowerCase().includes(q),
    )
  }, [faqQuery])

  return (
    <PublicLayout activePath="/help">
      <div className="mx-auto w-full max-w-[1440px] space-y-8 px-4 py-8 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-12">
          {/* Left Main Help + FAQs */}
          <div className="space-y-6 lg:col-span-8">
            <div className="space-y-2 border-b border-[var(--ls-divider)] pb-5">
              <h1 className="text-3xl font-semibold tracking-tight text-[var(--ls-ink)]">
                Help, FAQ &amp; Human Support
              </h1>
              <p className="text-sm leading-relaxed text-[var(--ls-muted)]">
                Find answers to common questions, learn how to submit and track requests, and
                understand how your personal data is protected.
              </p>
            </div>

            <div>
              <label htmlFor="help-faq-search" className="sr-only">
                Search for help
              </label>
              <input
                id="help-faq-search"
                type="search"
                value={faqQuery}
                onChange={(e) => setFaqQuery(e.target.value)}
                placeholder="Search for help..."
                className="min-h-11 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-4 py-2.5 text-sm text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] focus:border-[var(--ls-brand)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-focus)]/20"
              />
            </div>

            <section className="space-y-3">
              <h2 className="text-lg font-semibold text-[var(--ls-ink)]">
                Frequently asked questions
              </h2>
              {filteredFaqs.length === 0 ? (
                <p className="text-sm text-[var(--ls-muted)]">
                  No FAQ entries matched your search. Try asking Sahayak or browsing Services.
                </p>
              ) : (
                <div className="divide-y divide-[var(--ls-divider)] border-y border-[var(--ls-divider)]">
                  {filteredFaqs.map((item, idx) => {
                    const isOpen = openIndex === idx
                    return (
                      <div key={item.q}>
                        <button
                          type="button"
                          aria-expanded={isOpen}
                          onClick={() => setOpenIndex(isOpen ? -1 : idx)}
                          className="flex min-h-12 w-full items-center justify-between gap-4 py-3.5 text-left text-sm font-medium text-[var(--ls-ink)] hover:text-[var(--ls-brand)]"
                        >
                          <span>{item.q}</span>
                          <span aria-hidden="true" className="text-xs text-[var(--ls-muted)]">
                            {isOpen ? '−' : '+'}
                          </span>
                        </button>
                        {isOpen && (
                          <div className="pb-4 text-sm leading-relaxed text-[var(--ls-muted)]">
                            {item.a}
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </section>

            <HumanSupportQueueCard
              onUseStandardForm={() =>
                window.location.assign(buildLoginUrlWithReturn('/portal/report'))
              }
            />

            <section className="space-y-3 pt-2">
              <h2 className="text-lg font-semibold text-[var(--ls-ink)]">
                Related resources
              </h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {[
                  {
                    href: '/services',
                    title: 'Services',
                    desc: 'Browse civic issue categories before reporting.',
                  },
                  {
                    href: '/track',
                    title: 'Track request',
                    desc: 'Check status or sign in for full case details.',
                  },
                  {
                    href: '/policies/privacy',
                    title: 'Privacy policy',
                    desc: 'Learn how LokSuno isolates and protects personal data.',
                  },
                  {
                    href: '/policies/terms',
                    title: 'Terms of use',
                    desc: 'Conditions and responsible-use rules for LokSuno.',
                  },
                  {
                    href: '/accessibility',
                    title: 'Accessibility',
                    desc: 'Configure text size, high contrast, and reduced motion.',
                  },
                ].map((card) => (
                  <a
                    key={card.href}
                    href={card.href}
                    className="flex items-center justify-between gap-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4 transition-colors hover:border-[var(--ls-brand)]"
                  >
                    <div>
                      <p className="text-sm font-semibold text-[var(--ls-brand)]">{card.title}</p>
                      <p className="mt-1 text-xs text-[var(--ls-muted)]">{card.desc}</p>
                    </div>
                    <span aria-hidden="true" className="text-sm text-[var(--ls-muted)]">
                      →
                    </span>
                  </a>
                ))}
              </div>
            </section>
          </div>

          {/* Right Support Utilities Column */}
          <aside className="space-y-4 lg:col-span-4">
            <div className="space-y-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-5">
              <h2 className="text-base font-semibold text-[var(--ls-ink)]">Ask Sahayak</h2>
              <p className="text-sm text-[var(--ls-muted)]">
                Get anonymous guidance on navigating the grievance process.
              </p>
              <button
                type="button"
                onClick={() => {
                  if (typeof window !== 'undefined') {
                    window.dispatchEvent(new CustomEvent('loksuno:open-sahayak'))
                  }
                }}
                className="inline-flex min-h-11 w-full items-center justify-center rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2 text-sm font-semibold text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
              >
                Start conversation
              </button>
            </div>

            <div className="space-y-2 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-5">
              <h2 className="text-sm font-semibold text-[var(--ls-ink)]">Human assistance</h2>
              <p className="text-xs leading-relaxed text-[var(--ls-muted)]">
                Sign in to submit or cancel a support callback request linked to your account.
              </p>
              <a
                href={buildLoginUrlWithReturn('/portal')}
                className="inline-flex text-xs font-semibold text-[var(--ls-brand)] hover:underline"
              >
                Sign in for support requests →
              </a>
            </div>

            <div className="space-y-2 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-5">
              <h2 className="text-sm font-semibold text-[var(--ls-ink)]">Emergency assistance</h2>
              <p className="text-xs text-[var(--ls-muted)]">
                For immediate danger (police, fire, or medical), call 112.
              </p>
              <div className="pt-1">
                <EmergencyCallButton size="sm" variant="outline" />
              </div>
            </div>
          </aside>
        </div>
      </div>
    </PublicLayout>
  )
}

export const PrivacyPolicyPage: React.FC = () => (
  <PublicLayout activePath="/policies/privacy">
    <div className="mx-auto w-full max-w-3xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      <p className="text-xs text-[var(--ls-muted)]">
        <a href="/" className="text-[var(--ls-brand)] hover:underline">
          Home
        </a>{' '}
        › Policies › Privacy &amp; DPDP Policy
      </p>

      <article className="space-y-6">
        <div className="border-b border-[var(--ls-divider)] pb-4">
          <h1 className="text-3xl font-semibold tracking-tight text-[var(--ls-ink)]">
            Privacy Policy
          </h1>
          <p className="mt-1.5 text-sm text-[var(--ls-muted)]">
            How LokSuno separates, protects, anonymises, and retains civic grievance data under
            the Digital Personal Data Protection (DPDP) Act, 2023.
          </p>
        </div>

        <section className="space-y-2 border-b border-[var(--ls-divider)] pb-5">
          <h2 className="text-lg font-semibold text-[var(--ls-ink)]">Our Commitment</h2>
          <p className="text-sm leading-relaxed text-[var(--ls-muted)]">
            LokSuno separates public-safe grievance summaries from private citizen contact details,
            raw complaint narratives, and precise GPS coordinates. Access is enforced through
            row-level security and explicit consent records.
          </p>
        </section>

        <section className="space-y-2 border-b border-[var(--ls-divider)] pb-5">
          <h2 className="text-lg font-semibold text-[var(--ls-ink)]">
            Data Minimization &amp; Consent
          </h2>
          <p className="text-sm leading-relaxed text-[var(--ls-muted)]">
            Citizens can review, grant, or revoke optional consent purposes (such as GPS location
            sharing) from their Profile and Privacy Preferences page.
          </p>
        </section>

        <section className="space-y-2 border-b border-[var(--ls-divider)] pb-5">
          <h2 className="text-lg font-semibold text-[var(--ls-ink)]">
            Anonymisation &amp; k = 5 Spatial Privacy Threshold
          </h2>
          <p className="text-sm leading-relaxed text-[var(--ls-muted)]">
            Public analytics, heatmaps, and choropleth summaries apply a k = 5 anonymity threshold:
            aggregate counts fewer than 5 records are suppressed so individuals cannot be identified.
          </p>
        </section>

        <section className="space-y-3">
          <h2 className="text-lg font-semibold text-[var(--ls-ink)]">Retention Policy</h2>
          <div className="overflow-x-auto rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)]">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] text-[var(--ls-ink)]">
                <tr>
                  <th className="px-4 py-2.5 font-semibold">Data / Record</th>
                  <th className="px-4 py-2.5 font-semibold">Retention Period</th>
                  <th className="px-4 py-2.5 font-semibold">Purpose</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--ls-divider)] text-[var(--ls-ink)]">
                <tr>
                  <td className="px-4 py-2.5 font-medium">Grievance records</td>
                  <td className="px-4 py-2.5">Statutory retention schedule</td>
                  <td className="px-4 py-2.5">Service delivery, audit, and dispute resolution</td>
                </tr>
                <tr>
                  <td className="px-4 py-2.5 font-medium">Supporting media</td>
                  <td className="px-4 py-2.5">Metadata stripped on upload</td>
                  <td className="px-4 py-2.5">Verification and resolution</td>
                </tr>
                <tr>
                  <td className="px-4 py-2.5 font-medium">Aggregated / anonymised data</td>
                  <td className="px-4 py-2.5">De-identified summaries</td>
                  <td className="px-4 py-2.5">Civic planning and performance transparency</td>
                </tr>
              </tbody>
            </table>
          </div>
          <a href="/" className="inline-flex text-sm font-medium text-[var(--ls-brand)] hover:underline">
            ← Back to home
          </a>
        </section>
      </article>
    </div>
  </PublicLayout>
)

export const TermsOfUsePage: React.FC = () => (
  <PublicLayout activePath="/policies/terms">
    <div className="mx-auto w-full max-w-3xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      <p className="text-xs text-[var(--ls-muted)]">
        <a href="/" className="text-[var(--ls-brand)] hover:underline">
          Home
        </a>{' '}
        › Policies › Terms of Use
      </p>

      <article className="space-y-5">
        <div className="border-b border-[var(--ls-divider)] pb-4">
          <h1 className="text-3xl font-semibold tracking-tight text-[var(--ls-ink)]">
            Terms of Use
          </h1>
          <p className="mt-1 text-sm text-[var(--ls-muted)]">
            These Terms govern your use of LokSuno, the civic grievance portal.
          </p>
        </div>

        <section className="space-y-2 border-b border-[var(--ls-divider)] pb-4">
          <h2 className="text-base font-semibold text-[var(--ls-ink)]">1. Civic Grievance Scope</h2>
          <p className="text-sm leading-relaxed text-[var(--ls-muted)]">
            LokSuno is a civic grievance redressal portal. For life-threatening emergencies, always
            dial 112 directly rather than submitting a non-emergency grievance.
          </p>
        </section>

        <section className="space-y-2 border-b border-[var(--ls-divider)] pb-4">
          <h2 className="text-base font-semibold text-[var(--ls-ink)]">2. Acceptable Use</h2>
          <p className="text-sm leading-relaxed text-[var(--ls-muted)]">
            Citizens agree to submit accurate civic grievances in good faith. Authorized officers
            and supervisors use the portal strictly for official duties while protecting private PII.
          </p>
        </section>

        <a href="/" className="inline-flex text-sm font-medium text-[var(--ls-brand)] hover:underline">
          ← Back to home
        </a>
      </article>
    </div>
  </PublicLayout>
)

export const AccessibilityStatementPage: React.FC = () => (
  <PublicLayout activePath="/accessibility">
    <div className="mx-auto w-full max-w-3xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      <p className="text-xs text-[var(--ls-muted)]">
        <a href="/" className="text-[var(--ls-brand)] hover:underline">
          Home
        </a>{' '}
        › Accessibility Statement
      </p>

      <article className="space-y-5">
        <div className="border-b border-[var(--ls-divider)] pb-4">
          <h1 className="text-3xl font-semibold tracking-tight text-[var(--ls-ink)]">
            Accessibility Statement
          </h1>
          <p className="mt-1.5 text-sm text-[var(--ls-muted)]">
            LokSuno supports keyboard-only navigation, visible focus indicators, text-size scaling,
            high-contrast mode, reduced-motion preferences, and multilingual support in English,
            Hindi, and Marathi (WCAG 2.2 AA target).
          </p>
        </div>

        <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6">
          <AccessibilitySettingsPanel />
        </div>
      </article>
    </div>
  </PublicLayout>
)
