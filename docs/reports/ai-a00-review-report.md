# LokSuno AI — A00 Contract Consistency Review Report

**Module:** A00 — Citizen Support Domain Contract (Developer A)  
**Branch:** `feat/ai-a00-support-contract` (persistent Developer A branch)  
**Date:** 2026-12-01

---

## 1. Corrections Applied

1. **Removed Model-Trusted Auth Input (`is_authenticated`):**
   - Removed `is_authenticated` from `application_help` in `docs/ai/support/A00_TOOL_AND_PERMISSION_SPECIFICATION.md`.
   - Standardized across **all 7 tools** that `is_authenticated`, `citizen.user_id`, and `session_owner` MUST be derived exclusively from verified request/session context (`get_current_citizen` / `support_sessions`). Added `UNEXPECTED_AUTH_PARAMETER` (400) rejection rule and validation example.
2. **Standardized Telemetry Domain (`citizen_support`):**
   - Updated `"domain": "citizen_support_ai"` to `"domain": "citizen_support"` in `docs/ai/support/A00_API_AND_EVENT_CONTRACTS.md` to match the shared integration event contract.
3. **Explicit Citizen-Visible Field Allowlist & Denylist (A03):**
   - Defined exhaustive citizen-visible output allowlist for `personal_grievance_lookup` (`tracking_ref`, `title`, `canonical_status`, `status_label`, `handling_department`, `broad_taluka`, `broad_locality`, `submitted_at`, `recorded_due_at`, `latest_update.safe_note`, citizen-visible `pending_clarification`, owner-scoped `notifications_sent`) and explicit denylist (`app.grievance_internal_notes`, `app.grievance_private_details`, `app.grievance_locations.exact_point`/lat/lng, `assigned_officer_id`, `ai_assessments`, `policy_decisions`, `audit_events` internal metadata, and unauthorised communication content), with a validation example.
4. **Approved Route & Topic Registry (`APPROVED_NAVIGATION_REGISTRY`):**
   - Added a finite, server-resolved 14-entry `APPROVED_NAVIGATION_REGISTRY` (`topic_id` → canonical `target_route`, `requires_sign_in`) for `application_help`, `suggested_actions`, and frontend integration (`A00_TOOL_AND_PERMISSION_SPECIFICATION.md`, `A00_SUPPORT_DOMAIN_CONTRACT.md`, `A00_API_AND_EVENT_CONTRACTS.md`).
   - Added `INVALID_NAVIGATION_TOPIC` (422) rejection rule and validation example blocking arbitrary redirects or model-invented URLs.
5. **4-Tier Knowledge-Source Precedence Hierarchy (A02):**
   - Replaced recency-only conflict handling in `A00_SUPPORT_DOMAIN_CONTRACT.md` and `A00_ERROR_AND_FALLBACK_SPECIFICATION.md` with strict 4-tier precedence:
     1. Approved authoritative source (`authority_tier`)
     2. Applicable jurisdiction & service scope (`jurisdiction_scope`, `service_scope`)
     3. Effective date & validity window (`effective_date`, `valid_until`)
     4. Version & recency (tie-breaker only)
   - Added concrete precedence validation examples confirming conflicting sources are never resolved by recency alone.

---

## 2. Files Modified / Created in This Review

- `docs/ai/support/A00_SUPPORT_DOMAIN_CONTRACT.md`
- `docs/ai/support/A00_TOOL_AND_PERMISSION_SPECIFICATION.md`
- `docs/ai/support/A00_API_AND_EVENT_CONTRACTS.md`
- `docs/ai/support/A00_ERROR_AND_FALLBACK_SPECIFICATION.md`
- `docs/reports/ai-a00-review-report.md` (new)

---

## 3. Validation & Git Boundary Confirmation

- **Branch:** Stayed on `feat/ai-a00-support-contract` (no new branch created).
- **Isolation Confirmed:** Zero modifications to Developer B directories, `backend/app/main.py`, global router registrations, shared package files, canonical shared API types, or `main`/`master`.
- **Migrations:** Zero Supabase migrations created or applied.
- **A01:** Not started in this task.
