import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { SupportMetricsPanel } from './SupportMetricsPanel'

describe('SupportMetricsPanel (A09)', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('renders observed citizen_support metrics and distinguishes queued requests from completed handoffs', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            domain: 'citizen_support',
            sessions_started: 4,
            questions_answered: 7,
            unanswered_questions: 1,
            clarification_requests: 1,
            rag_retrieval_success: 3,
            rag_retrieval_failure: 0,
            citation_coverage_ratio: 0.5,
            personal_tool_success: 2,
            personal_tool_failure: 0,
            human_support_requests: 2,
            completed_handoffs: 0,
            callback_requests: 1,
            provider_failures: 0,
            gemini_usage: 6,
            ollama_fallback_usage: 1,
            average_response_latency_ms: 210.5,
            language_usage: { en: 5, mr: 2 },
            voice_usage: 0,
            guided_tour_starts: 3,
            guided_tour_completions: 2,
            guided_tour_failures: 0,
            feedback_helpful: 4,
            feedback_not_helpful: 0,
            disclaimer:
              'Citizen support metrics only; never counts AI answers as resolved government grievances or queued tickets as completed human handoffs.',
          }),
          { status: 200 },
        ),
      ),
    )

    render(<SupportMetricsPanel authToken="rep-token" />)
    await waitFor(() => {
      expect(screen.getByText('Citizen Support AI Metrics (citizen_support)')).toBeInTheDocument()
    })
    expect(screen.getByText('Human Requests (Queued)')).toBeInTheDocument()
    expect(screen.getByText('Completed Handoffs')).toBeInTheDocument()
    expect(screen.getByText('Citation coverage: 50%')).toBeInTheDocument()
  })
})
