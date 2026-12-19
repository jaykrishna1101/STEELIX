import React, { useEffect, useState } from 'react'

export interface SupportMetricsData {
  domain: string
  sessions_started: number
  questions_answered: number
  unanswered_questions: number
  clarification_requests: number
  rag_retrieval_success: number
  rag_retrieval_failure: number
  citation_coverage_ratio: number
  personal_tool_success: number
  personal_tool_failure: number
  human_support_requests: number
  completed_handoffs: number
  callback_requests: number
  provider_failures: number
  gemini_usage: number
  ollama_fallback_usage: number
  average_response_latency_ms: number
  language_usage: Record<string, number>
  voice_usage: number
  guided_tour_starts: number
  guided_tour_completions: number
  guided_tour_failures: number
  feedback_helpful: number
  feedback_not_helpful: number
  disclaimer: string
}

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ||
  'http://127.0.0.1:8000'

export const SupportMetricsPanel: React.FC<{ authToken: string }> = ({ authToken }) => {
  const [metrics, setMetrics] = useState<SupportMetricsData | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    void fetch(`${API_BASE}/api/v1/ai/support/metrics`, {
      headers: { Authorization: `Bearer ${authToken}` },
    })
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        return (await res.json()) as SupportMetricsData
      })
      .then((data) => {
        if (!cancelled) setMetrics(data)
      })
      .catch(() => {
        if (!cancelled) setError('Unable to load citizen_support metrics (representative role required).')
      })
    return () => {
      cancelled = true
    }
  }, [authToken])

  if (error) {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-xs text-red-800">
        {error}
      </div>
    )
  }

  if (!metrics) {
    return <p className="text-xs text-[var(--ls-muted)]">Loading support metrics...</p>
  }

  const cards = [
    { label: 'Sessions', value: metrics.sessions_started },
    { label: 'Questions Answered', value: metrics.questions_answered },
    { label: 'Human Requests (Queued)', value: metrics.human_support_requests },
    { label: 'Completed Handoffs', value: metrics.completed_handoffs },
    { label: 'Callback Requests', value: metrics.callback_requests },
    { label: 'Gemini Turns', value: metrics.gemini_usage },
    { label: 'Ollama Fallback Turns', value: metrics.ollama_fallback_usage },
    { label: 'Guided Tours Started', value: metrics.guided_tour_starts },
    { label: 'Avg Latency (ms)', value: metrics.average_response_latency_ms },
  ]

  return (
    <section aria-label="Citizen Support Metrics" className="space-y-3 rounded-lg border border-[var(--ls-border)] bg-white p-4">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold text-[#14532d]">
          Citizen Support AI Metrics ({metrics.domain})
        </h2>
        <span className="text-xs text-[var(--ls-muted)]">
          Citation coverage: {Math.round(metrics.citation_coverage_ratio * 100)}%
        </span>
      </div>
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
        {cards.map((c) => (
          <div key={c.label} className="rounded border border-[var(--ls-border)] bg-stone-50 p-2.5">
            <div className="text-[11px] text-[var(--ls-muted)]">{c.label}</div>
            <div className="text-base font-semibold tabular-nums text-[var(--ls-ink)]">{c.value}</div>
          </div>
        ))}
      </div>
      <p className="text-[11px] text-[var(--ls-muted)]">{metrics.disclaimer}</p>
    </section>
  )
}
