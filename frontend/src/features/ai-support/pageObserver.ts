import { getRegisteredAppElement, type AppElementType } from './appIntelligence'

export type PositionRegion =
  | 'top-left'
  | 'top-right'
  | 'sidebar'
  | 'center'
  | 'bottom-left'
  | 'bottom-right'

export type ToneHint = 'red' | 'green' | 'amber' | 'neutral'

export interface ObservedElement {
  element_id: string
  label: string
  element_type: AppElementType
  enabled: boolean
  visible: boolean
  position_region: PositionRegion
  rect: { x: number; y: number; width: number; height: number }
  tone_hint: ToneHint
  validation_state: 'empty' | 'valid' | 'invalid' | 'none'
  nearby_heading: string
  purpose: string
  expected_outcome: string
}

export interface SafePageObservation {
  revision: number
  route: string
  page_title: string
  viewport: { width: number; height: number; is_mobile: boolean }
  open_dialogs: string[]
  open_menus: string[]
  workflow_stage: string
  validation_messages: string[]
  elements: ObservedElement[]
}

let observationRevision = 0

function inferToneHint(el: HTMLElement): ToneHint {
  try {
    const style = window.getComputedStyle(el)
    const bg = style.backgroundColor || ''
    const color = style.color || ''
    const cls = (el.className || '').toString().toLowerCase()
    if (cls.includes('brand-800') || cls.includes('red') || bg.includes('139, 30, 30')) {
      return 'red'
    }
    if (cls.includes('15803d') || cls.includes('166534') || cls.includes('emerald') || cls.includes('green')) {
      return 'green'
    }
    if (cls.includes('amber') || cls.includes('yellow') || color.includes('168, 102, 18')) {
      return 'amber'
    }
  } catch {
    // Ignore jsdom / style errors
  }
  return 'neutral'
}

function inferPositionRegion(
  rect: { x: number; y: number; width: number; height: number },
  vw: number,
  vh: number,
): PositionRegion {
  if (rect.x < 260 && rect.y > 60 && vw >= 768) return 'sidebar'
  const isRight = rect.x + rect.width / 2 >= vw / 2
  const isTop = rect.y + rect.height / 2 < vh * 0.35
  const isBottom = rect.y + rect.height / 2 > vh * 0.72
  if (isTop) return isRight ? 'top-right' : 'top-left'
  if (isBottom) return isRight ? 'bottom-right' : 'bottom-left'
  return 'center'
}

function inferElementType(el: HTMLElement): AppElementType {
  const tag = el.tagName.toLowerCase()
  const role = (el.getAttribute('role') || '').toLowerCase()
  if (role === 'dialog' || tag === 'dialog') return 'dialog'
  if (role === 'tab') return 'tab'
  if (role === 'alert') return 'validation'
  if (tag === 'h1' || tag === 'h2' || tag === 'h3') return 'heading'
  if (tag === 'a') return 'link'
  if (tag === 'select') return 'select'
  if (tag === 'table') return 'table'
  if (tag === 'input') {
    const t = (el as HTMLInputElement).type
    if (t === 'checkbox' || t === 'radio') return 'checkbox'
    return 'input'
  }
  if (tag === 'textarea') return 'input'
  if (tag === 'button') return 'button'
  return 'text'
}

function findNearbyHeading(el: HTMLElement): string {
  const section = el.closest('section, form, main, dialog, [role="dialog"]')
  if (!section) return ''
  const h = section.querySelector('h1, h2, h3')
  return h?.textContent?.trim().slice(0, 80) || ''
}

function inferAbstractValidationState(
  el: HTMLElement,
): 'empty' | 'valid' | 'invalid' | 'none' {
  if (
    el instanceof HTMLInputElement ||
    el instanceof HTMLSelectElement ||
    el instanceof HTMLTextAreaElement
  ) {
    // NEVER read or return actual value; only abstract state
    if (el.type === 'password' || el.type === 'hidden') return 'none'
    const hasVal = el.value.trim().length > 0
    if (!hasVal) return 'empty'
    return el.checkValidity() ? 'valid' : 'invalid'
  }
  return 'none'
}

function isSensitivePrivateElement(el: HTMLElement): boolean {
  if (el instanceof HTMLInputElement) {
    if (el.type === 'password' || el.type === 'hidden') return true
  }
  if (el.closest('[data-support-companion-root="true"]')) return true
  if (el.closest('[data-private-content="true"]')) return true
  return false
}

function inferWorkflowStage(pathname: string, search: string): string {
  const view = new URLSearchParams(search).get('view')
  if ((pathname === '/' || pathname.startsWith('/portal')) && view === 'new_grievance') {
    return 'grievance_submission_form'
  }
  if ((pathname === '/' || pathname.startsWith('/portal')) && view === 'my_grievances') {
    return 'grievance_list_view'
  }
  if ((pathname === '/' || pathname.startsWith('/portal')) && view === 'profile') {
    return 'citizen_profile_view'
  }
  if (typeof document !== 'undefined') {
    const activeNav = document
      .querySelector('[aria-current="page"]')
      ?.getAttribute('data-support-target')
    if (activeNav === 'citizen.nav.new_grievance') return 'grievance_submission_form'
    if (activeNav === 'citizen.nav.my_grievances') return 'grievance_list_view'
    if (activeNav === 'citizen.nav.profile') return 'citizen_profile_view'
  }
  if (pathname.startsWith('/track')) return 'public_tracking_view'
  if (pathname.startsWith('/citizen/settings')) return 'settings_privacy_view'
  if (pathname.startsWith('/citizen/map')) return 'citizen_map_view'
  if (pathname.startsWith('/login')) return 'authentication_view'
  return 'citizen_dashboard'
}

/**
 * Capture a strictly privacy-safe snapshot of the currently rendered LokSuno page.
 * Excludes passwords, tokens, raw form values, private grievance descriptions, and GPS.
 */
export function captureSafePageObservation(): SafePageObservation {
  observationRevision += 1
  const pathname = typeof window !== 'undefined' ? window.location.pathname : '/'
  const search = typeof window !== 'undefined' ? window.location.search : ''
  const route = `${pathname}${search}`
  const vw = typeof window !== 'undefined' ? window.innerWidth : 1280
  const vh = typeof window !== 'undefined' ? window.innerHeight : 800

  const pageHeading =
    typeof document !== 'undefined'
      ? document.querySelector('h1')?.textContent?.trim().slice(0, 100) || document.title || 'LokSuno'
      : 'LokSuno'

  const openDialogs: string[] = []
  const openMenus: string[] = []
  const validationMessages: string[] = []
  const elements: ObservedElement[] = []
  const seenIds = new Set<string>()

  if (typeof document !== 'undefined') {
    document.querySelectorAll<HTMLElement>('[role="dialog"], dialog[open]').forEach((dlg) => {
      if (!dlg.closest('[data-support-companion-root="true"]')) {
        const label =
          dlg.getAttribute('aria-label') ||
          dlg.querySelector('h1, h2, h3')?.textContent?.trim() ||
          'Dialog'
        openDialogs.push(label.slice(0, 80))
      }
    })

    document.querySelectorAll<HTMLElement>('[aria-expanded="true"]').forEach((m) => {
      if (!m.closest('[data-support-companion-root="true"]')) {
        const label = m.getAttribute('aria-label') || m.textContent?.trim() || 'Menu'
        openMenus.push(label.slice(0, 60))
      }
    })

    document.querySelectorAll<HTMLElement>('[role="alert"]').forEach((al) => {
      if (!al.closest('[data-support-companion-root="true"]')) {
        const txt = al.textContent?.trim().slice(0, 120)
        if (txt) validationMessages.push(txt)
      }
    })

    const selector =
      '[data-support-target], button, a[href], input, select, textarea, [role="tab"], h1, h2'
    const mainRoot = document.querySelector('main, [role="main"]')
    const mainCandidates = mainRoot ? Array.from(mainRoot.querySelectorAll<HTMLElement>(selector)) : []
    const allCandidates = Array.from(document.querySelectorAll<HTMLElement>(selector))
    const seenEl = new Set<HTMLElement>()
    const candidates: HTMLElement[] = []
    for (const el of [...mainCandidates, ...allCandidates]) {
      if (!seenEl.has(el)) {
        seenEl.add(el)
        candidates.push(el)
      }
    }

    for (const el of candidates) {
      if (elements.length >= 60) break
      if (isSensitivePrivateElement(el)) continue

      const rect = el.getBoundingClientRect()
      const style = window.getComputedStyle(el)
      const isJsdom =
        typeof navigator !== 'undefined' && navigator.userAgent.toLowerCase().includes('jsdom')
      const visible =
        style.display !== 'none' &&
        style.visibility !== 'hidden' &&
        style.opacity !== '0' &&
        (rect.width > 0 || rect.height > 0 || el.hasAttribute('data-support-target') || isJsdom)

      if (!visible) continue

      const explicitId = el.getAttribute('data-support-target')
      const aria = el.getAttribute('aria-label')?.trim()
      const text =
        el instanceof HTMLInputElement
          ? el.placeholder?.trim() || el.name || ''
          : el.textContent?.trim() || ''
      const label = (aria || text || explicitId || '').replace(/\s+/g, ' ').slice(0, 80)
      if (!label) continue

      const elementId =
        explicitId ||
        `dom.${inferElementType(el)}.${label
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, '_')
          .replace(/^_|_$/g, '')
          .slice(0, 40)}`

      if (seenIds.has(elementId)) continue
      seenIds.add(elementId)

      if (!explicitId && /^[a-zA-Z0-9._-]+$/.test(elementId)) {
        el.setAttribute('data-support-target', elementId)
      }

      const reg = getRegisteredAppElement(elementId)
      const enabled = !(el as HTMLButtonElement).disabled && el.getAttribute('aria-disabled') !== 'true'

      elements.push({
        element_id: elementId,
        label,
        element_type: reg?.element_type ?? inferElementType(el),
        enabled,
        visible: true,
        position_region: inferPositionRegion(rect, vw, vh),
        rect: {
          x: Math.round(rect.x),
          y: Math.round(rect.y),
          width: Math.round(rect.width),
          height: Math.round(rect.height),
        },
        tone_hint: inferToneHint(el),
        validation_state: inferAbstractValidationState(el),
        nearby_heading: findNearbyHeading(el),
        purpose: reg?.purpose ?? `${label} (${inferElementType(el)})`,
        expected_outcome: reg?.expected_outcome ?? 'Updates interface state.',
      })
    }
  }

  return {
    revision: observationRevision,
    route,
    page_title: pageHeading,
    viewport: { width: vw, height: vh, is_mobile: vw < 768 },
    open_dialogs: openDialogs,
    open_menus: openMenus,
    workflow_stage: inferWorkflowStage(pathname, search),
    validation_messages: validationMessages,
    elements,
  }
}

/**
 * Subscribe to debounced live page observations via MutationObserver, ResizeObserver,
 * IntersectionObserver, and browser navigation events.
 */
export function observeLivePage(
  onObservation: (obs: SafePageObservation) => void,
  debounceMs = 180,
): () => void {
  if (typeof window === 'undefined' || typeof document === 'undefined') {
    return () => {}
  }

  let timer: number | null = null
  const scheduleEmit = () => {
    if (timer !== null) window.clearTimeout(timer)
    timer = window.setTimeout(() => {
      onObservation(captureSafePageObservation())
    }, debounceMs)
  }

  const mutationObs = new MutationObserver((mutations) => {
    const relevant = mutations.some(
      (m) => !(m.target instanceof HTMLElement && m.target.closest('[data-support-companion-root="true"]')),
    )
    if (relevant) scheduleEmit()
  })
  mutationObs.observe(document.body, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ['disabled', 'aria-disabled', 'aria-expanded', 'open', 'data-support-target'],
  })

  const resizeObs =
    typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => scheduleEmit()) : null
  resizeObs?.observe(document.body)

  const intersectionObs =
    typeof IntersectionObserver !== 'undefined'
      ? new IntersectionObserver(() => scheduleEmit(), { threshold: [0, 0.5] })
      : null
  const mainEl = document.querySelector('main')
  if (mainEl && intersectionObs) intersectionObs.observe(mainEl)

  window.addEventListener('popstate', scheduleEmit)
  window.addEventListener('resize', scheduleEmit)

  // Initial snapshot
  onObservation(captureSafePageObservation())

  return () => {
    if (timer !== null) window.clearTimeout(timer)
    mutationObs.disconnect()
    resizeObs?.disconnect()
    intersectionObs?.disconnect()
    window.removeEventListener('popstate', scheduleEmit)
    window.removeEventListener('resize', scheduleEmit)
  }
}
