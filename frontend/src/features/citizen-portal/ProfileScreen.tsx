import React, { useId, useRef, useState } from 'react'
import { ProfilePhotoUploader } from '../../components/ProfilePhotoUploader'
import { resolveJurisdictionLabel } from '../../i18n/controlledCatalog'
import { useLocale } from '../../i18n/localeContextState'
import { NATIVE_LANGUAGES } from '../../i18n/locales'
import { LokSunoApiError, updateMyProfile } from '../../services/loksunoApi'
import type { CitizenProfile, JurisdictionItem, LanguageCode } from '../../types/citizen'
import { ConsentPreferencesPanel } from '../consent'

interface ProfileScreenProps {
  profile: CitizenProfile
  jurisdictions?: JurisdictionItem[]
  isFirstTimeSetup: boolean
  onSaved: (updated: CitizenProfile) => void
  onBack?: () => void
}

const PHONE_CLEAN_RE = /[\s\-().]+/g
const PHONE_VALID_RE = /^\+?[1-9][0-9]{9,14}$/
const POSTAL_VALID_RE = /^[1-9][0-9]{5}$/

export const ProfileScreen: React.FC<ProfileScreenProps> = ({
  profile,
  jurisdictions = [],
  isFirstTimeSetup,
  onSaved,
  onBack,
}) => {
  const { t, nativeLanguage, applyProfilePreference } = useLocale()
  const [displayName, setDisplayName] = useState(profile.display_name ?? '')
  const [contactPhone, setContactPhone] = useState(profile.contact_phone ?? '')
  const [homeJurisdictionId, setHomeJurisdictionId] = useState(profile.home_jurisdiction_id ?? '')
  const [homeLocality, setHomeLocality] = useState(profile.home_locality ?? '')
  const [homePostalCode, setHomePostalCode] = useState(profile.home_postal_code ?? '')
  const externalLanguage: LanguageCode = isFirstTimeSetup
    ? nativeLanguage
    : profile.preferred_language
  const [draftLanguage, setDraftLanguage] = useState<{
    base: LanguageCode
    value: LanguageCode
  } | null>(null)
  const preferredLanguage =
    draftLanguage?.base === externalLanguage ? draftLanguage.value : externalLanguage
  const [isSaving, setIsSaving] = useState(false)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [invalidField, setInvalidField] = useState<'name' | 'phone' | 'postal' | null>(null)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)

  const nameInputRef = useRef<HTMLInputElement | null>(null)
  const phoneInputRef = useRef<HTMLInputElement | null>(null)
  const postalInputRef = useRef<HTMLInputElement | null>(null)
  const emailId = useId()
  const emailHintId = useId()
  const nameId = useId()
  const langId = useId()
  const phoneId = useId()
  const phoneHintId = useId()
  const homeTalukaId = useId()
  const homeLocalityId = useId()
  const homePostalId = useId()
  const errorId = useId()

  const talukaOptions = jurisdictions.filter((j) => j.jurisdiction_level === 'TALUKA')
  const districtStateSummary = [
    profile.home_district_name || 'Nagpur',
    profile.home_state_name || 'Maharashtra',
  ]
    .filter(Boolean)
    .join(', ')

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    setErrorMessage(null)
    setInvalidField(null)
    setSuccessMessage(null)

    const trimmed = displayName.trim()
    if (trimmed.length < 2) {
      setErrorMessage(t('profile.validationNameLength'))
      setInvalidField('name')
      nameInputRef.current?.focus()
      return
    }

    const cleanedPhone = contactPhone.trim().replace(PHONE_CLEAN_RE, '')
    if (cleanedPhone && !PHONE_VALID_RE.test(cleanedPhone)) {
      setErrorMessage(t('profile.validationPhoneInvalid'))
      setInvalidField('phone')
      phoneInputRef.current?.focus()
      return
    }

    const cleanedPostal = homePostalCode.trim().replace(/\s+/g, '')
    if (cleanedPostal && !POSTAL_VALID_RE.test(cleanedPostal)) {
      setErrorMessage(t('profile.validationPostalInvalid'))
      setInvalidField('postal')
      postalInputRef.current?.focus()
      return
    }

    const cleanedHomeLocality = homeLocality.trim()

    setIsSaving(true)
    try {
      const updated = await updateMyProfile({
        display_name: trimmed,
        preferred_language: preferredLanguage,
        contact_phone: cleanedPhone || null,
        home_jurisdiction_id: homeJurisdictionId || null,
        home_locality: cleanedHomeLocality || null,
        home_postal_code: cleanedPostal || null,
      })
      setDraftLanguage(null)
      setContactPhone(updated.contact_phone ?? '')
      setHomeJurisdictionId(updated.home_jurisdiction_id ?? '')
      setHomeLocality(updated.home_locality ?? '')
      setHomePostalCode(updated.home_postal_code ?? '')
      applyProfilePreference(updated.preferred_language)
      setSuccessMessage(t('profile.saveSuccess'))
      onSaved(updated)
    } catch (err) {
      setErrorMessage(
        err instanceof LokSunoApiError
          ? err.message
          : t('profile.saveError'),
      )
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--ls-divider)] pb-4">
          <div>
            <h1 className="ls-serif text-2xl font-bold tracking-tight text-[var(--ls-ink)] sm:text-[30px]">
              {isFirstTimeSetup ? t('profile.firstTimeTitle') : t('profile.title')}
            </h1>
            <p className="mt-1 text-sm text-[var(--ls-muted)]">
              {isFirstTimeSetup ? t('profile.firstTimeSubtitle') : t('profile.subtitle')}
            </p>
          </div>
          {onBack && !isFirstTimeSetup ? (
            <button
              type="button"
              onClick={onBack}
              className="inline-flex shrink-0 items-center gap-2 rounded-lg border border-[var(--ls-border)] bg-white px-4 py-2 text-sm font-medium text-[var(--ls-ink)] transition hover:bg-[var(--ls-surface-paper)]"
            >
              <span aria-hidden="true">&larr;</span>
              <span>{t('common.backToDashboard')}</span>
            </button>
          ) : null}
        </div>

        <div
          className={
            isFirstTimeSetup
              ? 'mx-auto w-full max-w-2xl'
              : 'grid grid-cols-1 gap-6 lg:grid-cols-12 items-start'
          }
        >
          <section
            className={`rounded-xl border border-[var(--ls-border)] bg-white p-6 sm:p-8 ${
              isFirstTimeSetup ? '' : 'lg:col-span-5'
            }`}
          >
          <ProfilePhotoUploader
            initials={(displayName.trim() || profile.email || 'LS').slice(0, 2).toUpperCase()}
            displayName={displayName.trim() || profile.email}
            userId={profile.id}
          />
        {errorMessage ? (
          <p
            id={errorId}
            role="alert"
            className="mb-4 rounded-md border border-red-300 bg-[#FDECEC] px-3 py-2 text-xs text-red-900"
          >
            {errorMessage}
          </p>
        ) : null}

        {successMessage && !isFirstTimeSetup ? (
          <p
            role="status"
            aria-live="polite"
            className="mb-4 rounded-md border border-emerald-300 bg-[#E6F4EA] px-3 py-2 text-xs text-[#166534]"
          >
            {successMessage}
          </p>
        ) : null}

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4" noValidate>
          <div>
            <label htmlFor={emailId} className="block text-sm font-semibold text-[var(--ls-ink)]">
              {t('profile.emailLabel')}
            </label>
            <input
              id={emailId}
              type="email"
              translate="no"
              readOnly
              aria-describedby={emailHintId}
              value={profile.email ?? ''}
              className="notranslate mt-1.5 w-full rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-3 py-2 text-sm text-[var(--ls-muted)]"
            />
            <span id={emailHintId} className="mt-1 block text-xs text-[var(--ls-muted)]">
              {t('profile.emailReadonlyHint')}
            </span>
          </div>

          <div>
            <label htmlFor={nameId} className="block text-sm font-semibold text-[var(--ls-ink)]">
              {t('profile.fullNameLabel')}{' '}
              <span aria-hidden="true" className="text-[var(--ls-danger)]">
                {t('common.requiredMark')}
              </span>
              <span className="sr-only"> ({t('common.required')})</span>
            </label>
            <input
              ref={nameInputRef}
              id={nameId}
              type="text"
              translate="no"
              required
              aria-required="true"
              aria-invalid={invalidField === 'name'}
              aria-describedby={invalidField === 'name' && errorMessage ? errorId : undefined}
              value={displayName}
              onChange={(e) => {
                setDisplayName(e.target.value)
                if (invalidField === 'name') setInvalidField(null)
              }}
              placeholder={t('profile.fullNamePlaceholder')}
              className="notranslate mt-1.5 w-full rounded-md border border-[var(--ls-border-strong)]/40 bg-white px-3 py-2 text-sm text-[var(--ls-ink)] focus:border-[var(--ls-brand-800)] focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor={langId} className="block text-sm font-semibold text-[var(--ls-ink)]">
              {t('profile.preferredLanguageLabel')}{' '}
              <span aria-hidden="true" className="text-[var(--ls-danger)]">
                {t('common.requiredMark')}
              </span>
              <span className="sr-only"> ({t('common.required')})</span>
            </label>
            <select
              id={langId}
              required
              aria-required="true"
              value={preferredLanguage}
              onChange={(e) =>
                setDraftLanguage({
                  base: externalLanguage,
                  value: e.target.value as LanguageCode,
                })
              }
              className="mt-1.5 w-full rounded-md border border-[var(--ls-border-strong)]/40 bg-white px-3 py-2 text-sm text-[var(--ls-ink)] focus:border-[var(--ls-brand-800)] focus:outline-none"
            >
              {NATIVE_LANGUAGES.map((lang) => (
                <option key={lang.code} value={lang.code}>
                  {lang.nativeName}
                </option>
              ))}
            </select>
          </div>

          <fieldset className="space-y-3 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)]/70 p-4">
            <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-[var(--ls-muted)]">
              {t('profile.optionalContactSectionTitle')}
            </legend>
            <p className="text-xs leading-relaxed text-[var(--ls-muted)]">
              {t('profile.optionalSectionNote')}
            </p>

            <div>
              <label htmlFor={phoneId} className="block text-sm font-semibold text-[var(--ls-ink)]">
                {t('profile.contactPhoneLabel')}{' '}
                <span className="text-xs font-normal text-[var(--ls-muted)]">
                  ({t('profile.optionalTag')})
                </span>
              </label>
              <input
                ref={phoneInputRef}
                id={phoneId}
                type="tel"
                inputMode="tel"
                translate="no"
                aria-invalid={invalidField === 'phone'}
                aria-describedby={`${phoneHintId}${invalidField === 'phone' && errorMessage ? ` ${errorId}` : ''}`}
                value={contactPhone}
                onChange={(e) => {
                  setContactPhone(e.target.value)
                  if (invalidField === 'phone') setInvalidField(null)
                }}
                placeholder={t('profile.contactPhonePlaceholder')}
                className="notranslate mt-1.5 w-full rounded-md border border-[var(--ls-border-strong)]/40 bg-white px-3 py-2 text-sm text-[var(--ls-ink)] focus:border-[var(--ls-brand-800)] focus:outline-none"
              />
              <span id={phoneHintId} className="mt-1 block text-xs text-[var(--ls-muted)]">
                {t('profile.contactPhoneHint')}
              </span>
            </div>

            {talukaOptions.length > 0 ? (
              <div>
                <label
                  htmlFor={homeTalukaId}
                  className="block text-sm font-semibold text-[var(--ls-ink)]"
                >
                  {t('profile.homeTalukaLabel')}{' '}
                  <span className="text-xs font-normal text-[var(--ls-muted)]">
                    ({t('profile.optionalTag')})
                  </span>
                </label>
                <select
                  id={homeTalukaId}
                  value={homeJurisdictionId}
                  onChange={(e) => setHomeJurisdictionId(e.target.value)}
                  className="mt-1.5 w-full rounded-md border border-[var(--ls-border-strong)]/40 bg-white px-3 py-2 text-sm text-[var(--ls-ink)] focus:border-[var(--ls-brand-800)] focus:outline-none"
                >
                  <option value="">{t('profile.homeTalukaNoneOption')}</option>
                  {talukaOptions.map((j) => (
                    <option
                      key={j.id}
                      value={j.id}
                      translate="no"
                      className="notranslate"
                    >
                      {resolveJurisdictionLabel(j, nativeLanguage)}
                    </option>
                  ))}
                </select>
              </div>
            ) : null}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label
                  htmlFor={homeLocalityId}
                  className="block text-sm font-semibold text-[var(--ls-ink)]"
                >
                  {t('profile.homeLocalityLabel')}{' '}
                  <span className="text-xs font-normal text-[var(--ls-muted)]">
                    ({t('profile.optionalTag')})
                  </span>
                </label>
                <input
                  id={homeLocalityId}
                  type="text"
                  translate="no"
                  maxLength={200}
                  value={homeLocality}
                  onChange={(e) => setHomeLocality(e.target.value)}
                  placeholder={t('profile.homeLocalityPlaceholder')}
                  className="notranslate mt-1.5 w-full rounded-md border border-[var(--ls-border-strong)]/40 bg-white px-3 py-2 text-sm text-[var(--ls-ink)] focus:border-[var(--ls-brand-800)] focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor={homePostalId}
                  className="block text-sm font-semibold text-[var(--ls-ink)]"
                >
                  {t('profile.homePostalLabel')}{' '}
                  <span className="text-xs font-normal text-[var(--ls-muted)]">
                    ({t('profile.optionalTag')})
                  </span>
                </label>
                <input
                  ref={postalInputRef}
                  id={homePostalId}
                  type="text"
                  inputMode="numeric"
                  translate="no"
                  maxLength={10}
                  aria-invalid={invalidField === 'postal'}
                  aria-describedby={invalidField === 'postal' && errorMessage ? errorId : undefined}
                  value={homePostalCode}
                  onChange={(e) => {
                    setHomePostalCode(e.target.value)
                    if (invalidField === 'postal') setInvalidField(null)
                  }}
                  placeholder={t('profile.homePostalPlaceholder')}
                  className="notranslate mt-1.5 w-full rounded-md border border-[var(--ls-border-strong)]/40 bg-white px-3 py-2 text-sm text-[var(--ls-ink)] focus:border-[var(--ls-brand-800)] focus:outline-none"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs text-[var(--ls-muted)]">
              <span>
                {t('profile.derivedDistrictState', { region: districtStateSummary })}
              </span>
              {(contactPhone || homeJurisdictionId || homeLocality || homePostalCode) ? (
                <button
                  type="button"
                  onClick={() => {
                    setContactPhone('')
                    setHomeJurisdictionId('')
                    setHomeLocality('')
                    setHomePostalCode('')
                  }}
                  className="font-medium text-[var(--ls-ink)] underline hover:text-[var(--ls-brand-800)]"
                >
                  {t('profile.clearOptionalButton')}
                </button>
              ) : null}
            </div>
          </fieldset>

          <p className="rounded-md border border-amber-300 bg-[#FDF2D6]/60 px-3.5 py-2.5 text-xs text-[var(--ls-ink)]">
            {t('profile.roleNotice')}
          </p>

          <div className="pt-2">
            <button
              type="submit"
              disabled={isSaving}
              aria-busy={isSaving}
              className="rounded-md bg-[var(--ls-brand-800)] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-50"
            >
              {isSaving
                ? t('profile.saving')
                : isFirstTimeSetup
                  ? t('profile.saveAndContinue')
                  : t('profile.saveChanges')}
            </button>
          </div>
        </form>
      </section>

        {!isFirstTimeSetup ? (
          <div className="space-y-6 lg:col-span-7">
            <ConsentPreferencesPanel />
          </div>
        ) : null}
      </div>
    </div>
  )
}
