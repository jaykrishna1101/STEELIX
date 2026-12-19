import React from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { OfficerCalendarDaySummary, OfficerCalendarEvent } from '../../types/officer'
import { CalendarEventCard } from './CalendarEventCard'

export interface CalendarWeekViewProps {
  dailySummaries: OfficerCalendarDaySummary[]
  events: OfficerCalendarEvent[]
  onSelectDay: (dateIso: string) => void
  onSelectEvent: (event: OfficerCalendarEvent) => void
}

export const CalendarWeekView: React.FC<CalendarWeekViewProps> = ({
  dailySummaries,
  events,
  onSelectDay,
  onSelectEvent,
}) => {
  const { t } = useLocale()
  const eventsByDate = new Map<string, OfficerCalendarEvent[]>()
  for (const ev of events) {
    const list = eventsByDate.get(ev.event_date) ?? []
    list.push(ev)
    eventsByDate.set(ev.event_date, list)
  }

  return (
    <section
      aria-label={t('officerCalendar.views.week')}
      className="grid grid-cols-1 gap-3 md:grid-cols-7"
    >
      {dailySummaries.map((day) => {
        const dayEvents = eventsByDate.get(day.date) ?? []
        return (
          <div
            key={day.date}
            className="flex min-h-48 flex-col rounded-lg border border-[var(--ls-border)] bg-white p-3 shadow-xs"
          >
            <div className="flex items-center justify-between border-b border-[var(--ls-border)] pb-2">
              <button
                type="button"
                onClick={() => onSelectDay(day.date)}
                className="text-xs font-semibold tabular-nums text-[var(--ls-ink)] hover:underline focus:outline-none focus:ring-2 focus:ring-slate-500"
              >
                {day.date}
              </button>
              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium tabular-nums text-[var(--ls-ink)]">
                {day.total_events}
              </span>
            </div>

            <div className="mt-2 flex-1 space-y-2">
              {dayEvents.length === 0 ? (
                <p className="text-[11px] text-slate-400">{t('officerCalendar.noDayEvents')}</p>
              ) : (
                dayEvents.map((ev) => (
                  <CalendarEventCard
                    key={ev.event_id}
                    event={ev}
                    compact
                    onSelectEvent={onSelectEvent}
                  />
                ))
              )}
            </div>
          </div>
        )
      })}
    </section>
  )
}
