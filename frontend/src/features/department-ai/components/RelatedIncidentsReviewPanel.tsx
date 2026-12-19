import React, { useEffect, useState } from 'react'
import {
  decideStaffIncidentLink,
  detectStaffRelatedIncidents,
  fetchStaffIncidentsOverview,
  proposeStaffIncidentLink,
} from '../api'
import type {
  ServerRelatedIncidentSearchResult,
  StaffIncidentsOverviewResponse,
} from '../types'

interface RelatedIncidentsReviewPanelProps {
  initialGrievanceRef?: string
  grievanceId?: string
  departmentId?: string
  onOpenGrievance?: (trackingRef: string) => void
}

const LINK_BADGE: Record<string, string> = {
  PROPOSED: 'border-[#fde68a] bg-[#fffbeb] text-[#92400e]',
  LINKED: 'border-[#bbf7d0] bg-[#f0fdf4] text-[#166534]',
  REJECTED: 'border-slate-200 bg-slate-100 text-slate-600',
  UNLINKED: 'border-[#fed7aa] bg-[#fff7ed] text-[#9a3412]',
}

export const RelatedIncidentsReviewPanel: React.FC<RelatedIncidentsReviewPanelProps> = ({
  initialGrievanceRef = '',
  grievanceId,
  departmentId,
  onOpenGrievance,
}) => {
  const [refInput, setRefInput] = useState(initialGrievanceRef)
  const [searchResult, setSearchResult] = useState<ServerRelatedIncidentSearchResult | null>(null)
  const [overview, setOverview] = useState<StaffIncidentsOverviewResponse | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    Promise.resolve(
      fetchStaffIncidentsOverview({
        grievance_id: grievanceId,
        department_id: departmentId,
      }),
    )
      .then((res) => {
        if (!active) return
        setOverview(res ?? null)
      })
      .catch(() => {
        // Keep search interactive even if initial overview load fails.
      })
    return () => {
      active = false
    }
  }, [departmentId, grievanceId])

  const handleDetect = async (e: React.FormEvent) => {
    e.preventDefault()
    if (refInput.trim().length < 2) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const res = await detectStaffRelatedIncidents(refInput.trim(), 6)
      setSearchResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Related-incident search failed.')
    } finally {
      setBusy(false)
    }
  }

  const handlePropose = async (
    targetId: string,
    matchType: string,
    similarity: number,
    explanation: string,
    signals: string[],
  ) => {
    if (!searchResult) return
    setBusy(true)
    setError(null)
    try {
      const link = await proposeStaffIncidentLink({
        source_grievance_id: searchResult.source_grievance_id,
        target_grievance_id: targetId,
        match_type: matchType,
        similarity_score: similarity,
        explanation,
        signal_summary: { matched_signals: signals },
      })
      setOverview((prev) =>
        prev ? { ...prev, links: [link, ...prev.links.filter((l) => l.id !== link.id)] } : prev,
      )
      setNotice(`Staged incident link proposal under ${link.incident_ref} for human review.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to propose incident link.')
    } finally {
      setBusy(false)
    }
  }

  const handleDecision = async (linkId: string, decision: 'approve' | 'reject' | 'unlink') => {
    setBusy(true)
    setError(null)
    try {
      const updated = await decideStaffIncidentLink(linkId, decision)
      setOverview((prev) =>
        prev
          ? { ...prev, links: prev.links.map((l) => (l.id === updated.id ? updated : l)) }
          : prev,
      )
      setNotice(`Updated incident link (${updated.tracking_ref}) to ${updated.link_status}.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Incident link decision failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-sm space-y-4">
      <div className="border-b border-[var(--ls-border)] pb-3">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ls-ink-muted)]">
          Server-Side Incident Clustering &amp; Duplicate Triage
        </p>
        <h2 className="text-base font-semibold text-[var(--ls-ink)]">
          Related Complaints &amp; Incident Linking
        </h2>
        <p className="text-xs text-[var(--ls-ink-muted)]">
          Scores server-authorized candidates without merging cases. Citizen IDs, tracking refs, and SLAs always remain separate.
        </p>
      </div>

      {overview?.cnn_evaluation && (
        <div className="rounded border border-slate-200 bg-slate-50 p-3 text-xs text-[var(--ls-ink)]">
          <strong>Visual / CNN Image Similarity Status:</strong>{' '}
          {overview.cnn_evaluation.production_enabled
            ? 'Enabled'
            : 'Disabled in production matching'}{' '}
          · Baseline evaluator ({overview.cnn_evaluation.evaluator_name}): F1{' '}
          <span className="font-mono tabular-nums">{overview.cnn_evaluation.f1_score}</span>.{' '}
          <span className="text-[var(--ls-ink-muted)]">{overview.cnn_evaluation.decision}</span>
        </div>
      )}

      {error && (
        <div className="rounded border border-[#fecaca] bg-[#fef2f2] px-3 py-2 text-xs text-[#991b1b]">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded border border-[#bbf7d0] bg-[#f0fdf4] px-3 py-2 text-xs text-[#166534]">
          {notice}
        </div>
      )}

      <form onSubmit={(e) => void handleDetect(e)} className="flex flex-wrap gap-2">
        <input
          type="text"
          value={refInput}
          onChange={(e) => setRefInput(e.target.value)}
          placeholder="Grievance tracking ref or UUID..."
          aria-label="Grievance reference for related-incident detection"
          className="min-w-[240px] flex-1 rounded border border-slate-300 px-2.5 py-1.5 text-xs"
        />
        <button
          type="submit"
          disabled={busy || refInput.trim().length < 2}
          className="rounded bg-[#14213d] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[#1e3159] disabled:opacity-50"
        >
          Find Related Incidents
        </button>
      </form>

      {searchResult && (
        <div className="space-y-2.5 rounded border border-slate-200 bg-slate-50 p-3.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-[var(--ls-ink)]">
              Candidates for {searchResult.source_tracking_ref} (pool: {searchResult.candidate_pool_size})
            </span>
            <span className="font-mono text-[11px] text-[var(--ls-ink-muted)]">
              Mode: {searchResult.semantic_mode}
              {searchResult.embedding_model ? ` · ${searchResult.embedding_model}` : ''}
            </span>
          </div>
          {searchResult.degraded_reason && (
            <div className="text-[#9a3412]">
              Semantic embedding diagnostic: {searchResult.degraded_reason}
            </div>
          )}
          {searchResult.suggestions.length === 0 ? (
            <p className="text-[var(--ls-ink-muted)]">No related complaint candidates crossed threshold.</p>
          ) : (
            searchResult.suggestions.map((s) => (
              <div
                key={s.target_grievance_id}
                className="rounded border border-slate-200 bg-white p-3 space-y-1.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-mono font-semibold text-[#14213d]">
                      {s.target_tracking_ref}
                    </span>{' '}
                    — <span className="font-medium text-[var(--ls-ink)]">{s.target_title}</span>
                  </div>
                  <span className="font-mono font-semibold tabular-nums text-[var(--ls-ink)]">
                    Combined {(s.similarity_score * 100).toFixed(0)}% ({s.match_type})
                  </span>
                </div>
                <div className="text-[11px] text-[var(--ls-ink-muted)]">
                  {s.caution_notice} · Signals: {s.matched_signals.join(', ')}
                  {s.semantic_similarity !== null ? ` · Semantic ${s.semantic_similarity}` : ''}
                  {s.distance_meters !== null ? ` · ${s.distance_meters}m apart` : ''}
                  {s.target_sla_due_at
                    ? ` · Separate SLA: ${new Date(s.target_sla_due_at).toLocaleDateString()}`
                    : ''}
                </div>
                <p className="text-[var(--ls-ink)]">{s.explanation}</p>
                <div className="flex gap-2 pt-1">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      void handlePropose(
                        s.target_grievance_id,
                        s.match_type,
                        s.similarity_score,
                        s.explanation,
                        s.matched_signals,
                      )
                    }
                    className="rounded bg-[#14213d] px-2.5 py-1 text-[11px] font-semibold text-white"
                  >
                    Propose Link
                  </button>
                  {onOpenGrievance && (
                    <button
                      type="button"
                      onClick={() => onOpenGrievance(s.target_tracking_ref)}
                      className="rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] text-[var(--ls-ink)]"
                    >
                      Inspect {s.target_tracking_ref}
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {overview && overview.links.length > 0 && (
        <div className="space-y-2 border-t border-[var(--ls-border)] pt-3">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--ls-ink-muted)]">
            Incident Cluster Links ({overview.links.length})
          </h3>
          {overview.links.map((lk) => (
            <div
              key={lk.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 bg-white p-3 text-xs"
            >
              <div>
                <div className="font-semibold text-[var(--ls-ink)]">
                  {lk.incident_ref}: {lk.tracking_ref} ({lk.grievance_status})
                </div>
                <div className="text-[11px] text-[var(--ls-ink-muted)]">
                  {lk.explanation || lk.incident_title}
                  {lk.grievance_sla_due_at
                    ? ` · Preserved SLA: ${new Date(lk.grievance_sla_due_at).toLocaleDateString()}`
                    : ''}
                </div>
              </div>
              <div className="flex items-center gap-1.5">
                <span
                  className={`rounded border px-2 py-0.5 text-[11px] font-semibold ${LINK_BADGE[lk.link_status]}`}
                >
                  {lk.link_status}
                </span>
                {lk.link_status === 'PROPOSED' && (
                  <>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleDecision(lk.id, 'approve')}
                      className="rounded bg-[#14213d] px-2 py-1 text-[11px] font-semibold text-white"
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleDecision(lk.id, 'reject')}
                      className="rounded border border-[#8b1e24] bg-white px-2 py-1 text-[11px] font-semibold text-[#8b1e24]"
                    >
                      Reject
                    </button>
                  </>
                )}
                {lk.link_status === 'LINKED' && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDecision(lk.id, 'unlink')}
                    className="rounded border border-slate-300 bg-white px-2 py-1 text-[11px]"
                  >
                    Unlink
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
