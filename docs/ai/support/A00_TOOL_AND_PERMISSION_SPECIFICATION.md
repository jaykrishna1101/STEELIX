# LokSuno AI — A00: Tool & Permission Specification

**Module:** A00 (Developer A — Citizen Support AI Domain)  
**Branch:** `feat/ai-a00-support-contract`  
**Scope:** Allow-listed Tool Registry, Personal Grievance Tools (A03), Human Support Tools (A06), Security & Audit Rules

---

## 1. Security & Allow-List Principles

1. **Explicit Allow-List Only:** A01 may invoke **only** the 7 named tools in this specification. Arbitrary function names, arbitrary SQL, arbitrary HTTP calls, or dynamic code execution are strictly prohibited.
2. **Verified Request/Session Identity (Zero Model-Trusted Auth Inputs):** For all tools, the backend MUST derive `is_authenticated`, `citizen.user_id`, and `session_owner` exclusively from the verified request/session context (`get_current_citizen` → `AuthenticatedCitizen.user_id` and server-side `support_sessions`). **No tool schema may accept `is_authenticated`, `user_id`, `citizen_user_id`, `role`, or `auth_state` from the AI model or client payload.** Any unexpected auth-override parameter in a tool call MUST be rejected (`UNEXPECTED_AUTH_PARAMETER`, 400).
3. **Read-Only Personal Access (A03) & Strict Field Allowlist:** A03 tools are strictly read-only (`SELECT` scoped by `citizen_user_id = auth_user_id`) and return **only** explicitly allowlisted citizen-visible fields. Officer-only internal notes, private details, exact GPS coordinates, staff PII, and unauthorised communication content are strictly excluded.
4. **No Cross-Citizen or Vector Leakage:** Private citizen grievance records (`app.grievance_private_details`, `app.grievance_locations`) MUST NOT be placed in any shared vector index or cross-citizen search.
5. **Approved Navigation Registry Only:** Tools returning navigation targets (`application_help`, `grievance_status_explanation`, and `suggested_actions`) MUST resolve routes deterministically from the server-side `APPROVED_NAVIGATION_REGISTRY`. The model MUST NEVER produce arbitrary URLs, external links, or unapproved redirect destinations.

---

## 2. Tool Registry Overview

| # | Tool Name | Owner Module | Auth Required | Mode | Timeout | Retries | Idempotent |
|---|---|---|---|---|---|---|---|
| 1 | `knowledge_search` | A02 | Optional (Public/Citizen) | Read-only | 3,000 ms | 1 (transient) | Yes |
| 2 | `personal_grievance_lookup` | A03 | **Yes** (`AuthenticatedCitizen`) | Read-only | 3,000 ms | 1 (transient) | Yes |
| 3 | `grievance_status_explanation` | A03 / A02 | Optional (Auth for personal ref) | Read-only | 2,500 ms | 1 (transient) | Yes |
| 4 | `application_help` | A02 | Optional (Public/Citizen) | Read-only | 2,000 ms | 1 (transient) | Yes |
| 5 | `language_selection` | A01 / Core | Optional (Auth to persist profile) | Idempotent Pref | 2,000 ms | 0 | Yes |
| 6 | `human_handoff_request` | A06 | Optional (Consent required) | Write (Support) | 4,000 ms | 0 (Idempotency Key) | Yes (via key) |
| 7 | `callback_request` | A06 | Optional (Consent + Contact) | Write (Support) | 4,000 ms | 0 (Idempotency Key) | Yes (via key) |

---

## 3. Detailed Tool Specifications

### Tool 1: `knowledge_search`
- **Purpose:** Retrieve approved LokSuno guides, FAQs, department/category directory info, policies, and public procedures.
- **Input Schema:**
  ```json
  {
    "query": "string (3..300 chars)",
    "locale": "en | hi | mr",
    "categories": ["faq | loksuno_user_guide | app_navigation | registration_procedure | department_directory | category_catalog | approved_policy | privacy_doc | accessibility_doc | public_service_procedure | verified_public_contact"],
    "limit": "integer (1..8, default 4)"
  }
  ```
- **Output Schema:** `{ "results": KnowledgeChunk[], "conflict_detected": boolean, "outdated_filtered_count": integer }`
- **Auth & Permissions:** None required (public-safe curated corpus only).
- **Validation:** Reject empty/whitespace queries or `limit > 8`. Strip PII patterns before logging telemetry.
- **Error Responses:** `KB_UNAVAILABLE`, `KB_INVALID_QUERY`, `TOOL_TIMEOUT`.
- **Audit Event:** `ai_support.tool.knowledge_search` (`safe_metadata`: `{ locale, result_count, conflict_detected }`).

---

### Tool 2: `personal_grievance_lookup` (A03)
- **Purpose:** Narrow, structured, read-only lookup of the **signed-in citizen's own** grievance summary, count, status, handling department, submission date, latest recorded update, pending clarification, SLA due date, and notifications sent.
- **Input Schema:**
  ```json
  {
    "lookup_mode": "summary_counts | list_recent | by_reference",
    "tracking_ref": "string | null (required when lookup_mode = by_reference, pattern ^[A-Z0-9-]{4,32}$)",
    "status_filter": "all | under_review | in_progress | resolved | closed (optional, default all)",
    "include_notifications": "boolean (default true)",
    "limit": "integer (1..10, default 5)"
  }
  ```
- **Citizen-Visible Field Allowlist (Exhaustive Output Contract):**
  - `total_submitted` (`integer`), `counts_by_group` (`under_review`, `in_progress`, `resolved`, `closed`)
  - Per grievance item (`app.grievances` scoped to `citizen_user_id = AuthenticatedCitizen.user_id`):
    - `tracking_ref`, `title`, `canonical_status`, `status_label`, `handling_department` (`department_name`), `broad_taluka`, `broad_locality`, `submitted_at` (`created_at`), `recorded_due_at` (`sla_due_at`)
  - `latest_update` (from `app.grievance_status_history`): `occurred_at`, `actor_kind`, `safe_note` (citizen-safe status note only)
  - `pending_clarification` (from `app.grievance_messages` scoped to owned `grievance_id` AND citizen-visible messages only): `is_pending` (`boolean`), `latest_department_prompt` (`string | null`, truncated/safe prompt only)
  - `notifications_sent` (from `app.notifications` scoped to `recipient_user_id = AuthenticatedCitizen.user_id`): `notification_type`, `safe_message`, `sent_at`, `is_read`
- **Explicit Exclusion / Denylist (MUST NEVER BE RETURNED):**
  - Officer-only internal notes (`app.grievance_internal_notes`)
  - Private complaint & reporter PII (`app.grievance_private_details`: `raw_complaint_text`, `reporter_display_name`, `reporter_contact_hint`, `confirmed_structured_draft`)
  - Exact GPS coordinates or accuracy metadata (`app.grievance_locations`: `exact_point`, `latitude`, `longitude`, `accuracy_metres`)
  - Staff identities (`assigned_officer_id`, `changed_by_user_id`, officer emails/names)
  - Internal workflow/policy/audit records (`app.ai_assessments`, `app.policy_decisions`, `app.audit_events` internal metadata)
  - Any cross-citizen or unauthorised communication content
- **Output Schema:**
  ```json
  {
    "total_submitted": "integer",
    "counts_by_group": { "under_review": 0, "in_progress": 0, "resolved": 0, "closed": 0 },
    "grievances": [
      {
        "tracking_ref": "string",
        "title": "string",
        "canonical_status": "string",
        "status_label": "string",
        "handling_department": "string",
        "broad_taluka": "string | null",
        "broad_locality": "string | null",
        "submitted_at": "ISO-8601",
        "recorded_due_at": "ISO-8601 | null",
        "latest_update": {
          "occurred_at": "ISO-8601",
          "actor_kind": "string",
          "safe_note": "string | null"
        },
        "pending_clarification": {
          "is_pending": "boolean",
          "latest_department_prompt": "string | null"
        },
        "notifications_sent": [
          {
            "notification_type": "string",
            "safe_message": "string",
            "sent_at": "ISO-8601",
            "is_read": "boolean"
          }
        ]
      }
    ]
  }
  ```
- **Auth & Permissions:** **Mandatory** `AuthenticatedCitizen`. Queries MUST filter by `citizen_user_id = AuthenticatedCitizen.user_id` AND enforce RLS. If `tracking_ref` belongs to another citizen, return `GRIEVANCE_NOT_FOUND` (404) — never reveal existence (`403` leakage avoidance).
- **Validation:** Strict `tracking_ref` format check; `limit` capped at 10. Reject any extra/unexpected fields.
- **Error Responses:** `AUTH_REQUIRED` (401), `GRIEVANCE_NOT_FOUND` (404), `INVALID_TRACKING_REF` (422), `DB_UNAVAILABLE` (503), `TOOL_TIMEOUT` (504).
- **Audit Event:** `ai_support.tool.personal_grievance_lookup` (`actor_user_id = citizen.user_id`, `safe_metadata`: `{ lookup_mode, result_count, has_ref: boolean }`).

---

### Tool 3: `grievance_status_explanation`
- **Purpose:** Explain a canonical LokSuno grievance status (`DRAFT`..`CLOSED`) and what citizen actions are expected (optionally contextualized to a citizen's own `tracking_ref`).
- **Input Schema:**
  ```json
  {
    "canonical_status": "DRAFT | SUBMITTED | TRIAGE_PENDING | NEEDS_CLARIFICATION | ASSIGNED | IN_PROGRESS | RESOLUTION_PENDING_REVIEW | RESOLVED | REOPENED | CLOSED",
    "tracking_ref": "string | null",
    "locale": "en | hi | mr"
  }
  ```
- **Output Schema:** `{ "canonical_status": "string", "localized_label": "string", "meaning": "string", "next_expected_step": "string", "citizen_action_required": "boolean", "recommended_route": "string | null" }`
- **Auth & Permissions:** Public for generic `canonical_status`; requires `AuthenticatedCitizen` if `tracking_ref` is supplied for personalized context.
- **Audit Event:** `ai_support.tool.grievance_status_explanation`.

---

### Tool 4: `application_help`
- **Purpose:** Return verified route navigation and UI workflow instructions for an approved LokSuno topic.
- **Input Schema (Model may ONLY choose an approved `topic_id`; zero auth or URL fields accepted):**
  ```json
  {
    "topic_id": "citizen_dashboard | submit_grievance | my_grievances | download_receipt | public_track | services_directory | citizen_profile | citizen_map | citizen_settings | privacy_policy | terms_of_use | accessibility_settings | help_faq | ai_assistant_voice",
    "locale": "en | hi | mr"
  }
  ```
- **Output Schema:** `{ "topic_id": "string", "title": "string", "steps": ["string"], "target_route": "string (resolved from APPROVED_NAVIGATION_REGISTRY)", "requires_sign_in": "boolean", "user_signed_in": "boolean (derived from verified request/session context)" }`
- **Approved Navigation Registry (`APPROVED_NAVIGATION_REGISTRY` — Exhaustive):**

| `topic_id` | Canonical `target_route` | `requires_sign_in` |
|---|---|---|
| `citizen_dashboard` | `/` | `true` |
| `submit_grievance` | `/?view=new_grievance` | `true` |
| `my_grievances` | `/?view=my_grievances` | `true` |
| `download_receipt` | `/?view=my_grievances` | `true` |
| `citizen_profile` | `/?view=profile` | `true` |
| `citizen_map` | `/citizen/map` | `true` |
| `citizen_settings` | `/citizen/settings` | `true` |
| `ai_assistant_voice` | `/assistant/voice` | `true` |
| `public_track` | `/track` | `false` |
| `services_directory` | `/services` | `false` |
| `help_faq` | `/help` | `false` |
| `privacy_policy` | `/policies/privacy` | `false` |
| `terms_of_use` | `/policies/terms` | `false` |
| `accessibility_settings` | `/accessibility` | `false` |

- **Auth & Permissions:** Public or Citizen. The backend derives `user_signed_in` from verified request/session context (`get_current_citizen` optional check) — **never** from tool input. If `requires_sign_in === true` and `user_signed_in === false`, the guidance includes sign-in instruction (`/login`) alongside the target route.
- **Validation:** `topic_id` MUST match `APPROVED_NAVIGATION_REGISTRY`; any unapproved `topic_id` or model-supplied URL/redirect target MUST be rejected (`INVALID_NAVIGATION_TOPIC`, 422).
- **Audit Event:** `ai_support.tool.application_help`.

---

### Tool 5: `language_selection`
- **Purpose:** Resolve or update the citizen's preferred portal language (`en`, `hi`, `mr`, or supported Google Translate Indian language code).
- **Input Schema:** `{ "language_code": "string (2..10 chars)", "persist_to_profile": "boolean (default false)" }`
- **Output Schema:** `{ "applied_language": "string", "is_native": "boolean", "persisted_to_profile": "boolean" }`
- **Auth & Permissions:** Public for session/local switch; **requires `AuthenticatedCitizen`** to persist `en|hi|mr` via `app.user_profiles` (`PUT /api/v1/me/profile`).
- **Validation:** Validate against `NATIVE_LANGUAGES` (`en|hi|mr`) + `GOOGLE_INDIAN_LANGUAGES` allowlist.
- **Audit Event:** `ai_support.tool.language_selection`.

---

### Tool 6: `human_handoff_request` (A06)
- **Purpose:** Create a citizen-support human handoff ticket when the citizen requests human support or AI escalates. **Distinct from departmental grievance assignment.**
- **Input Schema:**
  ```json
  {
    "session_id": "UUID",
    "consent_to_share_summary": "boolean (MUST be true)",
    "summary": "string (10..1000 chars, PII-minimized)",
    "preferred_language": "en | hi | mr",
    "reason_code": "USER_REQUESTED | AI_LOW_CONFIDENCE | REPEATED_CLARIFICATION_FAILURE | COMPLEX_POLICY_QUERY",
    "idempotency_key": "string (8..64 chars)"
  }
  ```
- **Output Schema:**
  ```json
  {
    "handoff_id": "UUID",
    "status": "QUEUED | NO_AGENT_AVAILABLE | CONNECTED | CANCELLED",
    "availability_verified": "boolean",
    "queue_position": "integer | null",
    "estimated_wait_note": "string | null",
    "fallback_options": ["callback_request", "standard_grievance_form", "help_page"]
  }
  ```
- **Auth & Permissions:** Public or Citizen (`owner_user_id` derived from session). **Hard Gate:** Reject with `CONSENT_REQUIRED` (400) if `consent_to_share_summary !== true`.
- **Honesty Rule:** Never return `CONNECTED` or claim an agent is online unless `availability_verified === true` from a live support queue service; otherwise return `NO_AGENT_AVAILABLE` with `fallback_options`.
- **Audit Event:** `ai_support.tool.human_handoff_request` (`safe_metadata`: `{ handoff_id, status, reason_code }`).

---

### Tool 7: `callback_request` (A06)
- **Purpose:** Log an asynchronous support callback request when live chat is unavailable or the citizen prefers a phone callback. (Note: in-app chat handoff does **not** transfer a live telephone call.)
- **Input Schema:**
  ```json
  {
    "session_id": "UUID",
    "consent_to_share_summary": "boolean (MUST be true)",
    "contact_phone_or_hint": "string (7..20 chars)",
    "preferred_time_window": "MORNING_9_12 | AFTERNOON_12_16 | EVENING_16_19 | ANYTIME",
    "preferred_language": "en | hi | mr",
    "topic_summary": "string (10..500 chars)",
    "idempotency_key": "string (8..64 chars)"
  }
  ```
- **Output Schema:**
  ```json
  {
    "callback_id": "UUID",
    "status": "REQUESTED | SCHEDULED | NO_SLOT_AVAILABLE | COMPLETED | CANCELLED",
    "reference_code": "string",
    "disclaimer": "string (states callback is for portal support, not emergency 112)"
  }
  ```
- **Auth & Permissions:** Public or Citizen; requires explicit `consent_to_share_summary === true`.
- **Audit Event:** `ai_support.tool.callback_request` (must **never** log raw phone number in `safe_metadata`).

---

## 4. Contract Validation Examples

### Example 1 — Reject Model-Injected Authentication State (`UNEXPECTED_AUTH_PARAMETER`)
```json
// INVALID tool call from model (MUST BE REJECTED):
{
  "tool": "application_help",
  "arguments": {
    "topic_id": "submit_grievance",
    "locale": "en",
    "is_authenticated": true
  }
}
// Expected validation result: 400 UNEXPECTED_AUTH_PARAMETER (auth state must be derived from verified session context)
```

### Example 2 — Reject Arbitrary Redirect / Unapproved Navigation Topic (`INVALID_NAVIGATION_TOPIC`)
```json
// INVALID tool call from model (MUST BE REJECTED):
{
  "tool": "application_help",
  "arguments": {
    "topic_id": "https://evil.example/phish",
    "locale": "en"
  }
}
// Expected validation result: 422 INVALID_NAVIGATION_TOPIC (must match APPROVED_NAVIGATION_REGISTRY)
```

### Example 3 — Personal Grievance Lookup Allowlist vs. Excluded Private/Staff Data
```json
// VALID A03 output (allowlisted citizen-visible fields only):
{
  "total_submitted": 1,
  "counts_by_group": { "under_review": 1, "in_progress": 0, "resolved": 0, "closed": 0 },
  "grievances": [
    {
      "tracking_ref": "LS-2026-0042",
      "title": "Water leakage near Vazirabad",
      "canonical_status": "NEEDS_CLARIFICATION",
      "status_label": "Needs Clarification",
      "handling_department": "Water Supply Department",
      "broad_taluka": "Nanded",
      "broad_locality": "Vazirabad",
      "submitted_at": "2026-11-30T10:00:00Z",
      "recorded_due_at": "2026-12-03T18:00:00Z",
      "latest_update": {
        "occurred_at": "2026-12-01T09:15:00Z",
        "actor_kind": "officer",
        "safe_note": "Please share landmark near water valve."
      },
      "pending_clarification": {
        "is_pending": true,
        "latest_department_prompt": "Please confirm street landmark."
      },
      "notifications_sent": []
    }
  ]
}
// MUST NOT contain: internal_notes, raw_complaint_text, reporter_contact_hint, exact_point, latitude, longitude, assigned_officer_id.
```
