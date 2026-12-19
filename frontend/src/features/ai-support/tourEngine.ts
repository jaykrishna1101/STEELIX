import { driver } from 'driver.js'
import 'driver.js/dist/driver.css'
import { APPROVED_TOURS, type ApprovedTourDefinition } from './guideRegistry'
import type { SupportedLocale } from './supportTypes'

const ACTIVE_TOUR_STORAGE_KEY = 'loksuno_active_tour_v1'

export function navigateSpa(route: string): void {
  if (typeof window === 'undefined' || !route.startsWith('/')) return
  const current = `${window.location.pathname}${window.location.search}`
  if (current === route) return
  window.history.pushState({}, '', route)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

export interface TourValidationResult {
  allowed: boolean
  reason?: string
  tour?: ApprovedTourDefinition
}

export function validateTourRequest(
  tourId: string,
  isAuthenticated: boolean,
): TourValidationResult {
  const tour = APPROVED_TOURS[tourId]
  if (!tour) {
    return { allowed: false, reason: `Unregistered tour: ${tourId}` }
  }
  if (tour.requiresAuth && !isAuthenticated) {
    return { allowed: false, reason: 'Please sign in first to use this guided walkthrough.' }
  }
  return { allowed: true, tour }
}

/**
 * Wait for a semantic `data-support-target` element to render using MutationObserver.
 */
export function waitForSupportTarget(
  targetId: string,
  timeoutMs = 3000,
): Promise<HTMLElement | null> {
  if (typeof document === 'undefined') return Promise.resolve(null)
  const selector = `[data-support-target="${targetId}"]`
  const existing = document.querySelector<HTMLElement>(selector)
  if (existing) return Promise.resolve(existing)

  return new Promise((resolve) => {
    let settled = false
    const finish = (el: HTMLElement | null) => {
      if (settled) return
      settled = true
      observer.disconnect()
      window.clearTimeout(timer)
      resolve(el)
    }

    const observer = new MutationObserver(() => {
      const found = document.querySelector<HTMLElement>(selector)
      if (found) finish(found)
    })
    observer.observe(document.body, { childList: true, subtree: true })

    const timer = window.setTimeout(() => {
      finish(document.querySelector<HTMLElement>(selector))
    }, timeoutMs)
  })
}

export async function startApprovedTour(
  tourId: string,
  locale: SupportedLocale,
  options: {
    isAuthenticated?: boolean
    startStepIndex?: number
    onNavigate?: (route: string) => void
    onError?: (message: string) => void
    onTelemetryEvent?: (eventType: 'started' | 'completed' | 'failed', tourId: string) => void
  } = {},
): Promise<boolean> {
  const validation = validateTourRequest(tourId, Boolean(options.isAuthenticated))
  if (!validation.allowed || !validation.tour) {
    options.onError?.(validation.reason ?? 'Tour unavailable')
    options.onTelemetryEvent?.('failed', tourId)
    return false
  }

  const tour = validation.tour
  const stepIndex = options.startStepIndex ?? 0
  const step = tour.steps[stepIndex]
  if (!step) {
    window.sessionStorage.removeItem(ACTIVE_TOUR_STORAGE_KEY)
    return false
  }

  const currentFull = `${window.location.pathname}${window.location.search}`
  if (step.route !== '/' && !currentFull.startsWith(step.route)) {
    window.sessionStorage.setItem(
      ACTIVE_TOUR_STORAGE_KEY,
      JSON.stringify({ tourId, locale, stepIndex }),
    )
    if (options.onNavigate) {
      options.onNavigate(step.route)
      return true
    }
    navigateSpa(step.route)
  }

  const targetEl = await waitForSupportTarget(step.targetId, 2500)
  if (!targetEl) {
    // Missing-element recovery: clear stale tour and notify gracefully
    window.sessionStorage.removeItem(ACTIVE_TOUR_STORAGE_KEY)
    options.onError?.(`Target control (${step.targetId}) is not visible on this screen.`)
    options.onTelemetryEvent?.('failed', tourId)
    return false
  }

  options.onTelemetryEvent?.('started', tourId)
  const notice = step.consequentialNotice?.[locale]
  const fullDesc = notice
    ? `${step.description[locale]} (${notice})`
    : step.description[locale]

  const driverObj = driver({
    showProgress: true,
    allowClose: true,
    allowKeyboardControl: true,
    steps: [
      {
        element: targetEl,
        popover: {
          title: step.title[locale],
          description: fullDesc,
        },
      },
    ],
    onDestroyed: () => {
      window.sessionStorage.removeItem(ACTIVE_TOUR_STORAGE_KEY)
      options.onTelemetryEvent?.('completed', tourId)
    },
  })
  driverObj.drive()
  return true
}

export async function resumePendingTour(isAuthenticated: boolean): Promise<void> {
  if (typeof window === 'undefined') return
  const raw = window.sessionStorage.getItem(ACTIVE_TOUR_STORAGE_KEY)
  if (!raw) return
  try {
    const parsed = JSON.parse(raw) as {
      tourId: string
      locale: SupportedLocale
      stepIndex: number
    }
    await startApprovedTour(parsed.tourId, parsed.locale, {
      isAuthenticated,
      startStepIndex: parsed.stepIndex,
    })
  } catch {
    window.sessionStorage.removeItem(ACTIVE_TOUR_STORAGE_KEY)
  }
}
