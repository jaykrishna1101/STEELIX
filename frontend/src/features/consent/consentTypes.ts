export type ConsentPurpose =
  | 'GRIEVANCE_SUBMISSION_ROUTING'
  | 'DEVICE_GPS_LOCATION'
  | 'EVIDENCE_ATTACHMENT_PROCESSING'
  | 'NOTIFICATION_UPDATES'

export type ConsentStatus = 'GRANTED' | 'REVOKED'
export type ConsentPersistenceMode = 'database' | 'migration_pending'

export interface ConsentPurposeCatalogItem {
  purpose: ConsentPurpose
  active_version: string
  title: string
  description: string
  revocable: boolean
}

export interface ConsentRecord {
  id: string
  actor_user_id: string
  purpose: ConsentPurpose
  consent_version: string
  grievance_id: string | null
  status: ConsentStatus
  context_note: string | null
  granted_at: string
  revoked_at: string | null
  revocation_reason: string | null
}

export interface ConsentListResponse {
  purposes: ConsentPurposeCatalogItem[]
  records: ConsentRecord[]
  persistence_mode: ConsentPersistenceMode
}
