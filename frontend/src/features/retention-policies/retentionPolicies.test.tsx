import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect } from 'vitest'
import { RetentionPolicyDashboard } from './RetentionPolicyDashboard'
import type { RetentionPoliciesListResponse } from './types'

const mockData: RetentionPoliciesListResponse = {
  active_holds_count: 3,
  policies: [
    {
      data_category: 'EVIDENCE_ATTACHMENTS',
      retention_days: 1095,
      retention_years_approx: 3.0,
      action_on_expiry: 'SOFT_DELETE',
      is_active: true,
      legal_basis: 'DPDP Storage Limitation',
    },
    {
      data_category: 'AUDIT_LOGS',
      retention_days: 3650,
      retention_years_approx: 10.0,
      action_on_expiry: 'IMMUTABLE_PRESERVE',
      is_active: true,
      legal_basis: 'CAG Audit Regulations',
    },
  ],
}

describe('RetentionPolicyDashboard', () => {
  it('renders fallback when no policies data provided', () => {
    render(<RetentionPolicyDashboard initialData={null} />)
    expect(screen.getByText(/no retention policies configured/i)).toBeInTheDocument()
  })

  it('renders KPI metrics, policy schedules table, and simulation controls', () => {
    render(<RetentionPolicyDashboard initialData={mockData} />)

    expect(screen.getByTestId('retention-policy-dashboard')).toBeInTheDocument()
    expect(screen.getByText(/data retention & statutory archival dashboard/i)).toBeInTheDocument()
    expect(screen.getAllByText('EVIDENCE_ATTACHMENTS')[0]).toBeInTheDocument()
    expect(screen.getByText('AUDIT_LOGS')).toBeInTheDocument()
    expect(screen.getByText('3')).toBeInTheDocument() // active holds count

    // Simulation buttons exist
    const simBtn = screen.getByRole('button', { name: /simulate \(dry-run\)/i })
    expect(simBtn).toBeInTheDocument()
    fireEvent.click(simBtn)

    expect(screen.getByRole('button', { name: /execute archival/i })).toBeInTheDocument()
  })
})
