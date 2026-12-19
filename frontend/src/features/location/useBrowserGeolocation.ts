import { useCallback, useReducer } from 'react'
import { INITIAL_LOCATION_STATE, locationReducer } from './locationReducer'
import {
  isGeolocationBlockedByPolicy,
  isLowAccuracyReading,
  isSecureGeolocationContext,
  mapGeolocationError,
  normalizeCoordinates,
} from './location-service'
import type { Coordinates, LocationState } from './location-types'
import { GEOLOCATION_TIMEOUT_MS } from './map-config'

export interface UseBrowserGeolocationResult {
  state: LocationState
  openConsentPrompt: () => void
  cancelConsent: () => void
  confirmConsentAndLocate: () => void
  selectGeocodedLocation: (coords: Coordinates, displayAddress: string) => void
  applyAgentGpsLocation: (payload: {
    coords: Coordinates
    accuracyMetres: number | null
    capturedAt: string
    displayAddress?: string | null
  }) => void
  movePin: (coords: Coordinates) => void
  resetPinToGps: () => void
  confirmPin: () => void
  selectManualFallback: () => void
  clearLocation: () => void
}

/**
 * Explicit-consent single-shot browser geolocation hook.
 * Adapted from FixMyStreet web/js/geolocation.js (getCurrentPosition with
 * enableHighAccuracy + timeout + structured error mapping, never watchPosition).
 */
export function useBrowserGeolocation(): UseBrowserGeolocationResult {
  const [state, dispatch] = useReducer(locationReducer, INITIAL_LOCATION_STATE)

  const openConsentPrompt = useCallback(() => {
    dispatch({ type: 'OPEN_CONSENT_PROMPT' })
  }, [])

  const cancelConsent = useCallback(() => {
    dispatch({ type: 'CANCEL_CONSENT' })
  }, [])

  const confirmConsentAndLocate = useCallback(() => {
    if (!isSecureGeolocationContext()) {
      dispatch({ type: 'GPS_ERROR', errorCode: 'INSECURE_CONTEXT' })
      return
    }
    if (isGeolocationBlockedByPolicy()) {
      dispatch({ type: 'GPS_ERROR', errorCode: 'PERMISSIONS_POLICY' })
      return
    }
    if (typeof navigator === 'undefined' || !('geolocation' in navigator)) {
      dispatch({ type: 'GPS_ERROR', errorCode: 'UNSUPPORTED' })
      return
    }

    dispatch({ type: 'START_LOCATING' })

    navigator.geolocation.getCurrentPosition(
      (position) => {
        const normalized = normalizeCoordinates({
          lat: position.coords.latitude,
          lng: position.coords.longitude,
        })
        if (!normalized) {
          dispatch({ type: 'GPS_ERROR', errorCode: 'POSITION_UNAVAILABLE' })
          return
        }
        const rawAcc = position.coords.accuracy
        const accuracyMetres =
          typeof rawAcc === 'number' && Number.isFinite(rawAcc) && rawAcc >= 0
            ? Math.round(rawAcc * 100) / 100
            : null
        dispatch({
          type: 'GPS_SUCCESS',
          coords: normalized,
          accuracyMetres,
          lowAccuracy: isLowAccuracyReading(accuracyMetres),
          capturedAt: new Date(position.timestamp || Date.now()).toISOString(),
        })
      },
      (error) => {
        dispatch({ type: 'GPS_ERROR', errorCode: mapGeolocationError(error) })
      },
      {
        enableHighAccuracy: true,
        timeout: GEOLOCATION_TIMEOUT_MS,
        maximumAge: 0,
      },
    )
  }, [])

  const selectGeocodedLocation = useCallback((coords: Coordinates, displayAddress: string) => {
    const normalized = normalizeCoordinates(coords)
    if (!normalized) return
    dispatch({ type: 'SELECT_GEOCODED_LOCATION', coords: normalized, displayAddress })
  }, [])

  const applyAgentGpsLocation = useCallback(
    (payload: {
      coords: Coordinates
      accuracyMetres: number | null
      capturedAt: string
      displayAddress?: string | null
    }) => {
      const normalized = normalizeCoordinates(payload.coords)
      if (!normalized) return
      const accuracyMetres =
        payload.accuracyMetres !== null &&
        Number.isFinite(payload.accuracyMetres) &&
        payload.accuracyMetres >= 0
          ? Math.round(payload.accuracyMetres * 100) / 100
          : null
      dispatch({
        type: 'APPLY_AGENT_GPS_LOCATION',
        coords: normalized,
        accuracyMetres,
        lowAccuracy: isLowAccuracyReading(accuracyMetres),
        capturedAt: payload.capturedAt,
        displayAddress: payload.displayAddress ?? null,
      })
    },
    [],
  )

  const movePin = useCallback((coords: Coordinates) => {
    const normalized = normalizeCoordinates(coords)
    if (!normalized) return
    dispatch({ type: 'MOVE_PIN', coords: normalized })
  }, [])

  const resetPinToGps = useCallback(() => {
    dispatch({ type: 'RESET_PIN_TO_GPS' })
  }, [])

  const confirmPin = useCallback(() => {
    dispatch({ type: 'CONFIRM_PIN' })
  }, [])

  const selectManualFallback = useCallback(() => {
    dispatch({ type: 'USE_MANUAL_FALLBACK' })
  }, [])

  const clearLocation = useCallback(() => {
    dispatch({ type: 'CLEAR_LOCATION' })
  }, [])

  return {
    state,
    openConsentPrompt,
    cancelConsent,
    confirmConsentAndLocate,
    selectGeocodedLocation,
    applyAgentGpsLocation,
    movePin,
    resetPinToGps,
    confirmPin,
    selectManualFallback,
    clearLocation,
  }
}
