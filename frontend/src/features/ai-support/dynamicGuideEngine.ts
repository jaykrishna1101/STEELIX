import { driver, type Driver } from 'driver.js'
import 'driver.js/dist/driver.css'
import { getRegisteredAppElement } from './appIntelligence'
import type { DynamicGuideAction } from './supportTypes'
import { navigateSpa, waitForSupportTarget } from './tourEngine'

let activeDriver: Driver | null = null
let activeLockCleanup: (() => void) | null = null
let suppressingExitCallback = false

export function clearActiveHighlight(): void {
  if (activeLockCleanup) {
    try {
      activeLockCleanup()
    } catch {
      // Ignore listener cleanup errors
    }
    activeLockCleanup = null
  }
  if (activeDriver) {
    suppressingExitCallback = true
    try {
      activeDriver.destroy()
    } catch {
      // Ignore cleanup errors
    } finally {
      suppressingExitCallback = false
    }
    activeDriver = null
  }
}

function findElementSafely(targetId: string): HTMLElement | null {
  if (typeof document === 'undefined') return null
  // Validate targetId contains only safe semantic characters (no arbitrary CSS/JS)
  if (!/^[a-zA-Z0-9._-]+$/.test(targetId)) {
    return null
  }
  const byAttr = document.querySelector<HTMLElement>(`[data-support-target="${targetId}"]`)
  if (byAttr) return byAttr

  // Fallback: match registered element's accessible_name on visible interactive controls
  const reg = getRegisteredAppElement(targetId)
  if (reg) {
    const candidates = document.querySelectorAll<HTMLElement>('button, a[href], input, select, h1, h2')
    for (const el of candidates) {
      if (el.closest('[data-support-companion-root="true"]')) continue
      const label = (el.getAttribute('aria-label') || el.textContent || '').trim()
      if (label.toLowerCase() === reg.accessible_name.toLowerCase()) {
        return el
      }
    }
  }
  return null
}

/**
 * Execute a validated DynamicGuideAction on the live DOM using driver.js.
 * Never executes arbitrary JS/CSS and never auto-clicks consequential actions.
 */
export async function executeDynamicGuideAction(
  action: DynamicGuideAction,
  options: {
    onMissingTarget?: (targetId: string) => void
    onClear?: () => void
    onTargetClick?: (targetId: string) => void
    onExitGuideMode?: () => void
  } = {},
): Promise<boolean> {
  if (action.action === 'clear_highlight' || action.action === 'stop' || action.action === 'complete') {
    clearActiveHighlight()
    options.onClear?.()
    return true
  }

  if (action.action === 'navigate' && action.route) {
    if (action.route.startsWith('/') && typeof window !== 'undefined') {
      navigateSpa(action.route)
      return true
    }
    return false
  }

  if (!action.target_id || !/^[a-zA-Z0-9._-]+$/.test(action.target_id)) {
    if (action.target_id) options.onMissingTarget?.(action.target_id)
    return false
  }

  let el = findElementSafely(action.target_id)
  if (!el) {
    el = (await waitForSupportTarget(action.target_id, 4000)) ?? findElementSafely(action.target_id)
  }
  if (!el) {
    options.onMissingTarget?.(action.target_id)
    return false
  }

  if (typeof el.scrollIntoView === 'function') {
    el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }

  if (action.action === 'scroll_to_element') {
    return true
  }

  clearActiveHighlight()
  const reg = getRegisteredAppElement(action.target_id)
  const domLabel = (el.getAttribute('aria-label') || el.textContent || '').trim()
  const title = reg?.accessible_name ?? (domLabel ? domLabel.slice(0, 60) : action.target_id)
  const desc = action.expected_outcome
    ? `${action.explanation} (Next: ${action.expected_outcome})`
    : action.explanation

  const targetId = action.target_id
  let completedClick = false
  const lockClickHandler = (ev: MouseEvent) => {
    const clickedNode = ev.target as Node | null
    if (!clickedNode) return
    const clickedEl = clickedNode instanceof Element ? clickedNode : clickedNode.parentElement
    if (
      clickedEl?.closest('[data-support-companion-root="true"]') ||
      clickedEl?.closest('.driver-popover')
    ) {
      return
    }
    if (el.contains(clickedNode)) {
      completedClick = true
      clearActiveHighlight()
      options.onTargetClick?.(targetId)
      return
    }
    ev.preventDefault()
    ev.stopPropagation()
    ev.stopImmediatePropagation()
  }

  document.addEventListener('click', lockClickHandler, true)
  activeLockCleanup = () => {
    document.removeEventListener('click', lockClickHandler, true)
  }

  activeDriver = driver({
    showProgress: false,
    allowClose: true,
    allowKeyboardControl: true,
    overlayColor: '#0f172a',
    overlayOpacity: 0.58,
    stagePadding: 6,
    disableActiveInteraction: false,
    steps: [
      {
        element: el,
        popover: {
          title,
          description: desc,
        },
      },
    ],
    onDestroyed: () => {
      if (activeLockCleanup) {
        activeLockCleanup()
        activeLockCleanup = null
      }
      activeDriver = null
      if (!completedClick && !suppressingExitCallback) {
        options.onExitGuideMode?.()
      }
    },
  })
  activeDriver.drive()
  return true
}
