import React, { useEffect, useId, useState } from 'react'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import { HumanSupportQueueCard } from '../../components/SystemStates'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { useLocale } from '../../i18n/localeContextState'
import { PortalLayout } from '../../layouts/PortalLayout'
import {
  getCurrentCitizenSession,
  signOutCitizenSession,
} from '../../services/authService'
import { uploadGrievanceEvidence } from '../../services/loksunoApi'
import {
  EVIDENCE_INPUT_ACCEPT,
  MAX_EVIDENCE_FILES_PER_GRIEVANCE,
  validateClientEvidenceFile,
} from '../evidence/evidence-utils'
import { publishAgentPrefillDraft } from '../ai-support/grievanceDraftBridge'
import {
  analyseCaseEvidence,
  EvidenceAnalysisCard,
  fetchCaseRuntimeHealth,
  prepareCaseDraft,
  recommendCaseTriage,
  submitCaseDraftExplicitly,
  transcribeVoiceIntake,
  TriageRecommendationPanel,
  updateCaseDraftField,
  type CaseGrievanceDraftDTO,
  type EvidenceAnalysisResult,
  type TriageRecommendationResult,
} from '../ai-case'

interface SpeechRecognitionAlternative {
  transcript: string
}
interface SpeechRecognitionResult {
  0: SpeechRecognitionAlternative
}
interface SpeechRecognitionEvent {
  results: ArrayLike<SpeechRecognitionResult>
}
interface BrowserSpeechRecognition {
  lang: string
  interimResults: boolean
  onresult: ((event: SpeechRecognitionEvent) => void) | null
  onerror: (() => void) | null
  onend: (() => void) | null
  start: () => void
}

const CitizenAssistantContent: React.FC<{ initialVoiceMode?: boolean; embedded?: boolean }> = ({
  initialVoiceMode = false,
  embedded = false,
}) => {
  const { t, nativeLanguage } = useLocale()
  const [voiceMode, setVoiceMode] = useState(initialVoiceMode)
  const [draftInput, setDraftInput] = useState('')
  const [localityInput, setLocalityInput] = useState('')
  const [showHumanSupport, setShowHumanSupport] = useState(false)

  const [runtimeOnline, setRuntimeOnline] = useState<boolean | null>(null)
  const [runtimeProvider, setRuntimeProvider] = useState<string>('checking...')

  const [evidenceAnalysis, setEvidenceAnalysis] = useState<EvidenceAnalysisResult | null>(null)
  const [evidenceLoading, setEvidenceLoading] = useState(false)
  const [evidenceError, setEvidenceError] = useState<string | null>(null)
  const [stagedFiles, setStagedFiles] = useState<File[]>([])
  const [failedUploadFiles, setFailedUploadFiles] = useState<File[]>([])
  const [submittedGrievanceId, setSubmittedGrievanceId] = useState<string | null>(null)
  const [activeUserId, setActiveUserId] = useState<string | null>(null)

  const [draft, setDraft] = useState<CaseGrievanceDraftDTO | null>(null)
  const [editedTitle, setEditedTitle] = useState('')
  const [triage, setTriage] = useState<TriageRecommendationResult | null>(null)
  const [isPreparing, setIsPreparing] = useState(false)
  const [isListening, setIsListening] = useState(false)
  const [submittedRef, setSubmittedRef] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const evidenceInputId = useId()
  const localityId = useId()
  const titleEditId = useId()

  useEffect(() => {
    let active = true
    void getCurrentCitizenSession()
      .then((session) => {
        if (active) setActiveUserId(session?.userId ?? null)
      })
      .catch(() => {
        if (active) setActiveUserId(null)
      })
    void fetchCaseRuntimeHealth()
      .then((res) => {
        if (!active) return
        setRuntimeOnline(res.status === 'ready')
        setRuntimeProvider(res.provider)
      })
      .catch(() => {
        if (!active) return
        setRuntimeOnline(false)
        setRuntimeProvider('offline')
      })
    return () => {
      active = false
    }
  }, [])

  const handleEvidenceFileChange = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(event.target.files ?? [])
    if (selected.length === 0) return

    const accepted: File[] = [...stagedFiles]
    const errors: string[] = []
    for (const file of selected) {
      if (accepted.length >= MAX_EVIDENCE_FILES_PER_GRIEVANCE) {
        errors.push(`${file.name}: max ${MAX_EVIDENCE_FILES_PER_GRIEVANCE} files allowed`)
        continue
      }
      const err = validateClientEvidenceFile(file)
      if (err) {
        errors.push(`${file.name}: ${err}`)
        continue
      }
      accepted.push(file)
    }
    setStagedFiles(accepted)
    setEvidenceError(errors.length > 0 ? errors.join('; ') : null)

    const primary = accepted[0]
    if (!primary) return
    setEvidenceLoading(true)
    try {
      const result = await analyseCaseEvidence({
        evidence_id: `ev-${Date.now()}`,
        mime_type: primary.type || 'application/octet-stream',
        filename: primary.name,
        file_size_bytes: primary.size,
        citizen_description: draftInput.trim() || primary.name,
      })
      setEvidenceAnalysis(result)
    } catch (err) {
      setEvidenceError((prev) =>
        [prev, err instanceof Error ? err.message : String(err)].filter(Boolean).join('; '),
      )
    } finally {
      setEvidenceLoading(false)
    }
  }

  const handleVoiceDictation = () => {
    const win = window as unknown as {
      SpeechRecognition?: new () => BrowserSpeechRecognition
      webkitSpeechRecognition?: new () => BrowserSpeechRecognition
    }
    const SpeechCtor = win.SpeechRecognition ?? win.webkitSpeechRecognition
    if (!SpeechCtor) {
      setActionError(
        'Browser speech recognition is unavailable here; type your message or use Voice Transcribe.',
      )
      return
    }
    setActionError(null)
    setIsListening(true)
    const recognition = new SpeechCtor()
    recognition.lang =
      nativeLanguage === 'hi' ? 'hi-IN' : nativeLanguage === 'mr' ? 'mr-IN' : 'en-IN'
    recognition.interimResults = false
    recognition.onresult = (evt) => {
      const transcript = evt.results[0]?.[0]?.transcript ?? ''
      if (transcript) {
        void transcribeVoiceIntake({
          language_code: nativeLanguage,
          audio_filename: 'mic-capture.webm',
          fallback_transcript_hint: transcript,
        })
          .then((res) => {
            setDraftInput((prev) => (prev ? `${prev} ${res.transcript_text}` : res.transcript_text))
          })
          .catch(() => {
            setDraftInput((prev) => (prev ? `${prev} ${transcript}` : transcript))
          })
      }
    }
    recognition.onerror = () => setIsListening(false)
    recognition.onend = () => setIsListening(false)
    recognition.start()
  }

  const handlePrepareDraftAndTriage = async () => {
    if (!draftInput.trim()) return
    setIsPreparing(true)
    setActionError(null)
    setSubmittedRef(null)
    try {
      const prepared = await prepareCaseDraft({
        language_code: nativeLanguage,
        citizen_message: draftInput.trim(),
        location: localityInput.trim()
          ? { broad_locality: localityInput.trim(), citizen_confirmed: true }
          : undefined,
        evidence_ids: evidenceAnalysis ? [evidenceAnalysis.evidence_id] : [],
        evidence_summaries: evidenceAnalysis ? [evidenceAnalysis] : [],
      })
      setDraft(prepared)
      setEditedTitle(prepared.title)

      const triageRes = await recommendCaseTriage({
        draft_or_grievance_id: prepared.draft_id,
        title: prepared.title,
        description: prepared.description,
        broad_locality: localityInput.trim() || undefined,
        has_evidence: Boolean(evidenceAnalysis),
      })
      setTriage(triageRes)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err))
    } finally {
      setIsPreparing(false)
    }
  }

  const handleSaveTitleEdit = async () => {
    if (!draft || !editedTitle.trim()) return
    setActionError(null)
    try {
      const updated = await updateCaseDraftField(
        draft.draft_id,
        'title',
        'edited',
        editedTitle.trim(),
      )
      setDraft(updated)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err))
    }
  }

  const uploadPendingEvidenceToGrievance = async (grievanceId: string, files: File[]) => {
    if (files.length === 0) return
    const failed: File[] = []
    for (const file of files) {
      try {
        await uploadGrievanceEvidence(grievanceId, file)
      } catch {
        failed.push(file)
      }
    }
    setFailedUploadFiles(failed)
    if (failed.length > 0) {
      setEvidenceError(
        `Grievance created, but ${failed.length} attachment(s) failed to upload (${failed.map((f) => f.name).join(', ')}). Retry upload below without resubmitting.`,
      )
    } else {
      setEvidenceError(null)
      setStagedFiles([])
    }
  }

  const handleExplicitSubmit = async () => {
    if (!draft) return
    setIsPreparing(true)
    setActionError(null)
    try {
      const res = await submitCaseDraftExplicitly(draft.draft_id, {
        category_id: triage?.recommended_category_id || draft.suggested_category_id || undefined,
        subcategory: triage?.recommended_subcategory || draft.suggested_subcategory || undefined,
        jurisdiction_code: triage?.recommended_jurisdiction_code || undefined,
        locality: localityInput.trim() || undefined,
      })
      setSubmittedRef(res.grievance_reference)
      setSubmittedGrievanceId(res.grievance_id ?? null)
      setDraft({ ...draft, is_submitted: true })
      if (stagedFiles.length > 0) {
        if (res.grievance_id) {
          await uploadPendingEvidenceToGrievance(res.grievance_id, stagedFiles)
        } else {
          setFailedUploadFiles(stagedFiles)
          setEvidenceError(
            `Grievance ${res.grievance_reference} created, but evidence upload requires opening the saved grievance.`,
          )
        }
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err))
    } finally {
      setIsPreparing(false)
    }
  }

  const handleOpenStandardFormWithDraft = async () => {
    const titleVal = (editedTitle || draft?.title || draftInput.trim().slice(0, 120)).trim()
    const descVal = (draft?.description || draftInput.trim()).trim()
    if (titleVal || descVal || stagedFiles.length > 0) {
      const bridgeRes = await publishAgentPrefillDraft(
        {
          createdAt: new Date().toISOString(),
          source: 'sahayak_agent',
          ...(activeUserId ? { userId: activeUserId } : {}),
          title: titleVal,
          description: descVal,
          categoryName: '',
          categoryId: triage?.recommended_category_id || draft?.suggested_category_id || '',
          categoryHint: triage?.recommended_subcategory || draft?.suggested_subcategory || undefined,
          jurisdictionId: '',
          locality: localityInput.trim(),
          confirmedRouting: false,
        },
        stagedFiles,
        activeUserId,
      )
      if (bridgeRes.failedFiles.length > 0) {
        setEvidenceError(
          `Some staged files need manual reattachment in the form: ${bridgeRes.failedFiles.map((f) => f.name).join(', ')}`,
        )
      }
    }
    window.location.assign('/portal/report')
  }

  const modeToggle = (
    <div className="inline-flex rounded-md border border-[var(--ls-border)] bg-white p-0.5">
      <button
        type="button"
        onClick={() => setVoiceMode(false)}
        className={`rounded px-3 py-1.5 text-xs font-semibold transition-colors ${
          !voiceMode
            ? 'bg-[var(--ls-brand-800)] text-white'
            : 'text-[var(--ls-ink)] hover:bg-[var(--ls-brand-50)]'
        }`}
      >
        Text Mode
      </button>
      <button
        type="button"
        onClick={() => setVoiceMode(true)}
        className={`rounded px-3 py-1.5 text-xs font-semibold transition-colors ${
          voiceMode
            ? 'bg-[var(--ls-brand-800)] text-white'
            : 'text-[var(--ls-ink)] hover:bg-[var(--ls-brand-50)]'
        }`}
      >
        Voice Mode
      </button>
    </div>
  )

  const body = (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-[var(--ls-border)] bg-white/95 px-5 py-4 shadow-xs backdrop-blur-sm">
        <div className="min-w-0">
          <p className="text-[11px] font-bold uppercase tracking-wider text-[var(--ls-brand-800)]">
            LOKSUNO / CITIZEN
          </p>
          <h1 className="ls-serif mt-0.5 text-2xl font-bold tracking-tight text-[var(--ls-ink)] sm:text-[30px]">
            {voiceMode ? 'LokSuno Voice Assistant' : t('assistant.heading')}
          </h1>
          <p className="mt-1 text-sm text-[var(--ls-muted)]">
            Describe your issue in English, Hindi, or Marathi. Case Intelligence AI analyses evidence, prepares an editable draft, and suggests routing.
          </p>
        </div>
        <div className="shrink-0">{modeToggle}</div>
      </div>
        <div
          className={`rounded-md border px-4 py-3 text-xs space-y-1 ${
            runtimeOnline
              ? 'border-emerald-200 bg-emerald-50 text-emerald-950'
              : 'border-amber-200 bg-[#FDF2D6]/70 text-[var(--ls-ink)]'
          }`}
        >
          <span
            className={`inline-flex rounded-full border px-2.5 py-0.5 font-semibold ${
              runtimeOnline
                ? 'border-emerald-300 bg-emerald-100 text-emerald-900'
                : 'border-amber-300 bg-[#FDF2D6] text-[#92400E]'
            }`}
          >
            {runtimeOnline
              ? `Case Intelligence AI Connected (${runtimeProvider})`
              : 'Checking AI Case Intelligence backend...'}
          </span>
          <p className="text-[var(--ls-muted)]">
            AI prepares editable drafts and recommendations; you must explicitly confirm before any grievance is submitted.
          </p>
        </div>

        {showHumanSupport && (
          <HumanSupportQueueCard
            onUseStandardForm={() => window.location.assign('/portal/report')}
          />
        )}

        {actionError && (
          <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-900">
            {actionError}{' '}
            {actionError.includes('401') && (
              <a href="/login" className="font-semibold underline">
                Sign in to continue
              </a>
            )}
          </div>
        )}

        <div className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface)] p-5 space-y-4">
          <label htmlFor="ai-composer" className="block text-sm font-semibold text-[var(--ls-ink)]">
            Describe your grievance
          </label>
          <textarea
            id="ai-composer"
            rows={3}
            value={draftInput}
            onChange={(e) => setDraftInput(e.target.value)}
            placeholder={t('assistant.inputPlaceholder')}
            className="w-full rounded-md border border-[var(--ls-border-strong)]/40 bg-white px-3.5 py-2.5 text-sm text-[var(--ls-ink)] focus:border-[var(--ls-brand-800)] focus:outline-none"
          />

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor={localityId} className="block text-xs font-medium text-[var(--ls-ink)]">
                Broad Locality / Landmark (Optional)
              </label>
              <input
                id={localityId}
                type="text"
                value={localityInput}
                onChange={(e) => setLocalityInput(e.target.value)}
                placeholder={t('assistant.localityPlaceholder')}
                className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs"
              />
            </div>
            <div>
              <label htmlFor={evidenceInputId} className="block text-xs font-medium text-[var(--ls-ink)]">
                Attach Photo or PDF for AI Evidence Analysis (B02)
              </label>
              <input
                id={evidenceInputId}
                type="file"
                multiple
                accept={EVIDENCE_INPUT_ACCEPT}
                onChange={(e) => void handleEvidenceFileChange(e)}
                className="mt-1 block w-full text-xs text-slate-600"
              />
              {stagedFiles.length > 0 && (
                <p className="mt-1 text-[11px] text-[var(--ls-muted)]">
                  Staged ({stagedFiles.length}/{MAX_EVIDENCE_FILES_PER_GRIEVANCE}):{' '}
                  {stagedFiles.map((f) => f.name).join(', ')}
                </p>
              )}
            </div>
          </div>

          {voiceMode && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-4 py-2.5 text-xs">
              <span className="font-semibold text-[var(--ls-brand-800)]">
                Voice Intake Ready ({nativeLanguage.toUpperCase()})
              </span>
              <button
                type="button"
                onClick={handleVoiceDictation}
                disabled={isListening}
                className="rounded-md bg-[var(--ls-brand-800)] px-3 py-1.5 text-xs font-semibold text-white hover:opacity-95 disabled:opacity-60"
              >
                {isListening ? 'Listening...' : 'Start Voice Dictation'}
              </button>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <button
              type="button"
              onClick={() => setShowHumanSupport((s) => !s)}
              className="rounded-md border border-[var(--ls-border)] bg-white px-3.5 py-2 text-xs font-semibold text-[var(--ls-ink)] hover:bg-[var(--ls-brand-50)]"
            >
              {showHumanSupport ? 'Hide Human Support Info' : 'Request Human Support'}
            </button>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => void handleOpenStandardFormWithDraft()}
                className="rounded-md border border-[var(--ls-border)] bg-white px-3.5 py-2 text-xs font-semibold text-[var(--ls-ink)] hover:bg-[var(--ls-brand-50)]"
              >
                Open Standard Form
              </button>
              <button
                type="button"
                disabled={isPreparing || draftInput.trim().length < 5}
                onClick={() => void handlePrepareDraftAndTriage()}
                className="rounded-md bg-[var(--ls-brand-800)] px-4 py-2 text-xs font-semibold text-white hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {isPreparing ? 'Preparing AI Draft...' : 'Prepare AI Draft & Triage'}
              </button>
            </div>
          </div>
        </div>

        {(evidenceLoading || evidenceError || evidenceAnalysis) && (
          <EvidenceAnalysisCard
            analysis={evidenceAnalysis}
            isLoading={evidenceLoading}
            error={evidenceError}
          />
        )}

        {draft && (
          <section className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface)] p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="ls-serif text-lg font-bold text-[var(--ls-ink)]">
                {t('assistant.draftPreviewHeading')}
              </h2>
              <span className="rounded bg-blue-100 px-2.5 py-0.5 text-xs font-semibold text-blue-900">
                Priority: {draft.suggested_priority}
              </span>
            </div>

            <div>
              <label htmlFor={titleEditId} className="block text-xs font-semibold text-[var(--ls-ink)]">
                Editable Draft Title
              </label>
              <div className="mt-1 flex gap-2">
                <input
                  id={titleEditId}
                  type="text"
                  value={editedTitle}
                  onChange={(e) => setEditedTitle(e.target.value)}
                  className="flex-1 rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-sm"
                />
                <button
                  type="button"
                  onClick={() => void handleSaveTitleEdit()}
                  className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-semibold hover:bg-slate-50"
                >
                  Save Edit
                </button>
              </div>
            </div>

            {draft.missing_info_prompts.length > 0 && (
              <ul className="list-disc pl-5 text-xs text-amber-800">
                {draft.missing_info_prompts.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            )}

            {triage && <TriageRecommendationPanel recommendation={triage} />}

            {!submittedRef ? (
              <button
                type="button"
                disabled={isPreparing || draft.is_submitted}
                onClick={() => void handleExplicitSubmit()}
                className="rounded-md bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
              >
                Confirm &amp; Submit Grievance
              </button>
            ) : (
              <div
                role="status"
                className="space-y-2 rounded-md border border-emerald-200 bg-emerald-50 p-3 text-xs font-semibold text-emerald-900"
              >
                <div>
                  Grievance submitted! Reference: <span className="font-mono">{submittedRef}</span>
                </div>
                {submittedGrievanceId && failedUploadFiles.length > 0 && (
                  <button
                    type="button"
                    onClick={() =>
                      void uploadPendingEvidenceToGrievance(submittedGrievanceId, failedUploadFiles)
                    }
                    className="rounded border border-amber-400 bg-white px-2.5 py-1 text-xs font-semibold text-amber-900 hover:bg-amber-50"
                  >
                    Retry Failed Attachment ({failedUploadFiles.length})
                  </button>
                )}
              </div>
            )}
          </section>
        )}
      </div>
  )

  if (embedded) {
    return body
  }

  return (
    <PortalLayout
      activeRoute="assistant"
      onSignOut={() => void signOutCitizenSession().finally(() => window.location.assign('/login'))}
    >
      {body}
    </PortalLayout>
  )
}

export const CitizenAssistantWorkspace: React.FC<{ initialVoiceMode?: boolean }> = ({
  initialVoiceMode = false,
}) => <CitizenAssistantContent initialVoiceMode={initialVoiceMode} embedded={true} />

export const CitizenAssistantPage: React.FC<{ initialVoiceMode?: boolean }> = ({
  initialVoiceMode = false,
}) => {
  return (
    <AccessibilityProvider>
      <LocaleProvider>
        <CitizenAssistantContent initialVoiceMode={initialVoiceMode} />
      </LocaleProvider>
    </AccessibilityProvider>
  )
}
