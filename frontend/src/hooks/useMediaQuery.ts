import { useCallback, useSyncExternalStore } from 'react'

/**
 * Matches a CSS media query safely, falling back cleanly when window.matchMedia
 * is unavailable (e.g., SSR or lightweight JSDOM unit tests).
 */
export function useMediaQuery(query: string, defaultMatches = true): boolean {
  const subscribe = useCallback(
    (onStoreChange: () => void) => {
      if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
        return () => {}
      }
      const mql = window.matchMedia(query)
      if (typeof mql.addEventListener === 'function') {
        mql.addEventListener('change', onStoreChange)
        return () => mql.removeEventListener('change', onStoreChange)
      }
      mql.addListener(onStoreChange)
      return () => mql.removeListener(onStoreChange)
    },
    [query],
  )

  const getSnapshot = useCallback(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return defaultMatches
    }
    return window.matchMedia(query).matches
  }, [query, defaultMatches])

  return useSyncExternalStore(subscribe, getSnapshot, () => defaultMatches)
}
