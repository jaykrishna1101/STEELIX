import React from 'react'
import { EVIDENCE_INPUT_ACCEPT } from '../evidence/evidence-utils'
import {
  type AgentDraftFlowState,
  type ChatEntry,
  FALLBACK_TALUKA_OPTIONS,
} from './supportCompanionTypes'
import type { PrefilledGrievanceDraft } from './supportTypes'

interface SupportMessageBubbleListProps {
  messages: ChatEntry[]
  variant?: 'floating' | 'inline'
  draftFlow: AgentDraftFlowState
  setDraftFlow: React.Dispatch<React.SetStateAction<AgentDraftFlowState>>
  draftFileInputRef: React.RefObject<HTMLInputElement | null>
  loading: boolean
  audioUrl: string | null
  audioPlayerRef: React.RefObject<HTMLAudioElement | null>
  onAudioLoadedMetadata?: (e: React.SyntheticEvent<HTMLAudioElement>) => void
  onAudioTimeUpdate?: (e: React.SyntheticEvent<HTMLAudioElement>) => void
  onAudioEnded?: (e: React.SyntheticEvent<HTMLAudioElement>) => void
  voiceStatus: 'idle' | 'initializing' | 'listening' | 'speaking'
  onNavigateSafe: (route: string) => void
  onTriggerDraftWorkflow: (seedDraft?: PrefilledGrievanceDraft | null) => void
  onOpenPrefilledDraft?: (draft: PrefilledGrievanceDraft) => Promise<void>
  onShareLiveLocation?: () => Promise<void>
  onSelectTaluka: (taluka: string) => void
  onRetryLocationForAddress: () => Promise<void>
  onPhotoChoice: (wantPhoto: boolean) => Promise<void>
  onDraftPhotoSelected: (e: React.ChangeEvent<HTMLInputElement>) => void
  onFinalizeAndFillRaiseGrievance: (flow: AgentDraftFlowState) => Promise<void>
  onSendMessage: (overrideText?: string) => Promise<void>
}

export const SupportMessageBubbleList: React.FC<SupportMessageBubbleListProps> = ({
  messages,
  variant = 'floating',
  draftFlow,
  setDraftFlow,
  draftFileInputRef,
  loading,
  audioUrl,
  audioPlayerRef,
  onAudioLoadedMetadata,
  onAudioTimeUpdate,
  onAudioEnded,
  voiceStatus,
  onNavigateSafe,
  onTriggerDraftWorkflow,
  onOpenPrefilledDraft,
  onShareLiveLocation,
  onSelectTaluka,
  onRetryLocationForAddress,
  onPhotoChoice,
  onDraftPhotoSelected,
  onFinalizeAndFillRaiseGrievance,
  onSendMessage,
}) => (
  <div className={variant === 'inline' ? 'space-y-4 py-2 text-sm' : 'flex-1 space-y-3 overflow-y-auto p-3 text-xs'}>
    {messages.length === 0 && variant !== 'inline' && (
      <p className="rounded-lg border border-[var(--ls-border)] bg-stone-50 p-3 text-[var(--ls-muted)]">
        Ask in English, Hindi, or Marathi about filing a grievance, checking status, departments, or
        navigating LokSuno.
      </p>
    )}
    {messages.map((m) => (
      <div
        key={m.id}
        className={`flex flex-col gap-1.5 ${m.role === 'citizen' ? 'items-end' : 'items-start'}`}
      >
        <div
          className={`max-w-[88%] whitespace-pre-wrap leading-relaxed ${
            m.role === 'citizen'
              ? variant === 'inline'
                ? 'rounded-2xl border border-[#D4E2E7] bg-[#EDF3F5] px-4 py-2.5 text-[#0F172A]'
                : 'rounded-lg bg-[#24586D] px-3 py-2 text-white'
              : variant === 'inline'
                ? 'rounded-xl bg-transparent px-1 py-1 text-[#1E293B]'
                : 'rounded-lg border border-[var(--ls-border)] bg-stone-50 px-3 py-2 text-[var(--ls-ink)]'
          }`}
        >
          {m.role === 'assistant' && variant === 'inline' ? (
            <div className="flex items-start gap-2.5">
              <span
                aria-hidden="true"
                className="mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-[#D4E2E7] bg-[#F2F7F9] text-xs font-semibold text-[#24586D]"
              >
                ✦
              </span>
              <span className="min-w-0 flex-1">{m.content}</span>
            </div>
          ) : (
            m.content
          )}
        </div>

        {m.attachments && m.attachments.length > 0 && (
          <div
            className={`flex flex-wrap gap-1 ${
              m.role === 'citizen' ? 'justify-end' : 'justify-start'
            }`}
          >
            {m.attachments.map((att, idx) => (
              <span
                key={`${att.filename}-${idx}`}
                className="inline-flex items-center gap-1 rounded border border-[#d6d3d1] bg-white px-2 py-0.5 text-[10px] font-medium text-[#1c1917]"
              >
                <span>{att.fileKind === 'pdf' ? 'PDF' : 'IMG'}</span>
                <span className="max-w-[140px] truncate">{att.filename}</span>
              </span>
            ))}
          </div>
        )}

        {m.attachmentWarning && (
          <div className="max-w-[88%] rounded border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900">
            {m.attachmentWarning}
          </div>
        )}

        {m.citations && m.citations.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {m.citations.map((c) => (
              <span
                key={c.document_id}
                className="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] text-[#166534]"
              >
                Source: {c.title}
              </span>
            ))}
          </div>
        )}

        {m.suggestedActions && m.suggestedActions.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {m.suggestedActions.map((act) => (
              <button
                key={act.topic_id}
                type="button"
                onClick={() => onNavigateSafe(act.route)}
                className="rounded border border-[#166534]/30 bg-white px-2 py-0.5 text-[11px] font-medium text-[#14532d] hover:bg-[#f0fdf4]"
              >
                {act.label}
              </button>
            ))}
          </div>
        )}

        {m.draftOfferLiveLocation && onShareLiveLocation && (
          <button
            type="button"
            onClick={() => void onShareLiveLocation()}
            className="rounded border border-[#15803d] bg-[#f0fdf4] px-2.5 py-1 text-[11px] font-semibold text-[#14532d] hover:bg-[#dcfce7]"
          >
            Use Live Location
          </button>
        )}

        {!m.draftPromptKind &&
          !m.draftActiveQa &&
          m.grievanceDraft?.ready_to_prefill &&
          variant === 'inline' ? (
          <div className="ml-8 w-full max-w-[440px] rounded-xl border border-[var(--ls-border)] bg-white p-4 shadow-xs">
            <p className="text-xs font-medium text-[var(--ls-muted)]">Grievance draft</p>
            <p className="mt-1 text-base font-semibold text-[var(--ls-ink)]">
              {m.grievanceDraft.title}
            </p>
            {(m.grievanceDraft.category_name || m.grievanceDraft.category_hint) && (
              <div className="mt-3 border-t border-[var(--ls-border)] pt-2.5">
                <p className="text-[11px] font-medium text-[var(--ls-muted)]">Category</p>
                <p className="text-xs font-medium text-[var(--ls-ink)]">
                  {m.grievanceDraft.category_name || m.grievanceDraft.category_hint}
                </p>
              </div>
            )}
            {(m.grievanceDraft.taluka_name || m.grievanceDraft.locality) && (
              <div className="mt-2.5 border-t border-[var(--ls-border)] pt-2.5">
                <p className="text-[11px] font-medium text-[var(--ls-muted)]">Incident location</p>
                <p className="text-xs font-medium text-[var(--ls-ink)]">
                  {[m.grievanceDraft.locality, m.grievanceDraft.taluka_name]
                    .filter(Boolean)
                    .join(', ')}
                </p>
              </div>
            )}
            <div className="mt-3.5">
              <button
                type="button"
                onClick={() => {
                  if (m.grievanceDraft && onOpenPrefilledDraft) {
                    void onOpenPrefilledDraft(m.grievanceDraft)
                    return
                  }
                  onTriggerDraftWorkflow(m.grievanceDraft)
                }}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[#24586D] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#1E4B5D]"
              >
                <span aria-hidden="true">→</span>
                <span>Review grievance</span>
              </button>
            </div>
          </div>
        ) : (
          !m.draftPromptKind &&
          !m.draftActiveQa &&
          (Boolean(m.grievanceDraft) ||
            m.canDraftGrievance ||
            m.intent === 'support.submission_guidance' ||
            (m.intent === 'support.general_help' &&
              m.suggestedActions?.some((a) => a.topic_id === 'submit_grievance'))) && (
            <button
              type="button"
              onClick={() => {
                if (m.grievanceDraft && onOpenPrefilledDraft && m.grievanceDraft.ready_to_prefill) {
                  void onOpenPrefilledDraft(m.grievanceDraft)
                  return
                }
                onTriggerDraftWorkflow(m.grievanceDraft)
              }}
              className="rounded border border-[#24586D] bg-[#EDF3F5] px-2.5 py-1 text-[11px] font-semibold text-[#1E4B5D] hover:bg-[#DFECEF]"
            >
              Draft the grievance for me
            </button>
          )
        )}

        {m.draftPromptKind === 'taluka' && draftFlow.step === 'asking_taluka' && (
          <div className="flex flex-wrap gap-1">
            {(draftFlow.jurisdictions.length > 0
              ? draftFlow.jurisdictions.map((j) => j.name)
              : FALLBACK_TALUKA_OPTIONS
            ).map((talukaOption) => (
              <button
                key={talukaOption}
                type="button"
                onClick={() => onSelectTaluka(talukaOption)}
                className="rounded border border-[#14213d]/30 bg-white px-2 py-0.5 text-[11px] font-medium text-[#14213d] hover:bg-[#fffbeb]"
              >
                {talukaOption}
              </button>
            ))}
          </div>
        )}

        {m.draftPromptKind === 'address' && draftFlow.step === 'asking_address' && (
          <button
            type="button"
            onClick={() => void onRetryLocationForAddress()}
            className="rounded border border-[#15803d] bg-[#f0fdf4] px-2.5 py-1 text-[11px] font-semibold text-[#14532d] hover:bg-[#dcfce7]"
          >
            Use Current Location
          </button>
        )}

        {m.draftPromptKind === 'photo_choice' && draftFlow.step === 'asking_photo_choice' && (
          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => void onPhotoChoice(true)}
              className="rounded border border-[#15803d] bg-[#15803d] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#166534]"
            >
              Yes, upload photo
            </button>
            <button
              type="button"
              onClick={() => void onPhotoChoice(false)}
              className="rounded border border-[#14213d]/30 bg-white px-2.5 py-1 text-[11px] font-medium text-[#14213d] hover:bg-stone-100"
            >
              No, fill form now
            </button>
          </div>
        )}

        {m.draftPromptKind === 'upload_photo' && draftFlow.step === 'uploading_photo' && (
          <div className="w-full max-w-[92%] space-y-2 rounded-lg border border-[#15803d]/35 bg-[#f0fdf4]/70 p-2.5">
            <input
              ref={draftFileInputRef}
              type="file"
              accept={EVIDENCE_INPUT_ACCEPT}
              multiple
              aria-label="Upload grievance evidence photo"
              onChange={onDraftPhotoSelected}
              className="hidden"
            />
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => draftFileInputRef.current?.click()}
                className="rounded border border-[#14213d] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#14213d] hover:bg-[#fffbeb]"
              >
                Choose Photo(s)
              </button>
              <button
                type="button"
                onClick={() => void onFinalizeAndFillRaiseGrievance(draftFlow)}
                className="rounded bg-[#15803d] px-3 py-1 text-[11px] font-semibold text-white hover:bg-[#166534]"
              >
                {draftFlow.stagedFiles.length > 0
                  ? `Fill Grievance Form (${draftFlow.stagedFiles.length})`
                  : 'Skip & Fill Grievance Form'}
              </button>
            </div>
            {draftFlow.photoError && <p className="text-[11px] text-red-700">{draftFlow.photoError}</p>}
            {draftFlow.stagedFiles.length > 0 && (
              <ul className="space-y-1">
                {draftFlow.stagedFiles.map((f, idx) => (
                  <li
                    key={`${f.name}-${idx}`}
                    className="flex items-center justify-between gap-2 rounded bg-white px-2 py-1 text-[11px]"
                  >
                    <span className="truncate">{f.name}</span>
                    <button
                      type="button"
                      onClick={() =>
                        setDraftFlow((prev) => ({
                          ...prev,
                          stagedFiles: prev.stagedFiles.filter((_, i) => i !== idx),
                        }))
                      }
                      className="text-red-700 hover:underline"
                    >
                      Remove
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {m.errorRetryText && (
          <button
            type="button"
            onClick={() => void onSendMessage(m.errorRetryText)}
            className="text-[11px] font-medium text-[#15803d] underline"
          >
            Retry
          </button>
        )}

        {m.providerLabel && (
          <span className="text-[10px] text-[var(--ls-muted)]">{m.providerLabel}</span>
        )}
      </div>
    ))}

    {loading && <p className="text-[11px] italic text-[var(--ls-muted)]">Processing your request...</p>}

    {audioUrl && (
      <audio
        ref={audioPlayerRef}
        controls
        src={audioUrl}
        onLoadedMetadata={onAudioLoadedMetadata}
        onTimeUpdate={onAudioTimeUpdate}
        onEnded={onAudioEnded}
        className="h-8 w-full"
      >
        <track kind="captions" />
      </audio>
    )}

    {voiceStatus !== 'idle' && (
      <p className="text-[11px] font-medium text-[#15803d]">
        {voiceStatus === 'initializing'
          ? 'Loading human-voice noise filter...'
          : voiceStatus === 'speaking'
            ? 'Human voice detected — listening...'
            : 'Hands-free Voice Agent active (listening for human voice)...'}
      </p>
    )}
  </div>
)
