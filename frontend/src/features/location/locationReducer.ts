import type { LocationAction, LocationState } from './location-types'

/**
 * Pure location permission and pin confirmation state machine.
 * Adapted from Claude-Office's pure reducer and permission transition pattern
 * (src/officeReducer.ts and src/permissions.ts).
 */
export const INITIAL_LOCATION_STATE: LocationState = {
  status: 'idle',
  selectionOrigin: null,
  consentGranted: false,
  gpsOrigin: null,
  pinCoords: null,
  selectedAddressLabel: null,
  accuracyMetres: null,
  lowAccuracy: false,
  capturedAt: null,
  pinAdjusted: false,
  errorCode: null,
}

export function locationReducer(state: LocationState, action: LocationAction): LocationState {
  switch (action.type) {
    case 'OPEN_CONSENT_PROMPT':
      return {
        ...state,
        status: 'consent_prompt',
        errorCode: null,
      }

    case 'CANCEL_CONSENT':
      return {
        ...INITIAL_LOCATION_STATE,
      }

    case 'START_LOCATING':
      return {
        ...state,
        status: 'locating',
        consentGranted: true,
        errorCode: null,
      }

    case 'GPS_SUCCESS': {
      if (!state.consentGranted) {
        return state
      }
      return {
        status: 'pin_unconfirmed',
        selectionOrigin: 'browser_gps',
        consentGranted: true,
        gpsOrigin: action.coords,
        pinCoords: action.coords,
        selectedAddressLabel: null,
        accuracyMetres: action.accuracyMetres,
        lowAccuracy: action.lowAccuracy,
        capturedAt: action.capturedAt,
        pinAdjusted: false,
        errorCode: null,
      }
    }

    case 'GPS_ERROR':
      return {
        ...INITIAL_LOCATION_STATE,
        status: 'error',
        errorCode: action.errorCode,
      }

    case 'SELECT_GEOCODED_LOCATION':
      return {
        ...INITIAL_LOCATION_STATE,
        status: 'pin_unconfirmed',
        selectionOrigin: 'geocoded_search',
        consentGranted: false,
        pinCoords: action.coords,
        selectedAddressLabel: action.displayAddress,
      }

    case 'MOVE_PIN': {
      if (state.consentGranted && state.gpsOrigin) {
        return {
          ...state,
          status: 'pin_unconfirmed',
          selectionOrigin: 'browser_gps',
          pinCoords: action.coords,
          pinAdjusted:
            action.coords.lat !== state.gpsOrigin.lat || action.coords.lng !== state.gpsOrigin.lng,
        }
      }
      if (state.selectionOrigin === 'geocoded_search' || state.selectionOrigin === 'manual_map_pin') {
        return {
          ...state,
          status: 'pin_unconfirmed',
          selectionOrigin: 'manual_map_pin',
          consentGranted: false,
          pinCoords: action.coords,
          pinAdjusted: true,
        }
      }
      return state
    }

    case 'RESET_PIN_TO_GPS': {
      if (!state.consentGranted || !state.gpsOrigin) {
        return state
      }
      return {
        ...state,
        status: 'pin_unconfirmed',
        selectionOrigin: 'browser_gps',
        pinCoords: state.gpsOrigin,
        pinAdjusted: false,
      }
    }

    case 'CONFIRM_PIN': {
      if (!state.pinCoords) {
        return state
      }
      if (state.selectionOrigin === 'browser_gps' && !state.consentGranted) {
        return state
      }
      return {
        ...state,
        status: 'pin_confirmed',
      }
    }

    case 'APPLY_AGENT_GPS_LOCATION':
      return {
        status: 'pin_confirmed',
        selectionOrigin: 'browser_gps',
        consentGranted: true,
        gpsOrigin: action.coords,
        pinCoords: action.coords,
        selectedAddressLabel: action.displayAddress ?? null,
        accuracyMetres: action.accuracyMetres,
        lowAccuracy: action.lowAccuracy,
        capturedAt: action.capturedAt,
        pinAdjusted: false,
        errorCode: null,
      }

    case 'USE_MANUAL_FALLBACK':
      return {
        ...INITIAL_LOCATION_STATE,
        status: 'manual_fallback',
      }

    case 'CLEAR_LOCATION':
      return {
        ...INITIAL_LOCATION_STATE,
      }
  }
}
