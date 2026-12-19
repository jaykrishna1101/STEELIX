import { GOOGLE_TRANSLATE_INCLUDED_CODES, isSupportedGoogleIndianLanguage } from './locales'

declare global {
  interface Window {
    google?: {
      translate?: {
        TranslateElement?: {
          new (
            options: {
              pageLanguage: string
              includedLanguages?: string
              autoDisplay?: boolean
            },
            containerId: string,
          ): unknown
        }
      }
    }
    __loksunoGoogleTranslateInit?: () => void
  }
}

const SCRIPT_ID = 'loksuno-google-translate-script'
const ELEMENT_CONTAINER_ID = 'loksuno-google-translate-element'
const GOOGLE_SCRIPT_URL =
  'https://translate.google.com/translate_a/element.js?cb=__loksunoGoogleTranslateInit'

let loadPromise: Promise<boolean> | null = null
let initialized = false
let privateDomObserver: MutationObserver | null = null

const PRIVATE_NODE_SELECTOR =
  'input, textarea, select, pre, code, [role="textbox"], [data-private-content="true"], [data-sensitive="true"], .ls-private-content'

export function protectPrivateContentRegions(root?: ParentNode): void {
  if (typeof document === 'undefined') return
  const scope = root ?? document
  scope.querySelectorAll(PRIVATE_NODE_SELECTOR).forEach((el) => {
    el.classList.add('notranslate')
    el.setAttribute('translate', 'no')
  })
}

function startPrivateContentObserver(): void {
  if (typeof document === 'undefined' || typeof MutationObserver === 'undefined') return
  protectPrivateContentRegions()
  if (privateDomObserver || !document.body) return
  privateDomObserver = new MutationObserver((mutations) => {
    for (const m of mutations) {
      for (const node of m.addedNodes) {
        if (node instanceof Element) {
          if (node.matches(PRIVATE_NODE_SELECTOR)) {
            node.classList.add('notranslate')
            node.setAttribute('translate', 'no')
          }
          protectPrivateContentRegions(node)
        }
      }
    }
  })
  privateDomObserver.observe(document.body, { childList: true, subtree: true })
}

function stopPrivateContentObserver(): void {
  if (privateDomObserver) {
    privateDomObserver.disconnect()
    privateDomObserver = null
  }
}

function ensureHiddenMount(): HTMLElement | null {
  if (typeof document === 'undefined' || !document.body) return null
  let mount = document.getElementById(ELEMENT_CONTAINER_ID)
  if (!mount) {
    mount = document.createElement('div')
    mount.id = ELEMENT_CONTAINER_ID
    mount.className = 'sr-only'
    mount.setAttribute('aria-hidden', 'true')
    document.body.appendChild(mount)
  }
  return mount
}

function initTranslateElement(): boolean {
  if (typeof window === 'undefined') return false
  const TranslateElement = window.google?.translate?.TranslateElement
  if (!TranslateElement) return false
  const mount = ensureHiddenMount()
  if (!mount) return false
  if (!initialized) {
    new TranslateElement(
      {
        pageLanguage: 'en',
        includedLanguages: GOOGLE_TRANSLATE_INCLUDED_CODES,
        autoDisplay: false,
      },
      ELEMENT_CONTAINER_ID,
    )
    initialized = true
  }
  return true
}

function applyComboSelection(targetLang: string): boolean {
  if (typeof document === 'undefined') return false
  const combo = document.querySelector<HTMLSelectElement>('select.goog-te-combo')
  if (!combo) return false
  if (combo.value === targetLang) return true
  combo.value = targetLang
  combo.dispatchEvent(new Event('change', { bubbles: true }))
  return true
}

function expireGoogTransCookies(): void {
  if (typeof document === 'undefined') return
  const past = 'Thu, 01 Jan 1970 00:00:00 GMT'
  document.cookie = `googtrans=; path=/; expires=${past}; max-age=0`
  if (typeof window !== 'undefined' && window.location?.hostname) {
    const host = window.location.hostname
    document.cookie = `googtrans=; path=/; domain=${host}; expires=${past}; max-age=0`
    if (host.includes('.')) {
      document.cookie = `googtrans=; path=/; domain=.${host}; expires=${past}; max-age=0`
    }
  }
}

function writeGoogTransCookie(value: string | null): void {
  if (typeof document === 'undefined') return
  if (!value) {
    expireGoogTransCookies()
    return
  }
  document.cookie = `googtrans=${value}; path=/`
}

function tryTriggerGoogleBannerRestore(): void {
  if (typeof document === 'undefined') return
  const bannerFrame = document.querySelector<HTMLIFrameElement>(
    'iframe.goog-te-banner-frame, iframe.VIpgJd-ZVi9od-ORHb-OEVmcd',
  )
  if (!bannerFrame) return
  try {
    const frameDoc = bannerFrame.contentDocument ?? bannerFrame.contentWindow?.document
    const restoreBtn = frameDoc?.querySelector<HTMLElement>(
      'button[id$=".restore"], a[id$=".restore"], button[id*="restore"]',
    )
    restoreBtn?.click()
  } catch {
    // Ignore cross-origin iframe access restrictions
  }
}

function cleanupGoogleDomArtifacts(): void {
  if (typeof document === 'undefined') return

  // Unwrap any <font> nodes injected by Google Website Translator outside React control
  const fonts = document.querySelectorAll('font[style*="vertical-align"]')
  fonts.forEach((fontEl) => {
    if (fontEl.closest(`#${ELEMENT_CONTAINER_ID}`)) return
    const parent = fontEl.parentNode
    if (!parent) return
    while (fontEl.firstChild) {
      parent.insertBefore(fontEl.firstChild, fontEl)
    }
    parent.removeChild(fontEl)
  })

  // Remove Google-injected translation classes and inline top offset
  document.documentElement.classList.remove('translated-ltr', 'translated-rtl')
  if (document.body) {
    document.body.style.top = ''
  }

  document
    .querySelectorAll('.goog-te-spinner-pos, .VIpgJd-ZVi9od-aZ2wEe-wOHMyf')
    .forEach((node) => node.remove())
}

export function loadGoogleWebsiteTranslator(): Promise<boolean> {
  if (typeof window === 'undefined' || typeof document === 'undefined') {
    return Promise.resolve(false)
  }
  startPrivateContentObserver()
  if (initTranslateElement()) {
    return Promise.resolve(true)
  }
  if (loadPromise) {
    return loadPromise
  }

  loadPromise = new Promise<boolean>((resolve) => {
    ensureHiddenMount()

    const cleanupOnFailure = () => {
      loadPromise = null
      const stale = document.getElementById(SCRIPT_ID)
      stale?.remove()
      resolve(false)
    }

    const timeoutId = window.setTimeout(cleanupOnFailure, 5000)

    window.__loksunoGoogleTranslateInit = () => {
      window.clearTimeout(timeoutId)
      const ok = initTranslateElement()
      if (!ok) {
        loadPromise = null
      }
      resolve(ok)
    }

    const existingScript = document.getElementById(SCRIPT_ID)
    if (existingScript) return

    const script = document.createElement('script')
    script.id = SCRIPT_ID
    script.src = GOOGLE_SCRIPT_URL
    script.async = true
    script.defer = true
    script.onerror = () => {
      window.clearTimeout(timeoutId)
      cleanupOnFailure()
    }
    document.head.appendChild(script)
  })

  return loadPromise
}

export async function activateGoogleIndianTranslation(langCode: string): Promise<boolean> {
  if (!isSupportedGoogleIndianLanguage(langCode)) return false
  writeGoogTransCookie(`/en/${langCode}`)
  const ready = await loadGoogleWebsiteTranslator()
  if (!ready) return false

  if (applyComboSelection(langCode)) return true

  // Widget sometimes inserts <select.goog-te-combo> one macrotask after construction.
  return new Promise<boolean>((resolve) => {
    window.setTimeout(() => {
      resolve(applyComboSelection(langCode))
    }, 150)
  })
}

/**
 * Tear down Google Website Translator cleanly when returning to a native portal
 * language (`en`, `hi`, `mr`), clearing googtrans cookies, resetting Google's combo/restore
 * control, and stripping orphaned Google DOM wrappers/classes.
 */
export function clearGoogleTranslation(): void {
  stopPrivateContentObserver()
  expireGoogTransCookies()
  tryTriggerGoogleBannerRestore()

  if (typeof document !== 'undefined') {
    const combo = document.querySelector<HTMLSelectElement>('select.goog-te-combo')
    if (combo) {
      const hasBlank = Array.from(combo.options).some((opt) => opt.value === '')
      const targetReset = hasBlank ? '' : 'en'
      if (combo.value !== targetReset) {
        combo.value = targetReset
        combo.dispatchEvent(new Event('change', { bubbles: true }))
      }
    }
  }

  cleanupGoogleDomArtifacts()
}

export function resetGoogleTranslateStateForTests(): void {
  stopPrivateContentObserver()
  loadPromise = null
  initialized = false
}
