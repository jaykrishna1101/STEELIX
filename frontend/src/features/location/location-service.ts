import type {
  Coordinates,
  GpsErrorCode,
  GrievanceLocationSubmission,
  LocationState,
} from './location-types'
import { LOW_ACCURACY_THRESHOLD_METRES } from './map-config'

/**
 * Truncate coordinate to 6 decimal places (< 1m accuracy at equator under WGS84).
 * Ported from FixMyStreet perllib/Utils.pm (truncate_coordinate).
 */
export function truncateCoordinate(value: number): number {
  return Math.round(value * 1_000_000) / 1_000_000
}

export function isFiniteLatLng(lat: number, lng: number): boolean {
  return (
    Number.isFinite(lat) &&
    Number.isFinite(lng) &&
    lat >= -90 &&
    lat <= 90 &&
    lng >= -180 &&
    lng <= 180
  )
}

export function normalizeCoordinates(coords: Coordinates): Coordinates | null {
  if (!isFiniteLatLng(coords.lat, coords.lng)) {
    return null
  }
  return {
    lat: truncateCoordinate(coords.lat),
    lng: truncateCoordinate(coords.lng),
  }
}

export function isLowAccuracyReading(accuracyMetres: number | null): boolean {
  return accuracyMetres !== null && Number.isFinite(accuracyMetres)
    ? accuracyMetres > LOW_ACCURACY_THRESHOLD_METRES
    : true
}

/**
 * Validate browser secure context for Geolocation API access.
 * Adapted from FixMyStreet web/js/geolocation.js HTTPS check, allowing localhost for dev.
 */
export function isSecureGeolocationContext(
  win: Pick<Window, 'location' | 'isSecureContext'> | undefined =
    typeof window !== 'undefined' ? window : undefined,
): boolean {
  if (!win) return false
  if (win.isSecureContext === false) return false
  const protocol = win.location?.protocol?.toLowerCase() ?? ''
  const hostname = win.location?.hostname?.toLowerCase() ?? ''
  if (protocol === 'https:') return true
  return hostname === 'localhost' || hostname === '127.0.0.1' || hostname === '[::1]'
}

export function isGeolocationBlockedByPolicy(
  doc: Document | undefined = typeof document !== 'undefined' ? document : undefined,
): boolean {
  if (!doc) return false
  const policyDoc = doc as Document & {
    permissionsPolicy?: { allowsFeature?: (feature: string) => boolean }
    featurePolicy?: { allowsFeature?: (feature: string) => boolean }
  }
  const checker = policyDoc.permissionsPolicy ?? policyDoc.featurePolicy
  if (checker && typeof checker.allowsFeature === 'function') {
    try {
      return checker.allowsFeature('geolocation') === false
    } catch {
      return false
    }
  }
  return false
}

/**
 * Map W3C GeolocationPositionError codes cleanly.
 * Ported from FixMyStreet web/js/geolocation.js error handler with Permissions Policy detection.
 */
export function mapGeolocationError(
  err: Pick<GeolocationPositionError, 'code' | 'message'> | { code?: number; message?: string },
): GpsErrorCode {
  const msg = (err.message ?? '').toLowerCase()
  if (msg.includes('permissions policy') || msg.includes('feature policy')) {
    return 'PERMISSIONS_POLICY'
  }
  switch (err.code) {
    case 1:
      return 'PERMISSION_DENIED'
    case 2:
      return 'POSITION_UNAVAILABLE'
    case 3:
      return 'TIMEOUT'
    default:
      return 'UNKNOWN'
  }
}

export function buildGrievanceLocationSubmission(
  state: LocationState,
): GrievanceLocationSubmission | null {
  if (state.status !== 'pin_confirmed' || !state.pinCoords || !state.selectionOrigin) {
    return null
  }
  const normalized = normalizeCoordinates(state.pinCoords)
  if (!normalized) {
    return null
  }

  if (state.selectionOrigin === 'browser_gps') {
    if (!state.consentGranted) {
      return null
    }
    const accuracy =
      state.accuracyMetres !== null && Number.isFinite(state.accuracyMetres) && state.accuracyMetres >= 0
        ? Math.round(state.accuracyMetres * 100) / 100
        : null

    return {
      latitude: normalized.lat,
      longitude: normalized.lng,
      accuracy_metres: accuracy,
      location_source: 'BROWSER_GPS_CONFIRMED',
      consent_granted: true,
      confirmed_by_citizen: true,
      captured_at: state.capturedAt,
    }
  }

  const locationSource =
    state.selectionOrigin === 'geocoded_search'
      ? 'GEOCODED_SEARCH_CONFIRMED'
      : 'MANUAL_MAP_PIN_CONFIRMED'

  return {
    latitude: normalized.lat,
    longitude: normalized.lng,
    accuracy_metres: null,
    location_source: locationSource,
    consent_granted: false,
    confirmed_by_citizen: true,
    captured_at: state.capturedAt,
  }
}
