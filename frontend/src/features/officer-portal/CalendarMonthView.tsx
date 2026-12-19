import React from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { OfficerCalendarDaySummary, OfficerCalendarEvent } from '../../types/officer'
import { CalendarEventCard } from './CalendarEventCard'

export interface CalendarMonthViewProps {
  startDate: string
  dailySummaries: OfficerCalendarDaySummary[]
  events: OfficerCalendarEvent[]
  onSelectDay: (dateIso: string) => void
  onSelectEvent: (event: OfficerCalendarEvent) => void
}

const WEEKDAY_KEYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'] as const

export const CalendarMonthView: React.FC<CalendarMonthViewProps> = ({
  startDate,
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

  // Compute Monday-first leading padding cells from startDate (YYYY-MM-DD)
  const firstDateObj = new Date(`${startDate}T00:00:00Z`)
  const jsDay = firstDateObj.getUTCDay() // 0=Sun..6=Sat
  const leadingBlanks = (jsDay + 6) % 7 // 0=Mon..6=Sun

  return (
    <section
      aria-label={t('officerCalendar.views.month')}
      className="rounded-lg border border-[var(--ls-border)] bg-white p-4 shadow-xs"
    >
      <div className="grid grid-cols-7 gap-2 border-b border-[var(--ls-border)] pb-2 text-center text-xs font-medium text-[var(--ls-muted)]">
        {WEEKDAY_KEYS.map((dayKey) => (
          <div key={dayKey}>{t(`officerCalendar.weekdays.${dayKey}`)}</div>
        ))}
      </div>

      <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-7">
        {Array.from({ length: leadingBlanks }).map((_, idx) => (
          <div
            key={`blank-${idx}`}
            aria-hidden="true"
            className="hidden min-h-24 rounded-lg bg-[var(--ls-surface-paper)] sm:block"
          />
        ))}

        {dailySummaries.map((day) => {
          const dayEvents = eventsByDate.get(day.date) ?? []
          const dayNum = Number(day.date.split('-')[2])
          return (
            <div
              key={day.date}
              className="flex min-h-28 flex-col rounded-lg border border-[var(--ls-border)] bg-white p-2"
            >
              <div className="flex items-center justify-between gap-1">
                <button
                  type="button"
                  onClick={() => onSelectDay(day.date)}
                  aria-label={`${day.date} (${day.total_events} ${t('officerCalendar.eventsLabel')})`}
                  className="rounded px-1.5 py-0.5 text-xs font-semibold tabular-nums text-[var(--ls-ink)] hover:bg-slate-100 focus:outline-none focus:ring-2 focus:ring-slate-500"
                >
                  {dayNum}
                </button>
                {day.total_events > 0 ? (
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium tabular-nums text-[var(--ls-ink)]">
                    {day.total_events}
                  </span>
                ) : null}
              </div>

              {day.critical_high_count > 0 || day.overdue_count > 0 ? (
                <div className="mt-1 flex flex-wrap gap-1 text-[10px]">
                  {day.critical_high_count > 0 ? (
                    <span className="rounded bg-amber-50 px-1 text-amber-800">
                      P1/P2: {day.critical_high_count}
                    </span>
                  ) : null}
                  {day.overdue_count > 0 ? (
                    <span className="rounded bg-red-50 px-1 text-red-800">
                      {t('officerCalendar.overdueShort')}: {day.overdue_count}
                    </span>
                  ) : null}
                </div>
              ) : null}

              <div className="mt-1.5 space-y-1">
                {dayEvents.slice(0, 3).map((ev) => (
                  <CalendarEventCard
                    key={ev.event_id}
                    event={ev}
                    compact
                    onSelectEvent={onSelectEvent}
                  />
                ))}
                {dayEvents.length > 3 ? (
                  <button
                    type="button"
                    onClick={() => onSelectDay(day.date)}
                    className="w-full text-left text-[10px] font-medium text-[var(--ls-muted)] hover:text-[var(--ls-ink)]"
                  >
                    +{dayEvents.length - 3} {t('officerCalendar.moreEvents')}
                  </button>
                ) : null}
              </div>
            </div>
          )
        })}
      </div>
    </section>
  )
}
