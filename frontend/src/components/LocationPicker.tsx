import { forwardRef, useEffect, useId, useState } from 'react'
import type { UseBrowserGeolocationResult } from '../features/location/useBrowserGeolocation'
import { useLocale } from '../i18n/localeContextState'
import {
  forwardGeocodeAddress,
  LokSunoApiError,
  reverseGeocodeCoordinates,
} from '../services/loksunoApi'
import type {
  CategoryMasterItem,
  GeocodingResultItem,
  ReverseGeocodeResponse,
} from '../types/citizen'
import { LocationMapPicker } from './LocationMapPicker'

interface LocationPickerProps {
  geolocation: UseBrowserGeolocationResult
  categories?: CategoryMasterItem[]
  validationError?: string | null
  onClearValidation?: () => void
  onSuggestLocality?: (suggestedLocality: string) => void
  onDetectedAddress?: (displayAddress: string) => void
}

export const LocationPicker = forwardRef<HTMLButtonElement, LocationPickerProps>(
  (
    {
      geolocation,
      categories,
      validationError,
      onClearValidation,
      onSuggestLocality,
      onDetectedAddress,
    },
    confirmButtonRef,
  ) => {
    const { t, nativeLanguage } = useLocale()
    const searchInputId = useId()
    const {
      state,
      openConsentPrompt,
      confirmConsentAndLocate,
      selectGeocodedLocation,
      movePin,
      resetPinToGps,
      confirmPin,
      selectManualFallback,
    } = geolocation

    const [addressQuery, setAddressQuery] = useState('')
    const [searchLoading, setSearchLoading] = useState(false)
    const [searchError, setSearchError] = useState<string | null>(null)
    const [searchResults, setSearchResults] = useState<GeocodingResultItem[] | null>(null)

    const [reverseLoading, setReverseLoading] = useState(false)
    const [reverseError, setReverseError] = useState<string | null>(null)
    const [reverseResult, setReverseResult] = useState<ReverseGeocodeResponse | null>(null)
    const [mapExpanded, setMapExpanded] = useState(false)

    useEffect(() => {
      if (!mapExpanded) return
      const handleKeyDown = (event: KeyboardEvent) => {
        if (event.key === 'Escape') setMapExpanded(false)
      }
      window.addEventListener('keydown', handleKeyDown)
      return () => window.removeEventListener('keydown', handleKeyDown)
    }, [mapExpanded])

    const isMapActive =
      (state.status === 'pin_unconfirmed' || state.status === 'pin_confirmed') &&
      state.pinCoords !== null

    const isGpsOrigin = state.selectionOrigin === 'browser_gps'

    const handleSearchAddress = async () => {
      const cleaned = addressQuery.trim()
      if (cleaned.length < 3 || /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/.test(cleaned)) {
        setSearchError(t('newGrievance.geocoding.queryTooShort'))
        setSearchResults(null)
        return
      }
      setSearchLoading(true)
      setSearchError(null)
      try {
        const res = await forwardGeocodeAddress({
          query: cleaned,
          language: nativeLanguage,
          limit: 5,
        })
        setSearchResults(res.results)
      } catch (err) {
        setSearchError(err instanceof LokSunoApiError ? err.message : t('common.retry'))
        setSearchResults(null)
      } finally {
        setSearchLoading(false)
      }
    }

    const handleReverseLookup = async () => {
      if (!state.pinCoords) return
      setReverseLoading(true)
      setReverseError(null)
      try {
        const res = await reverseGeocodeCoordinates({
          latitude: state.pinCoords.lat,
          longitude: state.pinCoords.lng,
          language: nativeLanguage,
        })
        setReverseResult(res)
        if (res.found && res.result?.display_address) {
          onDetectedAddress?.(res.result.display_address)
        }
      } catch (err) {
        setReverseError(err instanceof LokSunoApiError ? err.message : t('common.retry'))
        setReverseResult(null)
      } finally {
        setReverseLoading(false)
      }
    }

    return (
      <fieldset className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)]/70 p-4 sm:p-5">
        <legend className="float-left mb-1.5 w-full text-sm font-semibold text-[var(--ls-ink)]">
          {t('newGrievance.locationSectionHeading')}
        </legend>

        <p className="clear-both text-xs leading-relaxed text-[var(--ls-muted)]">
          {t('newGrievance.locationSectionIntro')}
        </p>

        {/* Explicit address search (never fires on keystroke — submitted explicitly only) */}
        <div className="mt-3 space-y-2 rounded-md border border-[var(--ls-border)] bg-white p-3">
          <label htmlFor={searchInputId} className="block text-xs font-medium text-[var(--ls-ink)]">
            {t('newGrievance.geocoding.searchHeading')}
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <input
              id={searchInputId}
              type="text"
              translate="no"
              value={addressQuery}
              onChange={(e) => {
                setAddressQuery(e.target.value)
                if (searchError) setSearchError(null)
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  void handleSearchAddress()
                }
              }}
              placeholder={t('newGrievance.geocoding.searchPlaceholder')}
              aria-label={t('newGrievance.geocoding.searchLabel')}
              className="notranslate min-w-[14rem] flex-1 rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs text-[var(--ls-ink)] focus:border-[var(--ls-brand-800)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-brand-800)]/20"
            />
            <button
              type="button"
              disabled={searchLoading}
              aria-busy={searchLoading}
              onClick={() => void handleSearchAddress()}
              className="rounded-md border border-[var(--ls-border)] bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {searchLoading
                ? t('newGrievance.geocoding.searching')
                : t('newGrievance.geocoding.searchButton')}
            </button>
          </div>

          {searchError ? (
            <p role="alert" className="text-xs text-red-800">
              {searchError}
            </p>
          ) : null}

          {searchResults !== null ? (
            searchResults.length === 0 ? (
              <p role="status" className="text-xs text-[var(--ls-muted)]">
                {t('newGrievance.geocoding.noResults')}
              </p>
            ) : (
              <div className="space-y-1.5 pt-1">
                <p role="status" className="text-[11px] font-medium text-[var(--ls-muted)]">
                  {t('newGrievance.geocoding.resultsCount', { count: searchResults.length })}
                </p>
                <ul className="divide-y divide-[var(--ls-border)] rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)]/70">
                  {searchResults.map((item, idx) => (
                    <li
                      key={`${item.latitude}-${item.longitude}-${idx}`}
                      className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-2 text-xs"
                    >
                      <div className="min-w-0 flex-1">
                        <p translate="no" className="notranslate font-medium text-[var(--ls-ink)]">
                          {item.display_address}
                        </p>
                        <p translate="no" className="notranslate font-mono text-[11px] text-[var(--ls-muted)]">
                          {item.latitude.toFixed(6)}, {item.longitude.toFixed(6)}
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => {
                            onClearValidation?.()
                            setReverseResult(null)
                            setReverseError(null)
                            selectGeocodedLocation(
                              { lat: item.latitude, lng: item.longitude },
                              item.display_address,
                            )
                            onDetectedAddress?.(item.display_address)
                          }}
                          className="rounded border border-[var(--ls-brand-800)] bg-white px-2.5 py-1 text-[11px] font-medium text-[var(--ls-brand-800)] hover:bg-[var(--ls-brand-100)]"
                        >
                          {t('newGrievance.geocoding.selectOnMap')}
                        </button>
                        {onSuggestLocality ? (
                          <button
                            type="button"
                            onClick={() =>
                              onSuggestLocality(item.locality_hint || item.display_address)
                            }
                            className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1 text-[11px] font-medium text-[var(--ls-ink)] hover:bg-slate-100"
                          >
                            {t('newGrievance.geocoding.useLocalityButton')}
                          </button>
                        ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            )
          ) : null}
        </div>

        {state.status === 'idle' ? (
          <div className="mt-3 flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={() => {
                onClearValidation?.()
                openConsentPrompt()
              }}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--ls-brand-800)] bg-white px-3.5 py-2 text-xs font-medium text-[var(--ls-brand-800)] hover:bg-[var(--ls-brand-100)]"
            >
              {t('newGrievance.useCurrentLocation')}
            </button>
            <button
              type="button"
              onClick={() => {
                onClearValidation?.()
                selectManualFallback()
              }}
              className="rounded-md border border-[var(--ls-border)] bg-white px-3.5 py-2 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-100"
            >
              {t('newGrievance.continueManualArea')}
            </button>
          </div>
        ) : null}

        {state.status === 'consent_prompt' ? (
          <div
            role="region"
            aria-label={t('newGrievance.consentHeading')}
            className="mt-3 space-y-3 rounded-md border border-[var(--ls-brand-800)]/30 bg-white p-3.5"
          >
            <p className="text-xs font-semibold text-[var(--ls-ink)]">
              {t('newGrievance.consentHeading')}
            </p>
            <p className="text-xs leading-relaxed text-[var(--ls-ink)]">
              {t('newGrievance.consentBody')}
            </p>
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                onClick={() => {
                  onClearValidation?.()
                  confirmConsentAndLocate()
                }}
                className="rounded-md bg-[var(--ls-brand-800)] px-3.5 py-2 text-xs font-medium text-white hover:bg-[var(--ls-brand-700)]"
              >
                {t('newGrievance.allowDetectLocation')}
              </button>
              <button
                type="button"
                onClick={() => {
                  onClearValidation?.()
                  selectManualFallback()
                }}
                className="rounded-md border border-[var(--ls-border)] bg-white px-3.5 py-2 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
              >
                {t('newGrievance.cancelUseManual')}
              </button>
            </div>
          </div>
        ) : null}

        {state.status === 'locating' ? (
          <p
            role="status"
            aria-live="polite"
            className="mt-3 rounded-md border border-[var(--ls-border)] bg-white px-3.5 py-2.5 text-xs font-medium text-[var(--ls-ink)]"
          >
            {t('newGrievance.locating')}
          </p>
        ) : null}

        {state.status === 'error' && state.errorCode ? (
          <div
            role="alert"
            className="mt-3 space-y-2.5 rounded-md border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-950"
          >
            <p>{t(`newGrievance.errors.${state.errorCode}`)}</p>
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                onClick={() => {
                  onClearValidation?.()
                  openConsentPrompt()
                }}
                className="rounded-md border border-amber-400 bg-white px-3 py-1.5 font-medium text-amber-950 hover:bg-amber-100"
              >
                {t('newGrievance.tryAgain')}
              </button>
              <button
                type="button"
                onClick={() => {
                  onClearValidation?.()
                  selectManualFallback()
                }}
                className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 font-medium text-[var(--ls-ink)] hover:bg-slate-100"
              >
                {t('newGrievance.continueManualArea')}
              </button>
            </div>
          </div>
        ) : null}

        {state.status === 'manual_fallback' ? (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2.5 rounded-md border border-[var(--ls-border)] bg-white px-3.5 py-2.5 text-xs text-[var(--ls-ink)]">
            <span>{t('newGrievance.manualFallbackNote')}</span>
            <button
              type="button"
              onClick={() => {
                onClearValidation?.()
                openConsentPrompt()
              }}
              className="font-medium text-[var(--ls-brand-800)] hover:underline"
            >
              {t('newGrievance.useCurrentLocation')}
            </button>
          </div>
        ) : null}

        {isMapActive && state.pinCoords ? (
          <div className="mt-3 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  role="status"
                  aria-live="polite"
                  className={
                    state.status === 'pin_confirmed'
                      ? 'inline-flex items-center rounded-full border border-emerald-300 bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-900'
                      : 'inline-flex items-center rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-950'
                  }
                >
                  {state.status === 'pin_confirmed'
                    ? t('newGrievance.pinConfirmedBadge')
                    : t('newGrievance.pinUnconfirmedBadge')}
                </span>
                {!isGpsOrigin ? (
                  <span className="inline-flex items-center rounded-full border border-[var(--ls-brand-800)]/30 bg-[var(--ls-brand-100)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--ls-brand-900)]">
                    {t('newGrievance.geocoding.sourceSearchBadge')}
                  </span>
                ) : null}
              </div>
              <div className="flex items-center gap-2">
                <span translate="no" className="notranslate font-mono text-xs text-[var(--ls-ink)]">
                  {t('newGrievance.coordinatesLabel')}: {state.pinCoords.lat.toFixed(6)},{' '}
                  {state.pinCoords.lng.toFixed(6)}
                </span>
                <button
                  type="button"
                  onClick={() => setMapExpanded(true)}
                  className="rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1 text-[11px] font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)] sm:hidden"
                >
                  Expand map
                </button>
              </div>
            </div>

            <div
              className={
                mapExpanded
                  ? 'fixed inset-0 z-50 flex flex-col gap-3 bg-[var(--ls-surface-paper)] p-4 sm:static sm:inset-auto sm:z-auto sm:block sm:bg-transparent sm:p-0'
                  : undefined
              }
            >
              {mapExpanded ? (
                <div className="flex items-center justify-between border-b border-[var(--ls-divider)] pb-2.5 sm:hidden">
                  <span className="text-sm font-semibold text-[var(--ls-ink)]">
                    {t('newGrievance.locationSectionHeading')}
                  </span>
                  <button
                    type="button"
                    onClick={() => setMapExpanded(false)}
                    className="rounded-md bg-[#24586D] px-3 py-1.5 text-xs font-medium text-white"
                  >
                    Done
                  </button>
                </div>
              ) : null}
              <div className={mapExpanded ? 'min-h-0 flex-1 overflow-auto sm:overflow-visible' : undefined}>
                <LocationMapPicker
                  pinCoords={state.pinCoords}
                  gpsOrigin={state.gpsOrigin}
                  accuracyMetres={state.accuracyMetres}
                  categories={categories}
                  onMovePin={(coords) => {
                    onClearValidation?.()
                    setReverseResult(null)
                    movePin(coords)
                  }}
                />
              </div>
            </div>

            <p className="text-xs text-[var(--ls-muted)]">{t('newGrievance.mapHelper')}</p>

            {isGpsOrigin ? (
              <div className="space-y-1 text-xs text-[var(--ls-ink)]">
                <p>
                  {state.accuracyMetres !== null
                    ? t('newGrievance.accuracyLabel', {
                        metres: Math.round(state.accuracyMetres),
                      })
                    : t('newGrievance.accuracyUnavailable')}
                </p>
                {state.lowAccuracy ? (
                  <p
                    role="status"
                    className="rounded border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-amber-950"
                  >
                    {t('newGrievance.lowAccuracyWarning')}
                  </p>
                ) : null}
                {state.pinAdjusted ? (
                  <p className="text-[var(--ls-muted)]">{t('newGrievance.pinAdjustedNote')}</p>
                ) : null}
              </div>
            ) : (
              <p className="rounded border border-[var(--ls-brand-800)]/30 bg-[var(--ls-brand-100)]/60 px-2.5 py-1.5 text-xs text-[var(--ls-ink)]">
                {t('newGrievance.geocoding.searchOriginNotice')}
              </p>
            )}

            {reverseError ? (
              <p role="alert" className="rounded border border-red-200 bg-red-50 px-2.5 py-1.5 text-xs text-red-900">
                {reverseError}
              </p>
            ) : null}

            {reverseResult ? (
              <div className="space-y-1.5 rounded-md border border-[var(--ls-border)] bg-white p-3 text-xs">
                <p className="font-semibold text-[var(--ls-ink)]">
                  {t('newGrievance.geocoding.reverseHeading')}
                </p>
                {reverseResult.found && reverseResult.result ? (
                  <>
                    <p translate="no" className="notranslate text-[var(--ls-ink)]">
                      {reverseResult.result.display_address}
                    </p>
                    <p className="text-[11px] text-[var(--ls-muted)]">
                      {t('newGrievance.geocoding.reverseDisclaimer')}
                    </p>
                    {onSuggestLocality ? (
                      <button
                        type="button"
                        onClick={() =>
                          onSuggestLocality(
                            reverseResult.result?.locality_hint ||
                              reverseResult.result?.display_address ||
                              '',
                          )
                        }
                        className="rounded border border-[var(--ls-brand-800)] bg-white px-2.5 py-1 text-[11px] font-medium text-[var(--ls-brand-800)] hover:bg-[var(--ls-brand-100)]"
                      >
                        {t('newGrievance.geocoding.useLocalityButton')}
                      </button>
                    ) : null}
                  </>
                ) : (
                  <p className="text-[var(--ls-muted)]">{t('newGrievance.geocoding.reverseNotFound')}</p>
                )}
              </div>
            ) : null}

            {validationError ? (
              <p
                role="alert"
                className="rounded border border-red-200 bg-red-50 px-2.5 py-1.5 text-xs text-red-900"
              >
                {validationError}
              </p>
            ) : null}

            <div className="flex flex-wrap items-center gap-2.5">
              {state.status !== 'pin_confirmed' ? (
                <button
                  ref={confirmButtonRef}
                  type="button"
                  onClick={() => {
                    onClearValidation?.()
                    confirmPin()
                  }}
                  className="rounded-md bg-emerald-800 px-3.5 py-2 text-xs font-medium text-white hover:bg-emerald-900"
                >
                  {t('newGrievance.confirmLocationButton')}
                </button>
              ) : null}

              <button
                type="button"
                disabled={reverseLoading}
                aria-busy={reverseLoading}
                onClick={() => void handleReverseLookup()}
                className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-100 disabled:opacity-50"
              >
                {reverseLoading
                  ? t('newGrievance.geocoding.reversing')
                  : t('newGrievance.geocoding.reverseButton')}
              </button>

              {isGpsOrigin && state.pinAdjusted ? (
                <button
                  type="button"
                  onClick={() => {
                    onClearValidation?.()
                    resetPinToGps()
                  }}
                  className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-100"
                >
                  {t('newGrievance.resetToGpsButton')}
                </button>
              ) : null}

              <button
                type="button"
                onClick={() => {
                  onClearValidation?.()
                  openConsentPrompt()
                }}
                className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-100"
              >
                {t('newGrievance.redetectGpsButton')}
              </button>

              <button
                type="button"
                onClick={() => {
                  onClearValidation?.()
                  setReverseResult(null)
                  selectManualFallback()
                }}
                className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-100"
              >
                {t('newGrievance.removePinUseManualButton')}
              </button>
            </div>
          </div>
        ) : null}
      </fieldset>
    )
  },
)

LocationPicker.displayName = 'LocationPicker'
