# LokSuno AI — A00: Citizen Support Domain Contract

**Module:** A00 (Developer A — Citizen Support AI Domain)  
**Branch:** `feat/ai-a00-support-contract`  
**Status:** Architecture & Contract Specification (Pre-A01)  
**Scope:** Citizen Support AI Architecture, Intents, Knowledge Retrieval (A02), Conversation & Session Memory, and Frontend Integration Contracts

---

## 1. Purpose & Non-Goals

A00 establishes the stable, implementation-ready domain contracts for **LokSuno Citizen Support AI** so modules **A01–A09** can be built independently without guessing authentication, database ownership, tool permissions, or frontend integration behavior.

- **In Scope:** Citizen support intent taxonomy, semantic/multilingual/code-switched disambiguation, A02 knowledge retrieval rules, A03 read-only personal grievance lookup rules, A06 human support/callback contracts, bounded session/conversation contracts, frontend assistant/widget contracts, and A09 telemetry contracts.
- **Explicitly Out of Scope:** Implementing the LLM orchestrator (A01), vector/FTS indexer (A02), runtime tools (A03/A06), or modifying Developer B modules, global routers (`backend/app/main.py`), canonical shared schemas, or Supabase migrations.

---

## 2. Actual LokSuno Platform Baseline (Verified vs. Proposed)

Contracts must build on **actual verified platform capabilities** and never present proposed AI endpoints or tables as already implemented.

### 2.1 Existing Verified Platform Capabilities
- **Authentication & Identity (`backend/app/core/auth.py`):**
  - Supabase Auth JWT verification (`verify_supabase_access_token` via JWKS `ES256`/`RS256`/`EdDSA` or `/auth/v1/user` fallback) producing `AuthenticatedCitizen(user_id: UUID, email: str | None)` from `get_current_citizen`.
  - User profiles in `app.user_profiles` (`id`, `display_name`, `preferred_language` `en|hi|mr`, `created_at`, `updated_at`), exposed via `GET /api/v1/me/profile` and `PUT /api/v1/me/profile`.
- **Citizen Grievance & Tracking APIs (`backend/app/api/v1/citizen.py`):**
  - Owner-isolated CRUD & detail: `POST /api/v1/grievances`, `GET /api/v1/grievances` (filterable by `all|under_review|in_progress|resolved|closed`), `GET /api/v1/grievances/{ref_or_id}`, `GET /api/v1/grievances/{ref_or_id}/receipt.pdf`.
  - Communication & timeline: `GET/POST /api/v1/grievances/{ref_or_id}/messages` (C8), `GET /api/v1/grievances/{ref_or_id}/activity-timeline` (C10), `GET /api/v1/grievances/{ref_or_id}/resolution-feedback` (C9).
  - Consent: `GET /api/v1/consent`, `POST /api/v1/consent/grant`, `POST /api/v1/consent/revoke` (P3).
- **Catalogues & Public APIs (`public_grievances.py`, `public_transparency.py`, `citizen.py`):**
  - `GET /api/v1/catalog/categories` (`app.category_master`), `GET /api/v1/catalog/jurisdictions` (`app.jurisdictions`), `GET /api/v1/catalog/departments` (`app.departments`, note `is_real_contact = false` on seeded demo rows).
  - Unauthenticated public tracking: `GET /api/v1/public/grievances/{public_reference}` and `GET /api/v1/public/transparency/summary`.
- **Database Schema (`docs/db/LOKSUNO_ACTUAL_SCHEMA.md`):**
  - Privacy-split grievance tables (`app.grievances`, `app.grievance_private_details`, `app.grievance_locations`) with `RLS enabled=true, force=true`.
  - Existing live `app.notifications` (`recipient_user_id`, `grievance_id`, `notification_type`, `template_key`, `safe_message`, `read_at`) and `app.audit_events` (`grievance_id`, `actor_user_id`, `actor_kind`, `action`, `target_table`, `target_id`, `policy_version`, `outcome`, `safe_metadata`).
- **Frontend Routes & i18n (`frontend/src/App.tsx`, `i18n/locales/{en,hi,mr}.json`):**
  - Routes: `/`, `/services`, `/services/:slug`, `/track`, `/login`, `/register`, `/auth/confirm`, `/forgot-password`, `/help`, `/policies/privacy`, `/policies/terms`, `/accessibility`, `/assistant`, `/assistant/voice`, `/citizen/map`, `/citizen/settings` (`/citizen/privacy`).
  - Native UI locales: `en`, `hi`, `mr` + Google Translate fallback for 18+ additional Indian languages.
  - Independent Emergency action: `<EmergencyCallButton />` (`tel:112` direct dialler link).

### 2.2 Proposed A-Domain Capabilities (Not Yet Implemented)
- `/api/v1/ai/support/*` session, messaging, knowledge search, personal lookup, human handoff, callback, and telemetry endpoints.
- Proposed support tables (`app.support_sessions`, `app.support_messages`, `app.support_handoffs`, `app.support_callbacks`, `app.knowledge_documents`, `app.knowledge_chunks`, `app.support_telemetry_events`) — documented for the migration steward in `A00_IMPLEMENTATION_BOUNDARIES.md`.
- Citizen-facing `GET /api/v1/notifications` read endpoint (live `app.notifications` table exists, but no citizen HTTP read endpoint is currently exposed).

---

## 3. Supported Citizen-Support Intents

### 3.1 Dynamic Intent Recognition Principles
1. **No brittle keyword matching:** Intent classification MUST NOT rely on a fixed list of exact keywords, regexes, or hardcoded phrases.
2. **Linguistic resilience:** A01 must handle paraphrases, spelling mistakes, informal phrasing, incomplete sentences, and **English / Hindi / Marathi code-switching** (e.g., *"mera water complaint LS-2026-0042 abhi tak pending kyun hai?"* or *"पाणी पुरवठा तक्रार कुठे नोंदवायची?"*).
3. **Clarification over premature rejection:** When an utterance is ambiguous between two or more valid intents (e.g., *"check my complaint"* without a reference, or *"water problem"* which could be service info vs. guidance to file), A01 MUST ask a concise, single-turn clarifying question rather than rejecting or guessing destructively.

### 3.2 Extensible Intent Registry

| Intent ID | Category | Representative Examples (Non-Exhaustive) | Expected Behaviour | Allowed Tools | Auth & Permissions | Fallback / Clarification |
|---|---|---|---|---|---|---|
| `support.general_help` | General LokSuno assistance | "What is LokSuno?", "How does this portal help?" | Concise overview of LokSuno capabilities + next steps. | `knowledge_search`, `application_help` | Public or Citizen | Offer topic chips (Report issue, Track status, Services). |
| `support.app_navigation` | Application usage & navigation | "Where do I download my PDF receipt?", "Settings kahan hai?" | Step-by-step navigation instructions with exact route links. | `application_help`, `knowledge_search` | Public or Citizen | Clarify whether user is signed in or on public portal. |
| `support.submission_guidance` | Grievance submission guidance | "How to report a pothole?", "Photo upload nahi ho raha" | Explain standard form flow (`/?view=new_grievance`), required fields, evidence limits (10 MB, JPG/PNG/WebP/PDF). **Never** create/submit via B03. | `knowledge_search`, `application_help` | Public or Citizen | Direct link to standard grievance form; clarify category if asked. |
| `support.personal_grievance_status` | Personal grievance status enquiries | "What is the status of my complaint?", "LS-2026-0012 ka update?" | Read-only lookup of citizen's own grievances, status, department, SLA due date, latest update, or pending clarification. | `personal_grievance_lookup`, `grievance_status_explanation` | **Signed-in Citizen required** (`AuthenticatedCitizen`) | If unauthenticated: prompt sign-in (`/login`) or offer public `/track` with tracking ref. If multiple open grievances: list refs and ask which one. |
| `support.department_service_info` | Department & service info | "Which department handles street lights?", "Water supply SLA kitna hai?" | Return verified department, category, and target SLA working days from `category_master` / `departments`. | `knowledge_search`, `application_help` | Public or Citizen | If `is_real_contact=false` on seeded dept row, state verified portal channels only; never invent phone/email. |
| `support.policy_procedure` | Policy & procedure questions | "How is my GPS data protected?", "What is k=5 privacy?" | Explain DPDP privacy policy, consent, anonymisation, retention, or terms with citations. | `knowledge_search` | Public or Citizen | Cite exact policy doc; if outside published policy, state unavailability honestly. |
| `support.notification_explanation` | Notifications & update explanations | "Why did I get a Needs Clarification alert?", "What does Resolution Pending Review mean?" | Explain canonical status meaning, notification/update context, and citizen action needed (e.g., reply in thread). | `grievance_status_explanation`, `personal_grievance_lookup`, `knowledge_search` | Public for generic status; **Citizen auth** for personal notification/update | Ask for status name or grievance ref if unspecified. |
| `support.multilingual_assistance` | Multilingual assistance | "Marathi madhe sanga", "Switch to Hindi" | Respond in requested language (`en`/`hi`/`mr`) or guide user to `LanguageSelector` / Profile language setting. | `language_selection` | Public or Citizen | Only persist profile preference when signed in (`PUT /api/v1/me/profile`); otherwise apply local/session preference. |
| `support.voice_assistance` | Voice assistance | User activates `/assistant/voice` or asks for voice help | Operate cleanly in voice-compatible concise text turns; respect pending voice-orchestration state if STT/TTS provider is disconnected. | Same as underlying intent | Public or Citizen | If voice provider unavailable, fall back to text mode + Standard Form without blocking. |
| `support.human_handoff` | Human support requests | "Talk to a real person", "Connect me to support agent" | Explain consent requirement, request user consent to share bounded conversation summary, create support handoff if available. | `human_handoff_request` | Public or Citizen (callback/handoff contact required if anon) | **Never** claim a live agent is online without verified availability; offer callback or Standard Form if unavailable. |
| `support.callback_request` | Callback requests | "Call me back tomorrow morning", "Phone par baat karni hai" | Collect preferred time window, language, and safe contact hint; create callback ticket (`support_callbacks`). | `callback_request` | Citizen auth or verified contact consent | Clarify preferred language and time window; confirm queue status honestly. |
| `support.emergency` | Emergency assistance | "Fire in building!", "Live electric wire fell", "Medical emergency" | Immediately surface `Call 112` direct `tel:112` action and safety notice. **Do not** delay with multi-turn intake or AI chit-chat. | None (direct UI `tel:112` bypass) | Public or Citizen | Always display `tel:112` button immediately; never route 112 through AI orchestration. |
| `support.unsupported` | Unsupported / out-of-scope requests | "Approve my grievance", "Assign to officer X", "Book a train ticket" | Politely state domain boundary, explain what LokSuno Support can/cannot do, and offer valid alternatives. | None | Public or Citizen | Never fabricate answers or attempt unauthorized mutations. |
| `support.ambiguous` | Ambiguous / underspecified utterances | "Help", "Status", "Problem hai" | Ask one focused clarifying question with 2–3 safe suggested options. | None until clarified | Public or Citizen | After 2 failed clarification turns, offer Standard Form or Human Support. |

---

## 4. Knowledge Retrieval Contract (A02)

### 4.1 Approved Knowledge Categories
A02 may index and retrieve **only** curated, approved, non-PII public/operational documents:
1. `loksuno_user_guide` — LokSuno user guides & onboarding steps
2. `faq` — Verified Frequently Asked Questions (`/help`)
3. `app_navigation` — Application routes, sidebar items, and UI workflows
4. `registration_procedure` — Grievance filing, evidence rules, offline drafts, correction requests
5. `department_directory` — Verified `app.departments` & `app.jurisdictions` metadata
6. `category_catalog` — Verified `app.category_master` categories, subcategories, default priority, SLA days
7. `approved_policy` — Terms of Use, SLA disclaimers, moderation/correction policies
8. `privacy_doc` — DPDP Privacy Policy, consent purposes, `k=5` anonymisation rules
9. `accessibility_doc` — WCAG 2.1 AA Accessibility Statement & display controls
10. `public_service_procedure` — Approved municipal/government service procedures (explicitly tagged as external procedure)
11. `verified_public_contact` — Verified public helpline (`112`) and explicitly verified municipal contacts (`is_real_contact = true` only; demo/synthetic contacts with `is_real_contact = false` MUST be excluded)

### 4.2 Provenance, Source Distinction & Result Format
Every retrieved chunk MUST distinguish **`source_origin: "loksuno_application" | "external_government_procedure"`** so the assistant never confuses UI instructions with statutory government rules.

```json
{
  "query": "how to download grievance receipt",
  "locale": "en",
  "results": [
    {
      "chunk_id": "kb_guide_receipt_01",
      "document_id": "doc_citizen_guide_v1",
      "title": "Downloading Your Grievance PDF Receipt",
      "category": "loksuno_user_guide",
      "source_origin": "loksuno_application",
      "authority_tier": "official_platform_guide",
      "jurisdiction_scope": "platform_wide",
      "service_scope": "all",
      "source_url_or_route": "/?view=my_grievances",
      "effective_date": "2026-11-30",
      "valid_until": null,
      "version": "1.0.0",
      "is_outdated": false,
      "relevance_score": 0.91,
      "confidence_band": "high",
      "excerpt": "Open My Grievances or Grievance Details and select Download PDF Receipt.",
      "citation_label": "LokSuno Citizen Guide (v1.0.0)"
    }
  ],
  "conflict_detected": false,
  "outdated_filtered_count": 0
}
```

### 4.3 Knowledge-Source Precedence Hierarchy (Mandatory)
When multiple candidate documents match a query or conflict with one another, A02 and A01 MUST evaluate precedence in this **strict 4-tier order** (conflicting sources MUST NOT be resolved using recency alone):

1. **Tier 1 — Approved Authoritative Source:** Official statutory/departmental policy or verified database catalog (`app.category_master`, `app.departments`, `official_policy`) outranks general LokSuno FAQs/user guides, which outrank secondary summaries. For contacts, `is_real_contact = true` is mandatory; unverified/demo contacts are never authoritative.
2. **Tier 2 — Applicable Jurisdiction & Service Scope:** A document scoped to the citizen's applicable jurisdiction (e.g., `Nanded Municipal Corporation` / specific taluka) and specific service/department outranks a generic or mismatched-jurisdiction document, even if the generic document has a newer timestamp.
3. **Tier 3 — Effective Date & Validity Window:** Currently in-force documents (`effective_date <= current_date` and (`valid_until IS NULL` or `valid_until >= current_date`)) outrank future-scheduled or expired/deprecated documents.
4. **Tier 4 — Version & Recency (Tie-Breaker Only):** Only when Tiers 1, 2, and 3 are equal may higher semantic `version` or more recent `effective_date` break the tie.

### 4.4 Retrieval Edge-Case Rules
- **Citations:** Every factual claim grounded in A02 MUST carry a structured citation (`document_id`, `title`, `citation_label`, `authority_tier`, `source_url_or_route`).
- **No-Result Behaviour:** Return empty `results: []`. A01 MUST state clearly that verified information is not available and offer `/help`, `/services`, or Human Support — **never invent government rules, fees, or deadlines**.
- **Conflicting Sources:** When two active documents at the same precedence level disagree (e.g., SLA or eligibility), A02 flags `conflict_detected: true` and returns both with `authority_tier`, `jurisdiction_scope`, `effective_date`, and `version`; A01 presents the higher-precedence authoritative source, explicitly notes the discrepancy if unresolved, and recommends human confirmation.
- **Outdated Documents:** Documents marked `status = "deprecated"` or past `valid_until` are excluded by default (`is_outdated = true`); if only outdated info exists, A01 must warn the user that the procedure may be outdated.
- **Re-indexing:** Triggered deterministically on catalog/policy updates via content `sha256` diffing (`reindexed_at`, `source_hash`), keeping `en`, `hi`, and `mr` language metadata synchronized.

### 4.5 Precedence Validation Examples
- **Example A (Authoritative > Newer Unofficial Summary):** An official Nanded Municipal Solid Waste SLA policy (`authority_tier: "official_policy"`, `effective_date: "2026-06-01"`) conflicts with a newer general FAQ draft (`authority_tier: "faq_summary"`, `effective_date: "2026-11-15"`). **Result:** Official policy wins via Tier 1; recency does NOT override authority.
- **Example B (Scoped Jurisdiction > Newer Generic Doc):** A Nanded Urban Water Supply circular (`jurisdiction_scope: "NANDED_URBAN"`, `effective_date: "2026-08-01"`) conflicts with a newer state-level generic guideline (`jurisdiction_scope: "STATE_GENERIC"`, `effective_date: "2026-10-01"`). **Result:** Applicable jurisdiction circular wins via Tier 2.

---

## 5. Conversation & Session Contracts

- **Session Identification:** `session_id` (UUID v4) bound to `owner_user_id` (`UUID | null` for anonymous public sessions; `AuthenticatedCitizen.user_id` for signed-in sessions).
- **Session Ownership & Isolation:**
  - Signed-in sessions (`owner_user_id IS NOT NULL`) can ONLY be read/resumed/messaged by the matching `AuthenticatedCitizen.user_id`.
  - Anonymous sessions use an opaque short-lived `anonymous_session_token` (hashed server-side) and **cannot** access A03 personal grievance tools.
  - Signing in may optionally bind an anonymous public session to the newly verified user, but never exposes another user's session.
- **Message Structure (`SupportMessage`):**
  - `message_id` (UUID), `session_id` (UUID), `role` (`"citizen" | "assistant" | "system_notice" | "human_agent"`), `content` (bounded text, max 4000 chars), `language` (`"en" | "hi" | "mr" | string`), `citations[]`, `tool_calls_summary[]` (safe tool names/outcomes only, no raw tokens), `created_at` (ISO-8601 UTC).
- **Bounded Session Memory:**
  - Active context window holds at most the last **20 turns** (or **8,000 tokens**) plus a structured, non-PII `conversation_state` (`active_intent`, `clarification_pending`, `preferred_language`, `active_grievance_ref` reference string only).
  - **Prohibition:** Never copy raw `grievance_private_details`, attachment contents, or cross-citizen records into persistent conversation memory.
- **Lifecycle:** `ACTIVE` → `WAITING_HUMAN` → `IDLE_EXPIRED` (default 24h inactivity for signed-in, 2h for anonymous) → `CLOSED`. Expired sessions return `SESSION_EXPIRED` and allow starting a fresh session cleanly.

---

## 6. Frontend Integration Contracts

The future floating support widget and `/assistant` (`/assistant/voice`) panel will consume a unified `SupportClientController` state contract:

- **Initialization:** Accepts `{ isAuthenticated, preferredLanguage, pageContext }`.
- **Safe `pageContext` Allowlist:**
  - Allowed: `{ route: string, page_title: string, help_topic?: string, locale: string }` (where `route` must match an approved LokSuno route pattern).
  - **Prohibited:** Never auto-attach form inputs, complaint descriptions, citizen names, emails, GPS coordinates, or grievance detail payloads just because the assistant widget is open.
- **Safe Navigation / Redirect Rule:**
  - Any `suggested_actions` or navigation links rendered by the widget MUST originate exclusively from the server-side `APPROVED_NAVIGATION_REGISTRY` (see `A00_TOOL_AND_PERMISSION_SPECIFICATION.md`). The model MUST NOT emit arbitrary URLs, external links, or unapproved redirect targets.
- **UI States Required:**
  - `idle` | `initializing` | `loading_response` | `executing_tool` (shows non-technical status e.g. *"Checking your grievance status..."*) | `rendering_citations` | `waiting_human` | `callback_confirmed` | `error` (with retry & Standard Form fallback).
- **Widget Controls:**
  - Minimize / reopen preserves in-memory `session_id` and scroll position without re-initializing.
  - Always displays an independent `Call 112` (`tel:112`) escape hatch that bypasses AI orchestration.

---

## 7. Dynamic Engineering Standard (Mandatory for A01–A09)

1. All intent routing, entity extraction, disambiguation, and tool parameter validation MUST be general-purpose and schema-driven — never hardcoded to a few demo questions or sample tracking IDs.
2. Every bug fix or edge case discovered in A01–A09 must identify the general problem class, implement a reusable fix, and add regression tests covering valid, invalid, ambiguous, boundary, code-switched, and unexpected inputs.
