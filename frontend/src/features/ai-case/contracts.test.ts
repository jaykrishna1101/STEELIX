import { describe, expect, it } from 'vitest'
import {
  HUMAN_REVIEW_CONFIDENCE_THRESHOLD,
  requiresHumanReview,
  type CaseMetricsEvent,
} from './contracts'

describe('B00 Case Intelligence Frontend Contracts', () => {
  it('enforces human review threshold and sensitivity rule', () => {
    expect(HUMAN_REVIEW_CONFIDENCE_THRESHOLD).toBe(0.7)
    expect(requiresHumanReview(0.65)).toBe(true)
    expect(requiresHumanReview(0.75)).toBe(false)
    expect(requiresHumanReview(0.99, true)).toBe(true)
  })

  it('constrains CaseMetricsEvent domain to case_operations', () => {
    const evt: CaseMetricsEvent = {
      event_id: 'evt-1',
      domain: 'case_operations',
      event_type: 'draft_created',
      occurred_at: new Date().toISOString(),
      outcome: 'success',
      trace_id: 'trace-1',
      model_version: 'gemini-2.5-flash',
      latency_ms: 15,
      safe_dimensions: { language: 'en' },
    }
    expect(evt.domain).toBe('case_operations')
  })
})
