import React, { useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { OperationalEventItem, OperationalReplayResponse } from './types'

interface OperationalReplayStudioProps {
  timeline: OperationalReplayResponse | null
  onClose?: () => void
}

export const OperationalReplayStudio: React.FC<OperationalReplayStudioProps> = ({
  timeline,
  onClose,
}) => {
  const { t } = useLocale()
  const [currentIndex, setCurrentIndex] = useState<number>(0)

  if (!timeline || timeline.events.length === 0) {
    return (
      <div className="p-4 bg-gray-50 dark:bg-gray-800 rounded-lg text-sm text-gray-500">
        {t('replay.noEvents')}
      </div>
    )
  }

  const events = timeline.events
  const currentEvent: OperationalEventItem = events[currentIndex] || events[0]

  // Reconstruct effective status up to current index from authoritative initial event
  let effectiveStatus = String(events[0]?.payload?.to_status ?? 'SUBMITTED')
  let effectiveOfficer: string | null = null
  let effectiveDept: string | null = null

  for (let i = 0; i <= currentIndex; i++) {
    const ev = events[i]
    if (ev.payload?.to_status) {
      effectiveStatus = String(ev.payload.to_status)
    }
    if (ev.payload?.assigned_officer_id) {
      effectiveOfficer = String(ev.payload.assigned_officer_id)
    }
    if (ev.payload?.department_id) {
      effectiveDept = String(ev.payload.department_id)
    }
  }

  return (
    <div
      data-testid="operational-replay-studio"
      className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-lg p-5 shadow-sm space-y-4 max-w-2xl"
    >
      <div className="flex items-center justify-between border-b pb-3 border-gray-100 dark:border-gray-800">
        <div>
          <h3 className="font-semibold text-gray-900 dark:text-gray-100">
            {t('replay.studioTitle')} — {timeline.tracking_ref}
          </h3>
          <p className="text-xs text-gray-500">{t('replay.studioSubtitle')}</p>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="text-xs px-2.5 py-1 text-gray-500 hover:text-gray-700 dark:text-gray-400"
          >
            {t('common.close')}
          </button>
        )}
      </div>

      {/* Point-in-time Reconstructed State Banner */}
      {timeline.storage_mode === 'degraded' && (
        <div
          role="alert"
          className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900"
        >
          Partial timeline loaded: one or more historical event sources were unavailable.
        </div>
      )}
      <div className="p-4 bg-gradient-to-r from-blue-50 to-indigo-50 dark:from-blue-950 dark:to-indigo-950 rounded-lg border border-blue-100 dark:border-blue-900 space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-[10px] font-mono uppercase tracking-wider text-[var(--ls-brand-800)] dark:text-blue-400 font-bold">
            {t('replay.reconstructedStateTitle')}
          </span>
          <span className="text-xs text-gray-500 font-mono">
            Step {currentIndex + 1} of {events.length}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="px-2.5 py-1 rounded-md text-xs font-bold bg-[var(--ls-brand-800)] text-white">
            {effectiveStatus}
          </span>
          {effectiveOfficer && (
            <span className="px-2 py-0.5 rounded text-[11px] bg-white dark:bg-gray-800 border border-[var(--ls-brand-800)]/30 dark:border-blue-800 text-gray-700 dark:text-gray-300">
              Officer: {effectiveOfficer.slice(0, 8)}…
            </span>
          )}
          {effectiveDept && (
            <span className="px-2 py-0.5 rounded text-[11px] bg-white dark:bg-gray-800 border border-[var(--ls-brand-800)]/30 dark:border-blue-800 text-gray-700 dark:text-gray-300">
              Dept: {effectiveDept.slice(0, 8)}…
            </span>
          )}
        </div>

        <div className="text-xs text-gray-600 dark:text-gray-400 pt-1">
          <span className="font-medium text-gray-700 dark:text-gray-300">
            {currentEvent.summary}
          </span>{' '}
          <span className="text-gray-400 text-[10px]">
            ({new Date(currentEvent.timestamp).toLocaleString()})
          </span>
        </div>
      </div>

      {/* Replay Scrubber Controls */}
      <div className="space-y-2">
        <label htmlFor="timeline-scrubber-slider" className="block text-xs font-medium text-gray-700 dark:text-gray-300">
          {t('replay.scrubberLabel')}: {new Date(currentEvent.timestamp).toLocaleDateString()}
        </label>
        <div className="flex items-center gap-3">
          <button
            type="button"
            disabled={currentIndex === 0}
            onClick={() => setCurrentIndex((prev) => Math.max(0, prev - 1))}
            className="px-2.5 py-1 text-xs bg-gray-100 dark:bg-gray-800 hover:bg-gray-200 rounded font-bold disabled:opacity-30"
          >
            ◀
          </button>
          <input
            id="timeline-scrubber-slider"
            type="range"
            aria-label="Timeline scrubber"
            min={0}
            max={events.length - 1}
            value={currentIndex}
            onChange={(e) => setCurrentIndex(Number(e.target.value))}
            className="flex-1 accent-[var(--ls-brand-800)]"
          />
          <button
            type="button"
            disabled={currentIndex === events.length - 1}
            onClick={() => setCurrentIndex((prev) => Math.min(events.length - 1, prev + 1))}
            className="px-2.5 py-1 text-xs bg-gray-100 dark:bg-gray-800 hover:bg-gray-200 rounded font-bold disabled:opacity-30"
          >
            ▶
          </button>
        </div>
      </div>

      {/* Events List Trace */}
      <div className="space-y-1.5 pt-2 border-t border-gray-100 dark:border-gray-800">
        <h4 className="text-xs font-semibold text-gray-800 dark:text-gray-200">
          {t('replay.eventHistoryTitle')}
        </h4>
        <div className="max-h-48 overflow-y-auto space-y-1 pr-1">
          {events.map((ev, idx) => (
            <div
              key={ev.event_id}
              onClick={() => setCurrentIndex(idx)}
              className={`p-2 rounded text-xs flex items-center justify-between cursor-pointer transition-colors border ${
                idx === currentIndex
                  ? 'bg-[var(--ls-brand-100)]/70 border-blue-400 dark:bg-blue-950/60 dark:border-[var(--ls-brand-800)] font-semibold text-[var(--ls-brand-900)] dark:text-blue-100'
                  : idx < currentIndex
                    ? 'bg-gray-50 dark:bg-gray-950 border-gray-100 dark:border-gray-800 text-gray-700 dark:text-gray-300'
                    : 'bg-white dark:bg-gray-900 border-dashed border-gray-200 dark:border-gray-800 text-gray-400'
              }`}
            >
              <div className="flex items-center gap-2">
                <span className="font-mono text-[10px] text-gray-400">#{idx + 1}</span>
                <span>{ev.summary}</span>
              </div>
              <span className="text-[10px] text-gray-400 font-mono">
                {new Date(ev.timestamp).toLocaleDateString()}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
