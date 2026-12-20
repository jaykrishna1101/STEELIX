import React, { useEffect, useState } from 'react'
import {
  fetchStaffKnowledgeSources,
  queryCivicWebLookup,
  retrieveStaffKnowledgeCitations,
  type CivicWebLookupResponse,
} from '../api'
import type {
  DepartmentKnowledgeSearchResult,
  DepartmentKnowledgeSourceRecord,
} from '../types'

interface OfficerKnowledgeCitationsPanelProps {
  departmentId: string
}

export const OfficerKnowledgeCitationsPanel: React.FC<OfficerKnowledgeCitationsPanelProps> = ({
  departmentId,
}) => {
  const [sources, setSources] = useState<DepartmentKnowledgeSourceRecord[]>([])
  const [query, setQuery] = useState('')
  const [result, setResult] = useState<DepartmentKnowledgeSearchResult | null>(null)
  const [searching, setSearching] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [webQuery, setWebQuery] = useState('')
  const [webLoading, setWebLoading] = useState(false)
  const [webError, setWebError] = useState<string | null>(null)
  const [webResult, setWebResult] = useState<CivicWebLookupResponse | null>(null)

  useEffect(() => {
    let active = true
    Promise.resolve(fetchStaffKnowledgeSources(departmentId))
      .then((res) => {
        if (!active) return
        setSources(res ?? [])
        setError(null)
      })
      .catch((err) => {
        if (!active) return
        setError(err instanceof Error ? err.message : 'Unable to load authorized knowledge sources.')
      })
    return () => {
      active = false
    }
  }, [departmentId])

  const handleRetrieve = async (e: React.FormEvent) => {
    e.preventDefault()
    if (query.trim().length < 2) return
    setSearching(true)
    setError(null)
    try {
      const res = await retrieveStaffKnowledgeCitations({
        department_id: departmentId,
        query: query.trim(),
        top_k: 4,
      })
      setResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Knowledge retrieval failed.')
    } finally {
      setSearching(false)
    }
  }

  const handleWebLookup = async (e: React.FormEvent) => {
    e.preventDefault()
    if (webQuery.trim().length < 4) return
    setWebLoading(true)
    setWebError(null)
    try {
      const res = await queryCivicWebLookup({ query: webQuery.trim() })
      setWebResult(res)
    } catch (err) {
      setWebError(err instanceof Error ? err.message : 'Live municipal lookup failed.')
    } finally {
      setWebLoading(false)
    }
  }

  return (
    <section className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface)] p-4 space-y-3">
      <div>
        <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
          Authorized Knowledge Sources &amp; Policy Citations ({sources.length})
        </h3>
        <p className="text-xs text-[var(--ls-muted)]">
          Scoped to your department and jurisdiction permissions. Unreliable or unavailable retrieval is flagged explicitly.
        </p>
      </div>

      {error && (
        <div className="rounded border border-[#fecaca] bg-[#fef2f2] px-3 py-2 text-xs text-[#991b1b]">
          {error}
        </div>
      )}

      {sources.length > 0 ? (
        <div className="flex flex-wrap gap-1.5 text-[11px]">
          {sources.map((s) => (
            <span
              key={s.id}
              className="rounded border border-slate-200 bg-white px-2 py-0.5 text-[var(--ls-ink)]"
            >
              {s.title} (v{s.version} · {s.ingestion_status})
            </span>
          ))}
        </div>
      ) : (
        <p className="text-xs text-[var(--ls-muted)]">
          No department-indexed policy sources registered for this scope.
        </p>
      )}

      <form onSubmit={(e) => void handleRetrieve(e)} className="flex flex-wrap gap-2">
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search department SOPs, procedures, or SLA policy..."
          aria-label="Search department knowledge base"
          className="min-w-[240px] flex-1 rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs"
        />
        <button
          type="submit"
          disabled={searching || query.trim().length < 2}
          className="rounded bg-[#14213d] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#1e3159] disabled:opacity-50"
        >
          {searching ? 'Searching...' : 'Retrieve Citations'}
        </button>
      </form>

      {result && (
        <div className="space-y-2 rounded border border-slate-200 bg-white p-3 text-xs">
          <div
            className={`font-medium ${result.reliable ? 'text-[#166534]' : 'text-[#991b1b]'}`}
          >
            {result.notice}
          </div>
          {result.citations.map((c) => (
            <div
              key={c.chunk_id}
              className="rounded border border-slate-200 bg-slate-50 p-2.5 space-y-1"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-[var(--ls-ink)]">
                  {c.title} ({c.source_key} · v{c.version})
                </span>
                <span className="font-mono text-[11px] tabular-nums text-[var(--ls-muted)]">
                  Score {c.similarity_score.toFixed(2)} · {c.access_classification}
                </span>
              </div>
              <p className="text-[11px] text-[var(--ls-ink)]">{c.excerpt}</p>
            </div>
          ))}
        </div>
      )}

      <div className="border-t border-[var(--ls-border)] pt-3 space-y-2">
        <div>
          <h4 className="text-xs font-semibold text-[var(--ls-ink)]">
            Live Municipal Web Lookup (Olostep)
          </h4>
          <p className="text-[11px] text-[var(--ls-muted)]">
            Query live Nagpur / Maharashtra civic circulars and advisories with citations.
          </p>
        </div>
        <form onSubmit={(e) => void handleWebLookup(e)} className="flex flex-wrap gap-2">
          <input
            type="text"
            value={webQuery}
            onChange={(e) => setWebQuery(e.target.value)}
            placeholder="e.g., Nagpur Municipal Corporation pothole repair timeline or MSEDCL outage..."
            aria-label="Live municipal web lookup query"
            className="min-w-[240px] flex-1 rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs"
          />
          <button
            type="submit"
            disabled={webLoading || webQuery.trim().length < 4}
            className="rounded bg-[#24586D] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#1C4556] disabled:opacity-50"
          >
            {webLoading ? 'Looking up...' : 'Search Live Web'}
          </button>
        </form>
        {webError && (
          <div className="rounded border border-[#fecaca] bg-[#fef2f2] px-3 py-2 text-xs text-[#991b1b]">
            {webError}
          </div>
        )}
        {webResult && (
          <div className="space-y-2 rounded border border-slate-200 bg-white p-3 text-xs">
            <p className="font-medium text-[var(--ls-ink)]">{webResult.summary}</p>
            {webResult.key_rules.length > 0 && (
              <ul className="list-disc pl-5 text-[11px] text-[var(--ls-ink)]">
                {webResult.key_rules.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            )}
            {webResult.statutory_sla_hint && (
              <p className="text-[11px] text-[var(--ls-muted)]">
                Statutory SLA hint: {webResult.statutory_sla_hint}
              </p>
            )}
            {webResult.sources.length > 0 && (
              <div className="flex flex-wrap gap-2 text-[11px]">
                {webResult.sources.map((src) => (
                  <a
                    key={src}
                    href={src}
                    target="_blank"
                    rel="noreferrer"
                    className="text-[#24586D] underline"
                  >
                    {src}
                  </a>
                ))}
              </div>
            )}
            <p className="text-[10px] text-amber-800">{webResult.disclaimer}</p>
          </div>
        )}
      </div>
    </section>
  )
}
