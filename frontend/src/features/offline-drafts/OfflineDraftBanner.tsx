import React from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { OfflineGrievanceDraft } from './offlineDraftTypes'

interface OfflineDraftBannerProps {
  draft: OfflineGrievanceDraft
  variant: 'dashboard' | 'form'
  onResume: () => void
  onDiscard: () => void
}

export const OfflineDraftBanner: React.FC<OfflineDraftBannerProps> = ({
  draft,
  variant,
  onResume,
  onDiscard,
}) => {
  const { t, formatDateTime } = useLocale()
  const previewTitle = draft.title.trim() || t('offlineDraft.untitledDraft')

  return (
    <section
      aria-label={t('offlineDraft.bannerAriaLabel')}
      className="rounded-lg border border-amber-300 bg-amber-50/80 p-4 shadow-xs sm:p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center rounded-full border border-amber-400 bg-white px-2.5 py-0.5 text-xs font-semibold text-amber-950">
              {t('offlineDraft.localDraftBadge')}
            </span>
            <span className="text-xs text-amber-900">
              {t('offlineDraft.savedAt', { time: formatDateTime(draft.savedAt) })}
            </span>
          </div>

          <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
            {variant === 'dashboard'
              ? t('offlineDraft.dashboardHeading')
              : t('offlineDraft.formHeading')}
          </h2>

          <p translate="no" className="notranslate truncate text-sm font-medium text-[var(--ls-ink)]">
            {previewTitle}
          </p>

          <p className="text-xs text-[var(--ls-ink)]">
            {t('offlineDraft.localOnlyNotice')}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onResume}
            className="rounded-md bg-[var(--ls-brand-800)] px-3.5 py-2 text-xs font-medium text-white hover:bg-[var(--ls-brand-700)]"
          >
            {t('offlineDraft.resumeButton')}
          </button>
          <button
            type="button"
            onClick={onDiscard}
            className="rounded-md border border-[var(--ls-border)] bg-white px-3.5 py-2 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
          >
            {t('offlineDraft.discardButton')}
          </button>
        </div>
      </div>
    </section>
  )
}
