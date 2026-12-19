import React, { useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import type { LanguageCode } from '../types/citizen'
import {
  activateGoogleIndianTranslation,
  clearGoogleTranslation,
} from './googleTranslate'
import {
  createTranslator,
  formatLocalizedDate,
  formatLocalizedDateTime,
} from './i18n'
import {
  LocaleContext,
  LocaleSyncContext,
  type LocaleContextValue,
  type LocaleSyncConfig,
} from './localeContextState'
import {
  getLanguageOption,
  isNativeLanguageCode,
  isSupportedGoogleIndianLanguage,
} from './locales'

const PREAUTH_LANG_STORAGE_KEY = 'loksuno.preauth_language'
const GOOGLE_LANG_STORAGE_KEY = 'loksuno.google_indian_language'

function readLocalStorageSafe(key: string): string | null {
  if (typeof window === 'undefined') return null
  try {
    return window.localStorage.getItem(key)
  } catch {
    return null
  }
}

function writeLocalStorageSafe(key: string, value: string | null): void {
  if (typeof window === 'undefined') return
  try {
    if (value === null) {
      window.localStorage.removeItem(key)
    } else {
      window.localStorage.setItem(key, value)
    }
  } catch {
    // Ignore blocked storage in restricted browser contexts
  }
}

interface LocaleProviderProps {
  children: React.ReactNode
  isAuthenticated?: boolean
  onPersistNativeLanguage?: (lang: LanguageCode) => Promise<void>
}

export const LocaleProviderRoot: React.FC<LocaleProviderProps> = ({
  children,
  isAuthenticated = false,
  onPersistNativeLanguage,
}) => {
  const [syncConfig, setSyncConfig] = useState<LocaleSyncConfig | null>(null)
  const syncConfigRef = useRef<LocaleSyncConfig | null>(null)
  const registerSync = useCallback((config: LocaleSyncConfig | null) => {
    syncConfigRef.current = config
    setSyncConfig(config)
  }, [])
  const effectiveIsAuthenticated = syncConfig ? syncConfig.isAuthenticated : isAuthenticated
  const effectiveOnPersistNativeLanguage = syncConfig
    ? syncConfig.onPersistNativeLanguage
    : onPersistNativeLanguage
  const [nativeLanguage, setNativeLanguage] = useState<LanguageCode>(() => {
    const saved = readLocalStorageSafe(PREAUTH_LANG_STORAGE_KEY)
    return isNativeLanguageCode(saved) ? saved : 'en'
  })
  const [googleLanguage, setGoogleLanguage] = useState<string | null>(() => {
    const saved = readLocalStorageSafe(GOOGLE_LANG_STORAGE_KEY)
    return isSupportedGoogleIndianLanguage(saved) ? saved : null
  })
  const [isUpdatingPreference, setIsUpdatingPreference] = useState(false)
  const [preferenceError, setPreferenceError] = useState<string | null>(null)
  const [googleTranslateUnavailable, setGoogleTranslateUnavailable] = useState(false)
  const [domResetEpoch, setDomResetEpoch] = useState(0)

  const committedNativeRef = useRef<LanguageCode>(nativeLanguage)
  const googleLanguageRef = useRef<string | null>(googleLanguage)
  useEffect(() => {
    googleLanguageRef.current = googleLanguage
  }, [googleLanguage])

  const activeLanguage = googleLanguage ?? nativeLanguage
  const isGoogleTranslated = Boolean(googleLanguage)

  // When Google Translate handles another Indian language, serve canonical English
  // so machine translation translates cleanly from English instead of mixing Hindi/Marathi.
  const translatorLang: LanguageCode = isGoogleTranslated ? 'en' : nativeLanguage
  const translator = useMemo(
    () => createTranslator(undefined, translatorLang),
    [translatorLang],
  )

  const languageMeta = useMemo(
    () => getLanguageOption(activeLanguage),
    [activeLanguage],
  )

  useEffect(() => {
    if (typeof document === 'undefined') return
    document.documentElement.lang = activeLanguage
    document.title = translator.t('brand.pageTitle')
  }, [activeLanguage, translator])

  useEffect(() => {
    if (!googleLanguage) return
    const pathname = typeof window !== 'undefined' ? window.location.pathname : ''
    if (pathname.startsWith('/officer') || pathname.startsWith('/admin')) {
      clearGoogleTranslation()
      return
    }
    let active = true
    void activateGoogleIndianTranslation(googleLanguage).then((ok) => {
      if (!active) return
      setGoogleTranslateUnavailable(!ok)
    })
    return () => {
      active = false
    }
  }, [googleLanguage])

  const applyProfilePreference = useCallback((preferredLanguage: LanguageCode) => {
    const safeLang: LanguageCode = isNativeLanguageCode(preferredLanguage)
      ? preferredLanguage
      : 'en'
    committedNativeRef.current = safeLang
    setNativeLanguage(safeLang)
    setPreferenceError(null)
    // Authenticated Supabase profile preference overrides pre-auth local choice cleanly
    // unless a local-only non-native Google language is active and user kept it.
    if (!readLocalStorageSafe(GOOGLE_LANG_STORAGE_KEY)) {
      if (googleLanguageRef.current !== null) {
        setDomResetEpoch((prev) => prev + 1)
      }
      setGoogleLanguage(null)
      clearGoogleTranslation()
      if (typeof document !== 'undefined') {
        document.documentElement.lang = safeLang
      }
    }
  }, [])

  const resetOnSignOut = useCallback(() => {
    setPreferenceError(null)
    setIsUpdatingPreference(false)
    writeLocalStorageSafe(GOOGLE_LANG_STORAGE_KEY, null)
    if (googleLanguageRef.current !== null) {
      setDomResetEpoch((prev) => prev + 1)
    }
    setGoogleLanguage(null)
    setGoogleTranslateUnavailable(false)
    clearGoogleTranslation()
    const preauth = readLocalStorageSafe(PREAUTH_LANG_STORAGE_KEY)
    const restoredNative: LanguageCode = isNativeLanguageCode(preauth) ? preauth : 'en'
    committedNativeRef.current = restoredNative
    setNativeLanguage(restoredNative)
  }, [])

  const selectLanguage = useCallback(
    async (nextCode: string) => {
      setPreferenceError(null)

      if (isSupportedGoogleIndianLanguage(nextCode)) {
        const pathname = typeof window !== 'undefined' ? window.location.pathname : ''
        if (pathname.startsWith('/officer') || pathname.startsWith('/admin')) {
          clearGoogleTranslation()
          setGoogleTranslateUnavailable(true)
          return
        }
        writeLocalStorageSafe(GOOGLE_LANG_STORAGE_KEY, nextCode)
        setGoogleLanguage(nextCode)
        const ok = await activateGoogleIndianTranslation(nextCode)
        setGoogleTranslateUnavailable(!ok)
        return
      }

      if (!isNativeLanguageCode(nextCode)) {
        return
      }

      // Leaving Google Translate back to native language
      const wasGoogleActive = googleLanguage !== null
      writeLocalStorageSafe(GOOGLE_LANG_STORAGE_KEY, null)
      setGoogleLanguage(null)
      setGoogleTranslateUnavailable(false)
      clearGoogleTranslation()
      if (wasGoogleActive) {
        setDomResetEpoch((prev) => prev + 1)
      }

      const resolvedAuth = syncConfigRef.current
        ? syncConfigRef.current.isAuthenticated
        : effectiveIsAuthenticated
      const resolvedPersist = syncConfigRef.current
        ? syncConfigRef.current.onPersistNativeLanguage
        : effectiveOnPersistNativeLanguage

      if (!resolvedAuth) {
        committedNativeRef.current = nextCode
        setNativeLanguage(nextCode)
        writeLocalStorageSafe(PREAUTH_LANG_STORAGE_KEY, nextCode)
        return
      }

      if (!resolvedPersist) {
        setNativeLanguage(nextCode)
        if (typeof document !== 'undefined') {
          document.documentElement.lang = nextCode
        }
        return
      }

      const previousCommitted = committedNativeRef.current
      // Optimistically update UI right away
      setNativeLanguage(nextCode)
      if (typeof document !== 'undefined') {
        document.documentElement.lang = nextCode
      }

      if (nextCode === previousCommitted) {
        return
      }

      setIsUpdatingPreference(true)
      try {
        await resolvedPersist(nextCode)
        committedNativeRef.current = nextCode
      } catch {
        // Restore previously saved preference on API failure
        setNativeLanguage(previousCommitted)
        if (typeof document !== 'undefined') {
          document.documentElement.lang = previousCommitted
        }
        const rollbackTranslator = createTranslator(undefined, previousCommitted)
        setPreferenceError(rollbackTranslator.t('languageSelector.saveFailedRollback'))
      } finally {
        setIsUpdatingPreference(false)
      }
    },
    [googleLanguage, effectiveIsAuthenticated, effectiveOnPersistNativeLanguage],
  )

  const formatDate = useCallback(
    (isoOrDate: string | Date) => formatLocalizedDate(isoOrDate, languageMeta.bcp47),
    [languageMeta.bcp47],
  )

  const formatDateTime = useCallback(
    (isoOrDate: string | Date) => formatLocalizedDateTime(isoOrDate, languageMeta.bcp47),
    [languageMeta.bcp47],
  )

  const value = useMemo<LocaleContextValue>(
    () => ({
      language: activeLanguage,
      nativeLanguage,
      isGoogleTranslated,
      googleTranslateUnavailable,
      domResetEpoch,
      isUpdatingPreference,
      preferenceError,
      clearPreferenceError: () => setPreferenceError(null),
      t: translator.t,
      tDynamic: translator.tDynamic,
      formatDate,
      formatDateTime,
      selectLanguage,
      applyProfilePreference,
      resetOnSignOut,
    }),
    [
      activeLanguage,
      nativeLanguage,
      isGoogleTranslated,
      googleTranslateUnavailable,
      domResetEpoch,
      isUpdatingPreference,
      preferenceError,
      translator,
      formatDate,
      formatDateTime,
      selectLanguage,
      applyProfilePreference,
      resetOnSignOut,
    ],
  )

  return (
    <LocaleSyncContext.Provider value={registerSync}>
      <LocaleContext.Provider value={value}>{children}</LocaleContext.Provider>
    </LocaleSyncContext.Provider>
  )
}

const LocaleSyncBridge: React.FC<LocaleProviderProps> = ({
  children,
  isAuthenticated = false,
  onPersistNativeLanguage,
}) => {
  const registerSync = useContext(LocaleSyncContext)
  useEffect(() => {
    if (!registerSync) return
    registerSync({ isAuthenticated, onPersistNativeLanguage })
    return () => {
      registerSync(null)
    }
  }, [registerSync, isAuthenticated, onPersistNativeLanguage])
  return <>{children}</>
}

export const LocaleProvider: React.FC<LocaleProviderProps> = ({
  children,
  isAuthenticated = false,
  onPersistNativeLanguage,
}) => {
  const existing = useContext(LocaleContext)
  if (existing) {
    return (
      <LocaleSyncBridge
        isAuthenticated={isAuthenticated}
        onPersistNativeLanguage={onPersistNativeLanguage}
      >
        {children}
      </LocaleSyncBridge>
    )
  }
  return (
    <LocaleProviderRoot
      isAuthenticated={isAuthenticated}
      onPersistNativeLanguage={onPersistNativeLanguage}
    >
      {children}
    </LocaleProviderRoot>
  )
}
