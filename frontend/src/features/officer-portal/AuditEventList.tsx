import React, { useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { AuditComparisonEvent } from '../../types/officer'
import { AuditFieldDiff } from './AuditFieldDiff'

export interface AuditEventListProps {
  events: AuditComparisonEvent[]
}

export const AuditEventList: React.FC<AuditEventListProps> = ({ events }) => {
  const { t, formatDateTime } = useLocale()
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>(() => {
    const initial: Record<string, boolean> = {}
    if (events[0]) initial[events[0].event_id] = true
    return initial
  })

  const toggleEvent = (eventId: string) => {
    setExpandedIds((prev) => ({ ...prev, [eventId]: !prev[eventId] }))
  }

  return (
    <ol aria-label={t('officerAudit.timelineHeading')} className="space-y-3">
      {events.map((ev) => {
        const isExpanded = Boolean(expandedIds[ev.event_id])
        return (
          <li
            key={ev.event_id}
            className="rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-xs"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="font-semibold tabular-nums text-[var(--ls-ink)]">
                    {ev.tracking_ref}
                  </span>
                  <span className="rounded border border-[var(--ls-border)] bg-slate-100 px-2 py-0.5 font-medium text-[var(--ls-ink)]">
                    {ev.event_type}
                  </span>
                  <span className="text-[var(--ls-muted)]">
                    {ev.actor_label} ({t(`officerAudit.actorTypes.${ev.actor_type}`)})
                  </span>
                </div>
                <p className="text-xs tabular-nums text-[var(--ls-muted)]">
                  {formatDateTime(ev.occurred_at)}
                </p>
                {ev.change_reason ? (
                  <p className="text-xs text-[var(--ls-ink)]">
                    <span className="font-medium">{t('officerAudit.reasonLabel')}:</span>{' '}
                    {ev.change_reason}
                  </p>
                ) : null}
              </div>

              <button
                type="button"
                aria-expanded={isExpanded}
                onClick={() => toggleEvent(ev.event_id)}
                className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)] focus:outline-none focus:ring-2 focus:ring-slate-500"
              >
                {isExpanded ? t('officerAudit.hideDiff') : t('officerAudit.showDiff')} (
                {ev.field_diffs.length})
              </button>
            </div>

            {isExpanded ? (
              <div className="mt-4 border-t border-[var(--ls-border)] pt-4">
                <AuditFieldDiff diffs={ev.field_diffs} />
              </div>
            ) : null}
          </li>
        )
      })}
    </ol>
  )
}
