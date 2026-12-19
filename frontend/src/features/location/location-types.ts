export interface Coordinates {
  lat: number
  lng: number
}

export type GpsErrorCode =
  | 'PERMISSION_DENIED'
  | 'POSITION_UNAVAILABLE'
  | 'TIMEOUT'
  | 'UNSUPPORTED'
  | 'INSECURE_CONTEXT'
  | 'PERMISSIONS_POLICY'
  | 'UNKNOWN'

export type LocationCaptureStatus =
  | 'idle'
  | 'consent_prompt'
  | 'locating'
  | 'pin_unconfirmed'
  | 'pin_confirmed'
  | 'manual_fallback'
  | 'error'

export type LocationSelectionOrigin = 'browser_gps' | 'geocoded_search' | 'manual_map_pin'

export interface LocationState {
  status: LocationCaptureStatus
  selectionOrigin: LocationSelectionOrigin | null
  consentGranted: boolean
  gpsOrigin: Coordinates | null
  pinCoords: Coordinates | null
  selectedAddressLabel: string | null
  accuracyMetres: number | null
  lowAccuracy: boolean
  capturedAt: string | null
  pinAdjusted: boolean
  errorCode: GpsErrorCode | null
}

export type LocationAction =
  | { type: 'OPEN_CONSENT_PROMPT' }
  | { type: 'CANCEL_CONSENT' }
  | { type: 'START_LOCATING' }
  | {
      type: 'GPS_SUCCESS'
      coords: Coordinates
      accuracyMetres: number | null
      lowAccuracy: boolean
      capturedAt: string
    }
  | { type: 'GPS_ERROR'; errorCode: GpsErrorCode }
  | { type: 'SELECT_GEOCODED_LOCATION'; coords: Coordinates; displayAddress: string }
  | { type: 'MOVE_PIN'; coords: Coordinates }
  | { type: 'RESET_PIN_TO_GPS' }
  | { type: 'CONFIRM_PIN' }
  | {
      type: 'APPLY_AGENT_GPS_LOCATION'
      coords: Coordinates
      accuracyMetres: number | null
      lowAccuracy: boolean
      capturedAt: string
      displayAddress?: string | null
    }
  | { type: 'USE_MANUAL_FALLBACK' }
  | { type: 'CLEAR_LOCATION' }

export type GrievanceLocationSource =
  | 'BROWSER_GPS_CONFIRMED'
  | 'GEOCODED_SEARCH_CONFIRMED'
  | 'MANUAL_MAP_PIN_CONFIRMED'

export interface GrievanceLocationSubmission {
  latitude: number
  longitude: number
  accuracy_metres: number | null
  location_source: GrievanceLocationSource
  consent_granted: boolean
  confirmed_by_citizen: true
  captured_at: string | null
}
