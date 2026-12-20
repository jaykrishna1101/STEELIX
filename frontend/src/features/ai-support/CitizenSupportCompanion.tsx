import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  getCurrentAccessToken,
  getCurrentCitizenSession,
} from '../../services/authService'
import { fetchCategoryCatalog, fetchJurisdictionCatalog } from '../../services/loksunoApi'
import type { CategoryMasterItem, JurisdictionItem } from '../../types/citizen'
import {
  EVIDENCE_INPUT_ACCEPT,
  MAX_EVIDENCE_FILES_PER_GRIEVANCE,
  validateClientEvidenceFile,
} from '../evidence/evidence-utils'
import {
  cleanCitizenIssueStatement,
  extractAiDraftFromMessages,
  extractCitizenIssueText,
  generateStructuredDraftText,
  looksLikeCivicProblem,
  looksLikeDraftOfferReply,
  matchCategoryFromCatalog,
  matchJurisdictionFromText,
  sanitizeLocalityText,
  tryAutoDetectCurrentAddress,
} from './agentDraftEngine'
import {
  type AgentGpsPayload,
  loadCitizenDraftMemory,
  publishAgentPrefillDraft,
  requestCitizenPortalNewGrievance,
  saveCitizenDraftMemory,
} from './grievanceDraftBridge'
import { MiniBotLauncher } from './MiniBotLauncher'
import { SupportHandoffPanel } from './SupportHandoffPanel'
import { SupportMessageBubbleList } from './SupportMessageBubbleList'
import {
  type AgentDraftFlowState,
  type ChatEntry,
  INITIAL_DRAFT_FLOW,
  SESSION_STORAGE_KEY,
  type SpeechFallbackPlaybackState,
  type VoiceAudioPlaybackState,
} from './supportCompanionTypes'
import { clearActiveHighlight, executeDynamicGuideAction } from './dynamicGuideEngine'
import { resolveCurrentPageMetadata } from './pageContext'
import { captureSafePageObservation, observeLivePage } from './pageObserver'
import { navigateSpa } from './tourEngine'
import { createHandsFreeVoiceAgent, type HandsFreeVoiceHandle } from './voiceAgent'
import {
  cancelHandoffTicket,
  controlGuidanceSession,
  createSupportSession,
  observeGuidanceProgress,
  requestCallback,
  requestHumanHandoff,
  resumeSupportSession,
  sendSupportMessage,
  sendSupportMessageWithAttachments,
  sendVoiceTurn,
} from './supportApi'
import type {
  ClientSupportContext,
  DynamicGuideAction,
  GrievanceDraftProgressState,
  GuidanceSessionState,
  HandoffTicketResponse,
  PrefilledGrievanceDraft,
  SessionAttachmentSummary,
  SupportClientAction,
  SupportedLocale,
} from './supportTypes'

export interface CitizenSupportCompanionProps {
  authToken?: string | null
  userId?: string | null
  initialLocale?: SupportedLocale
  variant?: 'floating' | 'inline'
  initialVoiceMode?: boolean
  onStartTour?: (tourId: string, locale: SupportedLocale) => void
  onNavigateRoute?: (route: string) => void
  onOpenManualForm?: () => void
  belowComposerSlot?: React.ReactNode
  heroTitle?: string
  heroSubtitle?: React.ReactNode
  hideLauncherButton?: boolean
}

export const CitizenSupportCompanion: React.FC<CitizenSupportCompanionProps> = ({
  authToken = null,
  userId = null,
  initialLocale = 'en',
  variant = 'floating',
  onNavigateRoute,
  onOpenManualForm,
  belowComposerSlot,
  heroTitle = 'How can we help you?',
  heroSubtitle = 'Report a civic issue in your own words.',
  hideLauncherButton = false,
}) => {
  const [isOpen, setIsOpen] = useState(false)
  const [locale, setLocale] = useState<SupportedLocale>(initialLocale)
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [anonToken, setAnonToken] = useState<string | null>(null)
  const [messages, setMessages] = useState<ChatEntry[]>([])
  const [input, setInput] = useState('')
  const [pendingAttachments, setPendingAttachments] = useState<File[]>([])
  const [attachmentInputError, setAttachmentInputError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [recording, setRecording] = useState(false)
  useEffect(() => {
    recordingRef.current = recording
  }, [recording])
  const [audioUrl, setAudioUrl] = useState<string | null>(null)
  const [audioTurnId, setAudioTurnId] = useState(0)

  // A06 Human Support / Callback state
  const [showHandoff, setShowHandoff] = useState(false)
  const [consentChecked, setConsentChecked] = useState(false)
  const [callbackPhone, setCallbackPhone] = useState('')
  const [callbackWindow, setCallbackWindow] = useState<
    'MORNING_9_12' | 'AFTERNOON_12_16' | 'EVENING_16_19' | 'ANYTIME'
  >('ANYTIME')
  const [activeTicket, setActiveTicket] = useState<HandoffTicketResponse | null>(null)
  const [handoffError, setHandoffError] = useState<string | null>(null)
  const [guidanceState, setGuidanceState] = useState<GuidanceSessionState | null>(null)
  const [draftFlow, setDraftFlow] = useState<AgentDraftFlowState>(INITIAL_DRAFT_FLOW)
  const [resolvedSessionUserId, setResolvedSessionUserId] = useState<string | null>(null)
  const activeUserId = userId ?? resolvedSessionUserId
  const prevUserIdRef = useRef<string | null>(activeUserId)

  useEffect(() => {
    if (userId) return
    let cancelled = false
    void getCurrentCitizenSession()
      .then((session) => {
        if (!cancelled) {
          const nextUid = session?.userId ?? null
          if (
            prevUserIdRef.current &&
            nextUid &&
            prevUserIdRef.current !== nextUid
          ) {
            setMessages([])
            setSessionId(null)
            setPendingAttachments([])
            setDraftFlow(INITIAL_DRAFT_FLOW)
          }
          prevUserIdRef.current = nextUid
          setResolvedSessionUserId(nextUid)
        }
      })
      .catch(() => {
        if (!cancelled) setResolvedSessionUserId(null)
      })
    return () => {
      cancelled = true
    }
  }, [authToken, userId])

  const draftFileInputRef = useRef<HTMLInputElement | null>(null)
  const latestGpsRef = useRef<AgentGpsPayload | null>(null)
  const gpsRejectedRef = useRef<boolean | null>(null)
  const pinnedSpeechVoiceNameRef = useRef<string | null>(null)
  const micResumeTimerRef = useRef<number | null>(null)
  const recordingRef = useRef(false)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const voiceHandleRef = useRef<HandsFreeVoiceHandle | null>(null)
  const audioPlayerRef = useRef<HTMLAudioElement | null>(null)
  const audioPlaybackRef = useRef<VoiceAudioPlaybackState | null>(null)
  const speechPlaybackRef = useRef<SpeechFallbackPlaybackState | null>(null)
  const activeUtteranceTokenRef = useRef<{ cancelled: boolean } | null>(null)
  const prevAudioTurnIdRef = useRef(0)
  const prevPanelVisibleRef = useRef(false)
  const chatAttachmentInputRef = useRef<HTMLInputElement | null>(null)
  const sessionAttachableFilesRef = useRef<File[]>([])
  const [voiceStatus, setVoiceStatus] = useState<'idle' | 'initializing' | 'listening' | 'speaking'>(
    'idle',
  )
  const idCounterRef = useRef(0)
  const nextId = (prefix: string) => {
    idCounterRef.current += 1
    return `${prefix}-${idCounterRef.current}`
  }

  const [locationState, setLocationState] = useState(() => ({
    pathname: typeof window !== 'undefined' ? window.location.pathname : '/',
    search: typeof window !== 'undefined' ? window.location.search : '',
  }))
  useEffect(() => {
    if (typeof window === 'undefined') return
    const sync = () =>
      setLocationState({
        pathname: window.location.pathname,
        search: window.location.search,
      })
    window.addEventListener('popstate', sync)
    return () => window.removeEventListener('popstate', sync)
  }, [])
  const { pathname, search } = locationState
  const pageMeta = useMemo(
    () => resolveCurrentPageMetadata(pathname, search, locale),
    [pathname, search, locale],
  )

  const resolveActiveAuthToken = React.useCallback(async (): Promise<string | null> => {
    if (authToken) return authToken
    return getCurrentAccessToken().catch(() => null)
  }, [authToken])

  const pauseVoiceMic = React.useCallback(() => {
    if (typeof window !== 'undefined' && micResumeTimerRef.current !== null) {
      window.clearTimeout(micResumeTimerRef.current)
      micResumeTimerRef.current = null
    }
    if (voiceHandleRef.current) {
      void voiceHandleRef.current.pause()
    }
  }, [])

  const scheduleResumeVoiceMic = React.useCallback(() => {
    if (typeof window === 'undefined') return
    if (micResumeTimerRef.current !== null) {
      window.clearTimeout(micResumeTimerRef.current)
    }
    micResumeTimerRef.current = window.setTimeout(() => {
      micResumeTimerRef.current = null
      if (voiceHandleRef.current && recordingRef.current) {
        void voiceHandleRef.current.resume()
      }
    }, 220)
  }, [])

  // Restore session on mount so minimize/reopen & page navigation preserve conversation
  useEffect(() => {
    let cancelled = false
    const raw =
      typeof window !== 'undefined' ? window.sessionStorage.getItem(SESSION_STORAGE_KEY) : null
    if (!raw) return
    try {
      const saved = JSON.parse(raw) as { sessionId: string; anonToken?: string | null }
      if (!saved.sessionId) return
      void (async () => {
        const jwt = await resolveActiveAuthToken()
        // If user signed in after an earlier anonymous session, don't restore the stale anonymous session
        if (saved.anonToken && jwt) {
          window.sessionStorage.removeItem(SESSION_STORAGE_KEY)
          return
        }
        try {
          const res = await resumeSupportSession(saved.sessionId, jwt, saved.anonToken)
          if (cancelled) return
          setSessionId(res.session_id)
          setAnonToken(saved.anonToken ?? null)
          setLocale(res.preferred_language)
          const savedGuidance = res.conversation_state?.guidance_state
          if (
            savedGuidance &&
            ['GUIDING', 'WAITING_FOR_USER', 'REPLANNING', 'PAUSED'].includes(savedGuidance.status)
          ) {
            setGuidanceState(savedGuidance)
          }
          setMessages(
            res.messages.map((m) => ({
              id: m.message_id,
              role: m.role === 'citizen' ? 'citizen' : 'assistant',
              content: m.content,
              citations: m.citations,
              attachments: m.attachments?.map((att) => ({
                filename: att.filename,
                fileKind: att.file_kind,
                status: att.analysis_status,
                errorReason: att.error_reason,
              })),
            })),
          )
        } catch {
          window.sessionStorage.removeItem(SESSION_STORAGE_KEY)
        }
      })()
    } catch {
      // Ignore malformed local storage
    }
    return () => {
      cancelled = true
    }
  }, [resolveActiveAuthToken])

  useEffect(() => {
    if (typeof window === 'undefined') return
    const handleOpenEvent = (event: Event) => {
      const detail = (event as CustomEvent<{ prompt?: string }>).detail
      setIsOpen(true)
      if (detail?.prompt) {
        setInput(detail.prompt)
      }
    }
    window.addEventListener('loksuno:open-sahayak', handleOpenEvent)
    return () => window.removeEventListener('loksuno:open-sahayak', handleOpenEvent)
  }, [])

  const ensureSession = async (
    forceNew = false,
  ): Promise<{ sid: string; tok: string | null; jwt: string | null }> => {
    const jwt = await resolveActiveAuthToken()
    // Upgrade anonymous support session to an authenticated session once signed in
    if (sessionId && !forceNew && !(anonToken && jwt)) {
      return { sid: sessionId, tok: anonToken, jwt }
    }
    const created = await createSupportSession(locale, jwt)
    const tok = created.anonymous_session_token ?? null
    setSessionId(created.session_id)
    setAnonToken(tok)
    if (typeof window !== 'undefined') {
      window.sessionStorage.setItem(
        SESSION_STORAGE_KEY,
        JSON.stringify({ sessionId: created.session_id, anonToken: tok }),
      )
    }
    return { sid: created.session_id, tok, jwt }
  }

  const handleGuidanceControl = React.useCallback(
    async (action: 'pause' | 'resume' | 'cancel' | 'clear') => {
      if (action === 'clear' || action === 'cancel') {
        clearActiveHighlight()
      }
      if (!sessionId) {
        setGuidanceState(null)
        return
      }
      try {
        const jwt = await resolveActiveAuthToken()
        const next = await controlGuidanceSession(sessionId, action, jwt, anonToken)
        setGuidanceState(next)
      } catch {
        setGuidanceState(null)
      }
    },
    [sessionId, resolveActiveAuthToken, anonToken],
  )

  const activeHighlightedTargetRef = useRef<string | null>(null)
  const pendingClickSyncRef = useRef(false)
  const runGuideActionRef = useRef<
    (
      action: NonNullable<Awaited<ReturnType<typeof sendSupportMessage>>['dynamic_guide_action']>,
      activeSid: string | null,
      activeTok: string | null,
    ) => void
  >(() => {})

  const cancelSpeechWithState = React.useCallback((markCompleted: boolean) => {
    if (activeUtteranceTokenRef.current) {
      activeUtteranceTokenRef.current.cancelled = true
      activeUtteranceTokenRef.current = null
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel()
      } catch {
        // Ignore TTS cancel errors
      }
    }
    if (markCompleted && speechPlaybackRef.current) {
      speechPlaybackRef.current.completed = true
      speechPlaybackRef.current.hasUnspoken = false
    }
  }, [])

  const speakTextWithProgress = React.useCallback(
    (fullText: string, lang: string, startOffset = 0, existingKey?: string) => {
      if (typeof window === 'undefined' || !('speechSynthesis' in window)) return
      const cleanFull = fullText.trim()
      if (!cleanFull) return
      const safeOffset = Math.max(0, Math.min(startOffset, cleanFull.length))
      const slice = cleanFull.slice(safeOffset).trimStart()
      const trimDelta = cleanFull.slice(safeOffset).length - slice.length
      const effectiveOffset = safeOffset + trimDelta
      if (!slice) {
        if (speechPlaybackRef.current && speechPlaybackRef.current.messageKey === existingKey) {
          speechPlaybackRef.current.completed = true
          speechPlaybackRef.current.hasUnspoken = false
          speechPlaybackRef.current.spokenCharOffset = cleanFull.length
        }
        return
      }
      cancelSpeechWithState(false)
      const messageKey = existingKey ?? `tts-${Date.now()}-${Math.random()}`
      speechPlaybackRef.current = {
        messageKey,
        fullText: cleanFull,
        spokenCharOffset: effectiveOffset,
        lang,
        hasUnspoken: true,
        completed: false,
      }
      const token = { cancelled: false }
      activeUtteranceTokenRef.current = token
      try {
        pauseVoiceMic()
        const utter = new SpeechSynthesisUtterance(slice)
        utter.lang = lang
        if (typeof window.speechSynthesis.getVoices === 'function') {
          const voices = window.speechSynthesis.getVoices()
          if (voices.length > 0) {
            const langPrefix = lang.split('-')[0].toLowerCase()
            const pinned = pinnedSpeechVoiceNameRef.current
              ? voices.find((v) => v.name === pinnedSpeechVoiceNameRef.current)
              : undefined
            const localeMatches = voices.filter((v) =>
              v.lang.toLowerCase().startsWith(langPrefix),
            )
            const pool = localeMatches.length > 0 ? localeMatches : voices
            const consistentPersona =
              pinned && pinned.lang.toLowerCase().startsWith(langPrefix)
                ? pinned
                : pool.find((v) =>
                    /heera|swara|neerja|zira|aria|jenny|samantha|female|woman/i.test(v.name),
                  ) ?? pool[0]
            if (consistentPersona) {
              utter.voice = consistentPersona
              pinnedSpeechVoiceNameRef.current = consistentPersona.name
            }
          }
        }
        utter.onboundary = (ev) => {
          if (token.cancelled) return
          const cur = speechPlaybackRef.current
          if (cur && cur.messageKey === messageKey && typeof ev.charIndex === 'number') {
            cur.spokenCharOffset = Math.min(
              cleanFull.length,
              Math.max(cur.spokenCharOffset, effectiveOffset + ev.charIndex),
            )
          }
        }
        utter.onend = () => {
          if (token.cancelled) return
          if (activeUtteranceTokenRef.current === token) {
            activeUtteranceTokenRef.current = null
          }
          const cur = speechPlaybackRef.current
          if (cur && cur.messageKey === messageKey) {
            cur.spokenCharOffset = cleanFull.length
            cur.completed = true
            cur.hasUnspoken = false
          }
          scheduleResumeVoiceMic()
        }
        utter.onerror = () => {
          if (token.cancelled) return
          if (activeUtteranceTokenRef.current === token) {
            activeUtteranceTokenRef.current = null
          }
          const cur = speechPlaybackRef.current
          if (cur && cur.messageKey === messageKey) {
            cur.completed = true
            cur.hasUnspoken = false
          }
          scheduleResumeVoiceMic()
        }
        window.speechSynthesis.speak(utter)
      } catch {
        speechPlaybackRef.current = null
        scheduleResumeVoiceMic()
      }
    },
    [cancelSpeechWithState, pauseVoiceMic, scheduleResumeVoiceMic],
  )

  const snapshotVoicePlaybackBeforeHide = React.useCallback(() => {
    const el = audioPlayerRef.current
    const st = audioPlaybackRef.current
    if (el && st) {
      const cur = Number.isFinite(el.currentTime) ? el.currentTime : st.currentTime
      const dur = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : st.duration
      st.currentTime = cur
      st.duration = dur
      if (el.ended || (dur > 0 && cur >= dur - 0.05)) {
        st.completed = true
        st.hasUnspoken = false
      } else {
        st.completed = false
        st.hasUnspoken = true
      }
      try {
        el.pause()
      } catch {
        // Ignore pause errors in non-media environments
      }
    }
    if (speechPlaybackRef.current && speechPlaybackRef.current.hasUnspoken && !speechPlaybackRef.current.completed) {
      cancelSpeechWithState(false)
    }
  }, [cancelSpeechWithState])

  const speakStepHint = React.useCallback(
    (text: string) => {
      if (!recording) return
      const lang = locale === 'hi' ? 'hi-IN' : locale === 'mr' ? 'mr-IN' : 'en-IN'
      speakTextWithProgress(text, lang, 0)
    },
    [recording, locale, speakTextWithProgress],
  )

  const runGuideAction = React.useCallback(
    (
      action: NonNullable<Awaited<ReturnType<typeof sendSupportMessage>>['dynamic_guide_action']>,
      activeSid: string | null,
      activeTok: string | null,
    ) => {
      if (
        action.action === 'clear_highlight' ||
        action.action === 'stop' ||
        action.action === 'complete'
      ) {
        activeHighlightedTargetRef.current = null
      } else if (action.target_id) {
        activeHighlightedTargetRef.current = action.target_id
      }
      void executeDynamicGuideAction(action, {
        onClear: () => {
          activeHighlightedTargetRef.current = null
          setGuidanceState(null)
        },
        onExitGuideMode: () => {
          activeHighlightedTargetRef.current = null
          void handleGuidanceControl('cancel')
        },
        onTargetClick: (targetId) => {
          if (!activeSid) return
          pendingClickSyncRef.current = true
          activeHighlightedTargetRef.current = null
          setGuidanceState((prev) =>
            prev ? { ...prev, status: 'GUIDING', highlighted_target: null } : prev,
          )
          window.setTimeout(() => {
            const obs = captureSafePageObservation()
            void resolveActiveAuthToken()
              .then((jwt) =>
                observeGuidanceProgress(
                  activeSid,
                  obs,
                  jwt,
                  activeTok,
                  `clicked:${targetId}`,
                ),
              )
              .then((res) => {
                setGuidanceState(res.guidance_state)
                if (res.dynamic_guide_action) {
                  if (res.dynamic_guide_action.action === 'complete') {
                    const doneMsg = res.dynamic_guide_action.explanation || 'Guided steps completed.'
                    setMessages((prev) => [
                      ...prev,
                      {
                        id: nextId('gdone'),
                        role: 'assistant',
                        content: doneMsg,
                      },
                    ])
                    speakStepHint(doneMsg)
                  } else if (res.dynamic_guide_action.action !== 'stop') {
                    const msgText = `Good! Next: ${res.dynamic_guide_action.explanation}`
                    setMessages((prev) => [
                      ...prev,
                      {
                        id: nextId('gstep'),
                        role: 'assistant',
                        content: msgText,
                      },
                    ])
                    speakStepHint(msgText)
                  }
                  runGuideActionRef.current(res.dynamic_guide_action, activeSid, activeTok)
                }
              })
              .catch(() => {
                // Keep state ready for observer sync on next DOM frame
              })
              .finally(() => {
                pendingClickSyncRef.current = false
              })
          }, 450)
        },
      })
    },
    [handleGuidanceControl, resolveActiveAuthToken, speakStepHint],
  )

  const submitSpotlightTimerRef = useRef<number | null>(null)

  useEffect(() => {
    runGuideActionRef.current = runGuideAction
  }, [runGuideAction])

  useEffect(() => {
    return () => {
      if (typeof window !== 'undefined' && submitSpotlightTimerRef.current !== null) {
        window.clearTimeout(submitSpotlightTimerRef.current)
        submitSpotlightTimerRef.current = null
      }
    }
  }, [])

  const finalizeAndFillRaiseGrievance = async (flow: AgentDraftFlowState) => {
    clearActiveHighlight()
    setGuidanceState(null)

    const validFiles: File[] = []
    const rejectedFiles: { name: string; reason: string }[] = []
    const seenKeys = new Set<string>()
    for (const file of flow.stagedFiles) {
      const key = `${file.name}:${file.size}:${file.lastModified}`
      if (seenKeys.has(key)) continue
      seenKeys.add(key)
      if (validFiles.length >= MAX_EVIDENCE_FILES_PER_GRIEVANCE) {
        rejectedFiles.push({
          name: file.name,
          reason: `Exceeds the ${MAX_EVIDENCE_FILES_PER_GRIEVANCE}-file evidence limit`,
        })
        continue
      }
      const err = validateClientEvidenceFile(file)
      if (err) {
        rejectedFiles.push({ name: file.name, reason: err })
        continue
      }
      validFiles.push(file)
    }

    saveCitizenDraftMemory(
      {
        ...(flow.jurisdictionId ? { jurisdictionId: flow.jurisdictionId } : {}),
        ...(flow.talukaName ? { talukaName: flow.talukaName } : {}),
        ...(flow.locality ? { locality: flow.locality } : {}),
        ...(flow.gpsLocation?.displayAddress
          ? { lastAddress: flow.gpsLocation.displayAddress }
          : {}),
      },
      activeUserId,
    )

    const publishRes = await publishAgentPrefillDraft(
      {
        createdAt: new Date().toISOString(),
        source: 'sahayak_agent',
        ...(activeUserId ? { userId: activeUserId } : {}),
        title: flow.title,
        description: flow.description,
        categoryName: flow.categoryName,
        categoryId: flow.categoryId,
        categoryHint: flow.categoryHint,
        departmentHint: flow.departmentHint,
        jurisdictionId: flow.jurisdictionId,
        talukaName: flow.talukaName,
        locality: flow.locality,
        ...(flow.incidentDate ? { incidentDate: flow.incidentDate } : {}),
        ...(flow.incidentDuration ? { incidentDuration: flow.incidentDuration } : {}),
        ...(flow.referenceNumber ? { referenceNumber: flow.referenceNumber } : {}),
        ...(flow.desiredOutcome ? { desiredOutcome: flow.desiredOutcome } : {}),
        confirmedRouting: true,
        autoSubmit: false,
        gpsLocation: flow.gpsLocation,
      },
      validFiles,
      activeUserId,
    )
    const allFailed = [...rejectedFiles, ...publishRes.failedFiles]

    const liveObs = captureSafePageObservation()
    const liveSearch = typeof window !== 'undefined' ? window.location.search : search
    const onNewGrievancePage =
      new URLSearchParams(liveSearch).get('view') === 'new_grievance' ||
      liveObs?.workflow_stage === 'grievance_submission_form'

    const photoNote =
      validFiles.length > 0
        ? ` and automatically attached ${validFiles.length} file(s) (${validFiles.map((f) => f.name).join(', ')}) to Evidence Attachments`
        : ''
    const cleanLocality = sanitizeLocalityText(flow.locality)
    const locationPart = cleanLocality
      ? `address (${cleanLocality})`
      : 'Locality / Area left blank (please fill your street/area manually)'
    const section3Parts: string[] = []
    if (flow.incidentDate) section3Parts.push(`incident date (${flow.incidentDate})`)
    if (flow.incidentDuration) section3Parts.push(`duration (${flow.incidentDuration})`)
    if (flow.referenceNumber) section3Parts.push(`reference (${flow.referenceNumber})`)
    if (flow.desiredOutcome) section3Parts.push('requested resolution')
    const section3Summary =
      section3Parts.length > 0 ? `, ${section3Parts.join(', ')}` : ''
    const failureNote =
      allFailed.length > 0
        ? ` Note: Could not auto-attach ${allFailed.map((f) => `${f.name} (${f.reason})`).join('; ')}. Please upload those file(s) manually in the Evidence Attachments section.`
        : ''
    setMessages((prev) => [
      ...prev,
      {
        id: nextId('draft-done'),
        role: 'assistant',
        content: onNewGrievancePage
          ? `I have pre-filled the Raise Grievance form right here with your title, category, description, Taluka (${flow.talukaName || 'matched'}), ${locationPart}${section3Summary}${photoNote}.${failureNote} Please review and click Submit Grievance.`
          : `I have pre-filled the Raise Grievance form with your title, category, description, Taluka (${flow.talukaName || 'matched'}), ${locationPart}${section3Summary}${photoNote}.${failureNote} Please review and click Submit Grievance.`,
        attachmentWarning:
          allFailed.length > 0
            ? `Manual upload needed for: ${allFailed.map((f) => f.name).join(', ')}`
            : undefined,
      },
    ])
    latestGpsRef.current = null
    gpsRejectedRef.current = null
    sessionAttachableFilesRef.current = []
    setDraftFlow(INITIAL_DRAFT_FLOW)
    if (!onNewGrievancePage) {
      requestCitizenPortalNewGrievance(onNavigateRoute)
      if (typeof window !== 'undefined') {
        if (submitSpotlightTimerRef.current !== null) {
          window.clearTimeout(submitSpotlightTimerRef.current)
        }
        submitSpotlightTimerRef.current = window.setTimeout(() => {
          submitSpotlightTimerRef.current = null
          runGuideActionRef.current(
            {
              action: 'highlight_element',
              target_id: 'citizen.grievance.submit',
              explanation:
                'All grievance details are pre-filled. Please review them and click Submit Grievance.',
              expected_outcome: 'Your grievance is submitted.',
              language: locale,
              candidate_targets: [],
            },
            sessionId,
            anonToken,
          )
        }, 150)
      }
    }
  }

  const buildClientSupportContext = (): ClientSupportContext => {
    const memory = loadCitizenDraftMemory(activeUserId)
    const activeGps = latestGpsRef.current ?? draftFlow.gpsLocation
    return {
      saved_jurisdiction_id: memory?.jurisdictionId ?? null,
      saved_taluka_name: memory?.talukaName ?? null,
      saved_locality: sanitizeLocalityText(memory?.locality) || null,
      gps_available: activeGps ? true : gpsRejectedRef.current ? false : null,
      gps_latitude: activeGps?.latitude ?? null,
      gps_longitude: activeGps?.longitude ?? null,
      gps_address: activeGps?.displayAddress ?? null,
      has_staged_evidence:
        draftFlow.stagedFiles.length > 0 || sessionAttachableFilesRef.current.length > 0,
    }
  }

  const mergeUniqueFiles = (primary: File[], extra: File[]): File[] => {
    const combined: File[] = []
    const seen = new Set<string>()
    for (const file of [...primary, ...extra]) {
      const key = `${file.name}:${file.size}:${file.lastModified}`
      if (seen.has(key)) continue
      seen.add(key)
      combined.push(file)
    }
    return combined.slice(0, MAX_EVIDENCE_FILES_PER_GRIEVANCE)
  }

  const buildFlowFromBackendDraft = async (
    draft: PrefilledGrievanceDraft,
    gpsOverride?: AgentGpsPayload | null,
    attachSessionFiles = true,
  ): Promise<AgentDraftFlowState> => {
    const token = await resolveActiveAuthToken()
    const hasToken = Boolean(token)
    let categories = draftFlow.categories
    let jurisdictions = draftFlow.jurisdictions
    if (hasToken && (categories.length === 0 || jurisdictions.length === 0)) {
      const [loadedCats, loadedJurs] = await Promise.all([
        categories.length > 0 ? Promise.resolve(categories) : fetchCategoryCatalog().catch(() => [] as CategoryMasterItem[]),
        jurisdictions.length > 0 ? Promise.resolve(jurisdictions) : fetchJurisdictionCatalog().catch(() => [] as JurisdictionItem[]),
      ])
      categories = loadedCats
      jurisdictions = loadedJurs
    }

    const matchedCategory =
      (draft.category_id ? categories.find((c) => c.category_id === draft.category_id) : null) ??
      matchCategoryFromCatalog(`${draft.title} ${draft.description}`, categories, {
        categoryHint: draft.category_name || draft.category_hint || draft.subcategory,
        departmentHint: draft.department_name,
      })

    const session = activeUserId ? null : await getCurrentCitizenSession().catch(() => null)
    const effectiveUserId = activeUserId ?? session?.userId ?? null
    const activeGps = gpsOverride ?? latestGpsRef.current ?? draftFlow.gpsLocation
    const memory = loadCitizenDraftMemory(effectiveUserId)
    const resolvedLocality =
      sanitizeLocalityText(draft.locality) ||
      sanitizeLocalityText(activeGps?.displayAddress) ||
      sanitizeLocalityText(draftFlow.locality) ||
      sanitizeLocalityText(memory?.locality) ||
      ''

    const matchedJurisdiction =
      (draft.jurisdiction_id ? jurisdictions.find((j) => j.id === draft.jurisdiction_id) : null) ??
      matchJurisdictionFromText(
        `${draft.taluka_name ?? ''} ${resolvedLocality} ${activeGps?.displayAddress ?? ''}`,
        jurisdictions,
      ) ??
      (memory?.jurisdictionId
        ? jurisdictions.find((j) => j.id === memory.jurisdictionId) ?? null
        : null)

    const mergedFiles = attachSessionFiles
      ? mergeUniqueFiles(draftFlow.stagedFiles, sessionAttachableFilesRef.current)
      : draftFlow.stagedFiles

    return {
      step: 'idle',
      title: draft.title,
      description: draft.description,
      categoryName: matchedCategory?.category_name ?? draft.category_name ?? draft.category_hint ?? '',
      categoryId: matchedCategory?.category_id ?? draft.category_id ?? '',
      categoryHint: draft.subcategory || draft.category_hint || matchedCategory?.subcategory,
      departmentHint: draft.department_name || matchedCategory?.responsible_department_name,
      jurisdictionId: matchedJurisdiction?.id ?? draft.jurisdiction_id ?? memory?.jurisdictionId ?? '',
      talukaName: matchedJurisdiction?.name ?? draft.taluka_name ?? memory?.talukaName ?? '',
      locality: resolvedLocality,
      ...(draft.incident_date ? { incidentDate: draft.incident_date } : {}),
      ...(draft.incident_duration
        ? { incidentDuration: draft.incident_duration as AgentDraftFlowState['incidentDuration'] }
        : {}),
      ...(draft.reference_number ? { referenceNumber: draft.reference_number } : {}),
      ...(draft.desired_outcome ? { desiredOutcome: draft.desired_outcome } : {}),
      gpsLocation: activeGps ?? null,
      stagedFiles: mergedFiles,
      photoError: null,
      categories,
      jurisdictions,
    }
  }

  const handleOpenPrefilledDraft = async (draft: PrefilledGrievanceDraft) => {
    const flow = await buildFlowFromBackendDraft(draft)
    await finalizeAndFillRaiseGrievance(flow)
  }

  const handleShareLiveLocation = async () => {
    if (loading) return
    setLoading(true)
    let followUpPrompt: string | null = null
    try {
      const token = await resolveActiveAuthToken()
      const detected = await tryAutoDetectCurrentAddress(locale, Boolean(token))
      if (detected.locationOn && (detected.addressText || detected.gpsLocation)) {
        gpsRejectedRef.current = false
        const autoLocality =
          detected.addressText ||
          `${detected.gpsLocation!.latitude.toFixed(5)}, ${detected.gpsLocation!.longitude.toFixed(5)}`
        saveCitizenDraftMemory({ locality: autoLocality }, activeUserId)
        latestGpsRef.current = detected.gpsLocation ?? latestGpsRef.current
        setDraftFlow((prev) => ({
          ...prev,
          locality: autoLocality,
          gpsLocation: detected.gpsLocation ?? prev.gpsLocation,
        }))
        followUpPrompt = `Use my live GPS location: ${detected.fullDisplayAddress || autoLocality}`
      } else {
        gpsRejectedRef.current = true
        latestGpsRef.current = null
        setMessages((prev) => [
          ...prev,
          {
            id: nextId('gps-off'),
            role: 'assistant',
            content:
              detected.permissionState === 'denied'
                ? 'You denied location access, so I could not fill your location automatically. Please allow browser location access or enter your Taluka and Locality manually (I will leave Locality blank for you).'
                : 'Live device location is unavailable. Please type your Taluka and street/landmark, or fill the Locality / Area field manually on the form.',
          },
        ])
      }
    } finally {
      setLoading(false)
    }
    if (followUpPrompt) {
      await handleSend(followUpPrompt)
    }
  }

  const handleAgentResponseArbitration = async (
    outcome: {
      intent: string
      replyText: string
      dynamicGuideAction?: DynamicGuideAction | null
      guidanceState?: GuidanceSessionState | null
      grievanceDraft?: PrefilledGrievanceDraft | null
      draftState?: GrievanceDraftProgressState | null
      clientAction?: SupportClientAction
      attachUploadedFilesToForm?: boolean
    },
    activeSid: string,
    activeTok: string | null,
    suppressUiSideEffects = false,
  ): Promise<{ draftPromptKind?: ChatEntry['draftPromptKind'] }> => {
    const isDraftMode = Boolean(
      outcome.draftState?.active ||
        outcome.grievanceDraft?.ready_to_prefill ||
        (outcome.clientAction && outcome.clientAction !== 'none'),
    )

    if (isDraftMode) {
      clearActiveHighlight()
      setGuidanceState(null)
    } else {
      if (outcome.guidanceState) {
        setGuidanceState(outcome.guidanceState)
      }
      if (outcome.dynamicGuideAction) {
        runGuideAction(outcome.dynamicGuideAction, activeSid, activeTok)
      }
    }

    if (suppressUiSideEffects) {
      return {}
    }

    if (outcome.clientAction === 'request_live_location') {
      const token = await resolveActiveAuthToken()
      const detected = await tryAutoDetectCurrentAddress(locale, Boolean(token))
      if (detected.locationOn && (detected.addressText || detected.gpsLocation)) {
        gpsRejectedRef.current = false
        const autoLocality =
          detected.addressText ||
          `${detected.gpsLocation!.latitude.toFixed(5)}, ${detected.gpsLocation!.longitude.toFixed(5)}`
        saveCitizenDraftMemory({ locality: autoLocality }, activeUserId)
        latestGpsRef.current = detected.gpsLocation ?? latestGpsRef.current
        setDraftFlow((prev) => ({
          ...prev,
          locality: autoLocality,
          gpsLocation: detected.gpsLocation ?? prev.gpsLocation,
        }))
        const liveObs = captureSafePageObservation()
        const ctxUpdate: ClientSupportContext = {
          ...buildClientSupportContext(),
          saved_locality: autoLocality,
          gps_available: true,
          gps_latitude: detected.gpsLocation?.latitude ?? null,
          gps_longitude: detected.gpsLocation?.longitude ?? null,
          gps_address: detected.fullDisplayAddress ?? autoLocality,
        }
        try {
          const nextResp = await sendSupportMessage(
            activeSid,
            `Detected live GPS location: ${detected.fullDisplayAddress || autoLocality}`,
            locale,
            pageMeta.context,
            token,
            activeTok,
            liveObs,
            ctxUpdate,
          )
          setMessages((prev) => [
            ...prev,
            {
              id: nextResp.message_id,
              role: 'assistant',
              content: nextResp.reply,
              intent: nextResp.intent,
              citations: nextResp.citations,
              suggestedActions: nextResp.suggested_actions,
              grievanceDraft: nextResp.grievance_draft,
              draftActiveQa: Boolean(
                nextResp.draft_state?.active && nextResp.draft_state.stage === 'gathering_info',
              ),
              providerLabel: nextResp.provider_used
                ? `${nextResp.provider_used}${nextResp.fallback_used ? ' (local fallback)' : ''}`
                : undefined,
            },
          ])
          if (nextResp.grievance_draft?.ready_to_prefill) {
            return handleAgentResponseArbitration(
              {
                intent: nextResp.intent,
                replyText: nextResp.reply,
                grievanceDraft: nextResp.grievance_draft,
                draftState: nextResp.draft_state,
                clientAction: nextResp.client_action,
              },
              activeSid,
              activeTok,
              true,
            ).then(async () => {
              const readyFlow = await buildFlowFromBackendDraft(
                nextResp.grievance_draft!,
                detected.gpsLocation,
                nextResp.attach_uploaded_files_to_form ?? true,
              )
              if (
                nextResp.client_action === 'prompt_evidence_upload' &&
                readyFlow.stagedFiles.length === 0
              ) {
                setDraftFlow({ ...readyFlow, step: 'asking_photo_choice' })
                return { draftPromptKind: 'photo_choice' }
              }
              await finalizeAndFillRaiseGrievance(readyFlow)
              return {}
            })
          }
        } catch {
          // Keep user message state cleanly usable if follow-up failed
        }
      } else {
        gpsRejectedRef.current = true
        latestGpsRef.current = null
        const liveObs = captureSafePageObservation()
        const deniedCtx: ClientSupportContext = {
          ...buildClientSupportContext(),
          gps_available: false,
          gps_latitude: null,
          gps_longitude: null,
          gps_address: null,
        }
        try {
          const deniedResp = await sendSupportMessage(
            activeSid,
            detected.permissionState === 'denied'
              ? 'User rejected browser location permission.'
              : 'Device location is unavailable.',
            locale,
            pageMeta.context,
            token,
            activeTok,
            liveObs,
            deniedCtx,
          )
          const reminderText = /manual|blank|allow|access/i.test(deniedResp.reply)
            ? deniedResp.reply
            : `${deniedResp.reply} You need to grant location access for auto-location, so I kept Locality / Area blank for you to fill manually.`
          setMessages((prev) => [
            ...prev,
            {
              id: deniedResp.message_id,
              role: 'assistant',
              content: reminderText,
              intent: deniedResp.intent,
              grievanceDraft: deniedResp.grievance_draft,
            },
          ])
          if (deniedResp.grievance_draft?.ready_to_prefill && deniedResp.client_action === 'prefill_grievance_form') {
            const readyFlow = await buildFlowFromBackendDraft(deniedResp.grievance_draft, null)
            await finalizeAndFillRaiseGrievance(readyFlow)
          }
        } catch {
          setMessages((prev) => [
            ...prev,
            {
              id: nextId('gps-deny'),
              role: 'assistant',
              content:
                'You need to give browser location permission to auto-fill your location. Since location access was declined, I have left Locality / Area blank so you can fill it manually.',
            },
          ])
        }
      }
      return {}
    }

    if (outcome.grievanceDraft?.ready_to_prefill) {
      const readyFlow = await buildFlowFromBackendDraft(
        outcome.grievanceDraft,
        undefined,
        outcome.attachUploadedFilesToForm ?? true,
      )
      if (
        outcome.clientAction === 'prompt_evidence_upload' &&
        readyFlow.stagedFiles.length === 0
      ) {
        setDraftFlow({ ...readyFlow, step: 'asking_photo_choice' })
        return { draftPromptKind: 'photo_choice' }
      }
      if (outcome.clientAction === 'prefill_grievance_form') {
        await finalizeAndFillRaiseGrievance(readyFlow)
      }
    }

    return {}
  }

  const advanceDraftWizard = (nextFlow: AgentDraftFlowState) => {
    if (!nextFlow.jurisdictionId && !nextFlow.talukaName) {
      const updated = { ...nextFlow, step: 'asking_taluka' as const }
      setDraftFlow(updated)
      setMessages((prev) => [
        ...prev,
        {
          id: nextId('ask-taluka'),
          role: 'assistant',
          content: `${nextFlow.locality ? `Address detected: ${nextFlow.locality}. ` : ''}Which Taluka / Jurisdiction does this issue belong to? (I will save this for your future grievances.)`,
          draftPromptKind: 'taluka',
        },
      ])
      return
    }

    if (!nextFlow.locality.trim()) {
      const updated = { ...nextFlow, step: 'asking_address' as const }
      setDraftFlow(updated)
      setMessages((prev) => [
        ...prev,
        {
          id: nextId('ask-addr'),
          role: 'assistant',
          content:
            'Your current location is off or unavailable, and I do not have a saved address yet. Please share your street, ward, or landmark address (I will store it for future needs).',
          draftPromptKind: 'address',
        },
      ])
      return
    }

    saveCitizenDraftMemory(
      {
        ...(nextFlow.jurisdictionId ? { jurisdictionId: nextFlow.jurisdictionId } : {}),
        ...(nextFlow.talukaName ? { talukaName: nextFlow.talukaName } : {}),
        ...(nextFlow.locality ? { locality: nextFlow.locality } : {}),
      },
      activeUserId,
    )

    const updated = { ...nextFlow, step: 'asking_photo_choice' as const }
    setDraftFlow(updated)
    setMessages((prev) => [
      ...prev,
      {
        id: nextId('ask-photo'),
        role: 'assistant',
        content:
          `I have prepared all details:\n` +
          `• Title: ${updated.title}\n` +
          `• Category: ${updated.categoryName || updated.categoryHint || 'Matched category'}\n` +
          `• Taluka: ${updated.talukaName}\n` +
          `• Address: ${updated.locality}\n\n` +
          `Do you want to upload a photo?`,
        draftPromptKind: 'photo_choice',
      },
    ])
  }

  const runAutoDraftWithIssue = async (
    issueOverride?: string,
    messagesSnapshot?: ChatEntry[],
    seedDraft?: PrefilledGrievanceDraft | null,
  ) => {
    const activeMessages = messagesSnapshot ?? messages
    // Only reuse a draft from messages if no newer citizen issue appeared after it
    let latestDraftFromCurrentTurn: PrefilledGrievanceDraft | null = null
    for (let i = activeMessages.length - 1; i >= 0; i -= 1) {
      const m = activeMessages[i]
      if (m.role === 'assistant' && m.grievanceDraft) {
        latestDraftFromCurrentTurn = m.grievanceDraft
        break
      }
      if (m.role === 'citizen') {
        const cleaned = cleanCitizenIssueStatement(m.content)
        if (
          cleaned.length >= 6 &&
          !/^(hi|hello|hey|namaste|ok|okay|thanks|draft the grievance for me)[!.\s]*$/i.test(
            cleaned,
          )
        ) {
          break
        }
      }
    }
    const resolvedSeed = seedDraft ?? latestDraftFromCurrentTurn
    const issueText = (issueOverride ?? extractCitizenIssueText(activeMessages)).trim()
    if (!issueText) {
      setDraftFlow({ ...INITIAL_DRAFT_FLOW, step: 'collecting_issue' })
      setMessages((prev) => [
        ...prev,
        {
          id: nextId('ask-issue'),
          role: 'assistant',
          content:
            'Please briefly describe the civic issue you want to report (for example: fallen electric pole, water leak, or pothole), and I will fill out the Raise Grievance form for you.',
        },
      ])
      return
    }

    setLoading(true)
    try {
      const token = authToken ?? (await getCurrentAccessToken().catch(() => null))
      const hasToken = Boolean(token)

      const existingAiDraft = extractAiDraftFromMessages(activeMessages)
      const hasLangGraphSeed = Boolean(
        resolvedSeed?.title &&
          resolvedSeed.title.trim().length >= 5 &&
          resolvedSeed?.description &&
          resolvedSeed.description.trim().length >= 40,
      )
      const fetchAiDraftPromise =
        hasLangGraphSeed || (existingAiDraft.title && existingAiDraft.description)
          ? Promise.resolve<string | null>(null)
          : ensureSession()
              .then(({ sid, tok, jwt: sessToken }) =>
                sendSupportMessage(
                  sid,
                  `Draft a formal grievance for this civic issue: "${issueText}". Format strictly with **Title:** <specific title>, **Description:** <detailed 2-3 sentence formal complaint describing safety/impact and urgent action requested>, and **Suggested Department:** <department name>.`,
                  locale,
                  pageMeta.context,
                  sessToken ?? token,
                  tok,
                  captureSafePageObservation(),
                ),
              )
              .then((res) => (res.error ? null : res.reply))
              .catch(() => null)

      const [categories, jurisdictions, detected, aiDraftReplyText] = await Promise.all([
        hasToken
          ? fetchCategoryCatalog().catch(() => [] as CategoryMasterItem[])
          : Promise.resolve([] as CategoryMasterItem[]),
        hasToken
          ? fetchJurisdictionCatalog().catch(() => [] as JurisdictionItem[])
          : Promise.resolve([] as JurisdictionItem[]),
        tryAutoDetectCurrentAddress(locale, hasToken),
        fetchAiDraftPromise,
      ])

      const session = activeUserId ? null : await getCurrentCitizenSession().catch(() => null)
      const effectiveUserId = activeUserId ?? session?.userId ?? null
      const memory = loadCitizenDraftMemory(effectiveUserId)
      const locality =
        detected.addressText?.trim() ||
        resolvedSeed?.locality?.trim() ||
        memory?.locality?.trim() ||
        ''

      const talukaSearchCorpus = [
        detected.fullDisplayAddress ?? '',
        locality,
        resolvedSeed?.taluka_name ?? '',
        resolvedSeed?.taluka_hint ?? '',
        issueText,
      ]
        .filter(Boolean)
        .join(' ')
      let matchedJurisdiction = matchJurisdictionFromText(talukaSearchCorpus, jurisdictions)
      if (!matchedJurisdiction && memory?.jurisdictionId) {
        matchedJurisdiction = jurisdictions.find((j) => j.id === memory.jurisdictionId) ?? null
      }
      if (!matchedJurisdiction && memory?.talukaName) {
        matchedJurisdiction = matchJurisdictionFromText(memory.talukaName, jurisdictions)
      }

      const resolvedTalukaName =
        matchedJurisdiction?.name ??
        (resolvedSeed?.taluka_hint?.trim() || memory?.talukaName?.trim() || '')
      const resolvedJurisdictionId =
        matchedJurisdiction?.id ??
        (memory?.jurisdictionId?.trim() || '')

      const structured = await generateStructuredDraftText({
        messages: activeMessages,
        issueOverride: issueText,
        addressHint: locality || detected.fullDisplayAddress,
        language: locale,
        hasAuthToken: hasToken,
        aiDraftReplyText,
        langGraphDraft: resolvedSeed,
      })

      const matchedCategory =
        (seedDraft?.category_id
          ? categories.find((c) => c.category_id === seedDraft.category_id)
          : undefined) ??
        matchCategoryFromCatalog(issueText, categories, {
          categoryHint: structured.categoryHint ?? seedDraft?.subcategory ?? seedDraft?.category_name,
          departmentHint: structured.departmentHint ?? seedDraft?.department_name,
        })

      advanceDraftWizard({
        step: 'idle',
        title: structured.title,
        description: structured.description,
        categoryName: matchedCategory?.category_name ?? seedDraft?.category_name ?? '',
        categoryId: matchedCategory?.category_id ?? seedDraft?.category_id ?? '',
        categoryHint: structured.categoryHint ?? matchedCategory?.subcategory,
        departmentHint:
          structured.departmentHint ??
          matchedCategory?.responsible_department_name ??
          seedDraft?.department_name,
        jurisdictionId: resolvedJurisdictionId,
        talukaName: resolvedTalukaName,
        locality,
        gpsLocation: detected.gpsLocation ?? null,
        stagedFiles: [],
        photoError: null,
        categories,
        jurisdictions,
      })
    } finally {
      setLoading(false)
    }
  }

  const handleSelectTalukaAnswer = (talukaText: string) => {
    const clean = talukaText.trim()
    if (!clean) return
    const matched = matchJurisdictionFromText(clean, draftFlow.jurisdictions)
    const jurisdictionId = matched?.id ?? ''
    const talukaName = matched?.name ?? clean
    saveCitizenDraftMemory(
      {
        ...(jurisdictionId ? { jurisdictionId } : {}),
        talukaName,
      },
      activeUserId,
    )
    setMessages((prev) => [...prev, { id: nextId('u-taluka'), role: 'citizen', content: talukaName }])
    advanceDraftWizard({
      ...draftFlow,
      jurisdictionId,
      talukaName,
    })
  }

  const handleAddressAnswer = (addressText: string) => {
    const clean = addressText.trim().slice(0, 200)
    if (clean.length < 2) {
      setMessages((prev) => [
        ...prev,
        {
          id: nextId('addr-err'),
          role: 'assistant',
          content: 'Please enter a valid street, ward, or landmark (at least 2 characters).',
          draftPromptKind: 'address',
        },
      ])
      return
    }
    saveCitizenDraftMemory({ locality: clean }, activeUserId)
    advanceDraftWizard({
      ...draftFlow,
      locality: clean,
    })
  }

  const handleRetryLocationForAddress = async () => {
    setLoading(true)
    try {
      const token = authToken ?? (await getCurrentAccessToken().catch(() => null))
      const detected = await tryAutoDetectCurrentAddress(locale, Boolean(token))
      if (detected.locationOn && (detected.addressText || detected.gpsLocation)) {
        const autoLocality =
          detected.addressText ||
          `${detected.gpsLocation!.latitude.toFixed(5)}, ${detected.gpsLocation!.longitude.toFixed(5)}`
        saveCitizenDraftMemory({ locality: autoLocality }, activeUserId)
        setMessages((prev) => [
          ...prev,
          { id: nextId('u-gps'), role: 'citizen', content: `Detected address: ${autoLocality}` },
        ])
        advanceDraftWizard({
          ...draftFlow,
          locality: autoLocality,
          gpsLocation: detected.gpsLocation ?? draftFlow.gpsLocation,
        })
      } else {
        setMessages((prev) => [
          ...prev,
          {
            id: nextId('gps-fail'),
            role: 'assistant',
            content:
              'Location permission is still off or unavailable. Please type your street/ward address below.',
            draftPromptKind: 'address',
          },
        ])
      }
    } finally {
      setLoading(false)
    }
  }

  const handlePhotoChoice = async (wantsPhoto: boolean) => {
    setMessages((prev) => [
      ...prev,
      {
        id: nextId('u-photo'),
        role: 'citizen',
        content: wantsPhoto ? 'Yes, upload photo' : 'No, fill form now',
      },
    ])
    if (!wantsPhoto) {
      await finalizeAndFillRaiseGrievance(draftFlow)
      return
    }
    setDraftFlow((prev) => ({ ...prev, step: 'uploading_photo', photoError: null }))
    setMessages((prev) => [
      ...prev,
      {
        id: nextId('prompt-upload'),
        role: 'assistant',
        content:
          'Please upload your photo(s) below (JPG, PNG, or WEBP up to 10 MB). When ready, click "Fill Grievance Form".',
        draftPromptKind: 'upload_photo',
      },
    ])
  }

  const handleDraftPhotoSelected = (event: React.ChangeEvent<HTMLInputElement>) => {
    const chosen = Array.from(event.target.files ?? [])
    event.target.value = ''
    if (chosen.length === 0) return

    setDraftFlow((prev) => {
      const remaining = Math.max(0, MAX_EVIDENCE_FILES_PER_GRIEVANCE - prev.stagedFiles.length)
      if (remaining <= 0) {
        return {
          ...prev,
          photoError: `Maximum ${MAX_EVIDENCE_FILES_PER_GRIEVANCE} files allowed per grievance.`,
        }
      }
      const nextFiles = [...prev.stagedFiles]
      let errMsg: string | null = null
      for (const file of chosen.slice(0, remaining)) {
        const errCode = validateClientEvidenceFile(file)
        if (errCode) {
          errMsg =
            errCode === 'too_large'
              ? `${file.name} exceeds 10 MB.`
              : `${file.name} is not a supported JPG/PNG/WEBP/PDF file.`
          continue
        }
        nextFiles.push(file)
      }
      return { ...prev, stagedFiles: nextFiles, photoError: errMsg }
    })
  }

  const triggerDraftWorkflowFromButton = (seedDraft?: PrefilledGrievanceDraft | null) => {
    if (loading) return
    const entry: ChatEntry = {
      id: nextId('u-draft'),
      role: 'citizen',
      content: 'Draft the grievance for me',
    }
    const snapshot = [...messages, entry]
    setMessages(snapshot)
    void runAutoDraftWithIssue(undefined, snapshot, seedDraft)
  }

  const handleChatFilesSelected = (e: React.ChangeEvent<HTMLInputElement>) => {
    const picked = Array.from(e.target.files ?? [])
    e.target.value = ''
    if (picked.length === 0) return

    const accepted: File[] = [...pendingAttachments]
    const errors: string[] = []
    for (const file of picked) {
      if (accepted.length >= MAX_EVIDENCE_FILES_PER_GRIEVANCE) {
        errors.push(`${file.name}: max ${MAX_EVIDENCE_FILES_PER_GRIEVANCE} files allowed per message.`)
        continue
      }
      const err = validateClientEvidenceFile(file)
      if (err) {
        errors.push(`${file.name}: ${err}`)
        continue
      }
      const dup = accepted.some(
        (existing) => existing.name === file.name && existing.size === file.size,
      )
      if (!dup) {
        accepted.push(file)
      }
    }
    setPendingAttachments(accepted)
    setAttachmentInputError(
      errors.length > 0
        ? `${errors.join(' ')} You can still upload valid evidence manually on the grievance form.`
        : null,
    )
  }

  const handleRemovePendingAttachment = (index: number) => {
    setPendingAttachments((prev) => prev.filter((_, idx) => idx !== index))
    setAttachmentInputError(null)
  }

  const handleSend = async (textToSend?: string, tourHint?: string) => {
    const trimmed = (textToSend ?? input).trim()
    const filesToSend = textToSend ? [] : pendingAttachments
    if ((!trimmed && filesToSend.length === 0) || loading) return
    if (!textToSend) {
      setInput('')
      if (filesToSend.length > 0) {
        setPendingAttachments([])
        setAttachmentInputError(null)
      }
    }

    const displayMessage =
      trimmed || `Uploaded ${filesToSend.length} attachment(s) for review.`
    const userEntry: ChatEntry = {
      id: nextId('u'),
      role: 'citizen',
      content: displayMessage,
      attachments:
        filesToSend.length > 0
          ? filesToSend.map((file) => ({
              filename: file.name,
              fileKind:
                file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')
                  ? 'pdf'
                  : 'image',
            }))
          : undefined,
    }
    const snapshot = [...messages, userEntry]
    setMessages(snapshot)

    if (filesToSend.length === 0) {
      if (draftFlow.step === 'collecting_issue') {
        if (looksLikeCivicProblem(trimmed)) {
          await runAutoDraftWithIssue(trimmed, snapshot)
          return
        }
        setDraftFlow(INITIAL_DRAFT_FLOW)
      }
      if (draftFlow.step === 'asking_taluka') {
        const matched = matchJurisdictionFromText(trimmed, draftFlow.jurisdictions)
        const jurisdictionId = matched?.id ?? ''
        const talukaName = matched?.name ?? trimmed
        saveCitizenDraftMemory(
          {
            ...(jurisdictionId ? { jurisdictionId } : {}),
            talukaName,
          },
          activeUserId,
        )
        advanceDraftWizard({ ...draftFlow, jurisdictionId, talukaName })
        return
      }
      if (draftFlow.step === 'asking_address') {
        handleAddressAnswer(trimmed)
        return
      }
      if (draftFlow.step === 'asking_photo_choice') {
        if (/\b(yes|yeah|yep|sure|ok|okay|haan|ha|ho|upload|photo|image|pic)\b/i.test(trimmed)) {
          if (!textToSend) {
            // Already appended citizen bubble in snapshot; transition straight to upload prompt
            setDraftFlow((prev) => ({ ...prev, step: 'uploading_photo', photoError: null }))
            setMessages((prev) => [
              ...prev,
              {
                id: nextId('prompt-upload'),
                role: 'assistant',
                content:
                  'Please upload your photo(s) below (JPG, PNG, or WEBP up to 10 MB). When ready, click "Fill Grievance Form".',
                draftPromptKind: 'upload_photo',
              },
            ])
          } else {
            await handlePhotoChoice(true)
          }
          return
        }
        if (/\b(no|nope|nahi|nako|skip|without|fill|proceed)\b/i.test(trimmed)) {
          await finalizeAndFillRaiseGrievance(draftFlow)
          return
        }
        // User typed a new message/greeting instead of answering Yes/No: exit photo prompt and send normally
        setDraftFlow(INITIAL_DRAFT_FLOW)
      }
      if (draftFlow.step === 'uploading_photo') {
        if (/\b(done|fill|submit|ready|finish|skip|proceed)\b/i.test(trimmed)) {
          await finalizeAndFillRaiseGrievance(draftFlow)
          return
        }
      }
      if (/^(please )?(draft|fill)( the)? grievance/i.test(trimmed)) {
        await runAutoDraftWithIssue(undefined, snapshot)
        return
      }
      const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant')
      if (
        lastAssistant?.canDraftGrievance &&
        /^(yes|yeah|yep|sure|ok|okay|haan|ha|ho|please do|draft it|yes please)\b/i.test(trimmed)
      ) {
        await runAutoDraftWithIssue(undefined, snapshot)
        return
      }
    }

    setLoading(true)

    try {
      const { sid, tok, jwt } = await ensureSession()
      let activeSid = sid
      let activeTok = tok
      const liveObs = captureSafePageObservation()
      let resp: Awaited<ReturnType<typeof sendSupportMessage>>
      const clientCtx = buildClientSupportContext()
      const sendRequest = (targetSid: string, targetJwt: string | null, targetTok: string | null) =>
        filesToSend.length > 0
          ? sendSupportMessageWithAttachments(
              targetSid,
              trimmed,
              filesToSend,
              locale,
              pageMeta.context,
              targetJwt,
              targetTok,
              liveObs,
              clientCtx,
            )
          : sendSupportMessage(
              targetSid,
              trimmed,
              locale,
              pageMeta.context,
              targetJwt,
              targetTok,
              liveObs,
              clientCtx,
            )

      try {
        resp = await sendRequest(sid, jwt, tok)
      } catch (err) {
        const msg = err instanceof Error ? err.message.toLowerCase() : ''
        if (msg.includes('404') || msg.includes('not found') || msg.includes('session_not_found')) {
          const fresh = await ensureSession(true)
          activeSid = fresh.sid
          activeTok = fresh.tok
          resp = await sendRequest(fresh.sid, fresh.jwt, fresh.tok)
        } else {
          throw err
        }
      }

      if (filesToSend.length > 0) {
        const attMetaByName = new Map<string, SessionAttachmentSummary>(
          (resp.attachments ?? []).map((att) => [att.filename, att]),
        )
        const attachableLocal = filesToSend.filter((file) => {
          const meta = attMetaByName.get(file.name)
          if (!meta) return !validateClientEvidenceFile(file)
          return meta.attachable_to_form && meta.attachment_purpose !== 'receipt_status'
        })
        if (attachableLocal.length > 0) {
          sessionAttachableFilesRef.current = mergeUniqueFiles(
            sessionAttachableFilesRef.current,
            attachableLocal,
          )
        }
      }

      const failedAttachmentNotices = (resp.attachments ?? [])
        .filter((att) => att.analysis_status === 'failed' || att.analysis_status === 'rejected')
        .map((att) => `${att.filename}: ${att.error_reason || 'could not be processed'}`)
      const detectedTour =
        resp.guide_instruction?.tour_id ??
        tourHint ??
        (resp.intent === 'support.app_navigation' || resp.intent === 'support.submission_guidance'
          ? pageMeta.quickActions.find((q) => q.tourId)?.tourId
          : undefined)

      const isActiveQa = Boolean(
        resp.draft_state?.active && resp.draft_state.stage === 'gathering_info',
      )
      const offersLocation = Boolean(
        isActiveQa &&
          !draftFlow.gpsLocation &&
          resp.draft_state?.missing_fields?.some((f) => /loc|gps|address|taluka/i.test(f)),
      )
      const canOfferDraft =
        !isActiveQa &&
        !resp.grievance_draft?.ready_to_prefill &&
        resp.intent !== 'support.personal_grievance_status' &&
        resp.intent !== 'support.emergency' &&
        (Boolean(resp.grievance_draft) ||
          resp.intent === 'support.submission_guidance' ||
          resp.suggested_actions?.some((a) => a.topic_id === 'submit_grievance') ||
          looksLikeDraftOfferReply(resp.reply) ||
          looksLikeCivicProblem(trimmed))
      const entryId = resp.message_id
      setMessages((prev) => [
        ...prev,
        {
          id: entryId,
          role: 'assistant',
          content: resp.reply,
          intent: resp.intent,
          citations: resp.citations,
          suggestedActions: resp.suggested_actions,
          grievanceDraft: resp.grievance_draft,
          tourId: detectedTour,
          canDraftGrievance: canOfferDraft,
          draftActiveQa: isActiveQa,
          draftOfferLiveLocation: offersLocation,
          attachmentWarning:
            failedAttachmentNotices.length > 0
              ? `Could not attach/process: ${failedAttachmentNotices.join('; ')}. Please upload manually on the grievance form.`
              : undefined,
          draftPromptKind:
            resp.client_action === 'prompt_evidence_upload' && resp.grievance_draft?.ready_to_prefill
              ? 'photo_choice'
              : undefined,
          errorRetryText: resp.error?.retryable ? trimmed : undefined,
          providerLabel: resp.provider_used
            ? `${resp.provider_used}${resp.fallback_used ? ' (local fallback)' : ''}`
            : undefined,
        },
      ])

      await handleAgentResponseArbitration(
        {
          intent: resp.intent,
          replyText: resp.reply,
          dynamicGuideAction: resp.dynamic_guide_action,
          guidanceState: resp.guidance_state,
          grievanceDraft: resp.grievance_draft,
          draftState: resp.draft_state,
          clientAction: resp.client_action,
          attachUploadedFilesToForm: resp.attach_uploaded_files_to_form,
        },
        activeSid,
        activeTok,
      )
    } catch (err) {
      const detail = err instanceof Error && err.message.trim() ? ` (${err.message.trim()})` : ''
      setMessages((prev) => [
        ...prev,
        {
          id: nextId('err'),
          role: 'assistant',
          content: `Unable to reach the support service right now${detail}. Please retry or use the navigation menu.`,
          canDraftGrievance: looksLikeCivicProblem(trimmed),
          errorRetryText: trimmed,
        },
      ])
    } finally {
      setLoading(false)
    }
  }

  const handleNewConversation = () => {
    cancelSpeechWithState(true)
    speechPlaybackRef.current = null
    audioPlaybackRef.current = null
    setSessionId(null)
    setAnonToken(null)
    setMessages([])
    setActiveTicket(null)
    setShowHandoff(false)
    setAudioUrl(null)
    latestGpsRef.current = null
    sessionAttachableFilesRef.current = []
    setPendingAttachments([])
    setAttachmentInputError(null)
    setDraftFlow(INITIAL_DRAFT_FLOW)
    if (typeof window !== 'undefined') {
      window.sessionStorage.removeItem(SESSION_STORAGE_KEY)
    }
  }

  const processVoiceBlob = async (blob: Blob) => {
    setLoading(true)
    pauseVoiceMic()
    let startedSpeech = false
    try {
      const { sid, tok, jwt } = await ensureSession()
      let activeSid = sid
      let activeTok = tok
      const liveObs = captureSafePageObservation()
      let voiceRes: Awaited<ReturnType<typeof sendVoiceTurn>>
      const clientCtx = buildClientSupportContext()
      try {
        voiceRes = await sendVoiceTurn(
          sid,
          { audioBlob: blob, pageObservation: liveObs, clientContext: clientCtx },
          jwt,
          tok,
        )
      } catch (err) {
        const msg = err instanceof Error ? err.message.toLowerCase() : ''
        if (msg.includes('404') || msg.includes('not found') || msg.includes('session_not_found')) {
          const fresh = await ensureSession(true)
          activeSid = fresh.sid
          activeTok = fresh.tok
          voiceRes = await sendVoiceTurn(
            fresh.sid,
            { audioBlob: blob, pageObservation: liveObs, clientContext: clientCtx },
            fresh.jwt,
            fresh.tok,
          )
        } else {
          throw err
        }
      }
      if (!voiceRes.transcript && !voiceRes.assistant_reply) {
        return
      }
      if (voiceRes.needs_confirmation && voiceRes.transcript) {
        setInput(voiceRes.transcript)
      }
      if (voiceRes.transcript) {
        setMessages((prev) => [
          ...prev,
          { id: nextId('vu'), role: 'citizen', content: voiceRes.transcript },
        ])
        // Handle voice confirmation during local photo prompt without re-triggering spotlight tours
        if (draftFlow.step === 'asking_photo_choice') {
          const spoken = voiceRes.transcript.toLowerCase()
          if (/\b(yes|yeah|yep|sure|ok|okay|haan|ha|ho|upload|photo|image)\b/i.test(spoken)) {
            await handlePhotoChoice(true)
            return
          }
          if (/\b(no|nope|nahi|nako|skip|without|fill|proceed)\b/i.test(spoken)) {
            await finalizeAndFillRaiseGrievance(draftFlow)
            return
          }
        }
        if (
          draftFlow.step === 'uploading_photo' &&
          /\b(done|fill|submit|ready|finish|skip|proceed)\b/i.test(voiceRes.transcript)
        ) {
          await finalizeAndFillRaiseGrievance(draftFlow)
          return
        }
      }

      const isActiveVoiceQa = Boolean(
        voiceRes.draft_state?.active && voiceRes.draft_state.stage === 'gathering_info',
      )
      const offersVoiceLocation = Boolean(
        isActiveVoiceQa &&
          !draftFlow.gpsLocation &&
          voiceRes.draft_state?.missing_fields?.some((f) => /loc|gps|address|taluka/i.test(f)),
      )
      if (voiceRes.assistant_reply) {
        const canOfferVoiceDraft =
          voiceRes.intent !== 'support.personal_grievance_status' &&
          voiceRes.intent !== 'support.emergency' &&
          (Boolean(voiceRes.grievance_draft) ||
            voiceRes.intent === 'support.submission_guidance' ||
            voiceRes.suggested_actions?.some((a) => a.topic_id === 'submit_grievance') ||
            looksLikeDraftOfferReply(voiceRes.assistant_reply) ||
            looksLikeCivicProblem(voiceRes.transcript))
        setMessages((prev) => [
          ...prev,
          {
            id: nextId('va'),
            role: 'assistant',
            content: voiceRes.assistant_reply,
            intent: voiceRes.intent,
            suggestedActions: voiceRes.suggested_actions,
            grievanceDraft: voiceRes.grievance_draft,
            canDraftGrievance: canOfferVoiceDraft,
            draftActiveQa: isActiveVoiceQa,
            draftOfferLiveLocation: offersVoiceLocation,
            draftPromptKind:
              voiceRes.client_action === 'prompt_evidence_upload' &&
              voiceRes.grievance_draft?.ready_to_prefill
                ? 'photo_choice'
                : undefined,
          },
        ])
      }
      if (voiceRes.audio_base64 && voiceRes.audio_content_type) {
        cancelSpeechWithState(true)
        const nextUrl = `data:${voiceRes.audio_content_type};base64,${voiceRes.audio_base64}`
        audioPlaybackRef.current = {
          messageKey: nextId('vaud'),
          url: nextUrl,
          currentTime: 0,
          duration: 0,
          hasUnspoken: true,
          completed: false,
        }
        startedSpeech = true
        setAudioUrl(nextUrl)
        setAudioTurnId((prev) => prev + 1)
      } else if (voiceRes.assistant_reply) {
        audioPlaybackRef.current = null
        const lang = locale === 'hi' ? 'hi-IN' : locale === 'mr' ? 'mr-IN' : 'en-IN'
        startedSpeech = true
        speakTextWithProgress(voiceRes.assistant_reply, lang, 0, nextId('vtts'))
      }

      await handleAgentResponseArbitration(
        {
          intent: voiceRes.intent,
          replyText: voiceRes.assistant_reply,
          dynamicGuideAction: voiceRes.dynamic_guide_action,
          guidanceState: voiceRes.guidance_state,
          grievanceDraft: voiceRes.grievance_draft,
          draftState: voiceRes.draft_state,
          clientAction: voiceRes.client_action,
        },
        activeSid,
        activeTok,
      )
    } catch (err) {
      const detail = err instanceof Error && err.message.trim() ? ` (${err.message.trim()})` : ''
      setMessages((prev) => [
        ...prev,
        {
          id: nextId('verr'),
          role: 'assistant',
          content: `Voice request could not be completed${detail}. You can continue typing below.`,
        },
      ])
    } finally {
      setLoading(false)
      if (!startedSpeech) {
        scheduleResumeVoiceMic()
      }
    }
  }

  const processVoiceBlobRef = useRef(processVoiceBlob)
  processVoiceBlobRef.current = processVoiceBlob

  const handleAudioLoadedMetadata = (e: React.SyntheticEvent<HTMLAudioElement>) => {
    const el = e.currentTarget
    const st = audioPlaybackRef.current
    if (!st || !audioUrl || st.url !== audioUrl) return
    if (Number.isFinite(el.duration) && el.duration > 0) {
      st.duration = el.duration
    }
    if (st.hasUnspoken && !st.completed && st.currentTime > 0 && Math.abs(el.currentTime - st.currentTime) > 0.15) {
      try {
        el.currentTime = st.currentTime
      } catch {
        // Ignore seek failures before buffer ready
      }
    }
  }

  const handleAudioTimeUpdate = (e: React.SyntheticEvent<HTMLAudioElement>) => {
    const el = e.currentTarget
    const st = audioPlaybackRef.current
    if (!st || !audioUrl || st.url !== audioUrl) return
    const cur = Number.isFinite(el.currentTime) ? el.currentTime : st.currentTime
    const dur = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : st.duration
    st.currentTime = cur
    st.duration = dur
    if (dur > 0 && cur >= dur - 0.05) {
      st.completed = true
      st.hasUnspoken = false
    }
  }

  const handleAudioEnded = (e: React.SyntheticEvent<HTMLAudioElement>) => {
    const el = e.currentTarget
    const st = audioPlaybackRef.current
    if (!st || !audioUrl || st.url !== audioUrl) return
    const dur = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : st.duration
    st.duration = dur
    st.currentTime = dur || el.currentTime || st.currentTime
    st.completed = true
    st.hasUnspoken = false
    scheduleResumeVoiceMic()
  }

  useEffect(() => {
    const panelVisible = isOpen && !showHandoff
    const panelJustOpened = panelVisible && !prevPanelVisibleRef.current
    const newAudioArrived = audioTurnId !== prevAudioTurnIdRef.current
    prevPanelVisibleRef.current = panelVisible
    prevAudioTurnIdRef.current = audioTurnId

    if (!panelVisible) return

    const el = audioPlayerRef.current
    const st = audioPlaybackRef.current
    if (el && audioUrl && st && st.url === audioUrl && st.hasUnspoken && !st.completed) {
      if (newAudioArrived) {
        if (typeof el.load === 'function') {
          el.load()
        }
        try {
          el.currentTime = 0
        } catch {
          // Ignore seek errors on initial load
        }
        pauseVoiceMic()
        void el.play?.().catch(() => {
          scheduleResumeVoiceMic()
        })
      } else if (panelJustOpened) {
        if (st.currentTime > 0 && el.readyState >= 1) {
          try {
            el.currentTime = st.currentTime
          } catch {
            // Will sync in loadedmetadata
          }
        }
        pauseVoiceMic()
        void el.play?.().catch(() => {
          scheduleResumeVoiceMic()
        })
      }
    }

    if (panelJustOpened) {
      const sp = speechPlaybackRef.current
      if (sp && sp.hasUnspoken && !sp.completed) {
        speakTextWithProgress(sp.fullText, sp.lang, sp.spokenCharOffset, sp.messageKey)
      }
    }
  }, [
    isOpen,
    showHandoff,
    audioUrl,
    audioTurnId,
    speakTextWithProgress,
    pauseVoiceMic,
    scheduleResumeVoiceMic,
  ])

  useEffect(() => {
    return () => {
      cancelSpeechWithState(false)
      if (voiceHandleRef.current) {
        void voiceHandleRef.current.destroy()
        voiceHandleRef.current = null
      }
    }
  }, [cancelSpeechWithState])

  const handleToggleOpen = () => {
    if (isOpen) {
      snapshotVoicePlaybackBeforeHide()
      setIsOpen(false)
    } else {
      setIsOpen(true)
    }
  }

  const handleToggleVoice = async () => {
    if (voiceHandleRef.current) {
      await voiceHandleRef.current.destroy()
      voiceHandleRef.current = null
      setRecording(false)
      setVoiceStatus('idle')
      audioPlayerRef.current?.pause()
      if (audioPlaybackRef.current) {
        audioPlaybackRef.current.hasUnspoken = false
      }
      cancelSpeechWithState(true)
      return
    }
    if (recording && mediaRecorderRef.current) {
      mediaRecorderRef.current.stop()
      setRecording(false)
      setVoiceStatus('idle')
      return
    }
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      setMessages((prev) => [
        ...prev,
        {
          id: nextId('mic'),
          role: 'assistant',
          content: 'Microphone access is unavailable in this browser. Please type your question.',
        },
      ])
      return
    }
    try {
      const handle = await createHandsFreeVoiceAgent({
        onStatusChange: (st) => {
          setVoiceStatus(st === 'error' ? 'idle' : st)
        },
        onUserSpeechStart: () => {
          if (audioPlayerRef.current && !audioPlayerRef.current.paused) {
            audioPlayerRef.current.pause()
          }
        },
        onUserUtterance: async (wavBlob) => {
          await processVoiceBlobRef.current(wavBlob)
        },
      })
      voiceHandleRef.current = handle
      setRecording(true)
      return
    } catch {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        })
        const recorder = new MediaRecorder(stream)
        chunksRef.current = []
        recorder.ondataavailable = (e) => {
          if (e.data.size > 0) chunksRef.current.push(e.data)
        }
        recorder.onstop = async () => {
          stream.getTracks().forEach((t) => t.stop())
          const blob = new Blob(chunksRef.current, { type: 'audio/webm' })
          await processVoiceBlobRef.current(blob)
        }
        mediaRecorderRef.current = recorder
        recorder.start()
        setRecording(true)
        setVoiceStatus('listening')
      } catch {
        setMessages((prev) => [
          ...prev,
          {
            id: nextId('mic-deny'),
            role: 'assistant',
            content: 'Microphone permission was declined. You can continue using text chat.',
          },
        ])
      }
    }
  }

  const handleJoinHumanQueue = async () => {
    setHandoffError(null)
    if (!consentChecked) {
      setHandoffError('Please confirm consent to share your conversation summary.')
      return
    }
    try {
      const { sid, tok, jwt } = await ensureSession()
      const ticket = await requestHumanHandoff(
        {
          session_id: sid,
          consent_to_share_summary: true,
          preferred_language: locale,
          idempotency_key: nextId(`handoff-${sid}`),
        },
        jwt,
        tok,
      )
      setActiveTicket(ticket)
    } catch {
      setHandoffError('Unable to create support request right now.')
    }
  }

  const handleScheduleCallback = async () => {
    setHandoffError(null)
    if (!consentChecked) {
      setHandoffError('Please confirm consent to share your conversation summary.')
      return
    }
    if (callbackPhone.trim().length < 7) {
      setHandoffError('Please enter a valid contact number (at least 7 digits).')
      return
    }
    try {
      const { sid, tok, jwt } = await ensureSession()
      const ticket = await requestCallback(
        {
          session_id: sid,
          consent_to_share_summary: true,
          contact_phone_or_hint: callbackPhone.trim(),
          preferred_time_window: callbackWindow,
          preferred_language: locale,
          idempotency_key: nextId(`callback-${sid}`),
        },
        jwt,
        tok,
      )
      setActiveTicket(ticket)
    } catch {
      setHandoffError('Unable to schedule callback request right now.')
    }
  }

  const handleCancelTicket = async () => {
    if (!activeTicket) return
    try {
      const jwt = await resolveActiveAuthToken()
      const updated = await cancelHandoffTicket(activeTicket.ticket_id, jwt, anonToken)
      setActiveTicket(updated)
    } catch {
      setHandoffError('Unable to cancel ticket right now.')
    }
  }

  const navigateSafe = (route: string) => {
    if (onNavigateRoute) {
      onNavigateRoute(route)
      return
    }
    navigateSpa(route)
  }

  const guidanceStatus = guidanceState?.status ?? null
  useEffect(() => {
    if (
      !sessionId ||
      !guidanceStatus ||
      !['GUIDING', 'WAITING_FOR_USER', 'REPLANNING'].includes(guidanceStatus)
    ) {
      return
    }
    const handleObservationResult = (res: Awaited<ReturnType<typeof observeGuidanceProgress>>) => {
      setGuidanceState(res.guidance_state)
      const nextAct = res.dynamic_guide_action
      if (!nextAct) return
      const isTerminal =
        nextAct.action === 'complete' ||
        nextAct.action === 'stop' ||
        nextAct.action === 'clear_highlight'
      if (!isTerminal && nextAct.target_id && nextAct.target_id === activeHighlightedTargetRef.current) {
        return
      }
      if (nextAct.action === 'complete') {
        const doneMsg = nextAct.explanation || 'Guided steps completed.'
        setMessages((prev) => [
          ...prev,
          {
            id: nextId('gdone'),
            role: 'assistant',
            content: doneMsg,
          },
        ])
        speakStepHint(doneMsg)
      } else if (!isTerminal && nextAct.target_id) {
        const msgText = `Next: ${nextAct.explanation}`
        setMessages((prev) => [
          ...prev,
          {
            id: nextId('gstep'),
            role: 'assistant',
            content: msgText,
          },
        ])
        speakStepHint(msgText)
      }
      runGuideActionRef.current(nextAct, sessionId, anonToken)
    }
    const syncGuidance = () => {
      if (pendingClickSyncRef.current) return
      const obs = captureSafePageObservation()
      void resolveActiveAuthToken()
        .then((jwt) => observeGuidanceProgress(sessionId, obs, jwt, anonToken))
        .then(handleObservationResult)
        .catch(() => {
          // Ignore transient observer sync failures
        })
    }
    const routeTimer = window.setTimeout(syncGuidance, 500)
    const replanPoll =
      guidanceStatus === 'REPLANNING'
        ? window.setInterval(() => {
            if (!pendingClickSyncRef.current) syncGuidance()
          }, 750)
        : null
    const stopObserver = observeLivePage((obs) => {
      if (pendingClickSyncRef.current) return
      void resolveActiveAuthToken()
        .then((jwt) => observeGuidanceProgress(sessionId, obs, jwt, anonToken))
        .then(handleObservationResult)
        .catch(() => {
          // Ignore transient observer sync failures
        })
    }, 300)
    return () => {
      window.clearTimeout(routeTimer)
      if (replanPoll !== null) window.clearInterval(replanPoll)
      stopObserver()
    }
  }, [sessionId, guidanceStatus, resolveActiveAuthToken, anonToken, pathname, search, speakStepHint])

  if (variant === 'inline') {
    const hasConversation = messages.length > 0 || showHandoff || recording
    return (
      <div
        data-support-companion-root="true"
        data-private-content="true"
        className="notranslate mx-auto w-full max-w-[780px] space-y-6"
      >
        {!hasConversation ? (
          <>
            <div className="space-y-2 pt-2 text-center">
              <h1 className="ls-serif text-3xl font-bold tracking-tight text-[var(--ls-ink)] sm:text-4xl">
                {heroTitle}
              </h1>
              <p className="text-sm text-[var(--ls-muted)] sm:text-base">{heroSubtitle}</p>
            </div>

            <div className="rounded-2xl border border-[var(--ls-border)] bg-white p-4 shadow-xs transition-colors focus-within:border-[#24586D] focus-within:ring-1 focus-within:ring-[#24586D]/20">
              {(pendingAttachments.length > 0 || attachmentInputError) && (
                <div className="mb-3 space-y-1.5">
                  {pendingAttachments.length > 0 && (
                    <div className="flex flex-wrap gap-1.5" aria-label="Selected attachments">
                      {pendingAttachments.map((file, idx) => (
                        <span
                          key={`${file.name}-${file.size}-${idx}`}
                          className="inline-flex items-center gap-1 rounded border border-[#D4E2E7] bg-[#F2F7F9] px-2.5 py-1 text-xs text-[var(--ls-ink)]"
                        >
                          <span className="max-w-[160px] truncate">{file.name}</span>
                          <button
                            type="button"
                            onClick={() => handleRemovePendingAttachment(idx)}
                            aria-label={`Remove ${file.name}`}
                            className="ml-0.5 text-[var(--ls-muted)] hover:text-red-700"
                          >
                            ×
                          </button>
                        </span>
                      ))}
                    </div>
                  )}
                  {attachmentInputError && (
                    <p role="alert" className="text-xs text-amber-800">
                      {attachmentInputError}
                    </p>
                  )}
                </div>
              )}

              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  void handleSend()
                }}
                className="space-y-3"
              >
                <input
                  ref={chatAttachmentInputRef}
                  type="file"
                  multiple
                  accept={EVIDENCE_INPUT_ACCEPT}
                  aria-label="Attach photos or PDF documents"
                  onChange={handleChatFilesSelected}
                  className="hidden"
                />
                <label htmlFor="inline-sahayak-input" className="sr-only">
                  Describe your issue
                </label>
                <textarea
                  id="inline-sahayak-input"
                  rows={3}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault()
                      if (input.trim() || pendingAttachments.length > 0) {
                        void handleSend()
                      }
                    }
                  }}
                  placeholder="Describe your issue..."
                  className="w-full resize-none bg-transparent text-sm text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] focus:outline-none sm:text-base"
                />
                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--ls-divider)] pt-2.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => chatAttachmentInputRef.current?.click()}
                      disabled={loading}
                      aria-label="Attach photos or PDF"
                      title="Attach photos or PDF receipt (up to 5 files, 10 MB each)"
                      className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--ls-divider)] bg-white text-[var(--ls-ink-secondary)] transition hover:border-[#24586D] hover:text-[#24586D] disabled:opacity-45"
                    >
                      <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                        <path
                          d="M14.5 9.5 8.8 15.2a3.2 3.2 0 1 1-4.5-4.5l6.4-6.4a2.2 2.2 0 1 1 3.1 3.1l-6.4 6.4a1.1 1.1 0 1 1-1.6-1.6l5.7-5.7"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        />
                      </svg>
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleShareLiveLocation()}
                      disabled={loading}
                      aria-label="Use Live Location"
                      title="Share device location for Sahayak draft"
                      className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--ls-divider)] bg-white text-[var(--ls-ink-secondary)] transition hover:border-[#24586D] hover:text-[#24586D] disabled:opacity-45"
                    >
                      <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                        <path d="M10 17s5-4.5 5-8.5a5 5 0 1 0-10 0C5 12.5 10 17 10 17Z" />
                        <circle cx="10" cy="8.5" r="1.75" />
                      </svg>
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleToggleVoice()}
                      aria-label={recording ? 'Stop voice agent' : 'Start hands-free voice agent'}
                      className={`inline-flex h-8 w-8 items-center justify-center rounded-lg border transition ${
                        recording
                          ? 'border-red-600 bg-red-600 text-white'
                          : 'border-[var(--ls-divider)] bg-white text-[var(--ls-ink-secondary)] hover:border-[#24586D] hover:text-[#24586D]'
                      }`}
                    >
                      <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                        <rect x="7" y="2.5" width="6" height="9" rx="3" />
                        <path d="M4.5 9.5a5.5 5.5 0 0 0 11 0M10 15v2.5M7.5 17.5h5" strokeLinecap="round" />
                      </svg>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        snapshotVoicePlaybackBeforeHide()
                        setShowHandoff(true)
                      }}
                      className="ml-1 text-xs font-medium text-[var(--ls-muted)] underline-offset-2 hover:text-[#24586D] hover:underline"
                    >
                      Talk to a person / Callback
                    </button>
                  </div>
                  <button
                    type="submit"
                    aria-label="Send"
                    disabled={loading || (!input.trim() && pendingAttachments.length === 0)}
                    className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-[#24586D] text-white transition hover:bg-[#1E4B5D] disabled:opacity-45"
                  >
                    <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                      <path d="M10 15V5M5.5 9.5 10 5l4.5 4.5" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  </button>
                </div>
              </form>
            </div>

            <div className="flex flex-wrap items-center justify-center gap-4 text-sm">
              <button
                type="button"
                onClick={() => {
                  if (onOpenManualForm) {
                    onOpenManualForm()
                    return
                  }
                  requestCitizenPortalNewGrievance(onNavigateRoute)
                }}
                className="inline-flex items-center gap-1.5 font-medium text-[#24586D] hover:text-[#1E4B5D] hover:underline"
              >
                <span>Fill a grievance form instead</span>
              </button>
            </div>

            {belowComposerSlot}
          </>
        ) : (
          <section aria-label="Sahayak AI Assistant" className="space-y-4">
            <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--ls-divider)] pb-3">
              <div className="flex items-center gap-2.5">
                <span
                  aria-hidden="true"
                  className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-[#D4E2E7] bg-[#F2F7F9] text-sm font-semibold text-[#24586D]"
                >
                  ✦
                </span>
                <div>
                  <h1 className="text-base font-semibold text-[var(--ls-ink)]">
                    Sahayak <span className="font-normal text-[var(--ls-muted)]">· AI assistant</span>
                  </h1>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <select
                  aria-label="Assistant language"
                  value={locale}
                  onChange={(e) => setLocale(e.target.value as SupportedLocale)}
                  className="rounded-lg border border-[var(--ls-divider)] bg-white px-2.5 py-1.5 text-xs font-medium text-[var(--ls-ink)] focus:border-[#24586D] focus:outline-none"
                >
                  <option value="en">EN</option>
                  <option value="hi">HI</option>
                  <option value="mr">MR</option>
                </select>
                {onOpenManualForm ? (
                  <button
                    type="button"
                    onClick={onOpenManualForm}
                    className="rounded-lg border border-[var(--ls-divider)] bg-white px-2.5 py-1.5 text-xs font-medium text-[#24586D] hover:bg-[var(--ls-hover)]"
                  >
                    Fill a grievance form instead
                  </button>
                ) : null}
                <button
                  type="button"
                  onClick={() => {
                    snapshotVoicePlaybackBeforeHide()
                    setShowHandoff((s) => !s)
                  }}
                  className="rounded-lg border border-[var(--ls-divider)] bg-white px-2.5 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
                >
                  {showHandoff ? 'Back to Sahayak' : 'Human Support'}
                </button>
                <button
                  type="button"
                  onClick={handleNewConversation}
                  className="rounded-lg border border-[var(--ls-divider)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
                >
                  + New conversation
                </button>
              </div>
            </header>

            {showHandoff ? (
              <div className="rounded-xl border border-[var(--ls-border)] bg-white p-2">
                <SupportHandoffPanel
                  activeTicket={activeTicket}
                  consentChecked={consentChecked}
                  setConsentChecked={setConsentChecked}
                  callbackPhone={callbackPhone}
                  setCallbackPhone={setCallbackPhone}
                  callbackWindow={callbackWindow}
                  setCallbackWindow={setCallbackWindow}
                  handoffError={handoffError}
                  onBackToAi={() => setShowHandoff(false)}
                  onCancelTicket={handleCancelTicket}
                  onJoinHumanQueue={handleJoinHumanQueue}
                  onScheduleCallback={handleScheduleCallback}
                />
              </div>
            ) : (
              <>
                <SupportMessageBubbleList
                  variant="inline"
                  messages={messages}
                  draftFlow={draftFlow}
                  setDraftFlow={setDraftFlow}
                  draftFileInputRef={draftFileInputRef}
                  loading={loading}
                  audioUrl={audioUrl}
                  audioPlayerRef={audioPlayerRef}
                  onAudioLoadedMetadata={handleAudioLoadedMetadata}
                  onAudioTimeUpdate={handleAudioTimeUpdate}
                  onAudioEnded={handleAudioEnded}
                  voiceStatus={voiceStatus}
                  onNavigateSafe={navigateSafe}
                  onTriggerDraftWorkflow={triggerDraftWorkflowFromButton}
                  onOpenPrefilledDraft={handleOpenPrefilledDraft}
                  onShareLiveLocation={handleShareLiveLocation}
                  onSelectTaluka={handleSelectTalukaAnswer}
                  onRetryLocationForAddress={handleRetryLocationForAddress}
                  onPhotoChoice={handlePhotoChoice}
                  onDraftPhotoSelected={handleDraftPhotoSelected}
                  onFinalizeAndFillRaiseGrievance={finalizeAndFillRaiseGrievance}
                  onSendMessage={handleSend}
                />

                <div className="rounded-2xl border border-[var(--ls-border)] bg-white p-3.5 shadow-xs focus-within:border-[#24586D]">
                  {(pendingAttachments.length > 0 || attachmentInputError) && (
                    <div className="mb-2 space-y-1">
                      {pendingAttachments.length > 0 && (
                        <div className="flex flex-wrap gap-1.5" aria-label="Selected attachments">
                          {pendingAttachments.map((file, idx) => (
                            <span
                              key={`${file.name}-${file.size}-${idx}`}
                              className="inline-flex items-center gap-1 rounded border border-[#D4E2E7] bg-[#F2F7F9] px-2 py-0.5 text-xs text-[var(--ls-ink)]"
                            >
                              <span className="max-w-[140px] truncate">{file.name}</span>
                              <button
                                type="button"
                                onClick={() => handleRemovePendingAttachment(idx)}
                                aria-label={`Remove ${file.name}`}
                                className="ml-0.5 text-[var(--ls-muted)] hover:text-red-700"
                              >
                                ×
                              </button>
                            </span>
                          ))}
                        </div>
                      )}
                      {attachmentInputError && (
                        <p role="alert" className="text-xs text-amber-800">
                          {attachmentInputError}
                        </p>
                      )}
                    </div>
                  )}
                  <form
                    onSubmit={(e) => {
                      e.preventDefault()
                      void handleSend()
                    }}
                    className="space-y-2"
                  >
                    <input
                      ref={chatAttachmentInputRef}
                      type="file"
                      multiple
                      accept={EVIDENCE_INPUT_ACCEPT}
                      aria-label="Attach photos or PDF documents"
                      onChange={handleChatFilesSelected}
                      className="hidden"
                    />
                    <input
                      type="text"
                      value={input}
                      onChange={(e) => setInput(e.target.value)}
                      placeholder="Reply to Sahayak..."
                      className="w-full bg-transparent px-1 py-1 text-sm text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] focus:outline-none"
                    />
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => chatAttachmentInputRef.current?.click()}
                          disabled={loading}
                          aria-label="Attach photos or PDF"
                          className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--ls-divider)] bg-white text-[var(--ls-ink-secondary)] hover:border-[#24586D]"
                        >
                          <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                            <path
                              d="M14.5 9.5 8.8 15.2a3.2 3.2 0 1 1-4.5-4.5l6.4-6.4a2.2 2.2 0 1 1 3.1 3.1l-6.4 6.4a1.1 1.1 0 1 1-1.6-1.6l5.7-5.7"
                              strokeLinecap="round"
                              strokeLinejoin="round"
                            />
                          </svg>
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleShareLiveLocation()}
                          disabled={loading}
                          aria-label="Use Live Location"
                          className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--ls-divider)] bg-white text-[var(--ls-ink-secondary)] hover:border-[#24586D]"
                        >
                          <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                            <path d="M10 17s5-4.5 5-8.5a5 5 0 1 0-10 0C5 12.5 10 17 10 17Z" />
                            <circle cx="10" cy="8.5" r="1.75" />
                          </svg>
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleToggleVoice()}
                          aria-label={recording ? 'Stop voice agent' : 'Start hands-free voice agent'}
                          className={`inline-flex h-8 w-8 items-center justify-center rounded-lg border transition ${
                            recording
                              ? 'border-red-600 bg-red-600 text-white'
                              : 'border-[var(--ls-divider)] bg-white text-[var(--ls-ink-secondary)] hover:border-[#24586D]'
                          }`}
                        >
                          <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                            <rect x="7" y="2.5" width="6" height="9" rx="3" />
                            <path d="M4.5 9.5a5.5 5.5 0 0 0 11 0M10 15v2.5M7.5 17.5h5" strokeLinecap="round" />
                          </svg>
                        </button>
                      </div>
                      <button
                        type="submit"
                        aria-label="Send"
                        disabled={loading || (!input.trim() && pendingAttachments.length === 0)}
                        className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-[#24586D] text-white transition hover:bg-[#1E4B5D] disabled:opacity-45"
                      >
                        <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                          <path d="M10 15V5M5.5 9.5 10 5l4.5 4.5" strokeLinecap="round" strokeLinejoin="round" />
                        </svg>
                      </button>
                    </div>
                  </form>
                </div>
              </>
            )}
          </section>
        )}
      </div>
    )
  }

  return (
    <div
      data-support-companion-root="true"
      className="fixed bottom-[4.5rem] right-3 z-40 flex flex-col items-end gap-2 sm:bottom-5 sm:right-5"
    >
      {isOpen && (
        <section
          aria-label="LokSuno Citizen Support Companion"
          className="flex w-[calc(100vw-2rem)] max-h-[78vh] flex-col overflow-hidden rounded-2xl border border-[#e5e5e5] bg-white shadow-2xl sm:w-[396px]"
        >
          {/* Header */}
          <header className="flex items-center justify-between border-b border-[#fca311]/30 bg-[#14213d] px-4 py-3.5 text-white">
            <div className="flex items-center gap-2.5">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#fca311] text-[#000000] shadow-xs">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-4 w-4" aria-hidden="true">
                  <path d="M12 3a7 7 0 0 1 7 7v4a3 3 0 0 1-3 3h-1l-3 3-3-3H8a3 3 0 0 1-3-3v-4a7 7 0 0 1 7-7Z" />
                  <circle cx="9.5" cy="10.5" r="1" fill="currentColor" />
                  <circle cx="14.5" cy="10.5" r="1" fill="currentColor" />
                </svg>
              </span>
              <div>
                <h2 className="text-sm font-semibold tracking-tight leading-tight">LokSuno Sahayak</h2>
                <p className="text-[11px] text-[#e5e5e5]/85">{pageMeta.context.page_title}</p>
              </div>
            </div>

            <div className="flex items-center gap-1.5">
              <select
                aria-label="Assistant language"
                value={locale}
                onChange={(e) => setLocale(e.target.value as SupportedLocale)}
                className="rounded-md border border-white/20 bg-[#1f325c] px-1.5 py-1 text-xs font-medium text-white focus:border-[#fca311] focus:outline-none"
              >
                <option value="en">EN</option>
                <option value="hi">HI</option>
                <option value="mr">MR</option>
              </select>
              <button
                type="button"
                onClick={handleNewConversation}
                title="New conversation"
                className="rounded-md px-2 py-1 text-xs font-medium text-[#e5e5e5] hover:bg-white/10 hover:text-[#fca311] transition"
              >
                New
              </button>
              <button
                type="button"
                onClick={handleToggleOpen}
                aria-label="Minimise assistant"
                className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[#e5e5e5] hover:bg-white/10 hover:text-white transition"
              >
                <svg viewBox="0 0 20 20" className="h-4 w-4" fill="currentColor" aria-hidden="true">
                  <path fillRule="evenodd" d="M4 10a.75.75 0 0 1 .75-.75h10.5a.75.75 0 0 1 0 1.5H4.75A.75.75 0 0 1 4 10Z" clipRule="evenodd" />
                </svg>
              </button>
            </div>
          </header>

          {/* Body: either Human Support view or Chat view */}
          {showHandoff ? (
            <SupportHandoffPanel
              activeTicket={activeTicket}
              consentChecked={consentChecked}
              setConsentChecked={setConsentChecked}
              callbackPhone={callbackPhone}
              setCallbackPhone={setCallbackPhone}
              callbackWindow={callbackWindow}
              setCallbackWindow={setCallbackWindow}
              handoffError={handoffError}
              onBackToAi={() => setShowHandoff(false)}
              onCancelTicket={handleCancelTicket}
              onJoinHumanQueue={handleJoinHumanQueue}
              onScheduleCallback={handleScheduleCallback}
            />
          ) : (
            <>
              {/* Contextual quick actions */}
              <div className="flex flex-wrap gap-1.5 border-b border-[#e5e5e5] bg-[#f5f5f5] px-3 py-2.5">
                {pageMeta.quickActions.map((qa) => (
                  <button
                    key={qa.id}
                    type="button"
                    onClick={() => void handleSend(qa.prompt, qa.tourId)}
                    className="rounded-full border border-[#e5e5e5] bg-white px-2.5 py-1 text-[11px] font-medium text-[#14213d] transition hover:border-[#fca311] hover:bg-[#fffbeb]"
                  >
                    {qa.label}
                  </button>
                ))}
                <button
                  type="button"
                  onClick={() => triggerDraftWorkflowFromButton()}
                  className="rounded-full border border-[#15803d]/40 bg-[#f0fdf4] px-2.5 py-1 text-[11px] font-semibold text-[#14532d] transition hover:bg-[#dcfce7]"
                >
                  Draft grievance for me
                </button>
              </div>

              {guidanceState &&
                ['GUIDING', 'WAITING_FOR_USER', 'PAUSED', 'REPLANNING', 'VERIFYING'].includes(
                  guidanceState.status,
                ) && (
                  <div className="flex items-center justify-between border-b border-[var(--ls-border)] bg-emerald-50 px-3 py-1.5 text-[11px] text-[#14532d]">
                    <span className="font-semibold">
                      Guide Mode ({guidanceState.status.toLowerCase().replace(/_/g, ' ')})
                    </span>
                    <div className="flex items-center gap-1.5">
                      {guidanceState.status === 'PAUSED' ? (
                        <button
                          type="button"
                          onClick={() => void handleGuidanceControl('resume')}
                          className="rounded border border-[#15803d] bg-white px-2 py-0.5 font-medium"
                        >
                          Resume
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => void handleGuidanceControl('pause')}
                          className="rounded border border-[var(--ls-border)] bg-white px-2 py-0.5 font-medium"
                        >
                          Pause
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void handleGuidanceControl('cancel')}
                        className="rounded border border-red-300 bg-white px-2 py-0.5 font-semibold text-red-700 hover:bg-red-50"
                      >
                        Exit Guide Mode
                      </button>
                    </div>
                  </div>
                )}

              <SupportMessageBubbleList
                messages={messages}
                draftFlow={draftFlow}
                setDraftFlow={setDraftFlow}
                draftFileInputRef={draftFileInputRef}
                loading={loading}
                audioUrl={audioUrl}
                audioPlayerRef={audioPlayerRef}
                onAudioLoadedMetadata={handleAudioLoadedMetadata}
                onAudioTimeUpdate={handleAudioTimeUpdate}
                onAudioEnded={handleAudioEnded}
                voiceStatus={voiceStatus}
                onNavigateSafe={navigateSafe}
                onTriggerDraftWorkflow={triggerDraftWorkflowFromButton}
                onOpenPrefilledDraft={handleOpenPrefilledDraft}
                onShareLiveLocation={handleShareLiveLocation}
                onSelectTaluka={handleSelectTalukaAnswer}
                onRetryLocationForAddress={handleRetryLocationForAddress}
                onPhotoChoice={handlePhotoChoice}
                onDraftPhotoSelected={handleDraftPhotoSelected}
                onFinalizeAndFillRaiseGrievance={finalizeAndFillRaiseGrievance}
                onSendMessage={handleSend}
              />

              {/* Footer input */}
              <div className="border-t border-[var(--ls-border)] bg-white p-2.5 space-y-2">
                {(pendingAttachments.length > 0 || attachmentInputError) && (
                  <div className="space-y-1.5">
                    {pendingAttachments.length > 0 && (
                      <div className="flex flex-wrap gap-1.5" aria-label="Selected attachments">
                        {pendingAttachments.map((file, idx) => (
                          <span
                            key={`${file.name}-${file.size}-${idx}`}
                            className="inline-flex items-center gap-1 rounded border border-[#d6d3d1] bg-[#f5f5f5] px-2 py-0.5 text-[11px] text-[#14213d]"
                          >
                            <span className="max-w-[140px] truncate">{file.name}</span>
                            <button
                              type="button"
                              onClick={() => handleRemovePendingAttachment(idx)}
                              aria-label={`Remove ${file.name}`}
                              className="ml-0.5 text-[#57534e] hover:text-red-700"
                            >
                              ×
                            </button>
                          </span>
                        ))}
                      </div>
                    )}
                    {attachmentInputError && (
                      <p role="alert" className="text-[11px] text-amber-800">
                        {attachmentInputError}
                      </p>
                    )}
                  </div>
                )}

                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    void handleSend()
                  }}
                  className="flex min-w-0 items-center gap-1.5"
                >
                  <input
                    ref={chatAttachmentInputRef}
                    type="file"
                    multiple
                    accept={EVIDENCE_INPUT_ACCEPT}
                    aria-label="Attach photos or PDF documents"
                    onChange={handleChatFilesSelected}
                    className="hidden"
                  />
                  <button
                    type="button"
                    onClick={() => chatAttachmentInputRef.current?.click()}
                    disabled={loading}
                    aria-label="Attach photos or PDF"
                    title="Attach photos or PDF receipt (up to 5 files, 10 MB each)"
                    className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[#e5e5e5] bg-white text-[#14213d] transition hover:border-[#fca311] hover:bg-[#fffbeb] disabled:opacity-45"
                  >
                    <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                      <path
                        d="M14.5 9.5 8.8 15.2a3.2 3.2 0 1 1-4.5-4.5l6.4-6.4a2.2 2.2 0 1 1 3.1 3.1l-6.4 6.4a1.1 1.1 0 1 1-1.6-1.6l5.7-5.7"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      />
                    </svg>
                  </button>
                  <input
                    type="text"
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    placeholder="Ask LokSuno Sahayak..."
                    className="min-w-0 flex-1 rounded-lg border border-[#e5e5e5] bg-[#f5f5f5] px-2.5 py-2 text-xs text-[#000000] placeholder:text-[#4b5563] focus:border-[#14213d] focus:bg-white focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => void handleToggleVoice()}
                    aria-label={recording ? 'Stop voice agent' : 'Start hands-free voice agent'}
                    className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border text-xs font-medium transition ${
                      recording
                        ? 'border-red-600 bg-red-600 text-white'
                        : 'border-[#e5e5e5] bg-white text-[#14213d] hover:border-[#fca311] hover:bg-[#fffbeb]'
                    }`}
                  >
                    {recording ? (
                      <svg viewBox="0 0 20 20" className="h-3.5 w-3.5" fill="currentColor" aria-hidden="true">
                        <rect x="5" y="5" width="10" height="10" rx="1.5" />
                      </svg>
                    ) : (
                      <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                        <rect x="7" y="2.5" width="6" height="9" rx="3" />
                        <path d="M4.5 9.5a5.5 5.5 0 0 0 11 0M10 15v2.5M7.5 17.5h5" strokeLinecap="round" />
                      </svg>
                    )}
                  </button>
                  <button
                    type="submit"
                    disabled={loading || (!input.trim() && pendingAttachments.length === 0)}
                    className="shrink-0 rounded-lg bg-[#14213d] px-3 py-2 text-xs font-semibold text-white transition hover:bg-[#1f325c] disabled:opacity-45"
                  >
                    Send
                  </button>
                </form>

                <div className="flex items-center justify-between text-[11px] text-[#4b5563]">
                  <button
                    type="button"
                    onClick={() => {
                      snapshotVoicePlaybackBeforeHide()
                      setShowHandoff(true)
                    }}
                    className="font-medium text-[#14213d] underline decoration-[#fca311] underline-offset-2 hover:text-[#000000]"
                  >
                    Talk to a person / Callback
                  </button>
                  <span>Emergency: 112</span>
                </div>
              </div>
            </>
          )}
        </section>
      )}

      {/* Minimal contextual Sahayak trigger (hidden when page provides a dedicated contextual button) */}
      {!hideLauncherButton && <MiniBotLauncher isOpen={isOpen} onClick={handleToggleOpen} />}
    </div>
  )
}
