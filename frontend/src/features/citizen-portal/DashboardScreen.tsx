import React, { useState } from 'react'
import { ReceiptDownloadButton } from '../../components/ReceiptDownloadButton'
import { StatusPill } from '../../components/StatusPill'
import { resolveCategoryLabel } from '../../i18n/controlledCatalog'
import { translateCanonicalStatus } from '../../i18n/i18n'
import { useLocale } from '../../i18n/localeContextState'
import type { CitizenProfile, GrievanceListResponse } from '../../types/citizen'
import { CitizenSupportCompanion } from '../ai-support/CitizenSupportCompanion'
import {
  OfflineDraftBanner,
  useOfflineDraft,
  type OfflineDraftStorage,
} from '../offline-drafts'

interface DashboardScreenProps {
  profile: CitizenProfile
  grievanceData: GrievanceListResponse | null
  isLoading: boolean
  errorMessage: string | null
  onRetry: () => void
  onRaiseGrievance: () => void
  onResumeDraft?: () => void
  onViewAll: () => void
  onOpenDetail: (refOrId: string) => void
  onNavigateRoute?: (route: string) => void
  draftStorage?: OfflineDraftStorage
}

export const DashboardScreen: React.FC<DashboardScreenProps> = ({
  profile,
  grievanceData,
  isLoading,
  errorMessage,
  onRetry,
  onRaiseGrievance,
  onResumeDraft,
  onViewAll,
  onOpenDetail,
  onNavigateRoute,
  draftStorage,
}) => {
  const { t, tDynamic, nativeLanguage, formatDate } = useLocale()
  const [receiptError, setReceiptError] = useState<string | null>(null)
  const { existingDraft, clearDraft } = useOfflineDraft({
    userId: profile.id,
    storage: draftStorage,
  })

  const allItems = grievanceData?.items ?? []
  const recent = allItems.slice(0, 5)
  const attentionItems = allItems
    .filter(
      (item) =>
        item.canonical_status === 'RESOLVED' ||
        /clarif|more info|information requested|action required/i.test(item.status_label),
    )
    .slice(0, 3)

  const subtitle = (() => {
    if (!profile.display_name) return t('dashboard.homeHeroSubtitle')
    const template = t('dashboard.homeHeroSubtitleNamed', { name: '__CITIZEN_NAME__' })
    const [before, after = ''] = template.split('__CITIZEN_NAME__')
    return (
      <>
        {before}
        <span translate="no" className="notranslate">
          {profile.display_name}
        </span>
        {after}
      </>
    )
  })()

  const belowComposerContent = (
    <div className="space-y-6 pt-2">
      {errorMessage ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-300 bg-[#FDECEC] px-4 py-3 text-sm text-red-900"
        >
          <span>{errorMessage}</span>
          <button
            type="button"
            onClick={onRetry}
            className="rounded-lg border border-red-300 bg-white px-3 py-1 text-xs font-semibold text-red-900 hover:bg-red-50"
          >
            {t('common.retry')}
          </button>
        </div>
      ) : null}

      {existingDraft ? (
        <OfflineDraftBanner
          draft={existingDraft}
          variant="dashboard"
          onResume={() => {
            if (onResumeDraft) {
              onResumeDraft()
            } else {
              onRaiseGrievance()
            }
          }}
          onDiscard={() => void clearDraft()}
        />
      ) : null}

      {!isLoading && attentionItems.length > 0 ? (
        <section aria-label={t('dashboard.needsAttention')} className="space-y-2.5">
          <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
            {t('dashboard.needsAttention')}
          </h2>
          <div className="space-y-2">
            {attentionItems.map((item) => {
              const isResolved = item.canonical_status === 'RESOLVED'
              const promptLabel = isResolved
                ? t('dashboard.resolvedConfirmationNeeded')
                : t('dashboard.clarificationRequested')
              return (
                <div
                  key={`attn-${item.id}`}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#D4E2E7] bg-[#F2F7F9] px-4 py-3"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-[var(--ls-ink)]">{promptLabel}</p>
                    <p className="mt-0.5 break-words text-xs leading-snug text-[var(--ls-muted)]">
                      <span translate="no" className="notranslate">
                        {item.title}
                      </span>{' '}
                      ·{' '}
                      <span translate="no" className="notranslate font-mono">
                        {item.tracking_ref}
                      </span>
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => onOpenDetail(item.tracking_ref)}
                    className="rounded-lg bg-[#24586D] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[#1E4B5D]"
                  >
                    {isResolved ? t('dashboard.reviewAction') : t('dashboard.respondAction')}
                  </button>
                </div>
              )
            })}
          </div>
        </section>
      ) : null}

      <section aria-label={t('dashboard.recentGrievances')} className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
            {t('dashboard.recentGrievances')}
          </h2>
          {recent.length > 0 ? (
            <button
              type="button"
              onClick={onViewAll}
              className="text-xs font-medium text-[#24586D] hover:text-[#1E4B5D] hover:underline"
            >
              {t('dashboard.viewAll')}
            </button>
          ) : null}
        </div>

        {receiptError ? (
          <p
            role="alert"
            className="rounded-lg border border-red-300 bg-[#FDECEC] px-4 py-2.5 text-sm text-red-900"
          >
            {receiptError}
          </p>
        ) : null}

        {isLoading ? (
          <div
            role="status"
            aria-live="polite"
            aria-label={t('dashboard.loadingGrievances')}
            className="divide-y divide-[var(--ls-divider)] rounded-xl border border-[var(--ls-divider)] bg-white p-4 motion-safe:animate-pulse"
          >
            {[0, 1, 2].map((row) => (
              <div
                key={row}
                className="flex items-center justify-between gap-4 py-3 first:pt-0 last:pb-0"
              >
                <div className="flex-1 space-y-2">
                  <div className="h-4 w-48 rounded bg-[var(--ls-hover)]" />
                  <div className="h-3 w-64 max-w-full rounded bg-[var(--ls-hover)]" />
                </div>
                <div className="h-6 w-20 rounded-full bg-[var(--ls-selected)]" />
              </div>
            ))}
            <span className="sr-only">{t('dashboard.loadingGrievances')}</span>
          </div>
        ) : recent.length === 0 ? (
          <div className="rounded-xl border border-[var(--ls-divider)] bg-white px-5 py-8 text-center">
            <p className="text-sm font-semibold text-[var(--ls-ink)]">
              {t('dashboard.emptyTitle')}
            </p>
            <p className="mt-1 text-xs text-[var(--ls-muted)]">
              {t('dashboard.emptyDescription')}
            </p>
            <button
              type="button"
              onClick={onRaiseGrievance}
              className="mt-4 rounded-lg bg-[#24586D] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1E4B5D]"
            >
              {t('dashboard.createFirstGrievance')}
            </button>
          </div>
        ) : (
          <ul className="divide-y divide-[var(--ls-divider)] rounded-xl border border-[var(--ls-divider)] bg-white">
            {recent.map((item) => {
              const categoryLabel = resolveCategoryLabel(
                item.category_id,
                item.category_name,
                nativeLanguage,
              )
              return (
                <li
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-4 py-3.5 transition-colors hover:bg-[var(--ls-canvas)]"
                >
                  <div className="min-w-0 flex-1">
                    <p
                      translate="no"
                      className="notranslate break-words text-sm font-semibold leading-snug text-[var(--ls-ink)]"
                    >
                      {item.title}
                    </p>
                    <p className="mt-0.5 text-xs text-[var(--ls-muted)]">
                      <span translate="no" className="notranslate font-mono">
                        {item.tracking_ref}
                      </span>{' '}
                      ·{' '}
                      <span translate="no" className="notranslate">
                        {categoryLabel}
                      </span>
                      {item.department_name ? (
                        <>
                          {' '}
                          ·{' '}
                          <span translate="no" className="notranslate">
                            {item.department_name}
                          </span>
                        </>
                      ) : null}{' '}
                      · {t('dashboard.submittedOn', { date: formatDate(item.created_at) })}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusPill
                      canonicalStatus={item.canonical_status}
                      label={translateCanonicalStatus(
                        tDynamic,
                        item.canonical_status,
                        item.status_label,
                      )}
                    />
                    <ReceiptDownloadButton
                      trackingRef={item.tracking_ref}
                      variant="compact"
                      onError={setReceiptError}
                    />
                    <button
                      type="button"
                      onClick={() => onOpenDetail(item.tracking_ref)}
                      className="rounded-lg border border-[var(--ls-divider)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:border-[#24586D] hover:text-[#24586D]"
                    >
                      {t('dashboard.viewDetails')}
                    </button>
                  </div>
                </li>
              )
            })}
          </ul>
        )}
      </section>
    </div>
  )

  return (
    <div className="py-2 sm:py-4">
      <CitizenSupportCompanion
        variant="inline"
        userId={profile.id}
        initialLocale={nativeLanguage}
        heroTitle={t('dashboard.homeHeroTitle')}
        heroSubtitle={subtitle}
        onOpenManualForm={onRaiseGrievance}
        onNavigateRoute={onNavigateRoute}
        belowComposerSlot={belowComposerContent}
      />
    </div>
  )
}
