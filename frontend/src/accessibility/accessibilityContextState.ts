import { createContext, useContext } from 'react'
import {
  DEFAULT_ACCESSIBILITY_PREFERENCES,
  type AccessibilityPreferences,
  type ReducedMotionPreference,
  type TextSizeOption,
} from './accessibilityTypes'

export interface AccessibilityContextValue {
  preferences: AccessibilityPreferences
  systemReducedMotion: boolean
  effectiveReducedMotion: boolean
  setTextSize: (size: TextSizeOption) => void
  setHighContrast: (enabled: boolean) => void
  setReducedMotion: (mode: ReducedMotionPreference) => void
  resetPreferences: () => void
}

export const AccessibilityContext = createContext<AccessibilityContextValue | null>(null)

export function useAccessibility(): AccessibilityContextValue {
  const ctx = useContext(AccessibilityContext)
  if (!ctx) {
    return {
      preferences: DEFAULT_ACCESSIBILITY_PREFERENCES,
      systemReducedMotion: false,
      effectiveReducedMotion: false,
      setTextSize: () => undefined,
      setHighContrast: () => undefined,
      setReducedMotion: () => undefined,
      resetPreferences: () => undefined,
    }
  }
  return ctx
}
