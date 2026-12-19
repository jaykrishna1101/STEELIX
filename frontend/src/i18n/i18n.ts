import enCatalog from './locales/en.json'
import hiCatalog from './locales/hi.json'
import mrCatalog from './locales/mr.json'
import type { LanguageCode } from '../types/citizen'
import { isNativeLanguageCode } from './locales'

export type LocaleCatalog = typeof enCatalog

type NestedKeyOf<T> = {
  [K in keyof T & string]: T[K] extends Record<string, unknown>
    ? `${K}.${NestedKeyOf<T[K]>}`
    : K
}[keyof T & string]

export type TranslationKey = NestedKeyOf<LocaleCatalog>
export type TranslationVars = Record<string, string | number>

export const NATIVE_CATALOGS: Record<LanguageCode, LocaleCatalog> = {
  en: enCatalog,
  hi: hiCatalog,
  mr: mrCatalog,
}

/**
 * Flatten a nested catalog object into dotted keys -> string leaves.
 * Mirrors Claude-Office's shared i18n flattening helper for parity tests.
 */
export function flattenCatalog(
  node: Record<string, unknown>,
  prefix = '',
  out: Record<string, string> = {},
): Record<string, string> {
  for (const [key, value] of Object.entries(node)) {
    const path = prefix ? `${prefix}.${key}` : key
    if (typeof value === 'string') {
      out[path] = value
    } else if (value && typeof value === 'object' && !Array.isArray(value)) {
      flattenCatalog(value as Record<string, unknown>, path, out)
    }
  }
  return out
}

function lookupKey(catalog: Record<string, unknown>, key: string): string | undefined {
  let current: unknown = catalog
  for (const segment of key.split('.')) {
    if (!current || typeof current !== 'object' || Array.isArray(current)) {
      return undefined
    }
    current = (current as Record<string, unknown>)[segment]
  }
  return typeof current === 'string' && current.trim().length > 0 ? current : undefined
}

/**
 * Replace `{name}` placeholders cleanly using a replacer callback so `$&` or `$1`
 * inside citizen-supplied data are inserted verbatim.
 */
export function interpolate(template: string, vars?: TranslationVars): string {
  if (!vars) return template
  return template.replace(/\{(\w+)\}/g, (whole, name: string) =>
    Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : whole,
  )
}

export interface Translator {
  lang: LanguageCode
  t: (key: TranslationKey, vars?: TranslationVars) => string
  tDynamic: (key: string, vars?: TranslationVars, fallback?: string) => string
}

export function createTranslator(
  catalogs: Partial<Record<LanguageCode, Record<string, unknown>>> = NATIVE_CATALOGS,
  requestedLang: string | null | undefined = 'en',
): Translator {
  const lang: LanguageCode = isNativeLanguageCode(requestedLang) ? requestedLang : 'en'
  const activeCatalog = (catalogs[lang] ?? catalogs.en ?? {}) as Record<string, unknown>
  const englishCatalog = (catalogs.en ?? {}) as Record<string, unknown>

  const resolve = (key: string, vars?: TranslationVars, fallback?: string): string => {
    const hit = lookupKey(activeCatalog, key) ?? lookupKey(englishCatalog, key)
    if (hit !== undefined) {
      return interpolate(hit, vars)
    }
    if (fallback !== undefined) {
      return interpolate(fallback, vars)
    }
    return key
  }

  return {
    lang,
    t: (key: TranslationKey, vars?: TranslationVars) => resolve(key, vars),
    tDynamic: resolve,
  }
}

export function translateCanonicalStatus(
  tDynamic: Translator['tDynamic'],
  canonicalStatus: string,
  englishFallback: string,
): string {
  return tDynamic(`status.${canonicalStatus}`, undefined, englishFallback)
}

export function translatePriorityLevel(
  tDynamic: Translator['tDynamic'],
  priority: string,
): string {
  return tDynamic(`priority.${priority}`, undefined, priority)
}

export function formatLocalizedDate(
  isoOrDate: string | Date,
  bcp47Locale: string,
): string {
  const date = typeof isoOrDate === 'string' ? new Date(isoOrDate) : isoOrDate
  if (Number.isNaN(date.getTime())) return String(isoOrDate)
  try {
    return date.toLocaleDateString(bcp47Locale)
  } catch {
    return date.toLocaleDateString('en-IN')
  }
}

export function formatLocalizedDateTime(
  isoOrDate: string | Date,
  bcp47Locale: string,
): string {
  if (!isoOrDate) return ''
  const date = typeof isoOrDate === 'string' ? new Date(isoOrDate) : isoOrDate
  if (!(date instanceof Date) || Number.isNaN(date.getTime())) return String(isoOrDate)
  try {
    return date.toLocaleString(bcp47Locale)
  } catch {
    return date.toLocaleString('en-IN')
  }
}
