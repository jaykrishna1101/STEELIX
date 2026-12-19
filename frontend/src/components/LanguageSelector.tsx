import React, { useId } from 'react'
import { GOOGLE_INDIAN_LANGUAGES, NATIVE_LANGUAGES } from '../i18n/locales'
import { useLocale } from '../i18n/localeContextState'

interface LanguageSelectorProps {
  className?: string
  compact?: boolean
}

export const LanguageSelector: React.FC<LanguageSelectorProps> = ({
  className = '',
  compact = false,
}) => {
  const selectId = useId()
  const {
    language,
    isUpdatingPreference,
    selectLanguage,
    t,
  } = useLocale()

  return (
    <div className={`inline-flex items-center gap-2 ${className}`}>
      <label
        htmlFor={selectId}
        className={compact ? 'sr-only' : 'text-xs font-medium text-[var(--ls-muted)]'}
      >
        {t('languageSelector.label')}
      </label>
      <select
        id={selectId}
        data-support-target="citizen.language_selector"
        aria-label={t('languageSelector.ariaLabel')}
        disabled={isUpdatingPreference}
        value={language}
        onChange={(e) => {
          void selectLanguage(e.target.value)
        }}
        className="notranslate min-w-0 max-w-[7.25rem] rounded-md border border-[var(--ls-border)] bg-white px-2 py-1.5 text-xs font-medium text-[var(--ls-ink)] shadow-2xs transition-colors hover:border-[var(--ls-border)] focus:border-[var(--ls-brand-800)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-brand-800)]/20 disabled:opacity-60 sm:max-w-[11rem] sm:px-2.5 md:max-w-[13rem]"
      >
        <optgroup label={t('languageSelector.primaryGroup')}>
          {NATIVE_LANGUAGES.map((lang) => (
            <option key={lang.code} value={lang.code}>
              {lang.nativeName}
            </option>
          ))}
        </optgroup>
        <optgroup label={t('languageSelector.otherIndianGroup')}>
          {GOOGLE_INDIAN_LANGUAGES.map((lang) => (
            <option key={lang.code} value={lang.code}>
              {lang.nativeName} ({lang.englishName})
            </option>
          ))}
        </optgroup>
      </select>
    </div>
  )
}
