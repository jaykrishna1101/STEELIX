import React, { useCallback, useContext, useEffect, useMemo, useState } from 'react'
import {
  AccessibilityContext,
  type AccessibilityContextValue,
} from './accessibilityContextState'
import {
  applyAccessibilityAttributes,
  DEFAULT_ACCESSIBILITY_PREFERENCES,
  loadStoredAccessibilityPreferences,
  readSystemReducedMotion,
  resolveEffectiveReducedMotion,
  saveAccessibilityPreferences,
  type AccessibilityPreferences,
  type ReducedMotionPreference,
  type TextSizeOption,
} from './accessibilityTypes'

interface AccessibilityProviderProps {
  children: React.ReactNode
}

const AccessibilityProviderRoot: React.FC<AccessibilityProviderProps> = ({ children }) => {
  const [preferences, setPreferences] = useState<AccessibilityPreferences>(() =>
    loadStoredAccessibilityPreferences(),
  )
  const [systemReducedMotion, setSystemReducedMotion] = useState<boolean>(() =>
    readSystemReducedMotion(),
  )

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return
    }
    const mediaQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
    const onChange = (event: MediaQueryListEvent) => {
      setSystemReducedMotion(event.matches)
    }

    if (typeof mediaQuery.addEventListener === 'function') {
      mediaQuery.addEventListener('change', onChange)
      return () => mediaQuery.removeEventListener('change', onChange)
    }
    mediaQuery.addListener(onChange)
    return () => mediaQuery.removeListener(onChange)
  }, [])

  const effectiveReducedMotion = useMemo(
    () => resolveEffectiveReducedMotion(preferences.reducedMotion, systemReducedMotion),
    [preferences.reducedMotion, systemReducedMotion],
  )

  useEffect(() => {
    applyAccessibilityAttributes(preferences, effectiveReducedMotion)
  }, [preferences, effectiveReducedMotion])

  const updatePreferences = useCallback(
    (updater: (prev: AccessibilityPreferences) => AccessibilityPreferences) => {
      setPreferences((prev) => {
        const next = updater(prev)
        saveAccessibilityPreferences(next)
        return next
      })
    },
    [],
  )

  const setTextSize = useCallback(
    (textSize: TextSizeOption) => {
      updatePreferences((prev) => ({ ...prev, textSize }))
    },
    [updatePreferences],
  )

  const setHighContrast = useCallback(
    (highContrast: boolean) => {
      updatePreferences((prev) => ({ ...prev, highContrast }))
    },
    [updatePreferences],
  )

  const setReducedMotion = useCallback(
    (reducedMotion: ReducedMotionPreference) => {
      updatePreferences((prev) => ({ ...prev, reducedMotion }))
    },
    [updatePreferences],
  )

  const resetPreferences = useCallback(() => {
    const reset = { ...DEFAULT_ACCESSIBILITY_PREFERENCES }
    saveAccessibilityPreferences(reset)
    setPreferences(reset)
  }, [])

  const value = useMemo<AccessibilityContextValue>(
    () => ({
      preferences,
      systemReducedMotion,
      effectiveReducedMotion,
      setTextSize,
      setHighContrast,
      setReducedMotion,
      resetPreferences,
    }),
    [
      preferences,
      systemReducedMotion,
      effectiveReducedMotion,
      setTextSize,
      setHighContrast,
      setReducedMotion,
      resetPreferences,
    ],
  )

  return <AccessibilityContext.Provider value={value}>{children}</AccessibilityContext.Provider>
}

export const AccessibilityProvider: React.FC<AccessibilityProviderProps> = ({ children }) => {
  const existing = useContext(AccessibilityContext)
  if (existing) {
    return <>{children}</>
  }
  return <AccessibilityProviderRoot>{children}</AccessibilityProviderRoot>
}
