import React, { useId, useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import { navigateSpa } from '../ai-support/tourEngine'
import { claimCitizenEmailIntake } from '../department-ai/api'
import type { ClaimEmailIntakeResponse } from '../department-ai/types'

interface CitizenEmailClaimPanelProps {
  onClaimed?: (trackingRef: string) => void
}

export const CitizenEmailClaimPanel: React.FC<CitizenEmailClaimPanelProps> = ({
  onClaimed,
}) => {
  const { t } = useLocale()
  const inputId = useId()
  const [claimToken, setClaimToken] = useState<string>(() => {
    if (typeof window === 'undefined') return ''
    const params = new URLSearchParams(window.location.search)
    return (params.get('claimToken') ?? params.get('token') ?? '').trim()
  })
  const [submitting, setSubmitting] = useState(false)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [claimResult, setClaimResult] = useState<ClaimEmailIntakeResponse | null>(null)

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const trimmed = claimToken.trim()
    setErrorMessage(null)
    setClaimResult(null)
    if (trimmed.length < 6) {
      setErrorMessage('Enter the claim token provided in your email acknowledgement.')
      return
    }
    setSubmitting(true)
    try {
      const response = await claimCitizenEmailIntake(trimmed)
      setClaimResult(response)
      setClaimToken('')
    } catch (err) {
      setErrorMessage(
        err instanceof Error && err.message.trim()
          ? err.message
          : 'Unable to claim this email grievance right now. Please check the token and account email.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section
      aria-labelledby={`${inputId}-heading`}
      className="rounded-xl border border-[var(--ls-border)] bg-white p-6"
    >
      <div className="border-b border-[var(--ls-divider)] pb-3">
        <h2 id={`${inputId}-heading`} className="ls-serif text-lg font-bold text-[var(--ls-ink)]">
          Claim an emailed grievance
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-[var(--ls-muted)]">
          If you sent a complaint by email, enter your claim token below to link it to this account.
          Only messages originating from your verified sign-in email can be claimed.
        </p>
      </div>

      <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-3" noValidate>
        <div>
          <label htmlFor={inputId} className="block text-xs font-semibold text-[var(--ls-ink)]">
            Email claim token
          </label>
          <div className="mt-1.5 flex flex-wrap gap-2.5">
            <input
              id={inputId}
              type="text"
              translate="no"
              value={claimToken}
              onChange={(e) => {
                setClaimToken(e.target.value)
                if (errorMessage) setErrorMessage(null)
              }}
              placeholder={t('citizenSettings.emailClaimPlaceholder')}
              className="notranslate min-w-0 flex-1 rounded-lg border border-[var(--ls-border)] bg-white px-3 py-2 font-mono text-xs text-[var(--ls-ink)] placeholder:font-sans placeholder:text-[var(--ls-muted)] focus:border-[#24586D] focus:outline-none"
            />
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg bg-[#24586D] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1C4556] disabled:opacity-50"
            >
              {submitting ? 'Claiming...' : 'Claim grievance'}
            </button>
          </div>
        </div>

        {errorMessage ? (
          <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-900">
            {errorMessage}
          </p>
        ) : null}

        {claimResult ? (
          <div
            role="status"
            className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-emerald-200 bg-[#F3FAF6] px-4 py-3 text-xs text-emerald-950"
          >
            <div>
              <p className="font-semibold">
                Grievance claimed and linked:{' '}
                <span translate="no" className="notranslate font-mono">
                  {claimResult.tracking_ref}
                </span>
              </p>
              <p className="mt-0.5 text-[11px] text-emerald-900">
                Identity check: {claimResult.identity_status} · Processing: {claimResult.processing_status}
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                if (onClaimed) {
                  onClaimed(claimResult.tracking_ref)
                } else {
                  navigateSpa(`/portal/grievances/${encodeURIComponent(claimResult.tracking_ref)}`)
                }
              }}
              className="rounded-lg border border-emerald-700 bg-white px-3 py-1.5 font-semibold text-emerald-900 hover:bg-emerald-50"
            >
              Open grievance
            </button>
          </div>
        ) : null}
      </form>
    </section>
  )
}
