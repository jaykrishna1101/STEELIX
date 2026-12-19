import React from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { OfficerCalendarEvent } from '../../types/officer'
import { CalendarEventCard } from './CalendarEventCard'

export interface CalendarDayViewProps {
  selectedDate: string
  events: OfficerCalendarEvent[]
  onSelectEvent: (event: OfficerCalendarEvent) => void
}

export const CalendarDayView: React.FC<CalendarDayViewProps> = ({
  selectedDate,
  events,
  onSelectEvent,
}) => {
  const { t } = useLocale()
  const dayEvents = events.filter((ev) => ev.event_date === selectedDate)

  return (
    <section
      aria-label={t('officerCalendar.views.day')}
      className="space-y-3 rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ls-border)] pb-3">
        <h2 className="text-base font-semibold tabular-nums text-[var(--ls-ink)]">{selectedDate}</h2>
        <span className="rounded-full border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-2.5 py-0.5 text-xs font-medium tabular-nums text-[var(--ls-ink)]">
          {dayEvents.length} {t('officerCalendar.eventsLabel')}
        </span>
      </div>

      {dayEvents.length === 0 ? (
        <p className="py-6 text-center text-sm text-[var(--ls-muted)]">
          {t('officerCalendar.noDayEvents')}
        </p>
      ) : (
        <div className="space-y-3">
          {dayEvents.map((ev) => (
            <CalendarEventCard key={ev.event_id} event={ev} onSelectEvent={onSelectEvent} />
          ))}
        </div>
      )}
    </section>
  )
}
