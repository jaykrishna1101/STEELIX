import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { CitizenSupportCompanion } from './CitizenSupportCompanion'
import type * as VoiceAgentModule from './voiceAgent'

let capturedVoiceCallbacks: Parameters<typeof VoiceAgentModule.createHandsFreeVoiceAgent>[0] | null =
  null

vi.mock('./voiceAgent', () => ({
  createHandsFreeVoiceAgent: vi.fn(
    async (callbacks: Parameters<typeof VoiceAgentModule.createHandsFreeVoiceAgent>[0]) => {
      capturedVoiceCallbacks = callbacks
      callbacks.onStatusChange?.('listening')
      return {
        pause: vi.fn(),
        resume: vi.fn(),
        destroy: vi.fn(async () => {}),
      }
    },
  ),
}))

function installMediaElementPlaybackMock() {
  const mediaState = new WeakMap<
    HTMLMediaElement,
    { currentTime: number; duration: number; paused: boolean; ended: boolean }
  >()
  const getState = (el: HTMLMediaElement) => {
    let s = mediaState.get(el)
    if (!s) {
      s = { currentTime: 0, duration: 10, paused: true, ended: false }
      mediaState.set(el, s)
    }
    return s
  }

  const origCurrentTime = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'currentTime')
  const origDuration = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'duration')
  const origEnded = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'ended')

  Object.defineProperty(HTMLMediaElement.prototype, 'currentTime', {
    configurable: true,
    get() {
      return getState(this as HTMLMediaElement).currentTime
    },
    set(val: number) {
      getState(this as HTMLMediaElement).currentTime = val
    },
  })
  Object.defineProperty(HTMLMediaElement.prototype, 'duration', {
    configurable: true,
    get() {
      return getState(this as HTMLMediaElement).duration
    },
  })
  Object.defineProperty(HTMLMediaElement.prototype, 'ended', {
    configurable: true,
    get() {
      return getState(this as HTMLMediaElement).ended
    },
  })

  const playMock = vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(function (
    this: HTMLMediaElement,
  ) {
    getState(this).paused = false
    return Promise.resolve()
  })
  const pauseMock = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(function (
    this: HTMLMediaElement,
  ) {
    getState(this).paused = true
  })
  vi.spyOn(HTMLMediaElement.prototype, 'load').mockImplementation(() => {})

  return {
    getState,
    playMock,
    pauseMock,
    restore() {
      if (origCurrentTime) {
        Object.defineProperty(HTMLMediaElement.prototype, 'currentTime', origCurrentTime)
      }
      if (origDuration) {
        Object.defineProperty(HTMLMediaElement.prototype, 'duration', origDuration)
      }
      if (origEnded) {
        Object.defineProperty(HTMLMediaElement.prototype, 'ended', origEnded)
      }
    },
  }
}

function stubVoiceFetch(voicePayload: Record<string, unknown>) {
  const fetchMock = vi.fn(async (url: RequestInfo | URL) => {
    const urlStr = String(url)
    if (urlStr.endsWith('/sessions')) {
      return new Response(
        JSON.stringify({
          session_id: '11111111-1111-1111-1111-111111111111',
          owner_type: 'anonymous',
          preferred_language: 'en',
          anonymous_session_token: 'anon-tok-123',
          expires_at: '2026-12-01T23:00:00Z',
          messages: [],
        }),
        { status: 201 },
      )
    }
    if (urlStr.endsWith('/voice/turn')) {
      return new Response(JSON.stringify(voicePayload), { status: 200 })
    }
    return new Response('{}', { status: 404 })
  })
  vi.stubGlobal('fetch', fetchMock)
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: {
      getUserMedia: vi.fn(async () => ({ getTracks: () => [] })),
    },
  })
}

describe('CitizenSupportCompanion (A07)', () => {
  beforeEach(() => {
    window.sessionStorage.clear()
    window.history.replaceState({}, '', '/?view=my_grievances')
  })

  afterEach(() => {
    cleanup()
    capturedVoiceCallbacks = null
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('expands, sends message via real API contract, preserves conversation on minimise/reopen, and handles human handoff consent', async () => {
    const fetchMock = vi.fn(async (url: RequestInfo | URL) => {
      const urlStr = String(url)
      if (urlStr.endsWith('/sessions')) {
        return new Response(
          JSON.stringify({
            session_id: '11111111-1111-1111-1111-111111111111',
            owner_type: 'anonymous',
            preferred_language: 'en',
            anonymous_session_token: 'anon-tok-123',
            expires_at: '2026-12-01T23:00:00Z',
            messages: [],
          }),
          { status: 201 },
        )
      }
      if (urlStr.endsWith('/messages')) {
        return new Response(
          JSON.stringify({
            message_id: '22222222-2222-2222-2222-222222222222',
            session_id: '11111111-1111-1111-1111-111111111111',
            intent: 'support.app_navigation',
            confidence_band: 'high',
            clarification_needed: false,
            reply: 'Open My Grievances and click Download PDF.',
            language: 'en',
            citations: [
              {
                document_id: 'guide-tracking-and-receipts',
                title: 'LokSuno Citizen Guide: Tracking Grievances & PDF Receipts',
                citation_label: 'Guide v2.0',
                source_origin: 'loksuno_application',
                source_url_or_route: '/?view=my_grievances',
              },
            ],
            suggested_actions: [
              { topic_id: 'my_grievances', label: 'My Grievances', route: '/?view=my_grievances' },
            ],
            tool_executions: [],
            emergency_bypass_triggered: false,
            handoff_recommended: false,
            provider_used: 'gemini',
            model_used: 'gemini-3.5-flash-lite',
            fallback_used: false,
            trace_id: 'tr_123',
          }),
          { status: 200 },
        )
      }
      if (urlStr.endsWith('/handoff')) {
        return new Response(
          JSON.stringify({
            ticket_id: '33333333-3333-3333-3333-333333333333',
            session_id: '11111111-1111-1111-1111-111111111111',
            request_type: 'human_handoff',
            status: 'QUEUED',
            summary: 'Citizen requested help',
            preferred_language: 'en',
            honest_status_note: 'Human support request queued.',
            created_at: '2026-12-01T21:00:00Z',
            updated_at: '2026-12-01T21:00:00Z',
          }),
          { status: 201 },
        )
      }
      return new Response('{}', { status: 404 })
    })
    vi.stubGlobal('fetch', fetchMock)

    render(<CitizenSupportCompanion />)

    // Launcher opens companion
    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    expect(screen.getByText('My Grievances')).toBeInTheDocument()
    expect(screen.getByText('Explain my grievance status')).toBeInTheDocument()

    // Send a message
    const input = screen.getByPlaceholderText('Ask LokSuno Sahayak...')
    fireEvent.change(input, { target: { value: 'How do I download my receipt?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => {
      expect(screen.getByText('Open My Grievances and click Download PDF.')).toBeInTheDocument()
    })
    expect(
      screen.getByText('Source: LokSuno Citizen Guide: Tracking Grievances & PDF Receipts'),
    ).toBeInTheDocument()

    // Minimise & reopen preserves conversation
    fireEvent.click(screen.getByRole('button', { name: /Minimise assistant/i }))
    expect(screen.queryByPlaceholderText('Ask LokSuno Sahayak...')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    expect(screen.getByText('Open My Grievances and click Download PDF.')).toBeInTheDocument()

    // Human support requires explicit consent
    fireEvent.click(screen.getByRole('button', { name: /Talk to a person/i }))
    fireEvent.click(screen.getByRole('button', { name: 'Join Human Support Queue' }))
    expect(
      screen.getByText('Please confirm consent to share your conversation summary.'),
    ).toBeInTheDocument()

    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: 'Join Human Support Queue' }))
    await waitFor(() => {
      expect(screen.getByText('Status: QUEUED')).toBeInTheDocument()
    })
  })

  it('does not replay finished audio when Sahayak is closed and reopened', async () => {
    const mediaMock = installMediaElementPlaybackMock()
    stubVoiceFetch({
      transcript: 'Where is my complaint?',
      detected_language: 'en',
      needs_confirmation: false,
      assistant_reply: 'Your complaint is under review.',
      intent: 'support.status',
      audio_base64: 'AAAA',
      audio_content_type: 'audio/mp3',
      tts_status: 'synthesized',
    })

    try {
      const { container } = render(<CitizenSupportCompanion />)
      fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
      fireEvent.click(screen.getByRole('button', { name: /Start hands-free voice agent/i }))

      await waitFor(() => {
        expect(capturedVoiceCallbacks).not.toBeNull()
      })

      await act(async () => {
        await capturedVoiceCallbacks!.onUserUtterance(new Blob(['wav'], { type: 'audio/wav' }))
      })

      await waitFor(() => {
        expect(screen.getByText('Your complaint is under review.')).toBeInTheDocument()
      })
      const audio = container.querySelector('audio') as HTMLAudioElement | null
      expect(audio).not.toBeNull()
      await waitFor(() => {
        expect(mediaMock.playMock).toHaveBeenCalledTimes(1)
      })

      // Mark audio finished naturally
      mediaMock.getState(audio!).currentTime = 10
      mediaMock.getState(audio!).ended = true
      fireEvent.ended(audio!)

      // Close via launcher/minimise and reopen -> stays quiet
      mediaMock.playMock.mockClear()
      mediaMock.pauseMock.mockClear()
      fireEvent.click(screen.getByRole('button', { name: /Minimise assistant/i }))
      fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))

      expect(screen.getByText('Your complaint is under review.')).toBeInTheDocument()
      expect(mediaMock.playMock).not.toHaveBeenCalled()
    } finally {
      mediaMock.restore()
    }
  })

  it('resumes only remaining audio from paused timestamp when reopened mid-message, then stays quiet after completion', async () => {
    const mediaMock = installMediaElementPlaybackMock()
    stubVoiceFetch({
      transcript: 'Check status',
      detected_language: 'en',
      needs_confirmation: false,
      assistant_reply: 'Open My Grievances and view the timeline.',
      intent: 'support.status',
      audio_base64: 'AAAA',
      audio_content_type: 'audio/mp3',
      tts_status: 'synthesized',
    })

    try {
      const { container } = render(<CitizenSupportCompanion />)
      fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
      fireEvent.click(screen.getByRole('button', { name: /Start hands-free voice agent/i }))

      await waitFor(() => {
        expect(capturedVoiceCallbacks).not.toBeNull()
      })

      await act(async () => {
        await capturedVoiceCallbacks!.onUserUtterance(new Blob(['wav'], { type: 'audio/wav' }))
      })

      await waitFor(() => {
        expect(mediaMock.playMock).toHaveBeenCalledTimes(1)
      })
      const firstAudio = container.querySelector('audio') as HTMLAudioElement
      fireEvent.loadedMetadata(firstAudio)
      mediaMock.getState(firstAudio).currentTime = 4
      fireEvent.timeUpdate(firstAudio)

      // Minimise mid-playback -> pauses at 4s
      fireEvent.click(screen.getByRole('button', { name: /Minimise assistant/i }))
      expect(mediaMock.pauseMock).toHaveBeenCalled()

      // Reopen via launcher -> resumes from 4s on new audio element
      mediaMock.playMock.mockClear()
      fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))

      const resumedAudio = container.querySelector('audio') as HTMLAudioElement
      fireEvent.loadedMetadata(resumedAudio)
      await waitFor(() => {
        expect(mediaMock.playMock).toHaveBeenCalledTimes(1)
      })
      expect(mediaMock.getState(resumedAudio).currentTime).toBe(4)

      // Complete playback, then close & reopen again -> quiet
      mediaMock.getState(resumedAudio).currentTime = 10
      mediaMock.getState(resumedAudio).ended = true
      fireEvent.ended(resumedAudio)

      mediaMock.playMock.mockClear()
      fireEvent.click(screen.getByRole('button', { name: /Close LokSuno Support Assistant/i }))
      fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
      expect(mediaMock.playMock).not.toHaveBeenCalled()
    } finally {
      mediaMock.restore()
    }
  })

  it('resumes only unspoken speechSynthesis text when reopened mid-utterance, and stays quiet after finishing', async () => {
    const utterances: Array<{
      text: string
      lang: string
      onboundary: ((ev: { charIndex: number }) => void) | null
      onend: (() => void) | null
      onerror: (() => void) | null
    }> = []

    class MockSpeechSynthesisUtterance {
      text: string
      lang = ''
      rate = 1
      onboundary: ((ev: { charIndex: number }) => void) | null = null
      onend: (() => void) | null = null
      onerror: (() => void) | null = null
      constructor(text: string) {
        this.text = text
      }
    }

    const speakMock = vi.fn((u: MockSpeechSynthesisUtterance) => {
      utterances.push(u)
    })
    const cancelMock = vi.fn()
    vi.stubGlobal('SpeechSynthesisUtterance', MockSpeechSynthesisUtterance)
    Object.defineProperty(window, 'speechSynthesis', {
      configurable: true,
      value: {
        speak: speakMock,
        cancel: cancelMock,
        speaking: true,
      },
    })

    const fullReply = 'Open My Grievances and click Download PDF.'
    stubVoiceFetch({
      transcript: 'How do I download receipt?',
      detected_language: 'en',
      needs_confirmation: false,
      assistant_reply: fullReply,
      intent: 'support.app_navigation',
      audio_base64: null,
      audio_content_type: null,
      tts_status: 'pending_activation',
    })

    render(<CitizenSupportCompanion />)
    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    fireEvent.click(screen.getByRole('button', { name: /Start hands-free voice agent/i }))

    await waitFor(() => {
      expect(capturedVoiceCallbacks).not.toBeNull()
    })

    await act(async () => {
      await capturedVoiceCallbacks!.onUserUtterance(new Blob(['wav'], { type: 'audio/wav' }))
    })

    await waitFor(() => {
      expect(speakMock).toHaveBeenCalledTimes(1)
    })
    expect(utterances[0].text).toBe(fullReply)

    // Advance speech partially before closing Sahayak
    utterances[0].onboundary?.({ charIndex: 18 })

    fireEvent.click(screen.getByRole('button', { name: /Minimise assistant/i }))
    expect(cancelMock).toHaveBeenCalled()

    // Reopen -> speaks only the remaining unspoken tail
    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    await waitFor(() => {
      expect(speakMock).toHaveBeenCalledTimes(2)
    })
    expect(utterances[1].text.length).toBeLessThan(fullReply.length)
    expect(fullReply.endsWith(utterances[1].text)).toBe(true)
    expect(utterances[1].text).toContain('Download PDF.')

    // Finish the resumed utterance, close and reopen again -> quiet
    utterances[1].onend?.()
    fireEvent.click(screen.getByRole('button', { name: /Minimise assistant/i }))
    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    expect(speakMock).toHaveBeenCalledTimes(2)
  })
})
