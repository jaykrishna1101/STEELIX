import React, { useEffect, useMemo, useState } from 'react'
import { translateCanonicalStatus } from '../../i18n/i18n'
import { useLocale } from '../../i18n/localeContextState'
import type { GrievanceStatusHistoryItem } from '../../types/citizen'
import { fetchGrievanceTimeline } from './timelineApi'
import type {
  CitizenActivityEventItem,
  CitizenActivityTimelineResponse,
  TimelineActorRole,
  TimelineFilter,
} from './timelineTypes'

interface CitizenActivityTimelineProps {
  trackingRef: string
  fallbackHistory: GrievanceStatusHistoryItem[]
  loadTimelineFn?: (refOrId: string) => Promise<CitizenActivityTimelineResponse>
}

function normalizeRole(raw: string): TimelineActorRole {
  if (raw === 'citizen' || raw === 'officer' || raw === 'supervisor' || raw === 'agent') {
    return raw
  }
  return 'system'
}

function mapFallbackHistory(history: GrievanceStatusHistoryItem[]): CitizenActivityEventItem[] {
  return history.map((entry) => ({
    id: `status:${entry.id}`,
    source: 'status_history',
    occurred_at: entry.created_at,
    event_type: 'STATUS_TRANSITION',
    status_code: entry.to_status,
    status_label: entry.to_status_label,
    actor_role: normalizeRole(entry.actor_kind),
    reason_code: entry.reason_code,
    safe_note: entry.safe_note,
    safe_details: {},
  }))
}

export const CitizenActivityTimeline: React.FC<CitizenActivityTimelineProps> = ({
  trackingRef,
  fallbackHistory,
  loadTimelineFn = fetchGrievanceTimeline,
}) => {
  const { t, tDynamic, formatDateTime } = useLocale()
  const [liveItems, setLiveItems] = useState<CitizenActivityEventItem[] | null>(null)
  const [loadedRef, setLoadedRef] = useState<string | null>(null)
  const [filter, setFilter] = useState<TimelineFilter>('all')

  useEffect(() => {
    let active = true
    void loadTimelineFn(trackingRef)
      .then((res) => {
        if (!active) return
        setLiveItems(res.items)
        setLoadedRef(trackingRef)
      })
      .catch(() => {
        if (!active) return
        setLiveItems(null)
        setLoadedRef(trackingRef)
      })

    return () => {
      active = false
    }
  }, [loadTimelineFn, trackingRef])

  const allItems = useMemo(() => {
    if (liveItems && loadedRef === trackingRef) {
      return liveItems
    }
    return mapFallbackHistory(fallbackHistory)
  }, [fallbackHistory, liveItems, loadedRef, trackingRef])

  const visibleItems = useMemo(() => {
    if (filter === 'status') {
      return allItems.filter((item) => item.event_type === 'STATUS_TRANSITION')
    }
    if (filter === 'milestones') {
      return allItems.filter((item) => item.event_type === 'AUDIT_MILESTONE')
    }
    return allItems
  }, [allItems, filter])

  const renderEventTitle = (item: CitizenActivityEventItem): string => {
    if (item.event_type === 'STATUS_TRANSITION' && item.status_code) {
      return translateCanonicalStatus(
        tDynamic,
        item.status_code,
        item.status_label ?? item.status_code,
      )
    }
    return tDynamic(
      `activityTimeline.actions.${item.reason_code}`,
      undefined,
      item.reason_code,
    )
  }

  const renderEventNote = (item: CitizenActivityEventItem): { text: string | null; untranslated: boolean } => {
    if (item.reason_code === 'CITIZEN_SUBMITTED') {
      return { text: t('grievanceDetail.citizenSubmittedNote'), untranslated: false }
    }
    if (item.reason_code === 'RECEIPT_DOWNLOADED') {
      return { text: t('activityTimeline.notes.receiptDownloaded'), untranslated: false }
    }
    if (item.safe_note) {
      return { text: item.safe_note, untranslated: true }
    }
    return { text: null, untranslated: false }
  }

  const filters: { id: TimelineFilter; label: string }[] = [
    { id: 'all', label: t('activityTimeline.filters.all') },
    { id: 'status', label: t('activityTimeline.filters.status') },
    { id: 'milestones', label: t('activityTimeline.filters.milestones') },
  ]

  return (
    <section className="rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
          {t('grievanceDetail.statusHistoryHeading')}
        </h2>

        <div
          role="group"
          aria-label={t('activityTimeline.filterAriaLabel')}
          className="flex flex-wrap gap-1.5"
        >
          {filters.map((f) => {
            const active = filter === f.id
            return (
              <button
                key={f.id}
                type="button"
                aria-pressed={active}
                onClick={() => setFilter(f.id)}
                className={`rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
                  active
                    ? 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-800)] text-white'
                    : 'border-[var(--ls-border)] bg-white text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]'
                }`}
              >
                {f.label}
              </button>
            )
          })}
        </div>
      </div>

      {visibleItems.length === 0 ? (
        <p className="mt-4 text-xs text-[var(--ls-muted)]">{t('activityTimeline.emptyFiltered')}</p>
      ) : (
        <ol
          aria-label={t('grievanceDetail.historyAriaLabel')}
          className="mt-4 space-y-4 border-l border-[var(--ls-border)] pl-4"
        >
          {visibleItems.map((entry) => {
            const note = renderEventNote(entry)
            const actorLabel = tDynamic(
              `activityTimeline.actors.${entry.actor_role}`,
              undefined,
              entry.actor_role,
            )
            return (
              <li key={entry.id} className="relative">
                <span
                  aria-hidden="true"
                  className={`absolute -left-[21px] top-1.5 h-2 w-2 rounded-full ${
                    entry.event_type === 'STATUS_TRANSITION' ? 'bg-[var(--ls-brand-800)]' : 'bg-slate-400'
                  }`}
                />
                <div className="flex flex-wrap items-center gap-2">
                  <p className="font-mono text-xs text-[var(--ls-muted)]">
                    {formatDateTime(entry.occurred_at)}
                  </p>
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium text-[var(--ls-ink)]">
                    {actorLabel}
                  </span>
                </div>
                <p className="mt-0.5 text-sm font-medium text-[var(--ls-ink)]">
                  {renderEventTitle(entry)}
                </p>
                {note.text ? (
                  <p
                    translate={note.untranslated ? 'no' : undefined}
                    className={`mt-0.5 text-xs text-[var(--ls-muted)] ${
                      note.untranslated ? 'notranslate' : ''
                    }`}
                  >
                    {note.text}
                  </p>
                ) : null}
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}
