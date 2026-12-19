import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { ConversationalDraftStudio } from './ConversationalDraftStudio'
import * as aiCaseApi from './api'

describe('B03 ConversationalDraftStudio', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('prepares editable draft and requires explicit confirmation button to submit', async () => {
    vi.spyOn(aiCaseApi, 'prepareCaseDraft').mockResolvedValue({
      draft_id: 'draft-001',
      citizen_user_id: 'cit-1',
      language_code: 'en',
      title: 'Water supply or pipeline leakage issue',
      description: 'Pipe leaking near bus stand',
      suggested_category_id: 'CAT-WATER-01',
      suggested_priority: 'HIGH',
      location: { citizen_confirmed: false },
      evidence_ids: [],
      evidence_summaries: [],
      missing_info_prompts: ['Please confirm the street address or map pin for this issue.'],
      field_states: { title: 'suggested' },
      requires_explicit_submission: true,
      is_submitted: false,
    })

    vi.spyOn(aiCaseApi, 'submitCaseDraftExplicitly').mockResolvedValue({
      draft_id: 'draft-001',
      grievance_id: '11111111-1111-4111-8111-111111111111',
      grievance_reference: 'LS-2026-9A8B7C6D',
      status: 'SUBMITTED',
    })

    render(
      <LocaleProvider>
        <ConversationalDraftStudio />
      </LocaleProvider>,
    )

    fireEvent.change(screen.getByLabelText(/Describe Your Issue/i), {
      target: { value: 'Pipe leaking near bus stand, that looks good' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Prepare AI Draft/i }))

    await waitFor(() => {
      expect(screen.getByDisplayValue('Water supply or pipeline leakage issue')).toBeInTheDocument()
    })
    expect(screen.queryByText(/LS-2026-9A8B7C6D/)).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Confirm & Submit Grievance/i }))

    await waitFor(() => {
      expect(screen.getByText(/LS-2026-9A8B7C6D/)).toBeInTheDocument()
    })
  })
})
