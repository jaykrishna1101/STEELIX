import React, { useEffect, useState } from 'react'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import { AccessibilitySettingsPanel } from '../../components/AccessibilitySettingsPanel'
import { LanguageSelector } from '../../components/LanguageSelector'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { useLocale } from '../../i18n/localeContextState'
import { PortalLayout } from '../../layouts/PortalLayout'
import { getCurrentCitizenSession, signOutCitizenSession } from '../../services/authService'
import { navigateSpa } from '../ai-support/tourEngine'
import { ConsentPreferencesPanel } from '../consent'
import { CitizenEmailClaimPanel } from './CitizenEmailClaimPanel'

type SettingsSectionId = 'all' | 'privacy' | 'language' | 'claim'

function readInitialSection(): SettingsSectionId {
  if (typeof window === 'undefined') return 'all'
  const raw = new URLSearchParams(window.location.search).get('section')?.trim().toLowerCase() ?? ''
  if (raw === 'privacy') return 'privacy'
  if (raw === 'language' || raw === 'accessibility' || raw === 'notifications') return 'language'
  if (raw === 'claim' || raw === 'email_claim') return 'claim'
  return 'all'
}

const CitizenSettingsContent: React.FC = () => {
  const { t } = useLocale()
  const [section, setSection] = useState<SettingsSectionId>(readInitialSection)
  const [sessionInfo, setSessionInfo] = useState<{ userId: string | null; email: string | null }>({
    userId: null,
    email: null,
  })

  useEffect(() => {
    let active = true
    void getCurrentCitizenSession().then((session) => {
      if (!active || !session) return
      setSessionInfo({ userId: session.userId, email: session.email })
    })
    return () => {
      active = false
    }
  }, [])

  const selectSection = (nextSection: SettingsSectionId) => {
    setSection(nextSection)
    if (typeof window !== 'undefined' && window.history?.replaceState) {
      const target =
        nextSection === 'all'
          ? '/portal/settings'
          : `/portal/settings?section=${encodeURIComponent(nextSection)}`
      window.history.replaceState({}, '', target)
    }
  }

  return (
    <PortalLayout
      activeRoute="profile"
      userId={sessionInfo.userId}
      userLabel={sessionInfo.email}
      onSignOut={() => void signOutCitizenSession().finally(() => window.location.assign('/login'))}
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--ls-divider)] pb-3">
          <div>
            <h1 className="ls-serif text-2xl font-bold tracking-tight text-[var(--ls-ink)] sm:text-[30px]">
              {t('citizenSettings.title')}
            </h1>
            <p className="mt-1 text-sm text-[var(--ls-muted)]">
              Manage your language, accessibility preferences, data-processing consent, and emailed grievance claims.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => navigateSpa('/portal/settings?section=profile')}
              className="rounded-lg border border-[var(--ls-border)] bg-white px-3.5 py-2 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
            >
              {t('nav.profile')}
            </button>
            <button
              type="button"
              onClick={() => navigateSpa('/portal')}
              className="inline-flex shrink-0 items-center gap-2 rounded-lg border border-[var(--ls-border)] bg-white px-3.5 py-2 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
            >
              <span aria-hidden="true">&larr;</span>
              <span>{t('common.backToDashboard')}</span>
            </button>
          </div>
        </div>

        <div role="group" aria-label={t('citizenSettings.sectionsAria')} className="flex flex-wrap gap-1.5">
          {(
            [
              ['all', 'All settings'],
              ['privacy', 'Privacy & Consent'],
              ['language', 'Language & Accessibility'],
              ['claim', 'Claim Emailed Grievance'],
            ] as const
          ).map(([id, label]) => {
            const active = section === id
            return (
              <button
                key={id}
                type="button"
                aria-pressed={active}
                onClick={() => selectSection(id)}
                className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                  active
                    ? 'border-[#24586D] bg-[#24586D] text-white'
                    : 'border-[var(--ls-border)] bg-white text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]'
                }`}
              >
                {label}
              </button>
            )
          })}
        </div>

        {section === 'all' || section === 'language' ? (
          <div className="grid grid-cols-1 items-stretch gap-4 lg:grid-cols-2">
            <section className="space-y-3 rounded-xl border border-[var(--ls-border)] bg-white p-4 sm:p-5">
              <div className="border-b border-[var(--ls-divider)] pb-2.5">
                <h2 className="ls-serif text-lg font-bold text-[var(--ls-ink)]">
                  {t('citizenSettings.preferredLanguage')}
                </h2>
                <p className="mt-1 text-sm text-[var(--ls-muted)]">
                  Choose your preferred display language for the LokSuno portal.
                </p>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                <span className="text-sm font-medium text-[var(--ls-ink)]">
                  {t('citizenSettings.preferredLanguage')}
                </span>
                <LanguageSelector />
              </div>
            </section>

            <section className="space-y-3 rounded-xl border border-[var(--ls-border)] bg-white p-4 sm:p-5">
              <div className="border-b border-[var(--ls-divider)] pb-2.5">
                <h2 className="ls-serif text-lg font-bold text-[var(--ls-ink)]">
                  Accessibility Settings
                </h2>
              </div>
              <AccessibilitySettingsPanel idPrefix="citizen-settings-a11y" />
            </section>
          </div>
        ) : null}

        {section === 'all' || section === 'privacy' ? <ConsentPreferencesPanel /> : null}

        {section === 'all' || section === 'claim' ? (
          <CitizenEmailClaimPanel
            onClaimed={(trackingRef) =>
              navigateSpa(`/portal/grievances/${encodeURIComponent(trackingRef)}`)
            }
          />
        ) : null}
      </div>
    </PortalLayout>
  )
}

export const CitizenSettingsPage: React.FC = () => (
  <AccessibilityProvider>
    <LocaleProvider>
      <CitizenSettingsContent />
    </LocaleProvider>
  </AccessibilityProvider>
)
