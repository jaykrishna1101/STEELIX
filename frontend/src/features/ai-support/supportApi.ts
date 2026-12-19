import type { SafePageObservation } from './pageObserver'
import type {
  ClientSupportContext,
  DynamicGuideAction,
  GuidanceSessionState,
  HandoffTicketResponse,
  PageContext,
  SupportedLocale,
  SupportMessageResponse,
  SupportSessionResponse,
  VoiceTurnResponse,
} from './supportTypes'

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ||
  'http://127.0.0.1:8000'

function buildHeaders(
  authToken?: string | null,
  anonToken?: string | null,
  isJson = true,
): Record<string, string> {
  const headers: Record<string, string> = {}
  if (isJson) {
    headers['Content-Type'] = 'application/json'
  }
  if (authToken) {
    headers['Authorization'] = `Bearer ${authToken}`
  }
  if (anonToken) {
    headers['X-Support-Session-Token'] = anonToken
  }
  return headers
}

async function fetchWithLatencyTolerance(
  input: string,
  init: RequestInit,
  timeoutMs = 45000,
): Promise<Response> {
  const transientStatuses = new Set([502, 503, 504])
  let lastError: unknown = null

  for (let attempt = 0; attempt < 2; attempt++) {
    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null
    const timer = controller ? window.setTimeout(() => controller.abort(), timeoutMs) : null
    try {
      const res = await fetch(input, controller ? { ...init, signal: controller.signal } : init)
      if (transientStatuses.has(res.status) && attempt === 0) {
        await new Promise((r) => window.setTimeout(r, 600))
        continue
      }
      return res
    } catch (err) {
      lastError = err
      if (attempt === 0) {
        await new Promise((r) => window.setTimeout(r, 600))
        continue
      }
    } finally {
      if (timer !== null) window.clearTimeout(timer)
    }
  }
  throw lastError instanceof Error
    ? lastError
    : new Error('Network request timed out waiting for the support service.')
}

async function parseJsonOrThrow<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const text = await res.text().catch(() => '')
    if (text) {
      try {
        const parsed = JSON.parse(text) as {
          detail?: string | { user_message?: string; error_code?: string }
        }
        if (typeof parsed.detail === 'string' && parsed.detail.trim()) {
          throw new Error(parsed.detail)
        }
        if (parsed.detail && typeof parsed.detail === 'object' && parsed.detail.user_message) {
          throw new Error(parsed.detail.user_message)
        }
      } catch (inner) {
        if (inner instanceof Error && !inner.message.includes('JSON')) {
          throw inner
        }
      }
    }
    throw new Error(text || `Support service error (HTTP ${res.status}).`)
  }
  return (await res.json()) as T
}

export async function createSupportSession(
  preferredLanguage: SupportedLocale,
  authToken?: string | null,
): Promise<SupportSessionResponse> {
  const res = await fetch(`${API_BASE}/api/v1/ai/support/sessions`, {
    method: 'POST',
    headers: buildHeaders(authToken),
    body: JSON.stringify({ preferred_language: preferredLanguage }),
  })
  return parseJsonOrThrow<SupportSessionResponse>(res)
}

export async function resumeSupportSession(
  sessionId: string,
  authToken?: string | null,
  anonToken?: string | null,
): Promise<SupportSessionResponse> {
  const res = await fetch(`${API_BASE}/api/v1/ai/support/sessions/${sessionId}`, {
    method: 'GET',
    headers: buildHeaders(authToken, anonToken, false),
  })
  return parseJsonOrThrow<SupportSessionResponse>(res)
}

export async function sendSupportMessage(
  sessionId: string,
  content: string,
  languageHint: SupportedLocale,
  pageContext: PageContext,
  authToken?: string | null,
  anonToken?: string | null,
  pageObservation?: SafePageObservation | null,
  clientContext?: ClientSupportContext | null,
): Promise<SupportMessageResponse> {
  const res = await fetchWithLatencyTolerance(
    `${API_BASE}/api/v1/ai/support/sessions/${sessionId}/messages`,
    {
      method: 'POST',
      headers: buildHeaders(authToken, anonToken),
      body: JSON.stringify({
        content,
        language_hint: languageHint,
        page_context: pageContext,
        ...(pageObservation ? { page_observation: pageObservation } : {}),
        ...(clientContext ? { client_context: clientContext } : {}),
      }),
    },
    45000,
  )
  return parseJsonOrThrow<SupportMessageResponse>(res)
}

export async function sendSupportMessageWithAttachments(
  sessionId: string,
  content: string,
  files: File[],
  languageHint: SupportedLocale,
  pageContext: PageContext,
  authToken?: string | null,
  anonToken?: string | null,
  pageObservation?: SafePageObservation | null,
  clientContext?: ClientSupportContext | null,
): Promise<SupportMessageResponse> {
  const form = new FormData()
  form.append('content', content)
  form.append('language_hint', languageHint)
  form.append('page_context_json', JSON.stringify(pageContext))
  if (pageObservation) {
    form.append('page_observation_json', JSON.stringify(pageObservation))
  }
  if (clientContext) {
    form.append('client_context_json', JSON.stringify(clientContext))
  }
  for (const file of files) {
    form.append('files', file)
  }

  const res = await fetchWithLatencyTolerance(
    `${API_BASE}/api/v1/ai/support/sessions/${sessionId}/messages/with-attachments`,
    {
      method: 'POST',
      headers: buildHeaders(authToken, anonToken, false),
      body: form,
    },
    60000,
  )
  return parseJsonOrThrow<SupportMessageResponse>(res)
}

export async function observeGuidanceProgress(
  sessionId: string,
  pageObservation: SafePageObservation,
  authToken?: string | null,
  anonToken?: string | null,
  userActionHint?: string,
): Promise<{
  guidance_state: GuidanceSessionState
  dynamic_guide_action?: DynamicGuideAction | null
  replan_needed: boolean
}> {
  const res = await fetchWithLatencyTolerance(
    `${API_BASE}/api/v1/ai/support/sessions/${sessionId}/guidance/observe`,
    {
      method: 'POST',
      headers: buildHeaders(authToken, anonToken),
      body: JSON.stringify({
        page_observation: pageObservation,
        ...(userActionHint ? { user_action_hint: userActionHint } : {}),
      }),
    },
    25000,
  )
  return parseJsonOrThrow(res)
}

export async function controlGuidanceSession(
  sessionId: string,
  action: 'pause' | 'resume' | 'cancel' | 'clear',
  authToken?: string | null,
  anonToken?: string | null,
): Promise<GuidanceSessionState> {
  const res = await fetch(
    `${API_BASE}/api/v1/ai/support/sessions/${sessionId}/guidance/control`,
    {
      method: 'POST',
      headers: buildHeaders(authToken, anonToken),
      body: JSON.stringify({ action }),
    },
  )
  return parseJsonOrThrow<GuidanceSessionState>(res)
}

export async function requestHumanHandoff(
  payload: {
    session_id: string
    consent_to_share_summary: boolean
    summary?: string
    preferred_language: SupportedLocale
    idempotency_key: string
  },
  authToken?: string | null,
  anonToken?: string | null,
): Promise<HandoffTicketResponse> {
  const res = await fetch(`${API_BASE}/api/v1/ai/support/handoff`, {
    method: 'POST',
    headers: buildHeaders(authToken, anonToken),
    body: JSON.stringify(payload),
  })
  return parseJsonOrThrow<HandoffTicketResponse>(res)
}

export async function requestCallback(
  payload: {
    session_id: string
    consent_to_share_summary: boolean
    contact_phone_or_hint: string
    preferred_time_window: 'MORNING_9_12' | 'AFTERNOON_12_16' | 'EVENING_16_19' | 'ANYTIME'
    preferred_language: SupportedLocale
    topic_summary?: string
    idempotency_key: string
  },
  authToken?: string | null,
  anonToken?: string | null,
): Promise<HandoffTicketResponse> {
  const res = await fetch(`${API_BASE}/api/v1/ai/support/callback`, {
    method: 'POST',
    headers: buildHeaders(authToken, anonToken),
    body: JSON.stringify(payload),
  })
  return parseJsonOrThrow<HandoffTicketResponse>(res)
}

export async function cancelHandoffTicket(
  ticketId: string,
  authToken?: string | null,
  anonToken?: string | null,
): Promise<HandoffTicketResponse> {
  const res = await fetch(`${API_BASE}/api/v1/ai/support/handoff/${ticketId}/cancel`, {
    method: 'POST',
    headers: buildHeaders(authToken, anonToken),
    body: JSON.stringify({}),
  })
  return parseJsonOrThrow<HandoffTicketResponse>(res)
}

export async function sendVoiceTurn(
  sessionId: string,
  options: {
    audioBlob?: Blob
    confirmedTranscript?: string
    pageObservation?: SafePageObservation | null
    clientContext?: ClientSupportContext | null
  },
  authToken?: string | null,
  anonToken?: string | null,
): Promise<VoiceTurnResponse> {
  const form = new FormData()
  if (options.audioBlob) {
    const ext = options.audioBlob.type.includes('wav') ? 'wav' : 'webm'
    form.append('audio', options.audioBlob, `speech.${ext}`)
  }
  if (options.confirmedTranscript) {
    form.append('confirmed_transcript', options.confirmedTranscript)
  }
  if (options.pageObservation) {
    form.append('page_observation_json', JSON.stringify(options.pageObservation))
  }
  if (options.clientContext) {
    form.append('client_context_json', JSON.stringify(options.clientContext))
  }
  const res = await fetchWithLatencyTolerance(
    `${API_BASE}/api/v1/ai/support/sessions/${sessionId}/voice/turn`,
    {
      method: 'POST',
      headers: buildHeaders(authToken, anonToken, false),
      body: form,
    },
    60000,
  )
  return parseJsonOrThrow<VoiceTurnResponse>(res)
}
