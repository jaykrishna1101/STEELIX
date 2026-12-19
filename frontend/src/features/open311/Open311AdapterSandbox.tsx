import React, { useEffect, useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import {
  createOpen311Request,
  fetchOpen311RequestStatus,
  fetchOpen311Services,
} from './api'
import type {
  Open311CreatedResponse,
  Open311RequestStatusResponse,
  Open311ServiceItem,
} from './types'

export const Open311AdapterSandbox: React.FC = () => {
  const { t } = useLocale()
  const [services, setServices] = useState<Open311ServiceItem[]>([])
  const [selectedService, setSelectedService] = useState<string>('ROAD_POTHOLE')
  const [description, setDescription] = useState<string>('')
  const [address, setAddress] = useState<string>('')
  const [lat, setLat] = useState<string>('19.1383')
  const [long, setLong] = useState<string>('77.3210')
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false)
  const [submissionResult, setSubmissionResult] = useState<Open311CreatedResponse | null>(null)
  const [statusLookupId, setStatusLookupId] = useState<string>('')
  const [statusResult, setStatusResult] = useState<Open311RequestStatusResponse | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  useEffect(() => {
    void fetchOpen311Services()
      .then((data) => {
        setServices(data)
        if (data.length > 0 && !selectedService) {
          setSelectedService(data[0].service_code)
        }
      })
      .catch((err) => {
        setErrorMsg(err instanceof Error ? err.message : String(err))
      })
  }, [selectedService])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    setIsSubmitting(true)
    setErrorMsg(null)
    setSubmissionResult(null)
    try {
      const res = await createOpen311Request({
        service_code: selectedService,
        description,
        address_string: address || undefined,
        lat: lat ? parseFloat(lat) : undefined,
        long: long ? parseFloat(long) : undefined,
      })
      if (res.length > 0) {
        setSubmissionResult(res[0])
        setStatusLookupId(res[0].service_request_id)
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err))
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleLookup = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!statusLookupId) return
    setErrorMsg(null)
    setStatusResult(null)
    try {
      const res = await fetchOpen311RequestStatus(statusLookupId)
      if (res.length > 0) {
        setStatusResult(res[0])
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err))
    }
  }

  return (
    <div className="space-y-6 rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs">
      <div className="border-b border-[var(--ls-border)] pb-4">
        <h2 className="text-xl font-bold text-[var(--ls-ink)]">
          {t('open311.sandboxTitle')}
        </h2>
        <p className="mt-1 text-sm text-[var(--ls-muted)]">
          {t('open311.sandboxSubtitle')}
        </p>
        <div
          role="note"
          className="mt-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950"
        >
          <span className="font-semibold">Live database write warning:</span> Submitting this Open311 form creates a real persisted grievance record and audit trail in the active database — it is not a dry run.
        </div>
      </div>

      {errorMsg && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          {errorMsg}
        </div>
      )}

      {/* Services Catalog */}
      <div>
        <h3 className="mb-2 text-sm font-semibold uppercase tracking-wider text-[var(--ls-muted)]">
          {t('open311.catalogHeading')}
        </h3>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {services.map((svc) => (
            <div
              key={svc.service_code}
              className={`rounded-lg border p-3 cursor-pointer transition ${
                selectedService === svc.service_code
                  ? 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-100)]/50'
                  : 'border-[var(--ls-border)] hover:border-[var(--ls-border)]'
              }`}
              onClick={() => setSelectedService(svc.service_code)}
            >
              <div className="font-semibold text-[var(--ls-ink)] text-sm">{svc.service_name}</div>
              <div className="text-xs text-[var(--ls-muted)] mt-1">{svc.service_code}</div>
              <p className="text-xs text-[var(--ls-muted)] mt-1">{svc.description}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Submission Form */}
      <form onSubmit={(e) => void handleCreate(e)} className="space-y-4 border-t border-[var(--ls-border)] pt-4">
        <h3 className="text-sm font-semibold uppercase tracking-wider text-[var(--ls-muted)]">
          {t('open311.submitHeading')}
        </h3>

        <div>
          <label htmlFor="service-code-select" className="block text-xs font-medium text-[var(--ls-ink)]">
            {t('open311.serviceCodeLabel')}
          </label>
          <select
            id="service-code-select"
            value={selectedService}
            onChange={(e) => setSelectedService(e.target.value)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white p-2 text-sm"
          >
            {services.map((s) => (
              <option key={s.service_code} value={s.service_code}>
                {s.service_name} ({s.service_code})
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="open311-desc" className="block text-xs font-medium text-[var(--ls-ink)]">
            {t('open311.descriptionLabel')}
          </label>
          <textarea
            id="open311-desc"
            rows={2}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            required
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] p-2 text-sm"
            placeholder="Report details..."
          />
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div>
            <label htmlFor="open311-address" className="block text-xs font-medium text-[var(--ls-ink)]">
              {t('open311.addressLabel')}
            </label>
            <input
              id="open311-address"
              type="text"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              className="mt-1 block w-full rounded-md border border-[var(--ls-border)] p-2 text-sm"
              placeholder="e.g. Station Road, Nanded"
            />
          </div>
          <div>
            <label htmlFor="open311-lat" className="block text-xs font-medium text-[var(--ls-ink)]">
              Latitude
            </label>
            <input
              id="open311-lat"
              type="text"
              value={lat}
              onChange={(e) => setLat(e.target.value)}
              className="mt-1 block w-full rounded-md border border-[var(--ls-border)] p-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="open311-long" className="block text-xs font-medium text-[var(--ls-ink)]">
              Longitude
            </label>
            <input
              id="open311-long"
              type="text"
              value={long}
              onChange={(e) => setLong(e.target.value)}
              className="mt-1 block w-full rounded-md border border-[var(--ls-border)] p-2 text-sm"
            />
          </div>
        </div>

        <button
          type="submit"
          disabled={isSubmitting || !description}
          className="rounded-md bg-[var(--ls-brand-800)] px-4 py-2 text-sm font-medium text-white hover:bg-[var(--ls-brand-800)] disabled:opacity-50"
        >
          {isSubmitting ? t('open311.submitting') : `${t('open311.submitButton')} (Writes Live Record)`}
        </button>
      </form>

      {/* Submission Result */}
      {submissionResult && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4">
          <div className="text-sm font-semibold text-[var(--ls-brand-800)]">
            {t('open311.createdTitle')}
          </div>
          <div className="mt-1 text-xs text-[var(--ls-brand-800)]">
            Request ID: <span className="font-mono font-bold">{submissionResult.service_request_id}</span>
          </div>
          {submissionResult.service_notice && (
            <div className="mt-1 text-xs text-emerald-600">{submissionResult.service_notice}</div>
          )}
        </div>
      )}

      {/* Lookup Form */}
      <form onSubmit={(e) => void handleLookup(e)} className="border-t border-[var(--ls-border)] pt-4 space-y-3">
        <h3 className="text-sm font-semibold uppercase tracking-wider text-[var(--ls-muted)]">
          {t('open311.statusLookupHeading')}
        </h3>
        <div className="flex gap-2">
          <input
            type="text"
            value={statusLookupId}
            onChange={(e) => setStatusLookupId(e.target.value)}
            placeholder="311-..."
            className="flex-1 rounded-md border border-[var(--ls-border)] p-2 text-sm font-mono"
          />
          <button
            type="submit"
            className="rounded-md bg-slate-800 px-4 py-2 text-sm font-medium text-white hover:bg-[var(--ls-brand-800)]"
          >
            {t('open311.lookupButton')}
          </button>
        </div>
      </form>

      {/* Lookup Result */}
      {statusResult && (
        <div className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-4 text-xs space-y-1">
          <div className="font-semibold text-[var(--ls-ink)] text-sm">
            Status: <span className="uppercase text-[var(--ls-brand-800)]">{statusResult.status}</span>
          </div>
          <div>Agency: {statusResult.agency_responsible}</div>
          <div>Service: {statusResult.service_name} ({statusResult.service_code})</div>
          <div>Description: {statusResult.description}</div>
          <div>Requested At: {statusResult.requested_datetime}</div>
        </div>
      )}
    </div>
  )
}
