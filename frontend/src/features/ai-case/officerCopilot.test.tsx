import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { OfficerCopilotPanel } from './OfficerCopilotPanel'
import type { OfficerCopilotBrief } from './contracts'

describe('B06 OfficerCopilotPanel', () => {
  it('renders investigation checklist and draft-only citizen reply', () => {
    const brief: OfficerCopilotBrief = {
      grievance_id: 'grv-500',
      case_summary: 'Water main burst near school.',
      timeline_summary: 'Submitted -> Assigned',
      key_facts: ['Department: DEPT-WATER'],
      unanswered_questions: [],
      investigation_checklist: ['Dispatch valve technician within 4 hours.'],
      sop_references: ['SOP-WATER-01'],
      draft_citizen_reply: 'Dear Citizen, your grievance is under active review.',
      is_draft_only: true,
    }

    render(
      <LocaleProvider>
        <OfficerCopilotPanel brief={brief} />
      </LocaleProvider>,
    )

    expect(screen.getByText('Officer Investigation Copilot')).toBeInTheDocument()
    expect(screen.getByText(/Dispatch valve technician/i)).toBeInTheDocument()
    expect(screen.getByText(/Draft Only/i)).toBeInTheDocument()
  })
})
