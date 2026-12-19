import React, { useEffect, useId, useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import { fetchCategoryCatalog, fetchJurisdictionCatalog } from '../../services/loksunoApi'
import type { CategoryMasterItem, JurisdictionItem } from '../../types/citizen'
import { prepareCaseDraft, submitCaseDraftExplicitly, updateCaseDraftField } from './api'
import type { CaseGrievanceDraftDTO } from './contracts'

export const ConversationalDraftStudio: React.FC = () => {
  const { t, nativeLanguage } = useLocale()
  const [message, setMessage] = useState('')
  const [draft, setDraft] = useState<CaseGrievanceDraftDTO | null>(null)
  const [editedTitle, setEditedTitle] = useState('')
  const [categories, setCategories] = useState<CategoryMasterItem[]>([])
  const [jurisdictions, setJurisdictions] = useState<JurisdictionItem[]>([])
  const [selectedCategoryId, setSelectedCategoryId] = useState('')
  const [selectedJurisdictionId, setSelectedJurisdictionId] = useState('')
  const [locality, setLocality] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [submittedRef, setSubmittedRef] = useState<string | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  const messageInputId = useId()
  const titleInputId = useId()
  const categorySelectId = useId()
  const jurisdictionSelectId = useId()
  const localityInputId = useId()

  useEffect(() => {
    let active = true
    void Promise.all([
      fetchCategoryCatalog().catch(() => []),
      fetchJurisdictionCatalog().catch(() => []),
    ]).then(([cats, jurs]) => {
      if (!active) return
      setCategories(Array.isArray(cats) ? cats : [])
      setJurisdictions(Array.isArray(jurs) ? jurs : [])
    })
    return () => {
      active = false
    }
  }, [])

  const handlePrepare = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!message.trim()) return
    setIsLoading(true)
    setErrorMsg(null)
    try {
      const prepared = await prepareCaseDraft({
        language_code: nativeLanguage,
        citizen_message: message.trim(),
      })
      setDraft(prepared)
      setEditedTitle(prepared.title)
      if (prepared.suggested_category_id) {
        setSelectedCategoryId(prepared.suggested_category_id)
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err))
    } finally {
      setIsLoading(false)
    }
  }

  const handleSaveTitleEdit = async () => {
    if (!draft) return
    setIsLoading(true)
    setErrorMsg(null)
    try {
      const updated = await updateCaseDraftField(draft.draft_id, 'title', 'edited', editedTitle)
      setDraft(updated)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err))
    } finally {
      setIsLoading(false)
    }
  }

  const handleExplicitSubmit = async () => {
    if (!draft) return
    setIsLoading(true)
    setErrorMsg(null)
    try {
      const chosenCategory = categories.find(
        (c) => c.category_id === (selectedCategoryId || draft.suggested_category_id),
      )
      const res = await submitCaseDraftExplicitly(draft.draft_id, {
        category_id: selectedCategoryId || draft.suggested_category_id || undefined,
        subcategory: chosenCategory?.subcategory,
        jurisdiction_id: selectedJurisdictionId || undefined,
        locality: locality.trim() || undefined,
      })
      setSubmittedRef(res.grievance_reference)
      setDraft({ ...draft, is_submitted: true })
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err))
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <div className="space-y-5 rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
      <div className="border-b border-slate-100 pb-3">
        <h2 className="text-lg font-bold text-slate-900">{t('aiCase.draftStudioTitle')}</h2>
        <p className="mt-1 text-xs text-slate-600">{t('aiCase.draftStudioSubtitle')}</p>
      </div>

      {errorMsg && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
          {errorMsg}
        </div>
      )}

      <form onSubmit={(e) => void handlePrepare(e)} className="space-y-3">
        <div>
          <label htmlFor={messageInputId} className="block text-xs font-medium text-slate-700">
            {t('aiCase.describeIssueLabel')}
          </label>
          <textarea
            id={messageInputId}
            rows={3}
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            required
            className="mt-1 block w-full rounded-md border border-slate-300 p-2 text-sm"
          />
        </div>
        <button
          type="submit"
          disabled={isLoading || !message.trim()}
          className="rounded-md bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
        >
          {isLoading ? t('aiCase.draftPreparing') : t('aiCase.prepareDraftButton')}
        </button>
      </form>

      {draft && (
        <div className="space-y-4 rounded-lg border border-slate-200 bg-slate-50 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-600">
              {t('aiCase.draftPreviewLabel')}
            </span>
            <span className="rounded bg-blue-100 px-2 py-0.5 text-xs font-medium text-blue-800">
              {draft.suggested_priority}
            </span>
          </div>

          <div>
            <label htmlFor={titleInputId} className="block text-xs font-medium text-slate-700">
              {t('aiCase.draftTitleLabel')}
            </label>
            <div className="mt-1 flex gap-2">
              <input
                id={titleInputId}
                type="text"
                value={editedTitle}
                onChange={(e) => setEditedTitle(e.target.value)}
                className="flex-1 rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              />
              <button
                type="button"
                onClick={() => void handleSaveTitleEdit()}
                className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                {t('aiCase.saveEditButton')}
              </button>
            </div>
          </div>

          {draft.missing_info_prompts.length > 0 && (
            <ul className="list-disc pl-5 text-xs text-amber-800">
              {draft.missing_info_prompts.map((prompt) => (
                <li key={prompt}>{prompt}</li>
              ))}
            </ul>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {categories.length > 0 && (
              <div>
                <label htmlFor={categorySelectId} className="block text-xs font-medium text-slate-700">
                  Category
                </label>
                <select
                  id={categorySelectId}
                  value={selectedCategoryId}
                  onChange={(e) => setSelectedCategoryId(e.target.value)}
                  className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  <option value="">{draft.suggested_category_id || 'Select category'}</option>
                  {categories.map((cat) => (
                    <option key={cat.category_id} value={cat.category_id}>
                      {cat.category_name} — {cat.subcategory}
                    </option>
                  ))}
                </select>
              </div>
            )}
            {jurisdictions.length > 0 && (
              <div>
                <label htmlFor={jurisdictionSelectId} className="block text-xs font-medium text-slate-700">
                  Taluka
                </label>
                <select
                  id={jurisdictionSelectId}
                  value={selectedJurisdictionId}
                  onChange={(e) => setSelectedJurisdictionId(e.target.value)}
                  className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  <option value="">Auto / department default</option>
                  {jurisdictions.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.name}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div>
              <label htmlFor={localityInputId} className="block text-xs font-medium text-slate-700">
                Locality
              </label>
              <input
                id={localityInputId}
                type="text"
                value={locality}
                onChange={(e) => setLocality(e.target.value)}
                placeholder="Ward / landmark"
                className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
              />
            </div>
          </div>

          {!submittedRef ? (
            <button
              type="button"
              disabled={isLoading || draft.is_submitted}
              onClick={() => void handleExplicitSubmit()}
              className="rounded-md bg-blue-700 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
            >
              {t('aiCase.explicitConfirmSubmitButton')}
            </button>
          ) : (
            <div
              role="status"
              className="rounded-md border border-emerald-200 bg-emerald-50 p-3 text-xs font-medium text-emerald-900"
            >
              {t('aiCase.submittedSuccess')}: <span className="font-mono">{submittedRef}</span>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
