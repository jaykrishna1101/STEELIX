import { describe, expect, it } from 'vitest'
import {
  APPROVED_CATEGORY_LABELS,
  APPROVED_DEPARTMENT_LABELS,
  APPROVED_JURISDICTION_LABELS,
  APPROVED_SUBCATEGORY_LABELS,
  resolveCategoryLabel,
  resolveDepartmentLabel,
  resolveJurisdictionLabel,
  resolveSubcategoryLabel,
} from './controlledCatalog'
import {
  createTranslator,
  flattenCatalog,
  interpolate,
  NATIVE_CATALOGS,
} from './i18n'
import {
  ALL_INDIAN_LANGUAGES,
  GOOGLE_INDIAN_LANGUAGES,
  isNativeLanguageCode,
  isSupportedGoogleIndianLanguage,
  NATIVE_LANGUAGES,
  normalizeNativeLanguage,
} from './locales'

function extractPlaceholders(text: string): string[] {
  const matches = text.match(/\{(\w+)\}/g) ?? []
  return matches.sort()
}

describe('LokSuno locale catalogs & parity (en, hi, mr)', () => {
  const enFlat = flattenCatalog(NATIVE_CATALOGS.en)
  const hiFlat = flattenCatalog(NATIVE_CATALOGS.hi)
  const mrFlat = flattenCatalog(NATIVE_CATALOGS.mr)

  it('has identical translation keys across English, Hindi, and Marathi', () => {
    const enKeys = Object.keys(enFlat).sort()
    const hiKeys = Object.keys(hiFlat).sort()
    const mrKeys = Object.keys(mrFlat).sort()

    expect(hiKeys).toEqual(enKeys)
    expect(mrKeys).toEqual(enKeys)
  })

  it('has non-empty translations for every key in all three locales', () => {
    for (const [localeCode, flat] of Object.entries({ en: enFlat, hi: hiFlat, mr: mrFlat })) {
      for (const [key, value] of Object.entries(flat)) {
        expect(value.trim().length, `${localeCode}.${key} should be non-empty`).toBeGreaterThan(0)
      }
    }
  })

  it('preserves identical {placeholder} interpolation tokens across all three locales', () => {
    for (const key of Object.keys(enFlat)) {
      const enVars = extractPlaceholders(enFlat[key])
      expect(extractPlaceholders(hiFlat[key]), `hi.${key}`).toEqual(enVars)
      expect(extractPlaceholders(mrFlat[key]), `mr.${key}`).toEqual(enVars)
    }
  })

  it('translates keys cleanly and falls back to English for missing or blank keys', () => {
    const partialCatalogs = {
      en: NATIVE_CATALOGS.en,
      hi: {
        nav: { dashboard: 'डैशबोर्ड', newGrievance: '' },
      },
      mr: NATIVE_CATALOGS.mr,
    }
    const { t, tDynamic } = createTranslator(partialCatalogs, 'hi')
    expect(t('nav.dashboard')).toBe('डैशबोर्ड')
    // Blank key falls back to English
    expect(t('nav.newGrievance')).toBe('Report an issue')
    // Unknown key returns key string cleanly
    expect(tDynamic('unknown.missing.key')).toBe('unknown.missing.key')
  })

  it('interpolates values safely including special regex sequences', () => {
    expect(interpolate('Welcome, {name}', { name: '$& Aarti $1' })).toBe('Welcome, $& Aarti $1')
    expect(interpolate('Submitted {date}')).toBe('Submitted {date}')
  })

  it('exposes native (en, hi, mr) + all 18 additional Indian languages without duplicates', () => {
    expect(NATIVE_LANGUAGES.map((l) => l.code)).toEqual(['en', 'hi', 'mr'])
    expect(GOOGLE_INDIAN_LANGUAGES.length).toBeGreaterThanOrEqual(18)

    const allCodes = ALL_INDIAN_LANGUAGES.map((l) => l.code)
    expect(new Set(allCodes).size).toBe(allCodes.length)
    expect(isNativeLanguageCode('mr')).toBe(true)
    expect(isNativeLanguageCode('ta')).toBe(false)
    expect(isSupportedGoogleIndianLanguage('ta')).toBe(true)
    expect(isSupportedGoogleIndianLanguage('hi')).toBe(false)
    expect(normalizeNativeLanguage('mr-IN')).toBe('mr')
    expect(normalizeNativeLanguage('ta')).toBe('en')
  })

  it('matches catalog meta codes and locale BCP-47 tags for English, Hindi, and Marathi', () => {
    expect(NATIVE_CATALOGS.en.meta).toEqual({
      code: 'en',
      nativeName: 'English',
      englishName: 'English',
      bcp47: 'en-IN',
    })
    expect(NATIVE_CATALOGS.hi.meta).toEqual({
      code: 'hi',
      nativeName: 'हिन्दी',
      englishName: 'Hindi',
      bcp47: 'hi-IN',
    })
    expect(NATIVE_CATALOGS.mr.meta).toEqual({
      code: 'mr',
      nativeName: 'मराठी',
      englishName: 'Marathi',
      bcp47: 'mr-IN',
    })
  })
})

describe('GIGW 3.0 controlled entity label governance catalog', () => {
  it('ships with zero invented category/department/jurisdiction translations and preserves source names', () => {
    expect(APPROVED_CATEGORY_LABELS).toEqual({})
    expect(APPROVED_SUBCATEGORY_LABELS).toEqual({})
    expect(APPROVED_DEPARTMENT_LABELS).toEqual({})
    expect(APPROVED_JURISDICTION_LABELS).toEqual({})

    expect(resolveCategoryLabel('C003', 'Water Supply', 'hi')).toBe('Water Supply')
    expect(resolveSubcategoryLabel('C003', 'Pipeline leakage', 'mr')).toBe('Pipeline leakage')
    expect(resolveDepartmentLabel('D002', 'Water Supply Department', 'hi')).toBe(
      'Water Supply Department',
    )
    expect(
      resolveJurisdictionLabel(
        { jurisdiction_code: 'TALUKA-NANDED', name: 'Nanded' },
        'mr',
      ),
    ).toBe('Nanded')
  })

  it('resolves approved ID-mapped translations cleanly and falls back to source when a locale is missing', () => {
    const approvedCategories = {
      C003: { hi: 'पेयजल आपूर्ति', mr: 'पाणीपुरवठा' },
    }
    const approvedDepartments = {
      D002: { mr: 'पाणीपुरवठा विभाग' },
    }
    const approvedJurisdictions = {
      'TALUKA-NANDED': { hi: 'नांदेड' },
    }

    expect(resolveCategoryLabel('C003', 'Water Supply', 'en', approvedCategories)).toBe(
      'Water Supply',
    )
    expect(resolveCategoryLabel('C003', 'Water Supply', 'hi', approvedCategories)).toBe(
      'पेयजल आपूर्ति',
    )
    expect(resolveCategoryLabel('C003', 'Water Supply', 'mr', approvedCategories)).toBe(
      'पाणीपुरवठा',
    )

    // Missing Hindi entry in departments falls back to authoritative English value
    expect(
      resolveDepartmentLabel('D002', 'Water Supply Department', 'hi', approvedDepartments),
    ).toBe('Water Supply Department')
    expect(
      resolveDepartmentLabel('D002', 'Water Supply Department', 'mr', approvedDepartments),
    ).toBe('पाणीपुरवठा विभाग')

    expect(
      resolveJurisdictionLabel(
        { jurisdiction_code: 'TALUKA-NANDED', name: 'Nanded' },
        'hi',
        approvedJurisdictions,
      ),
    ).toBe('नांदेड')
  })
})
