import React, { useId, useMemo, useRef, useState } from 'react'
import { ReceiptDownloadButton } from '../../components/ReceiptDownloadButton'
import { StatusPill } from '../../components/StatusPill'
import { RadiusSearchPanel } from '../location/RadiusSearchPanel'
import { resolveCategoryLabel } from '../../i18n/controlledCatalog'
import { translateCanonicalStatus } from '../../i18n/i18n'
import { useLocale } from '../../i18n/localeContextState'
import type {
  CategoryMasterItem,
  GrievanceFilterGroup,
  GrievanceListResponse,
} from '../../types/citizen'

interface MyGrievancesScreenProps {
  data: GrievanceListResponse | null
  categories?: CategoryMasterItem[]
  activeFilter: GrievanceFilterGroup
  viewMode?: 'list' | 'map'
  isLoading: boolean
  errorMessage: string | null
  onChangeFilter: (filter: GrievanceFilterGroup) => void
  onChangeViewMode?: (mode: 'list' | 'map') => void
  onRetry: () => void
  onOpenDetail: (refOrId: string) => void
  onRaiseNew: () => void
}

const FILTER_IDS: GrievanceFilterGroup[] = [
  'all',
  'under_review',
  'in_progress',
  'resolved',
  'closed',
]

const PAGE_SIZE = 10

type SortMode = 'latest' | 'oldest' | 'ref'

export const MyGrievancesScreen: React.FC<MyGrievancesScreenProps> = ({
  data,
  categories = [],
  activeFilter,
  viewMode,
  isLoading,
  errorMessage,
  onChangeFilter,
  onChangeViewMode,
  onRetry,
  onOpenDetail,
  onRaiseNew,
}) => {
  const { t, tDynamic, nativeLanguage, formatDate } = useLocale()
  const [receiptError, setReceiptError] = useState<string | null>(null)
  const [localViewMode, setLocalViewMode] = useState<'list' | 'map'>('list')
  const [searchQuery, setSearchQuery] = useState('')
  const [sortMode, setSortMode] = useState<SortMode>('latest')
  const [currentPage, setCurrentPage] = useState(1)
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([])
  const panelId = useId()
  const searchInputId = useId()
  const sortSelectId = useId()

  const activeViewMode = viewMode ?? localViewMode
  const switchViewMode = (nextMode: 'list' | 'map') => {
    setLocalViewMode(nextMode)
    onChangeViewMode?.(nextMode)
  }

  const filteredItems = useMemo(() => {
    const rawItems = data?.items ?? []
    const needle = searchQuery.trim().toLowerCase()
    const filtered = needle
      ? rawItems.filter((item) => {
          const hay = [
            item.tracking_ref,
            item.title,
            item.locality,
            item.category_name,
            item.department_name,
            item.taluka_name,
          ]
            .filter(Boolean)
            .join(' ')
            .toLowerCase()
          return hay.includes(needle)
        })
      : rawItems

    return [...filtered].sort((a, b) => {
      if (sortMode === 'oldest') {
        return Date.parse(a.created_at) - Date.parse(b.created_at)
      }
      if (sortMode === 'ref') {
        return a.tracking_ref.localeCompare(b.tracking_ref)
      }
      return Date.parse(b.created_at) - Date.parse(a.created_at)
    })
  }, [data?.items, searchQuery, sortMode])

  const totalPages = Math.max(1, Math.ceil(filteredItems.length / PAGE_SIZE))
  const safePage = Math.min(currentPage, totalPages)
  const pagedItems = useMemo(() => {
    const start = (safePage - 1) * PAGE_SIZE
    return filteredItems.slice(start, start + PAGE_SIZE)
  }, [filteredItems, safePage])

  const handleTabKeyDown = (event: React.KeyboardEvent, index: number) => {
    let nextIndex = -1
    if (event.key === 'ArrowRight') {
      nextIndex = (index + 1) % FILTER_IDS.length
    } else if (event.key === 'ArrowLeft') {
      nextIndex = (index - 1 + FILTER_IDS.length) % FILTER_IDS.length
    } else if (event.key === 'Home') {
      nextIndex = 0
    } else if (event.key === 'End') {
      nextIndex = FILTER_IDS.length - 1
    }

    if (nextIndex >= 0) {
      event.preventDefault()
      setCurrentPage(1)
      onChangeFilter(FILTER_IDS[nextIndex])
      tabRefs.current[nextIndex]?.focus()
    }
  }

  const startIndex = filteredItems.length === 0 ? 0 : (safePage - 1) * PAGE_SIZE + 1
  const endIndex = Math.min(filteredItems.length, safePage * PAGE_SIZE)

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--ls-divider)] pb-4">
        <div>
          <h1 className="ls-serif text-2xl font-bold tracking-tight text-[var(--ls-ink)] sm:text-[30px]">
            {t('myGrievances.title')}
          </h1>
          <p className="mt-1 text-sm text-[var(--ls-muted)]">{t('myGrievances.subtitle')}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div
            role="group"
            aria-label={t('myGrievances.displayViewAria')}
            className="inline-flex rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-0.5 text-xs"
          >
            <button
              type="button"
              aria-pressed={activeViewMode === 'list'}
              onClick={() => switchViewMode('list')}
              className={`rounded-md px-3 py-1.5 font-medium transition-colors ${
                activeViewMode === 'list'
                  ? 'bg-white font-semibold text-[var(--ls-ink)] shadow-2xs'
                  : 'text-[var(--ls-muted)] hover:text-[var(--ls-ink)]'
              }`}
            >
              {t('myGrievances.viewList')}
            </button>
            <button
              type="button"
              aria-label={t('myGrievances.radiusSearch.toggleOpen')}
              aria-pressed={activeViewMode === 'map'}
              onClick={() => switchViewMode('map')}
              className={`rounded-md px-3 py-1.5 font-medium transition-colors ${
                activeViewMode === 'map'
                  ? 'bg-white font-semibold text-[var(--ls-ink)] shadow-2xs'
                  : 'text-[var(--ls-muted)] hover:text-[var(--ls-ink)]'
              }`}
            >
              {t('myGrievances.viewMap')}
            </button>
          </div>

          <button
            type="button"
            onClick={onRaiseNew}
            className="rounded-lg bg-[#24586D] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#1C4556]"
          >
            {t('myGrievances.newGrievance')}
          </button>
        </div>
      </div>

      {activeViewMode === 'map' ? (
        <div className="space-y-4">
          <p className="text-xs text-[var(--ls-muted)]">
            Showing only your own GPS-confirmed grievances and verified spatial layers. Sensitive cases and other citizens’ locations remain hidden.
          </p>
          <RadiusSearchPanel categories={categories} onOpenDetail={onOpenDetail} />
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div
              role="tablist"
              aria-label={t('myGrievances.filterAriaLabel')}
              className="flex flex-wrap gap-1.5"
            >
              {FILTER_IDS.map((filterId, idx) => {
                const active = activeFilter === filterId
                return (
                  <button
                    key={filterId}
                    ref={(el) => {
                      tabRefs.current[idx] = el
                    }}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    aria-controls={panelId}
                    tabIndex={active ? 0 : -1}
                    onClick={() => {
                      setCurrentPage(1)
                      onChangeFilter(filterId)
                    }}
                    onKeyDown={(e) => handleTabKeyDown(e, idx)}
                    className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                      active
                        ? 'border-[#24586D] bg-[#24586D] text-white'
                        : 'border-[var(--ls-border)] bg-white text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]'
                    }`}
                  >
                    {t(`myGrievances.filters.${filterId}`)}
                  </button>
                )
              })}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <label htmlFor={searchInputId} className="sr-only">
                {t('myGrievances.searchPlaceholder')}
              </label>
              <input
                id={searchInputId}
                type="search"
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.target.value)
                  setCurrentPage(1)
                }}
                placeholder={t('myGrievances.searchPlaceholder')}
                className="w-56 rounded-lg border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] focus:border-[#24586D] focus:outline-none sm:w-64"
              />
              <label htmlFor={sortSelectId} className="sr-only">
                {t('myGrievances.sortLabel')}
              </label>
              <select
                id={sortSelectId}
                value={sortMode}
                onChange={(e) => {
                  setSortMode(e.target.value as SortMode)
                  setCurrentPage(1)
                }}
                className="rounded-lg border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)] focus:border-[#24586D] focus:outline-none"
              >
                <option value="latest">{t('myGrievances.sortLatest')}</option>
                <option value="oldest">{t('myGrievances.sortOldest')}</option>
                <option value="ref">{t('myGrievances.sortRef')}</option>
              </select>
            </div>
          </div>

          {!isLoading && !errorMessage ? (
            <p role="status" aria-live="polite" className="sr-only">
              {t('myGrievances.resultsCount', { count: filteredItems.length })}
            </p>
          ) : null}

          {errorMessage ? (
            <div
              role="alert"
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-300 bg-[#FDECEC] px-4 py-3 text-sm text-red-900"
            >
              <span>{errorMessage}</span>
              <button
                type="button"
                onClick={onRetry}
                className="rounded border border-red-300 bg-white px-3 py-1 text-xs font-semibold text-red-900"
              >
                {t('common.retry')}
              </button>
            </div>
          ) : null}

          <div
            id={panelId}
            role="tabpanel"
            className="overflow-hidden rounded-xl border border-[var(--ls-border)] bg-white"
          >
            {receiptError ? (
              <p
                role="alert"
                className="border-b border-red-300 bg-[#FDECEC] px-5 py-2.5 text-sm text-red-900"
              >
                {receiptError}
              </p>
            ) : null}

            {isLoading ? (
              <div
                role="status"
                aria-live="polite"
                aria-label={t('myGrievances.loading')}
                className="animate-pulse divide-y divide-[var(--ls-divider)] p-5"
              >
                {[0, 1, 2, 3].map((row) => (
                  <div
                    key={row}
                    className="flex items-center justify-between gap-4 py-4 first:pt-0 last:pb-0"
                  >
                    <div className="flex-1 space-y-2">
                      <div className="h-4 w-44 rounded bg-slate-200" />
                      <div className="h-3 w-72 max-w-full rounded bg-slate-200" />
                    </div>
                    <div className="h-6 w-24 rounded-full bg-slate-100" />
                  </div>
                ))}
                <span className="sr-only">{t('myGrievances.loading')}</span>
              </div>
            ) : filteredItems.length === 0 ? (
              <div className="px-5 py-12 text-center">
                <p className="text-sm font-semibold text-[var(--ls-ink)]">
                  {activeFilter === 'all' && !searchQuery.trim()
                    ? t('myGrievances.emptyAllTitle')
                    : t('myGrievances.emptyFilteredTitle')}
                </p>
                <p className="mt-1 text-sm text-[var(--ls-muted)]">
                  {activeFilter === 'all' && !searchQuery.trim()
                    ? t('myGrievances.emptyAllDescription')
                    : t('myGrievances.emptyFilteredDescription')}
                </p>
              </div>
            ) : (
              <>
                <ul className="divide-y divide-[var(--ls-divider)]">
                  {pagedItems.map((item) => {
                    const categoryLabel = resolveCategoryLabel(
                      item.category_id,
                      item.category_name,
                      nativeLanguage,
                    )
                    const needsResolutionAction = item.canonical_status === 'RESOLVED'
                    return (
                      <li
                        key={item.id}
                        className="flex flex-wrap items-center justify-between gap-4 px-5 py-4 transition-colors hover:bg-[var(--ls-surface-paper)]/70"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              translate="no"
                              className="notranslate rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-2 py-0.5 font-mono text-xs font-semibold text-[var(--ls-ink)]"
                            >
                              {item.tracking_ref}
                            </span>
                            <StatusPill
                              canonicalStatus={item.canonical_status}
                              label={translateCanonicalStatus(
                                tDynamic,
                                item.canonical_status,
                                item.status_label,
                              )}
                            />
                            {needsResolutionAction ? (
                              <span className="rounded bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-900">
                                {t('myGrievances.resolutionReviewNeeded')}
                              </span>
                            ) : null}
                          </div>

                          <button
                            type="button"
                            onClick={() => onOpenDetail(item.tracking_ref)}
                            className="mt-1.5 block text-left"
                          >
                            <span
                              translate="no"
                              className="notranslate text-sm font-semibold text-[var(--ls-ink)] hover:text-[#24586D]"
                            >
                              {item.title}
                            </span>
                          </button>

                          <p className="mt-0.5 text-xs text-[var(--ls-muted)]">
                            <span translate="no" className="notranslate">
                              {categoryLabel}
                            </span>
                            {item.department_name ? (
                              <>
                                {' · '}
                                <span translate="no" className="notranslate">
                                  {item.department_name}
                                </span>
                              </>
                            ) : null}
                            {item.taluka_name ? ` · ${item.taluka_name}` : ''}
                            {' · '}
                            {t('myGrievances.submittedOn', { date: formatDate(item.created_at) })}
                            {item.updated_at !== item.created_at
                              ? ` · ${t('myGrievances.updatedOn', { date: formatDate(item.updated_at) })}`
                              : ''}
                          </p>
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          <ReceiptDownloadButton
                            trackingRef={item.tracking_ref}
                            variant="compact"
                            onError={setReceiptError}
                          />
                          <button
                            type="button"
                            onClick={() => onOpenDetail(item.tracking_ref)}
                            className="rounded-lg border border-[var(--ls-border)] bg-white px-3.5 py-1.5 text-xs font-semibold text-[var(--ls-ink)] hover:border-[#24586D] hover:text-[#24586D]"
                          >
                            {t('myGrievances.openDetails')}
                          </button>
                        </div>
                      </li>
                    )
                  })}
                </ul>

                {filteredItems.length > PAGE_SIZE ? (
                  <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--ls-divider)] bg-[var(--ls-surface-paper)]/50 px-5 py-3 text-xs text-[var(--ls-muted)]">
                    <span>
                      {t('myGrievances.showingRange', {
                        start: startIndex,
                        end: endIndex,
                        total: filteredItems.length,
                      })}
                    </span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={safePage <= 1}
                        onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                        className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1 font-medium text-[var(--ls-ink)] disabled:opacity-40"
                      >
                        {t('myGrievances.radiusSearch.previousPage')}
                      </button>
                      <button
                        type="button"
                        disabled={safePage >= totalPages}
                        onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                        className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1 font-medium text-[var(--ls-ink)] disabled:opacity-40"
                      >
                        {t('myGrievances.radiusSearch.nextPage')}
                      </button>
                    </div>
                  </div>
                ) : null}
              </>
            )}
          </div>
        </>
      )}
    </div>
  )
}
