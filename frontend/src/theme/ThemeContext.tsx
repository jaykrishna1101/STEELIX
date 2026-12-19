import React, { useCallback, useContext, useEffect, useMemo, useState } from 'react'
import {
  THEME_STORAGE_KEY,
  ThemeContext,
  loadStoredThemePreference,
  resolveEffectiveTheme,
  type PortalSurface,
  type ThemeContextValue,
  type ThemePreference,
} from './themeContextState'

const ThemeProviderRoot: React.FC<{
  defaultSurface?: PortalSurface
  children: React.ReactNode
}> = ({ defaultSurface = 'staff', children }) => {
  const [preference, setPreferenceState] = useState<ThemePreference>(() =>
    loadStoredThemePreference(),
  )
  const [portalSurface, setPortalSurface] = useState<PortalSurface>(defaultSurface)

  const theme = useMemo(
    () => resolveEffectiveTheme(preference, portalSurface),
    [preference, portalSurface],
  )

  useEffect(() => {
    if (typeof document === 'undefined') return
    document.documentElement.dataset.theme = theme
  }, [theme])

  const setPreference = useCallback((next: ThemePreference) => {
    setPreferenceState(next)
    if (typeof window !== 'undefined') {
      try {
        window.localStorage.setItem(THEME_STORAGE_KEY, next)
      } catch {
        // Ignore restricted storage
      }
    }
  }, [])

  const value = useMemo(
    () => ({
      preference,
      portalSurface,
      theme,
      setPreference,
      setPortalSurface,
    }),
    [preference, portalSurface, theme, setPreference],
  )

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

const ThemeSurfaceBridge: React.FC<{
  parent: ThemeContextValue
  defaultSurface?: PortalSurface
  children: React.ReactNode
}> = ({ parent, defaultSurface, children }) => {
  const { setPortalSurface } = parent
  useEffect(() => {
    if (defaultSurface) {
      setPortalSurface(defaultSurface)
    }
  }, [defaultSurface, setPortalSurface])
  return <>{children}</>
}

export const ThemeProvider: React.FC<{
  defaultSurface?: PortalSurface
  children: React.ReactNode
}> = ({ defaultSurface, children }) => {
  const existing = useContext(ThemeContext)
  if (existing) {
    return (
      <ThemeSurfaceBridge parent={existing} defaultSurface={defaultSurface}>
        {children}
      </ThemeSurfaceBridge>
    )
  }
  return <ThemeProviderRoot defaultSurface={defaultSurface}>{children}</ThemeProviderRoot>
}
