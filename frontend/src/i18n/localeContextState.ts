import { createContext, useContext } from 'react'
import type { LanguageCode } from '../types/citizen'
import {
  createTranslator,
  formatLocalizedDate,
  formatLocalizedDateTime,
  type TranslationKey,
  type TranslationVars,
} from './i18n'

export interface LocaleContextValue {
  /** Active display code: either native ('en' | 'hi' | 'mr') or a Google Indian language code. */
  language: string
  /** Underlying persisted native portal language ('en' | 'hi' | 'mr'). */
  nativeLanguage: LanguageCode
  isGoogleTranslated: boolean
  googleTranslateUnavailable: boolean
  /** Increments when leaving Google Translate so React remounts clean unwrapped text nodes. */
  domResetEpoch: number
  isUpdatingPreference: boolean
  preferenceError: string | null
  clearPreferenceError: () => void
  t: (key: TranslationKey, vars?: TranslationVars) => string
  tDynamic: (key: string, vars?: TranslationVars, fallback?: string) => string
  formatDate: (isoOrDate: string | Date) => string
  formatDateTime: (isoOrDate: string | Date) => string
  /** Switch portal language (native or Google Indian language). */
  selectLanguage: (nextCode: string) => Promise<void>
  /** Restore language cleanly when an authenticated Supabase profile loads or updates. */
  applyProfilePreference: (preferredLanguage: LanguageCode) => void
  /** Clear session-scoped preference error / restore pre-auth default cleanly on sign-out. */
  resetOnSignOut: () => void
}

export interface LocaleSyncConfig {
  isAuthenticated: boolean
  onPersistNativeLanguage?: (lang: LanguageCode) => Promise<void>
}

export const LocaleContext = createContext<LocaleContextValue | null>(null)
export const LocaleSyncContext = createContext<((config: LocaleSyncConfig | null) => void) | null>(null)

export function useLocale(): LocaleContextValue {
  const ctx = useContext(LocaleContext)
  if (!ctx) {
    // Graceful fallback if a subcomponent is mounted standalone in unit tests without Provider
    const fallback = createTranslator(undefined, 'en')
    return {
      language: 'en',
      nativeLanguage: 'en',
      isGoogleTranslated: false,
      googleTranslateUnavailable: false,
      domResetEpoch: 0,
      isUpdatingPreference: false,
      preferenceError: null,
      clearPreferenceError: () => undefined,
      t: fallback.t,
      tDynamic: fallback.tDynamic,
      formatDate: (v) => formatLocalizedDate(v, 'en-IN'),
      formatDateTime: (v) => formatLocalizedDateTime(v, 'en-IN'),
      selectLanguage: async () => undefined,
      applyProfilePreference: () => undefined,
      resetOnSignOut: () => undefined,
    }
  }
  return ctx
}
