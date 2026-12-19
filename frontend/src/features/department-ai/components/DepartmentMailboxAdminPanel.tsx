/*
 * Adapted from OpenMausBot / Ylar `src/components/EmailMailbox.tsx`
 * under Apache License 2.0 (Copyright 2026 Milind Soni and OpenMausBot contributors).
 */

import React, { useCallback, useEffect, useState } from 'react'
import {
  PENDING_GMAIL_OAUTH_STORAGE_KEY,
  getDefaultGmailOAuthRedirectUri,
} from '../adminAiDraftHelpers'
import {
  completeDepartmentMailboxOAuthCallback,
  fetchAdminMailboxes,
  renewDepartmentMailboxWatch,
  revokeDepartmentMailbox,
  startDepartmentMailboxOAuth,
} from '../api'
import type { MailboxConnectionView, OAuthStartResponse } from '../types'

interface DepartmentMailboxAdminPanelProps {
  departmentId: string
  departmentAgentId?: string | null
  refreshKey?: number
  onConnectionChanged?: () => void
}

const STATUS_BADGE: Record<MailboxConnectionView['status'], string> = {
  pending_oauth: 'border-[#fde68a] bg-[#fffbeb] text-[#92400e]',
  connected: 'border-[#bbf7d0] bg-[#f0fdf4] text-[#166534]',
  revoked: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
  error: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
  disconnected: 'border-slate-200 bg-slate-50 text-slate-700',
}

const IconMail = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true" className="shrink-0 text-[#14213d]">
    <rect x="2" y="4" width="20" height="16" rx="2" />
    <path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7" />
  </svg>
)

export const DepartmentMailboxAdminPanel: React.FC<DepartmentMailboxAdminPanelProps> = ({
  departmentId,
  departmentAgentId,
  refreshKey = 0,
  onConnectionChanged,
}) => {
  const [mailbox, setMailbox] = useState<MailboxConnectionView | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [oauthChallenge, setOauthChallenge] = useState<OAuthStartResponse | null>(null)
  const [authCodeInput, setAuthCodeInput] = useState('')
  const [redirectUriInput, setRedirectUriInput] = useState('')

  const loadMailbox = useCallback(async () => {
    try {
      const all = await fetchAdminMailboxes()
      const found = all.find((m) => m.department_id === departmentId) ?? null
      setMailbox(found)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load mailbox connection status.')
    } finally {
      setLoading(false)
    }
  }, [departmentId])

  useEffect(() => {
    let active = true
    Promise.resolve(fetchAdminMailboxes())
      .then((all) => {
        if (!active) return
        const found = (all ?? []).find((m) => m.department_id === departmentId) ?? null
        setMailbox(found)
        setError(null)
      })
      .catch((err) => {
        if (!active) return
        setError(err instanceof Error ? err.message : 'Unable to load mailbox connection status.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [departmentId, refreshKey])

  const handleStartOAuth = async () => {
    setBusy(true)
    setError(null)
    setNotice(null)
    const effectiveRedirectUri =
      redirectUriInput.trim() || getDefaultGmailOAuthRedirectUri() || null
    try {
      const started = await startDepartmentMailboxOAuth({
        department_id: departmentId,
        department_agent_id: departmentAgentId ?? null,
        redirect_uri: effectiveRedirectUri,
      })
      if (typeof window !== 'undefined') {
        try {
          window.sessionStorage.setItem(
            PENDING_GMAIL_OAUTH_STORAGE_KEY,
            JSON.stringify({
              state: started.state,
              departmentId,
              redirectUri: effectiveRedirectUri,
            }),
          )
        } catch {
          // Ignore storage quota errors in restricted contexts
        }
      }
      setOauthChallenge(started)
      setNotice('Redirecting to Google consent screen…')
      if (typeof window !== 'undefined' && started.authorization_url) {
        try {
          window.location.assign(started.authorization_url)
          return
        } catch {
          // Fallback to manual link/code completion if automatic navigation is blocked
        }
      }
      await loadMailbox()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to initialize Gmail OAuth flow.')
    } finally {
      setBusy(false)
    }
  }

  const handleCompleteCallback = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!oauthChallenge || !authCodeInput.trim()) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const res = await completeDepartmentMailboxOAuthCallback({
        state: oauthChallenge.state,
        code: authCodeInput.trim(),
        redirect_uri: redirectUriInput.trim() || null,
      })
      setMailbox(res.mailbox)
      setOauthChallenge(null)
      setAuthCodeInput('')
      setNotice(
        res.watch_activated
          ? `Connected ${res.mailbox.email_address ?? 'mailbox'} with active Gmail push watch.`
          : `Connected ${res.mailbox.email_address ?? 'mailbox'} (manual/poll sync ready).`,
      )
      onConnectionChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'OAuth callback completion failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleRenewWatch = async () => {
    if (!mailbox) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await renewDepartmentMailboxWatch(mailbox.id)
      setMailbox(updated)
      setNotice('Gmail push watch renewed cleanly.')
      onConnectionChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Watch renewal failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleRevoke = async () => {
    if (!mailbox) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await revokeDepartmentMailbox(mailbox.id)
      setMailbox(updated)
      setNotice('Department Gmail OAuth credentials revoked and deleted from server storage.')
      onConnectionChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Mailbox revocation failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-3 rounded-lg border border-[var(--ls-border)] bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <IconMail />
          <div>
            <h4 className="text-sm font-semibold text-[var(--ls-ink)]">
              Department Gmail Mailbox (OAuth 2.0)
            </h4>
            <p className="text-xs text-[var(--ls-muted)]">
              Encrypted server-side credentials. Access tokens are never returned to browsers or logs.
            </p>
          </div>
        </div>
        {mailbox && (
          <span
            className={`rounded border px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${
              STATUS_BADGE[mailbox.status] ?? STATUS_BADGE.disconnected
            }`}
          >
            {(mailbox.status ?? 'disconnected').replace(/_/g, ' ')}
          </span>
        )}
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

      {loading ? (
        <p className="text-xs text-[var(--ls-muted)]">Checking mailbox authorization state...</p>
      ) : mailbox ? (
        <dl className="grid grid-cols-1 gap-2 rounded border border-slate-200 bg-slate-50 p-3 text-xs sm:grid-cols-2">
          <div>
            <dt className="text-[11px] font-medium text-[var(--ls-muted)]">Mailbox Email</dt>
            <dd className="font-mono text-[var(--ls-ink)]">
              {mailbox.email_address ?? 'Pending OAuth sign-in'}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] font-medium text-[var(--ls-muted)]">Secret Reference</dt>
            <dd className="font-mono text-[var(--ls-ink)]">{mailbox.secret_ref}</dd>
          </div>
          <div>
            <dt className="text-[11px] font-medium text-[var(--ls-muted)]">Gmail History Cursor</dt>
            <dd className="font-mono tabular-nums text-[var(--ls-ink)]">
              {mailbox.history_id ?? 'Initial sync pending'}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] font-medium text-[var(--ls-muted)]">Watch Expiration</dt>
            <dd className="tabular-nums text-[var(--ls-ink)]">
              {mailbox.watch_expiration
                ? new Date(mailbox.watch_expiration).toLocaleString()
                : 'Not active'}
            </dd>
          </div>
          {(mailbox.oauth_scopes ?? []).length > 0 && (
            <div className="sm:col-span-2">
              <dt className="text-[11px] font-medium text-[var(--ls-muted)]">Authorized Scopes</dt>
              <dd className="mt-1 flex flex-wrap gap-1.5">
                {(mailbox.oauth_scopes ?? []).map((s) => (
                  <code
                    key={s}
                    className="rounded border border-slate-200 bg-white px-1.5 py-0.5 font-mono text-[11px] text-slate-700"
                  >
                    {s.replace('https://www.googleapis.com/auth/', '')}
                  </code>
                ))}
              </dd>
            </div>
          )}
          {mailbox.last_sync_error && (
            <div className="sm:col-span-2">
              <dt className="text-[11px] font-medium text-[#8b1e24]">Last Sync Diagnostic</dt>
              <dd className="text-[#991b1b]">{mailbox.last_sync_error}</dd>
            </div>
          )}
        </dl>
      ) : (
        <p className="rounded border border-slate-200 bg-slate-50 p-3 text-xs text-[var(--ls-muted)]">
          No Gmail mailbox is connected to this department yet.
        </p>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <input
          type="url"
          value={redirectUriInput}
          onChange={(e) => setRedirectUriInput(e.target.value)}
          placeholder={`Default: ${getDefaultGmailOAuthRedirectUri() || '/admin/ai-employees/gmail/callback'}`}
          aria-label="Optional OAuth redirect URI"
          className="min-w-[240px] flex-1 rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs"
        />
        <button
          type="button"
          disabled={busy}
          onClick={() => void handleStartOAuth()}
          className="rounded bg-[#14213d] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#1e3159] disabled:opacity-50"
        >
          {mailbox?.status === 'connected' ? 'Reconnect Gmail OAuth' : 'Connect Gmail via OAuth'}
        </button>
        {mailbox?.status === 'connected' && (
          <>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleRenewWatch()}
              className="rounded border border-[#14213d] bg-white px-3 py-1.5 text-xs font-semibold text-[#14213d] hover:bg-slate-50 disabled:opacity-50"
            >
              Renew Watch
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleRevoke()}
              className="rounded border border-[#8b1e24] bg-white px-3 py-1.5 text-xs font-semibold text-[#8b1e24] hover:bg-[#fef2f2] disabled:opacity-50"
            >
              Revoke Mailbox
            </button>
          </>
        )}
      </div>

      {oauthChallenge && (
        <form
          onSubmit={(e) => void handleCompleteCallback(e)}
          className="space-y-2.5 rounded border border-slate-300 bg-slate-50 p-3"
        >
          <div className="text-xs text-[var(--ls-ink)]">
            <strong>Step 2:</strong> Open Google consent screen, then paste the returned{' '}
            <code className="font-mono">code</code> parameter to finalize server-side token exchange.
          </div>
          <a
            href={oauthChallenge.authorization_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-block rounded border border-[#14213d] bg-white px-2.5 py-1 text-xs font-semibold text-[#14213d] hover:bg-slate-100"
          >
            Open Google Authorization Screen
          </a>
          <div className="flex flex-wrap gap-2">
            <input
              type="text"
              value={authCodeInput}
              onChange={(e) => setAuthCodeInput(e.target.value)}
              placeholder="Paste authorization code from callback"
              aria-label="OAuth authorization code"
              className="min-w-[240px] flex-1 rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 font-mono text-xs"
            />
            <button
              type="submit"
              disabled={busy || !authCodeInput.trim()}
              className="rounded bg-[#14213d] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#1e3159] disabled:opacity-50"
            >
              Complete OAuth Connection
            </button>
          </div>
        </form>
      )}
    </div>
  )
}
