import React, { useEffect, useState } from 'react'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { useLocale } from '../../i18n/localeContextState'
import { PortalLayout } from '../../layouts/PortalLayout'
import { signOutCitizenSession } from '../../services/authService'
import { fetchCategoryCatalog } from '../../services/loksunoApi'
import type { CategoryMasterItem } from '../../types/citizen'
import { navigateSpa } from '../ai-support/tourEngine'
import { RadiusSearchPanel } from '../location/RadiusSearchPanel'

const CitizenMapContent: React.FC = () => {
  const { t } = useLocale()
  const [categories, setCategories] = useState<CategoryMasterItem[]>([])

  useEffect(() => {
    let active = true
    void fetchCategoryCatalog()
      .then((rows) => {
        if (active) setCategories(rows)
      })
      .catch(() => {
        if (active) setCategories([])
      })
    return () => {
      active = false
    }
  }, [])

  return (
    <PortalLayout
      activeRoute="citizen_map"
      onSignOut={() => void signOutCitizenSession().finally(() => window.location.assign('/login'))}
    >
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--ls-divider)] pb-4">
          <div>
            <h1 className="ls-serif text-2xl font-bold tracking-tight text-[var(--ls-ink)] sm:text-[30px]">
              {t('myGrievances.title')}
            </h1>
            <p className="mt-1 text-sm text-[var(--ls-muted)]">
              {'Explore your own GPS-confirmed grievances and verified spatial layers. Sensitive cases and other citizens’ locations remain hidden.'}
            </p>
          </div>
          <div className="inline-flex rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-0.5 text-xs">
            <button
              type="button"
              onClick={() => navigateSpa('/portal/grievances')}
              className="rounded-md px-3 py-1.5 font-medium text-[var(--ls-muted)] hover:text-[var(--ls-ink)]"
            >
              {t('myGrievances.viewList')}
            </button>
            <button
              type="button"
              aria-current="page"
              className="rounded-md bg-white px-3 py-1.5 font-semibold text-[var(--ls-ink)] shadow-2xs"
            >
              {t('myGrievances.viewMap')}
            </button>
          </div>
        </div>
        <RadiusSearchPanel
          categories={categories}
          onOpenDetail={(refOrId) =>
            navigateSpa(`/portal/grievances/${encodeURIComponent(refOrId)}`)
          }
        />
      </div>
    </PortalLayout>
  )
}

export const CitizenMapPage: React.FC = () => (
  <AccessibilityProvider>
    <LocaleProvider>
      <CitizenMapContent />
    </LocaleProvider>
  </AccessibilityProvider>
)
