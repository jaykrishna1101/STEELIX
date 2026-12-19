import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from './api'
import { AdminKnowledgePanel } from './components/AdminKnowledgePanel'
import { OfficerKnowledgeCitationsPanel } from './components/OfficerKnowledgeCitationsPanel'
import { RelatedIncidentsReviewPanel } from './components/RelatedIncidentsReviewPanel'

vi.mock('./api', async () => {
  const actual = await vi.importActual<typeof import('./api')>('./api')
  return {
    ...actual,
    fetchAdminKnowledgeSources: vi.fn(),
    createAdminKnowledgeSource: vi.fn(),
    revokeAdminKnowledgeSource: vi.fn(),
    reindexAdminKnowledgeSources: vi.fn(),
    fetchStaffKnowledgeSources: vi.fn(),
    retrieveStaffKnowledgeCitations: vi.fn(),
    fetchStaffIncidentsOverview: vi.fn(),
    detectStaffRelatedIncidents: vi.fn(),
    proposeStaffIncidentLink: vi.fn(),
    decideStaffIncidentLink: vi.fn(),
  }
})

describe('Phase 6 Department Knowledge RAG & Related-Incident UI', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('creates, indexes, and revokes department knowledge sources in AdminKnowledgePanel', async () => {
    vi.mocked(api.fetchAdminKnowledgeSources).mockResolvedValue([])
    vi.mocked(api.createAdminKnowledgeSource).mockResolvedValue({
      id: 'src-1',
      department_id: 'dept-water',
      department_code: 'WATER',
      department_name: 'Water Supply',
      jurisdiction_id: null,
      jurisdiction_name: null,
      source_key: 'water-valve-sop',
      title: 'Main Valve SOP',
      source_type: 'procedure',
      content_body: 'Close main isolation valve within 4 hours.',
      content_sha256: 'abc',
      version: 1,
      effective_from: null,
      effective_to: null,
      retention_until: null,
      access_classification: 'department_private',
      cross_department_readable: false,
      ingestion_status: 'indexed',
      embedding_model: 'gemini-embedding-001',
      embedding_version: 'v1beta',
      embedding_dimensions: 768,
      chunk_count: 1,
      is_active: true,
      revoked_at: null,
      deleted_at: null,
      last_indexed_at: '2026-12-04T15:30:00Z',
      last_error_code: null,
      last_error_detail: null,
      created_at: '2026-12-04T15:30:00Z',
      updated_at: '2026-12-04T15:30:00Z',
    })
    vi.mocked(api.revokeAdminKnowledgeSource).mockResolvedValue({
      id: 'src-1',
      department_id: 'dept-water',
      department_code: 'WATER',
      department_name: 'Water Supply',
      jurisdiction_id: null,
      jurisdiction_name: null,
      source_key: 'water-valve-sop',
      title: 'Main Valve SOP',
      source_type: 'procedure',
      content_body: 'Close main isolation valve within 4 hours.',
      content_sha256: 'abc',
      version: 2,
      effective_from: null,
      effective_to: null,
      retention_until: null,
      access_classification: 'department_private',
      cross_department_readable: false,
      ingestion_status: 'revoked',
      embedding_model: 'gemini-embedding-001',
      embedding_version: 'v1beta',
      embedding_dimensions: 768,
      chunk_count: 0,
      is_active: false,
      revoked_at: '2026-12-04T15:31:00Z',
      deleted_at: null,
      last_indexed_at: null,
      last_error_code: null,
      last_error_detail: null,
      created_at: '2026-12-04T15:30:00Z',
      updated_at: '2026-12-04T15:31:00Z',
    })

    render(<AdminKnowledgePanel departmentId="dept-water" jurisdictions={[]} />)
    await screen.findByText(/No department knowledge sources registered/i)

    fireEvent.change(screen.getByLabelText(/Knowledge source key/i), {
      target: { value: 'water-valve-sop' },
    })
    fireEvent.change(screen.getByLabelText(/Knowledge source title/i), {
      target: { value: 'Main Valve SOP' },
    })
    fireEvent.change(screen.getByLabelText(/Knowledge content body/i), {
      target: { value: 'Close main isolation valve within 4 hours.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Save & Index Knowledge/i }))

    await screen.findByText('Main Valve SOP')
    expect(screen.getByText('indexed')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Revoke Access/i }))
    await waitFor(() => {
      expect(api.revokeAdminKnowledgeSource).toHaveBeenCalledWith('src-1')
    })
    expect(screen.getByText('revoked')).toBeInTheDocument()
  })

  it('displays citations honestly in OfficerKnowledgeCitationsPanel', async () => {
    vi.mocked(api.fetchStaffKnowledgeSources).mockResolvedValue([])
    vi.mocked(api.retrieveStaffKnowledgeCitations).mockResolvedValue({
      department_id: 'dept-water',
      query: 'missing rule',
      retrieval_mode: 'no_indexed_sources',
      reliable: false,
      notice: 'No active indexed policy or procedure sources are available for your scope.',
      embedding_model: null,
      embedding_version: null,
      degraded_reason: null,
      cache_hit: false,
      citations: [],
    })

    render(<OfficerKnowledgeCitationsPanel departmentId="dept-water" />)
    fireEvent.change(screen.getByLabelText(/Search department knowledge base/i), {
      target: { value: 'missing rule' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Retrieve Citations/i }))

    await screen.findByText(/No active indexed policy or procedure sources/i)
  })

  it('searches server candidates, proposes link, and approves preserving SLAs', async () => {
    vi.mocked(api.fetchStaffIncidentsOverview).mockResolvedValue({
      links: [],
      cnn_evaluation: {
        evaluator_name: 'sobel-rgb-conv-patch-baseline-v1',
        production_enabled: false,
        decision: 'DEFERRED_FOR_PRETRAINED_BACKBONE',
        threshold_used: 0.88,
        total_pairs: 4,
        true_positives: 1,
        false_positives: 0,
        false_negatives: 1,
        precision: 1,
        recall: 0.5,
        f1_score: 0.6667,
        model_requirements: [],
        observed_limitations: [],
      },
    })
    vi.mocked(api.detectStaffRelatedIncidents).mockResolvedValue({
      source_grievance_id: 'g-1',
      source_tracking_ref: 'LS-2026-WTR1',
      source_status: 'SUBMITTED',
      source_sla_due_at: '2026-12-08T00:00:00Z',
      candidate_pool_size: 4,
      semantic_mode: 'embedding_vector',
      embedding_model: 'gemini-embedding-001',
      embedding_version: 'v1beta',
      image_similarity_enabled: false,
      image_similarity_reason: 'CNN disabled',
      degraded_reason: null,
      preserve_individual_references: true,
      suggestions: [
        {
          target_grievance_id: 'g-2',
          target_tracking_ref: 'LS-2026-WTR2',
          target_status: 'IN_PROGRESS',
          target_sla_due_at: '2026-12-10T00:00:00Z',
          target_category_id: 'CAT-WATER-01',
          target_jurisdiction_name: 'Station Road',
          target_title: 'Burst pipe at Station Road',
          match_type: 'multi_citizen_same_incident',
          similarity_score: 0.86,
          semantic_similarity: 0.91,
          lexical_similarity: 0.45,
          image_similarity: null,
          distance_meters: 18.0,
          hours_apart: 2.0,
          matched_signals: ['multilingual_semantic_match', 'geo_proximity_250m'],
          explanation: 'Same pipe rupture reported across channels.',
          is_ai_suggestion: true,
          caution_notice: 'AI-generated candidate suggestion—verify before linking.',
        },
      ],
    })
    vi.mocked(api.proposeStaffIncidentLink).mockResolvedValue({
      id: 'lk-1',
      incident_id: 'inc-1',
      incident_ref: 'INC-2026-W1',
      incident_title: 'Station Road Pipe Rupture',
      incident_status: 'OPEN',
      department_id: 'dept-water',
      grievance_id: 'g-2',
      tracking_ref: 'LS-2026-WTR2',
      grievance_status: 'IN_PROGRESS',
      grievance_sla_due_at: '2026-12-10T00:00:00Z',
      source_grievance_id: 'g-1',
      link_status: 'PROPOSED',
      similarity_score: 0.86,
      match_type: 'multi_citizen_same_incident',
      explanation: 'Same pipe rupture reported across channels.',
      signal_summary: {},
      reviewed_by_user_id: null,
      reviewed_at: null,
      created_at: '2026-12-04T15:30:00Z',
      updated_at: '2026-12-04T15:30:00Z',
    })
    vi.mocked(api.decideStaffIncidentLink).mockResolvedValue({
      id: 'lk-1',
      incident_id: 'inc-1',
      incident_ref: 'INC-2026-W1',
      incident_title: 'Station Road Pipe Rupture',
      incident_status: 'OPEN',
      department_id: 'dept-water',
      grievance_id: 'g-2',
      tracking_ref: 'LS-2026-WTR2',
      grievance_status: 'IN_PROGRESS',
      grievance_sla_due_at: '2026-12-10T00:00:00Z',
      source_grievance_id: 'g-1',
      link_status: 'LINKED',
      similarity_score: 0.86,
      match_type: 'multi_citizen_same_incident',
      explanation: 'Verified',
      signal_summary: {},
      reviewed_by_user_id: 'u-1',
      reviewed_at: '2026-12-04T15:32:00Z',
      created_at: '2026-12-04T15:30:00Z',
      updated_at: '2026-12-04T15:32:00Z',
    })

    render(<RelatedIncidentsReviewPanel />)
    await screen.findByText(/DEFERRED_FOR_PRETRAINED_BACKBONE/i)

    fireEvent.change(screen.getByLabelText(/Grievance reference for related-incident/i), {
      target: { value: 'LS-2026-WTR1' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Find Related Incidents/i }))

    await screen.findByText('LS-2026-WTR2')
    fireEvent.click(screen.getByRole('button', { name: /Propose Link/i }))
    await screen.findByText('PROPOSED')

    fireEvent.click(screen.getByRole('button', { name: /Approve/i }))
    await waitFor(() => {
      expect(api.decideStaffIncidentLink).toHaveBeenCalledWith('lk-1', 'approve')
    })
    expect(screen.getByText('LINKED')).toBeInTheDocument()
  })
})
