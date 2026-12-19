import React from 'react'
import type { HandoffTicketResponse } from './supportTypes'

interface SupportHandoffPanelProps {
  activeTicket: HandoffTicketResponse | null
  consentChecked: boolean
  setConsentChecked: (checked: boolean) => void
  callbackPhone: string
  setCallbackPhone: (value: string) => void
  callbackWindow: 'MORNING_9_12' | 'AFTERNOON_12_16' | 'EVENING_16_19' | 'ANYTIME'
  setCallbackWindow: (value: 'MORNING_9_12' | 'AFTERNOON_12_16' | 'EVENING_16_19' | 'ANYTIME') => void
  handoffError: string | null
  onBackToAi: () => void
  onCancelTicket: () => Promise<void>
  onJoinHumanQueue: () => Promise<void>
  onScheduleCallback: () => Promise<void>
}

export const SupportHandoffPanel: React.FC<SupportHandoffPanelProps> = ({
  activeTicket,
  consentChecked,
  setConsentChecked,
  callbackPhone,
  setCallbackPhone,
  callbackWindow,
  setCallbackWindow,
  handoffError,
  onBackToAi,
  onCancelTicket,
  onJoinHumanQueue,
  onScheduleCallback,
}) => (
  <div className="flex-1 space-y-3 overflow-y-auto p-4 text-xs text-[var(--ls-ink)]">
    <div className="flex items-center justify-between">
      <h3 className="text-sm font-semibold text-[#14532d]">Human Support & Callback</h3>
      <button
        type="button"
        onClick={onBackToAi}
        className="rounded border border-[var(--ls-border)] px-2 py-1 text-xs hover:bg-stone-100"
      >
        Back to AI
      </button>
    </div>

    {activeTicket ? (
      <div className="space-y-2 rounded-lg border border-[#166534]/25 bg-[#f0fdf4] p-3">
        <p className="font-semibold text-[#14532d]">Status: {activeTicket.status}</p>
        <p className="text-[var(--ls-muted)]">{activeTicket.honest_status_note}</p>
        <p className="text-[11px] text-[var(--ls-muted)]">Ticket: {activeTicket.ticket_id}</p>
        {activeTicket.status !== 'CANCELLED' && (
          <button
            type="button"
            onClick={() => void onCancelTicket()}
            className="rounded border border-red-300 bg-white px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-50"
          >
            Cancel Request
          </button>
        )}
      </div>
    ) : (
      <div className="space-y-3">
        <label className="flex items-start gap-2 rounded border border-[var(--ls-border)] bg-stone-50 p-2.5">
          <input
            type="checkbox"
            checked={consentChecked}
            onChange={(e) => setConsentChecked(e.target.checked)}
            className="mt-0.5"
          />
          <span>
            I consent to sharing a non-sensitive summary of this conversation with an authorised
            LokSuno support representative.
          </span>
        </label>

        <button
          type="button"
          onClick={() => void onJoinHumanQueue()}
          className="w-full rounded-md bg-[#15803d] px-3 py-2 text-xs font-semibold text-white hover:bg-[#166534]"
        >
          Join Human Support Queue
        </button>

        <div className="border-t border-[var(--ls-border)] pt-3 space-y-2">
          <p className="font-semibold">Or request a callback</p>
          <input
            type="tel"
            value={callbackPhone}
            onChange={(e) => setCallbackPhone(e.target.value)}
            placeholder="Phone number (7-20 digits)"
            className="w-full rounded border border-[var(--ls-border)] px-2.5 py-1.5 text-xs"
          />
          <select
            aria-label="Preferred callback window"
            value={callbackWindow}
            onChange={(e) =>
              setCallbackWindow(
                e.target.value as
                  | 'MORNING_9_12'
                  | 'AFTERNOON_12_16'
                  | 'EVENING_16_19'
                  | 'ANYTIME',
              )
            }
            className="w-full rounded border border-[var(--ls-border)] px-2.5 py-1.5 text-xs"
          >
            <option value="ANYTIME">Anytime</option>
            <option value="MORNING_9_12">Morning (9 AM - 12 PM)</option>
            <option value="AFTERNOON_12_16">Afternoon (12 PM - 4 PM)</option>
            <option value="EVENING_16_19">Evening (4 PM - 7 PM)</option>
          </select>
          <button
            type="button"
            onClick={() => void onScheduleCallback()}
            className="w-full rounded-md border border-[#15803d] bg-white px-3 py-2 text-xs font-semibold text-[#15803d] hover:bg-[#f0fdf4]"
          >
            Request Callback
          </button>
        </div>

        {handoffError && <p className="text-xs text-red-700">{handoffError}</p>}
      </div>
    )}
  </div>
)
