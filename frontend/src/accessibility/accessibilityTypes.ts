export type TextSizeOption = 'small' | 'normal' | 'large'
export type ReducedMotionPreference = 'system' | 'reduce' | 'allow'

export interface AccessibilityPreferences {
  textSize: TextSizeOption
  highContrast: boolean
  reducedMotion: ReducedMotionPreference
}

export const ACCESSIBILITY_STORAGE_KEY = 'loksuno.accessibility_preferences'

export const DEFAULT_ACCESSIBILITY_PREFERENCES: AccessibilityPreferences = {
  textSize: 'normal',
  highContrast: false,
  reducedMotion: 'system',
}

export function isValidTextSize(value: unknown): value is TextSizeOption {
  return value === 'small' || value === 'normal' || value === 'large'
}

export function isValidReducedMotion(value: unknown): value is ReducedMotionPreference {
  return value === 'system' || value === 'reduce' || value === 'allow'
}

export function readSystemReducedMotion(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return false
  }
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches
  } catch {
    return false
  }
}

export function resolveEffectiveReducedMotion(
  preference: ReducedMotionPreference,
  systemPrefersReduced: boolean,
): boolean {
  if (preference === 'reduce') return true
  if (preference === 'allow') return false
  return systemPrefersReduced
}

export function loadStoredAccessibilityPreferences(): AccessibilityPreferences {
  if (typeof window === 'undefined') {
    return { ...DEFAULT_ACCESSIBILITY_PREFERENCES }
  }
  try {
    const raw = window.localStorage.getItem(ACCESSIBILITY_STORAGE_KEY)
    if (!raw) return { ...DEFAULT_ACCESSIBILITY_PREFERENCES }
    const parsed = JSON.parse(raw) as Partial<AccessibilityPreferences> | null
    if (!parsed || typeof parsed !== 'object') {
      return { ...DEFAULT_ACCESSIBILITY_PREFERENCES }
    }
    return {
      textSize: isValidTextSize(parsed.textSize)
        ? parsed.textSize
        : DEFAULT_ACCESSIBILITY_PREFERENCES.textSize,
      highContrast:
        typeof parsed.highContrast === 'boolean'
          ? parsed.highContrast
          : DEFAULT_ACCESSIBILITY_PREFERENCES.highContrast,
      reducedMotion: isValidReducedMotion(parsed.reducedMotion)
        ? parsed.reducedMotion
        : DEFAULT_ACCESSIBILITY_PREFERENCES.reducedMotion,
    }
  } catch {
    return { ...DEFAULT_ACCESSIBILITY_PREFERENCES }
  }
}

export function saveAccessibilityPreferences(prefs: AccessibilityPreferences): void {
  if (typeof window === 'undefined') return
  try {
    window.localStorage.setItem(ACCESSIBILITY_STORAGE_KEY, JSON.stringify(prefs))
  } catch {
    // Ignore storage quota or private-mode restrictions
  }
}

export function applyAccessibilityAttributes(
  prefs: AccessibilityPreferences,
  effectiveReducedMotion: boolean,
): void {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  root.dataset.textSize = prefs.textSize
  root.dataset.highContrast = prefs.highContrast ? 'true' : 'false'
  root.dataset.reducedMotion = effectiveReducedMotion ? 'true' : 'false'
}
