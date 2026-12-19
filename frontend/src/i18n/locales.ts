import type { LanguageCode } from '../types/citizen'

export interface LanguageOption {
  code: string
  nativeName: string
  englishName: string
  bcp47: string
  mode: 'native' | 'google'
}

export const NATIVE_LANGUAGES: readonly (LanguageOption & {
  code: LanguageCode
  mode: 'native'
})[] = [
  {
    code: 'en',
    nativeName: 'English',
    englishName: 'English',
    bcp47: 'en-IN',
    mode: 'native',
  },
  {
    code: 'hi',
    nativeName: 'हिन्दी',
    englishName: 'Hindi',
    bcp47: 'hi-IN',
    mode: 'native',
  },
  {
    code: 'mr',
    nativeName: 'मराठी',
    englishName: 'Marathi',
    bcp47: 'mr-IN',
    mode: 'native',
  },
] as const

/**
 * Scheduled & regional Indian languages supported client-side by Google Website Translator.
 * Selected values outside ('en' | 'hi' | 'mr') remain browser-local so existing Supabase
 * user_profiles.preferred_language constraints stay unchanged.
 */
export const GOOGLE_INDIAN_LANGUAGES: readonly (LanguageOption & { mode: 'google' })[] = [
  { code: 'as', nativeName: 'অসমীয়া', englishName: 'Assamese', bcp47: 'as-IN', mode: 'google' },
  { code: 'bn', nativeName: 'বাংলা', englishName: 'Bengali', bcp47: 'bn-IN', mode: 'google' },
  { code: 'bho', nativeName: 'भोजपुरी', englishName: 'Bhojpuri', bcp47: 'bho-IN', mode: 'google' },
  { code: 'doi', nativeName: 'डोगरी', englishName: 'Dogri', bcp47: 'doi-IN', mode: 'google' },
  { code: 'gu', nativeName: 'ગુજરાતી', englishName: 'Gujarati', bcp47: 'gu-IN', mode: 'google' },
  { code: 'kn', nativeName: 'ಕನ್ನಡ', englishName: 'Kannada', bcp47: 'kn-IN', mode: 'google' },
  { code: 'kok', nativeName: 'कोंकणी', englishName: 'Konkani', bcp47: 'kok-IN', mode: 'google' },
  { code: 'mai', nativeName: 'मैथिली', englishName: 'Maithili', bcp47: 'mai-IN', mode: 'google' },
  { code: 'ml', nativeName: 'മലയാളം', englishName: 'Malayalam', bcp47: 'ml-IN', mode: 'google' },
  { code: 'mni-Mtei', nativeName: 'ꯃꯩꯇꯩꯂꯣꯟ', englishName: 'Manipuri (Meitei)', bcp47: 'mni-IN', mode: 'google' },
  { code: 'ne', nativeName: 'नेपाली', englishName: 'Nepali', bcp47: 'ne-IN', mode: 'google' },
  { code: 'or', nativeName: 'ଓଡ଼ିଆ', englishName: 'Odia', bcp47: 'or-IN', mode: 'google' },
  { code: 'pa', nativeName: 'ਪੰਜਾਬੀ', englishName: 'Punjabi', bcp47: 'pa-IN', mode: 'google' },
  { code: 'sa', nativeName: 'संस्कृतम्', englishName: 'Sanskrit', bcp47: 'sa-IN', mode: 'google' },
  { code: 'sd', nativeName: 'سنڌي', englishName: 'Sindhi', bcp47: 'sd-IN', mode: 'google' },
  { code: 'ta', nativeName: 'தமிழ்', englishName: 'Tamil', bcp47: 'ta-IN', mode: 'google' },
  { code: 'te', nativeName: 'తెలుగు', englishName: 'Telugu', bcp47: 'te-IN', mode: 'google' },
  { code: 'ur', nativeName: 'اردو', englishName: 'Urdu', bcp47: 'ur-IN', mode: 'google' },
] as const

export const ALL_INDIAN_LANGUAGES: readonly LanguageOption[] = [
  ...NATIVE_LANGUAGES,
  ...GOOGLE_INDIAN_LANGUAGES,
]

export const GOOGLE_TRANSLATE_INCLUDED_CODES = GOOGLE_INDIAN_LANGUAGES.map((l) => l.code).join(',')

export function isNativeLanguageCode(value: string | null | undefined): value is LanguageCode {
  return value === 'en' || value === 'hi' || value === 'mr'
}

export function isSupportedGoogleIndianLanguage(value: string | null | undefined): boolean {
  if (!value) return false
  return GOOGLE_INDIAN_LANGUAGES.some((item) => item.code === value)
}

export function isSupportedAnyLanguage(value: string | null | undefined): boolean {
  return isNativeLanguageCode(value) || isSupportedGoogleIndianLanguage(value)
}

export function getLanguageOption(code: string | null | undefined): LanguageOption {
  return (
    ALL_INDIAN_LANGUAGES.find((item) => item.code === code) ??
    NATIVE_LANGUAGES[0]
  )
}

export function normalizeNativeLanguage(value: string | null | undefined): LanguageCode {
  if (!value) return 'en'
  const base = value.trim().toLowerCase().replace('_', '-').split('-')[0]
  return isNativeLanguageCode(base) ? base : 'en'
}
