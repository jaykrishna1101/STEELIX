# LokSuno AI — A00: Implementation Boundaries & Migration Notes

**Module:** A00 (Developer A — Citizen Support AI Domain)  
**Branch:** `feat/ai-a00-support-contract`  
**Scope:** Strict Domain A vs. Domain B Boundaries, Prohibited Operations, Proposed Schema Notes (Migration Steward), and A01–A09 Roadmap

---

## 1. Strict Domain Boundaries (Developer A vs. Developer B)

### 1.1 What Domain A (`A00–A09`) MUST NOT Do
1. **No Grievance Creation / Submission:** Domain A MUST NOT draft grievances through Developer B's future drafting module or submit grievances via B03 (`POST /api/v1/grievances`). It may only explain the reporting process and link citizens to `/?view=new_grievance` or `/services`.
2. **No Cross-Citizen Data Access:** Never query or expose another citizen's grievances, private details, attachments, or GPS coordinates.
3. **No Officer / Supervisor Decisions:** Never approve, reject, assign, reassign, close, or reopen official grievances (`app.grievances`, `app.grievance_assignments`, `app.grievance_status_history`).
4. **No SLA Adjudication:** Never compute or override official SLA deadlines or working-day calendars (`app.department_sla_calendars`, O5). May only display recorded `sla_due_at` returned by A03.
5. **No Unrestricted Database / SQL Access:** All DB access must go through parameterized, owner-scoped backend services with RLS enforced.
6. **No Interference with Emergency 112:** `tel:112` remains an independent, client-direct escape hatch.

### 1.2 Shared File & Ownership Rules
- **Developer A Owned (Future A01–A09):** Dedicated `backend/app/features/ai_support/` (or `backend/app/agents/support/`), `docs/ai/support/`, and Citizen Support UI widget/panel integration.
- **Do Not Modify Without Owner Approval:** Developer B feature directories, `backend/app/main.py` global router wiring (until integration), shared package files, or canonical shared API types.

---

## 2. Proposed Database Schema Notes (For Migration Steward Review)

> **Important:** **No Supabase migrations were created or applied in A00.** The tables below are proposed for future A01/A02/A06/A09 modules and require Migration Steward review before creation:

1. `app.support_sessions` — `id (uuid PK)`, `owner_user_id (uuid nullable FK -> app.user_profiles.id)`, `anon_token_hash (text nullable)`, `status (ACTIVE|WAITING_HUMAN|IDLE_EXPIRED|CLOSED)`, `preferred_language (en|hi|mr)`, `conversation_state (jsonb, non-PII)`, `expires_at`, `created_at`, `updated_at`. RLS: owner-only (`owner_user_id = app.current_actor_id()`).
2. `app.support_messages` — `id (uuid PK)`, `session_id (uuid FK -> app.support_sessions.id ON DELETE CASCADE)`, `role (citizen|assistant|system_notice|human_agent)`, `content (text)`, `language`, `citations (jsonb)`, `tool_calls_summary (jsonb)`, `created_at`. RLS: via parent `support_sessions` ownership.
3. `app.knowledge_documents` & `app.knowledge_chunks` — Curated non-PII knowledge base (`category`, `source_origin`, `version`, `effective_date`, `valid_until`, `status`, `locale`, `source_hash`, `embedding vector`). Public-read / service-write RLS.
4. `app.support_handoffs` & `app.support_callbacks` — Support helpdesk queue & callback tickets (`session_id`, `owner_user_id`, `consent_granted_at`, `bounded_summary`, `status`, `preferred_time_window`, `preferred_language`). Strictly isolated from `app.grievance_assignments`.
5. `app.support_telemetry_events` — Non-PII outcome & latency events (`event_id`, `event_type`, `outcome`, `trace_id`, `safe_dimensions jsonb`, `occurred_at`).

---

## 3. A01–A09 Independent Implementation Map

- **A01 (Orchestrator & Session Engine):** Implements `POST/GET/DELETE /api/v1/ai/support/sessions*`, semantic/multilingual intent routing, clarification loop, and allow-listed tool execution using `A00_SUPPORT_DOMAIN_CONTRACT.md` & `A00_TOOL_AND_PERMISSION_SPECIFICATION.md`.
- **A02 (Knowledge Retrieval):** Implements curated indexing & `knowledge_search` / `application_help` with provenance, conflict, and outdated-doc handling.
- **A03 (Personal Grievance Read Tools):** Implements `personal_grievance_lookup` & `grievance_status_explanation` strictly scoped by `AuthenticatedCitizen.user_id`.
- **A06 (Human Handoff & Callback):** Implements `human_handoff_request` & `callback_request` with explicit consent gate and honest availability reporting.
- **A09 (Support Telemetry):** Implements `support.*` event emission with PII exclusion and separation from official grievance resolution metrics.
