export interface SlaBreakdownResponse {
  grievance_id: string | null
  tracking_ref: string | null
  canonical_status: string
  priority: string
  sla_days: number
  timezone: string
  calendar_version: string
  is_24x7_exempt: boolean
  working_days: number[]
  holidays_skipped: string[]
  non_working_days_skipped: number
  sla_due_at: string
  critical_ack_due_at: string | null
  sla_health: string
  remaining_hours: number
}
