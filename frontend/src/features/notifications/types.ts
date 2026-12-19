export type DeliveryStatus = 'PENDING' | 'SENT' | 'FAILED' | 'SUPPRESSED'

export interface OutboxNotificationItem {
  id: string
  recipient_email: string
  subject: string
  body_text: string
  status: DeliveryStatus
  retry_count: number
  max_retries: number
  last_error?: string | null
  idempotency_key: string
  next_retry_at: string
  sent_at?: string | null
  created_at: string
}

export interface OutboxListResponse {
  items: OutboxNotificationItem[]
  total: number
  storage_mode: 'persisted' | 'migration_pending'
}

export interface OutboxDispatchResponse {
  dispatched_count: number
  failed_count: number
  suppressed_count: number
  storage_mode: 'persisted' | 'migration_pending'
}

export interface EnqueueNotificationRequest {
  recipient_email: string
  subject: string
  body_text: string
  body_html?: string | null
  idempotency_key: string
}

export interface SuppressionRequest {
  email: string
  reason: string
}

export interface SuppressionResponse {
  email: string
  reason: string
  is_suppressed: boolean
  storage_mode: 'persisted' | 'migration_pending'
}

export interface SuppressionRecord {
  email: string
  reason: string
  created_at: string
}

export interface SuppressionListResponse {
  items: SuppressionRecord[]
  total: number
  storage_mode: 'persisted' | 'migration_pending'
}
