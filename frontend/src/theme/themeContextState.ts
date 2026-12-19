import { createContext, useContext } from 'react'

export type PortalSurface = 'staff' | 'citizen'
export type ThemePreference = 'auto' | 'graphite'
export type ThemeAppearance = 'staff' | 'citizen' | 'graphite'

export const THEME_STORAGE_KEY = 'loksuno.theme_preference'

function isValidThemePreference(value: unknown): value is ThemePreference {
  return value === 'auto' || value === 'graphite'
}

export function loadStoredThemePreference(): ThemePreference {
  if (typeof window === 'undefined') return 'auto'
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY)
    return isValidThemePreference(raw) ? raw : 'auto'
  } catch {
    return 'auto'
  }
}

export function resolveEffectiveTheme(
  preference: ThemePreference,
  portalSurface: PortalSurface,
): ThemeAppearance {
  if (preference === 'graphite') return 'graphite'
  return portalSurface
}

export interface ThemeContextValue {
  preference: ThemePreference
  portalSurface: PortalSurface
  theme: ThemeAppearance
  setPreference: (next: ThemePreference) => void
  setPortalSurface: (surface: PortalSurface) => void
}

export const ThemeContext = createContext<ThemeContextValue | null>(null)

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext)
  if (!ctx) {
    return {
      preference: 'auto',
      portalSurface: 'staff',
      theme: 'staff',
      setPreference: () => undefined,
      setPortalSurface: () => undefined,
    }
  }
  return ctx
}
