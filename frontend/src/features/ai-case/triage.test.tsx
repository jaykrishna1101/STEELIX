import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { TriageRecommendationPanel } from './TriageRecommendationPanel'
import type { TriageRecommendationResult } from './contracts'

describe('B04 TriageRecommendationPanel', () => {
  it('displays human review banner when confidence is low or ambiguous', () => {
    const rec: TriageRecommendationResult = {
      draft_or_grievance_id: 'draft-1',
      recommended_category_id: 'CAT-ROADS-01',
      recommended_subcategory: 'Road Surface Damage',
      recommended_department_code: 'DEPT-ROADS',
      recommended_jurisdiction_code: 'NANDED-CENTRAL',
      recommended_priority: 'MEDIUM',
      urgency_rationale: 'Case spans multiple categories; human triage review recommended.',
      missing_details: [],
      service_guidelines: [],
      confidence: 0.52,
      confidence_band: 'low',
      catalogue_validated: true,
      requires_human_review: true,
      is_autonomous_assignment: false,
    }

    render(
      <LocaleProvider>
        <TriageRecommendationPanel recommendation={rec} />
      </LocaleProvider>,
    )

    expect(screen.getByText('AI Triage & Routing Recommendation')).toBeInTheDocument()
    expect(screen.getByText(/Flagged for human triage review/i)).toBeInTheDocument()
    expect(screen.getByText('DEPT-ROADS')).toBeInTheDocument()
  })
})
