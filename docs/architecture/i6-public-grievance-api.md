# I6 — Public Grievance Data API Architecture

## Overview
I6 provides a strictly allowlisted, rate-limited, read-only public grievance projection API under `/api/v1/public/grievances/*`. It reuses P7's `ANON_PUBLIC_SUB` anonymous RLS context and P4/P6 disclosure contracts.

## Security & Disclosure Controls
- **P4 + P6 Fail-Closed Gates:** Record-level public endpoints require both `p4_anonymisation_enabled=True` (`PublicAnonymisationProvider`) and `p6_public_record_disclosure_enabled=True` (`PublicRecordDisclosurePolicy`). By default, both fail closed with HTTP `503`.
- **Strict Field Allowlist (`PublicGrievanceProjection` with `extra="forbid"`):**
  - *Exposed:* `public_reference` (`tracking_ref`), `public_title`, `category_id`, `category_name`, `subcategory`, `department_code`, `department_name`, `broad_taluka`, `canonical_status`, `status_label`, `priority`, `filed_month` (`YYYY-MM`), `resolved_at`.
  - *Explicitly Excluded:* `id` (internal UUID PK), `citizen_user_id`, citizen name/email/phone, `description`, `exact_point`, `latitude`, `longitude`, `locality_address`, `assigned_officer_id`, `internal_notes`, `attachments`, `audit_events`, `is_sensitive`, `identity_hiding`.
- **Rate Limiting & Abuse Monitoring (`app/services/public_rate_limiter.py`):**
  - Production defaults to `UnavailableSharedRateLimiter` (`503`) so multi-worker deployments never rely on a process-local in-memory limiter.
  - Ignores `X-Forwarded-For` unless `trust_proxy_headers=True`.
  - Emits structured `loksuno.public_security` events (`RATE_LIMIT_EXCEEDED`, `RATE_LIMITER_UNAVAILABLE`, `EXCESSIVE_PAGINATION`, `REJECTED_QUERY_PARAM`, `DISCLOSURE_DENIED`, `SUSPICIOUS_FILTER_COMBINATION`) without PII.
