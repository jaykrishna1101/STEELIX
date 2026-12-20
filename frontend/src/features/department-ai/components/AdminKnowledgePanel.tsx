import React, { useEffect, useState } from 'react'
import {
  createAdminKnowledgeSource,
  deleteAdminKnowledgeSource,
  fetchAdminKnowledgeSources,
  importAdminKnowledgeFromUrl,
  reindexAdminKnowledgeSources,
  revokeAdminKnowledgeSource,
  updateAdminKnowledgeSource,
} from '../api'
import type {
  DepartmentKnowledgeSourceRecord,
  JurisdictionReferenceOption,
  KnowledgeAccessClass,
  KnowledgeSourceType,
} from '../types'

interface AdminKnowledgePanelProps {
  departmentId: string
  jurisdictions: JurisdictionReferenceOption[]
}

const INGEST_BADGE: Record<DepartmentKnowledgeSourceRecord['ingestion_status'], string> = {
  indexed: 'border-[#bbf7d0] bg-[#f0fdf4] text-[#166534]',
  pending: 'border-[#fde68a] bg-[#fffbeb] text-[#92400e]',
  stale: 'border-[#fed7aa] bg-[#fff7ed] text-[#9a3412]',
  failed_provider: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
  revoked: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
  deleted: 'border-slate-200 bg-slate-100 text-slate-600',
}

export const AdminKnowledgePanel: React.FC<AdminKnowledgePanelProps> = ({
  departmentId,
  jurisdictions,
}) => {
  const [sources, setSources] = useState<DepartmentKnowledgeSourceRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const [sourceKey, setSourceKey] = useState('')
  const [title, setTitle] = useState('')
  const [sourceType, setSourceType] = useState<KnowledgeSourceType>('procedure')
  const [accessClass, setAccessClass] = useState<KnowledgeAccessClass>('department_private')
  const [jurisdictionId, setJurisdictionId] = useState('')
  const [crossDeptReadable, setCrossDeptReadable] = useState(false)
  const [contentBody, setContentBody] = useState('')
  const [importUrl, setImportUrl] = useState('')
  const [importTitle, setImportTitle] = useState('')

  const [editing, setEditing] = useState<DepartmentKnowledgeSourceRecord | null>(null)
  const [editTitle, setEditTitle] = useState('')
  const [editContent, setEditContent] = useState('')

  useEffect(() => {
    let active = true
    Promise.resolve(fetchAdminKnowledgeSources(departmentId))
      .then((res) => {
        if (!active) return
        setSources(res ?? [])
        setError(null)
      })
      .catch((err) => {
        if (!active) return
        setError(err instanceof Error ? err.message : 'Unable to load department knowledge sources.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [departmentId])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!sourceKey.trim() || !title.trim() || contentBody.trim().length < 10) {
      setError('Provide source key, title, and at least 10 characters of content.')
      return
    }
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const created = await createAdminKnowledgeSource({
        department_id: departmentId,
        jurisdiction_id: jurisdictionId || null,
        source_key: sourceKey.trim().toLowerCase(),
        title: title.trim(),
        source_type: sourceType,
        content_body: contentBody.trim(),
        access_classification: accessClass,
        cross_department_readable: crossDeptReadable,
      })
      setSources((prev) => [created, ...prev])
      setSourceKey('')
      setTitle('')
      setContentBody('')
      setNotice(
        created.ingestion_status === 'indexed'
          ? `Indexed "${created.title}" (${created.chunk_count} chunk(s), ${created.embedding_model}).`
          : `Saved "${created.title}" with status ${created.ingestion_status}: ${created.last_error_detail ?? 'embedding pending'}.`,
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create knowledge source.')
    } finally {
      setBusy(false)
    }
  }

  const handleReindexAll = async () => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const res = await reindexAdminKnowledgeSources(departmentId)
      setSources(res.sources)
      setNotice(
        `Reindexed ${res.indexed_sources}/${res.processed_sources} source(s)` +
          (res.failed_sources > 0 ? ` (${res.failed_sources} failed provider)` : '.'),
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Reindex failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!editing) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await updateAdminKnowledgeSource(editing.id, {
        expected_version: editing.version,
        title: editTitle.trim(),
        content_body: editContent.trim(),
      })
      setSources((prev) => prev.map((s) => (s.id === updated.id ? updated : s)))
      setEditing(null)
      setNotice(`Updated "${updated.title}" to v${updated.version} (${updated.ingestion_status}).`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Update failed (possible version conflict).')
    } finally {
      setBusy(false)
    }
  }

  const handleRevoke = async (sourceId: string) => {
    setBusy(true)
    setError(null)
    try {
      const updated = await revokeAdminKnowledgeSource(sourceId)
      setSources((prev) => prev.map((s) => (s.id === updated.id ? updated : s)))
      setNotice(`Revoked access and purged index chunks for "${updated.title}".`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Revocation failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleDelete = async (sourceId: string) => {
    setBusy(true)
    setError(null)
    try {
      await deleteAdminKnowledgeSource(sourceId)
      setSources((prev) => prev.filter((s) => s.id !== sourceId))
      setNotice('Deleted knowledge source and propagated removal to index chunks.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Deletion failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleImportUrl = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!importUrl.trim()) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const created = await importAdminKnowledgeFromUrl({
        department_id: departmentId,
        url: importUrl.trim(),
        ...(importTitle.trim() ? { title: importTitle.trim() } : {}),
      })
      setSources((prev) => [created, ...prev])
      setImportUrl('')
      setImportTitle('')
      setNotice(`Imported & indexed "${created.title}" via Olostep.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'URL import via Olostep failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="space-y-4 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface)] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ls-border)] pb-3">
        <div>
          <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
            Department Knowledge Sources &amp; RAG Index
          </h3>
          <p className="text-xs text-[var(--ls-muted)]">
            Manage approved SOPs, circulars, and policies indexed per department and jurisdiction.
          </p>
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={() => void handleReindexAll()}
          className="rounded border border-[#14213d] bg-white px-3 py-1.5 text-xs font-semibold text-[#14213d] hover:bg-slate-50 disabled:opacity-50"
        >
          Reindex Active Sources
        </button>
      </div>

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

      <form
        onSubmit={(e) => void handleImportUrl(e)}
        className="space-y-2 rounded border border-slate-200 bg-white p-3"
      >
        <div className="text-xs font-semibold text-[var(--ls-ink)]">
          Import Official Municipal URL (Olostep Web Scrape)
        </div>
        <div className="flex flex-wrap gap-2">
          <input
            type="url"
            value={importUrl}
            onChange={(e) => setImportUrl(e.target.value)}
            placeholder="https://nmcnagpur.gov.in/..."
            aria-label="Official municipal URL to import via Olostep"
            className="min-w-[220px] flex-1 rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs"
          />
          <input
            type="text"
            value={importTitle}
            onChange={(e) => setImportTitle(e.target.value)}
            placeholder="Optional title"
            aria-label="Optional title for imported URL"
            className="w-44 rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs"
          />
          <button
            type="submit"
            disabled={busy || !importUrl.trim()}
            className="rounded bg-[#24586D] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#1C4556] disabled:opacity-50"
          >
            {busy ? 'Importing...' : 'Scrape & Index URL'}
          </button>
        </div>
      </form>

      <form
        onSubmit={(e) => void handleCreate(e)}
        className="space-y-3 rounded border border-slate-200 bg-white p-3.5"
      >
        <div className="text-xs font-semibold text-[var(--ls-ink)]">Add Approved Knowledge Source</div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          <input
            type="text"
            value={sourceKey}
            onChange={(e) => setSourceKey(e.target.value)}
            placeholder="source-key (e.g. water-leak-sop)"
            aria-label="Knowledge source key"
            className="rounded border border-slate-300 px-2.5 py-1.5 font-mono text-xs"
          />
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Document title"
            aria-label="Knowledge source title"
            className="rounded border border-slate-300 px-2.5 py-1.5 text-xs sm:col-span-2"
          />
        </div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          <select
            value={sourceType}
            onChange={(e) => setSourceType(e.target.value as KnowledgeSourceType)}
            aria-label="Source type"
            className="rounded border border-slate-300 px-2.5 py-1.5 text-xs"
          >
            <option value="procedure">Procedure / SOP</option>
            <option value="policy">Department Policy</option>
            <option value="circular">Official Circular</option>
            <option value="sla_rule">SLA Rule</option>
            <option value="faq">Operational FAQ</option>
          </select>
          <select
            value={accessClass}
            onChange={(e) => setAccessClass(e.target.value as KnowledgeAccessClass)}
            aria-label="Access classification"
            className="rounded border border-slate-300 px-2.5 py-1.5 text-xs"
          >
            <option value="department_private">Department Private</option>
            <option value="restricted_internal">Restricted Internal</option>
            <option value="public_policy">Public Policy Reference</option>
          </select>
          <select
            value={jurisdictionId}
            onChange={(e) => setJurisdictionId(e.target.value)}
            aria-label="Jurisdiction scope"
            className="rounded border border-slate-300 px-2.5 py-1.5 text-xs"
          >
            <option value="">All department jurisdictions</option>
            {jurisdictions.map((j) => (
              <option key={j.id} value={j.id}>
                {j.name}
              </option>
            ))}
          </select>
        </div>
        <label className="flex items-center gap-2 text-xs text-[var(--ls-ink)]">
          <input
            type="checkbox"
            checked={crossDeptReadable}
            onChange={(e) => setCrossDeptReadable(e.target.checked)}
          />
          Allow read access from other departments
        </label>
        <textarea
          rows={4}
          value={contentBody}
          onChange={(e) => setContentBody(e.target.value)}
          placeholder="Approved procedure steps, escalation rules, or circular guidance..."
          aria-label="Knowledge content body"
          className="w-full rounded border border-slate-300 p-2.5 text-xs"
        />
        <button
          type="submit"
          disabled={busy}
          className="rounded bg-[#14213d] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#1e3159] disabled:opacity-50"
        >
          Save &amp; Index Knowledge
        </button>
      </form>

      {editing && (
        <form
          onSubmit={(e) => void handleSaveEdit(e)}
          className="space-y-2 rounded border border-[#14213d] bg-slate-50 p-3 text-xs"
        >
          <div className="font-semibold text-[var(--ls-ink)]">
            Edit Source v{editing.version}: {editing.source_key}
          </div>
          <input
            type="text"
            value={editTitle}
            onChange={(e) => setEditTitle(e.target.value)}
            aria-label="Edit source title"
            className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
          />
          <textarea
            rows={4}
            value={editContent}
            onChange={(e) => setEditContent(e.target.value)}
            aria-label="Edit source content"
            className="w-full rounded border border-slate-300 bg-white p-2"
          />
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={busy}
              className="rounded bg-[#14213d] px-3 py-1 font-semibold text-white"
            >
              Save New Revision
            </button>
            <button
              type="button"
              onClick={() => setEditing(null)}
              className="rounded border border-slate-300 bg-white px-3 py-1"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <p className="text-xs text-[var(--ls-muted)]">Loading knowledge index...</p>
      ) : sources.length === 0 ? (
        <p className="rounded border border-slate-200 bg-white p-3 text-xs text-[var(--ls-muted)]">
          No department knowledge sources registered yet.
        </p>
      ) : (
        <div className="space-y-2">
          {sources.map((src) => (
            <div
              key={src.id}
              className="rounded border border-slate-200 bg-white p-3 text-xs space-y-1.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-semibold text-[var(--ls-ink)]">{src.title}</span>{' '}
                  <code className="font-mono text-[11px] text-slate-600">
                    {src.source_key} · v{src.version}
                  </code>
                </div>
                <span
                  className={`rounded border px-2 py-0.5 text-[11px] font-semibold uppercase ${INGEST_BADGE[src.ingestion_status]}`}
                >
                  {src.ingestion_status}
                </span>
              </div>
              <div className="text-[11px] text-[var(--ls-muted)]">
                Class: {src.access_classification} · Chunks: {src.chunk_count} · Model:{' '}
                {src.embedding_model ?? 'unindexed'}
                {src.embedding_version ? ` (${src.embedding_version})` : ''}
              </div>
              {src.last_error_detail && (
                <div className="text-[11px] text-[#991b1b]">
                  Indexing error: {src.last_error_detail}
                </div>
              )}
              <div className="flex flex-wrap gap-2 pt-1">
                {src.is_active && (
                  <button
                    type="button"
                    onClick={() => {
                      setEditing(src)
                      setEditTitle(src.title)
                      setEditContent(src.content_body)
                    }}
                    className="rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium"
                  >
                    Edit
                  </button>
                )}
                {src.is_active && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleRevoke(src.id)}
                    className="rounded border border-[#8b1e24] bg-white px-2.5 py-1 text-[11px] font-medium text-[#8b1e24]"
                  >
                    Revoke Access
                  </button>
                )}
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleDelete(src.id)}
                  className="rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] text-slate-700"
                >
                  Delete
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
