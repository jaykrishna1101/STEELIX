import React, { useState } from 'react'
import { Button, InlineNotice, StatusBadge } from '../../components/ui'
import { useLocale } from '../../i18n/localeContextState'
import type { OutboxDispatchResponse, OutboxListResponse } from './types'

interface NotificationOutboxMonitorProps {
  initialOutbox: OutboxListResponse | null
  onClose?: () => void
  onRefresh?: () => void | Promise<void>
}

export const NotificationOutboxMonitor: React.FC<NotificationOutboxMonitorProps> = ({
  initialOutbox,
  onClose,
  onRefresh,
}) => {
  const { t } = useLocale()
  const [dispatchResult, setDispatchResult] = useState<OutboxDispatchResponse | null>(null)
  const [dispatchError, setDispatchError] = useState<string | null>(null)
  const [isDispatching, setIsDispatching] = useState(false)

  const handleRunDispatch = async () => {
    setIsDispatching(true)
    setDispatchError(null)
    try {
      const { triggerOutboxDispatch } = await import('./api')
      const res = await triggerOutboxDispatch()
      setDispatchResult(res)
      if (onRefresh) await onRefresh()
    } catch (err) {
      setDispatchResult(null)
      setDispatchError(
        err instanceof Error ? err.message : 'Unable to run notification outbox dispatch cycle.',
      )
    } finally {
      setIsDispatching(false)
    }
  }

  if (!initialOutbox) {
    return (
      <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4 text-sm text-[var(--ls-muted)]">
        {t('notifications.noOutbox')}
      </div>
    )
  }

  return (
    <div
      data-testid="notification-outbox-monitor"
      className="w-full space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ls-divider)] pb-3">
        <div>
          <h2 className="text-base font-semibold text-[var(--ls-ink)]">
            {t('notifications.outboxTitle')}
          </h2>
          <p className="text-xs text-[var(--ls-muted)]">
            {t('notifications.outboxSubtitle')} Separate from department Gmail OAuth mailboxes.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {onRefresh && (
            <Button variant="secondary" size="sm" onClick={() => void onRefresh()}>
              Refresh Outbox
            </Button>
          )}
          <Button
            variant="primary"
            size="sm"
            disabled={isDispatching}
            onClick={() => void handleRunDispatch()}
          >
            {isDispatching ? 'Dispatching…' : t('notifications.dispatchButton')}
          </Button>
          {onClose && (
            <Button variant="ghost" size="sm" onClick={onClose}>
              {t('common.close')}
            </Button>
          )}
        </div>
      </div>

      {dispatchError && <InlineNotice tone="danger" description={dispatchError} />}

      {dispatchResult && (
        <InlineNotice
          tone={dispatchResult.failed_count > 0 ? 'warning' : 'success'}
          description={`${t('notifications.dispatchSummary')}: ${dispatchResult.dispatched_count} sent, ${dispatchResult.failed_count} failed/retrying, ${dispatchResult.suppressed_count} suppressed (${dispatchResult.storage_mode}).`}
        />
      )}

      {/* Outbox Items Table */}
      <div className="overflow-x-auto rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)]">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] font-medium text-[var(--ls-muted)]">
            <tr>
              <th className="p-2.5">Recipient</th>
              <th className="p-2.5">Subject</th>
              <th className="p-2.5">Status</th>
              <th className="p-2.5">Retries</th>
              <th className="p-2.5">Last Error</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--ls-divider)]">
            {initialOutbox.items.length === 0 ? (
              <tr>
                <td colSpan={5} className="p-4 text-center text-[var(--ls-muted)]">
                  No outbox notifications recorded.
                </td>
              </tr>
            ) : (
              initialOutbox.items.map((item) => (
                <tr key={item.id} className="hover:bg-[var(--ls-hover)]">
                  <td className="p-2.5 font-mono text-[11px] text-[var(--ls-ink)]">
                    {item.recipient_email}
                  </td>
                  <td className="max-w-xs truncate p-2.5 font-medium text-[var(--ls-ink)]">
                    {item.subject}
                  </td>
                  <td className="p-2.5">
                    <StatusBadge
                      label={item.status}
                      tone={
                        item.status === 'SENT'
                          ? 'success'
                          : item.status === 'PENDING'
                            ? 'info'
                            : item.status === 'SUPPRESSED'
                              ? 'neutral'
                              : 'danger'
                      }
                    />
                  </td>
                  <td className="p-2.5 font-mono text-[11px] ls-tabular text-[var(--ls-muted)]">
                    {item.retry_count}/{item.max_retries}
                  </td>
                  <td className="max-w-xs truncate p-2.5 text-[11px] text-[var(--ls-muted)]">
                    {item.last_error || '—'}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
