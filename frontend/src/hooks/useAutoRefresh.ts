import { useEffect, useRef } from 'react'

/**
 * Periodically invokes `onRefresh` while `enabled` is true and the browser tab
 * is visible, and triggers an immediate refresh when the tab regains visibility.
 * Designed for silent background syncing without flashing loading skeletons.
 */
export function useAutoRefresh(
  onRefresh: () => void | Promise<void>,
  enabled: boolean,
  intervalMs = 10000,
): void {
  const onRefreshRef = useRef(onRefresh)
  const inFlightRef = useRef(false)

  useEffect(() => {
    onRefreshRef.current = onRefresh
  }, [onRefresh])

  useEffect(() => {
    if (!enabled || typeof window === 'undefined' || typeof document === 'undefined') {
      return
    }

    const triggerRefresh = () => {
      if (document.visibilityState === 'hidden' || inFlightRef.current) {
        return
      }
      inFlightRef.current = true
      Promise.resolve(onRefreshRef.current())
        .catch(() => {
          // Individual fetchers manage their own error state; silent polling should not throw.
        })
        .finally(() => {
          inFlightRef.current = false
        })
    }

    const timerId = window.setInterval(triggerRefresh, intervalMs)
    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        triggerRefresh()
      }
    }
    document.addEventListener('visibilitychange', handleVisibilityChange)

    return () => {
      window.clearInterval(timerId)
      document.removeEventListener('visibilitychange', handleVisibilityChange)
    }
  }, [enabled, intervalMs])
}
