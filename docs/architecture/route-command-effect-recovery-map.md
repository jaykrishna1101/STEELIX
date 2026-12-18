# LokSuno Architecture, Consolidation & Route-to-Recovery Map

This document captures the verified post-consolidation architecture across **Phases A–G**, the applied Supabase schema migrations (`20261204000600`–`20261206000100`), module boundaries, and the end-to-end **Route -> Contract -> Command -> Effect -> Recovery** map for operating LokSuno truthfully without synthetic fallbacks.

---

## 1. Authoritative Platform Invariants

1. **Single Case Lifecycle:** Manual intake, Open311, field capture, AI draft submission, and email-intake conversion all funnel through `create_grievance_record_in_tx` ([`grievance_intake_service.py`](../../backend/app/services/grievance_intake_service.py)) with idempotency keys, category policy lookup, jurisdictional routing overrides (`app.department_routing_overrides`), working-day SLA calculation (`app.department_work_calendars` / `features/sla/service.py`), status history, audit append (`record_audit_event`), and transactionally queued classification work.
2. **Restricted Database Roles & RLS:** Staff and citizen paths use `open_rls_transaction(user_id, settings)`; background worker, webhook, and token-isolation paths use `open_backend_service_transaction(settings, actor_user_id=...)` operating under the restricted `loksuno_service_worker` role.
3. **Separated Decisions vs. External Effects:** Supervisor approvals (`app.ai_action_approvals`) remain `APPROVED` (never marked `EXECUTED` or `COMPLETED`) until deterministic execution succeeds; outbound email delivery persists `UNCERTAIN` when provider acceptance cannot be confirmed via RFC822 Sent lookup and blocks blind resends without explicit `confirm_resend_risk=true`.
4. **Honest Capability & Unavailability Reporting:** Non-executable connectors (`mcp`, `webhook`, `database`), unconfigured model/embedding providers, unverified CNN visual similarity (`ConfiguredImageEmbeddingTransport.is_configured() -> False`), and unsupported digest settings report explicit unconfigured/unavailable states rather than fabricated success.

---

## 2. Supabase Migrations Added (Phases B–G)

| Migration | Responsibility |
|---|---|
| `20261204000600_phase_b_intake_idempotency_and_worker_role.sql` | Unified intake idempotency constraints & restricted `loksuno_service_worker` grants |
| `20261204000700_phase_c_support_sessions_handoff_and_fencing.sql` | Durable AI support Postgres sessions/handoffs & lease/attempt fencing columns |
| `20261204000800_phase_d_notifications_email_and_evidence.sql` | Notification outbox adapter state, durable email sync checkpoints & evidence linkage |
| `20261204000900_phase_e_splits_rag_and_connectors.sql` | `SCHEDULED` department split plans, routing-override index & worker split permissions |
| `20261204001000_phase_f_notifications_and_security.sql` | Department-scoped notification outbox RLS (`department_id` / `grievance_id`) & suppression constraints |
| `20261204001100_phase_g_durable_report_exports.sql` | Persistent `app.report_export_jobs` metadata (`filename`, `mime_type`, `byte_size`, `selected_fields`, `storage_object_key`) & owner RLS |
| `20261206000100_public_rate_limit_windows.sql` | Shared PostgreSQL sliding-window table & RPC (`app.public_rate_limit_windows`) for distributed intake/public rate limiting |

---

## 3. Route -> Contract -> Command -> Effect -> Recovery Map

### A. Public Auth, Discovery & Recovery

| UI Route (`App.tsx`) | API Endpoint(s) | Request / Contract | Service Command | Persisted / External Effect | Failure & Recovery Path |
|---|---|---|---|---|---|
| `/`, `/home`, `/services`, `/services/:slug`, `/track`, `/help`, `/policies/privacy`, `/policies/terms`, `/accessibility` | `GET /api/v1/public/grievances`, `GET /api/v1/public/transparency/*` | Public projection schemas (`PublicGrievanceItem`, metadata filters) | `public_grievance_service` + `redact_public_free_text` | Read-only redacted public projections; PII scrubbed even on non-sensitive titles | Empty / unavailable state rendered cleanly; no raw table exposure |
| `/login`, `/admin/login`, `/register`, `/auth/confirm`, `/forgot-password`, `/reset-password`, `/auth/callback` | Supabase Auth (`signInWithOtp`, `signInWithPassword`, `resetPasswordForEmail`, `updateUser`) | PKCE / token_hash exchange & `PASSWORD_RECOVERY` event | `authService.ts` (`processAuthCallbackAndRestoreSession`, `updateRecoveredPassword`) | Single Supabase session source (`loksuno_token` fallback removed); sign-out clears companion/translate state | Expired/invalid links show explicit error & fresh-link prompt |
| Unmatched path (`*`) & Lazy failures | Client router in `App.tsx` | SPA route match + React error boundary | `NotFoundPage` (`404`) + `AppErrorBoundary` | Clean fallback UI without infinite spinner or silent blank page | Reload button or `/portal` / `/` escape links |

### B. Citizen Portal, Intake, Evidence & Geospatial Search

| UI Route (`App.tsx`) | API Endpoint(s) | Request / Contract | Service Command | Persisted / External Effect | Failure & Recovery Path |
|---|---|---|---|---|---|
| `/portal` (`NewGrievanceScreen`) | `POST /api/v1/grievances` (`Idempotency-Key`) | `CreateGrievanceRequest` | `create_manual_grievance` -> `create_manual_grievance_idempotent` | `app.grievances`, `grievance_locations`, `grievance_sla`, `status_history`, `audit_events`, queued `workflow_jobs` | Matching `Idempotency-Key` replays `(grievance_id, tracking_ref)`; payload mismatch returns `409` |
| `/portal` (Evidence) | `POST /api/v1/grievances/{id}/evidence`, `POST /api/v1/evidence/validate-and-derive`, `POST /api/v1/evidence/redact` | Multipart upload / `RedactRequest` | `evidence_service`, `evidence_derivatives`, `evidence_redaction` | Bytes stored in Supabase Storage + SHA-256 verified row (`exif_stripped`, file-count race guarded) | Storage/DB compensating cleanup + recoverable `failed` item status |
| `/portal` (Detail, Comms, Corrections, PDF) | `GET/POST /api/v1/grievances/{ref}/messages`, `POST .../correction-requests`, `POST .../disputes`, `GET .../receipt.pdf` | Citizen message / correction / receipt schemas | `citizen_service`, `correction_service`, `feedback_dispute_service` | RLS-scoped thread rows, correction requests (`before/after`), downloadable localized PDF | Validation / `409` state guards preserve citizen grievance reference & SLA |
| `/citizen/map`, `/officer/map` | `GET /api/v1/grievances/map-layers`, `GET .../heatmap`, `GET .../radius-search`, `POST .../area-search`, `GET .../temporal-geo` | Viewport / radius preset / GeoJSON polygon | `citizen_geo_service`, `temporal_geo_service` | GiST `ST_DWithin` / `ST_SnapToGrid` PostGIS queries excluding `is_sensitive` / `identity_hiding` | Unverified boundaries flagged unavailable (`NO_VERIFIED_BOUNDARY_GEOMETRY`); low-count cells suppressed (`k`) |
| `/assistant`, `/assistant/voice` & `CitizenSupportCompanion` | `POST /api/v1/ai/support/sessions`, `.../messages`, `.../voice/turn`, `.../guidance/*`, `POST .../handoff`, `.../callback` | `SupportSession`, `SendSupportMessageRequest`, `SafePageObservationPayload` | `SupportTurnLangGraphRunner`, `GuidanceLoopLangGraphRunner`, Postgres session & handoff repos | Persistent sessions, citations, human-handoff tickets shared across workers | Explicit consent check for handoff/callback; retry button & voice mic denial fallback |

### C. Alternate Intake Channels & Background Worker

| Channel / Runtime | Endpoint / Entry Point | Request / Contract | Service Command | Persisted / External Effect | Failure & Recovery Path |
|---|---|---|---|---|---|
| Open311 | `POST /api/v1/open311/requests.json` | Open311 form payload (`service_code`) | `open311/service.py` -> `create_grievance_record_in_tx` | Real `app.grievances` + SLA + queued triage using mapped service category | Rejects unmapped codes (`404`/`422`) cleanly without hardcoded fallback |
| Field Capture | `GET /api/v1/field-capture/staff-context`, `POST /api/v1/field-capture/sync` | Device draft batch + `device_draft_id` + version | `field_capture_service.py` -> `create_grievance_record_in_tx` | Authenticated staff-scoped capture & sync preserving full description, coords, SLA & history | Conflict/replay returns synced/conflict result without overwriting concurrent edits |
| Background Worker | `backend/app/jobs/workflow_worker.py` | `app.workflow_jobs` (`classify_and_route_grievance`, `execute_department_ai_work_item`) | `WorkflowWorker.process_job` + due-split activation | Lease-fenced claim/execution, token-budget enforcement, checkpoint persistence | Transient failures schedule backoff `FAILED`; max-attempt failures move to `DEAD_LETTER` for operator retry |

### D. Officer, Supervisor & Department AI Workspaces

| UI Route (`App.tsx`) | API Endpoint(s) | Request / Contract | Service Command | Persisted / External Effect | Failure & Recovery Path |
|---|---|---|---|---|---|
| `/officer` (`OfficerWorkQueuePage`) | `POST /api/v1/officer/grievances/{ref}/{assign,status,reassign,internal-notes}`, `POST .../bulk-assign/execute` | `TransitionRequest`, `AssignRequest`, `BulkAssignRequest` | `assignments`, `status_transitions`, `reassignment`, `internal_notes`, `bulk_assignment` -> `record_audit_event` | Atomic status/assignment update + history + immutable `app.audit_events` (`actor_kind`, `outcome`, `safe_metadata`) | Optimistic version checks (`409`); transition allowlist (`ALLOWED_TRANSITIONS`) enforced |
| `/officer/ai-workbench`, `/officer/ai-capabilities`, `/officer/escalations` | `GET /api/v1/officer/ai/capabilities`, `POST .../threads`, `.../work-items/{id}/execute`, `POST .../incidents/{detect,propose,links/{id}/decide}` | `DepartmentAgentRecord`, `ExecuteWorkItemRequest`, `IncidentLinkProposalRequest` | `DepartmentEmployeeGraphRunner`, `Phase2ToolExecutor`, `DepartmentIncidentMatchingService` | Pinned-revision checkpoints (`agent_runtime`, `checkpoint_store`), `app.incident_grievance_links` proposals/decisions | Mid-run pause/cancel gate halts effects (`RUN_REVOKED_OR_PAUSED`); constraint/scope denials recorded & returned |
| `/officer/ai-supervisor`, `/officer/escalations` | `GET /api/v1/officer/ai/approvals`, `POST .../approvals/{id}/decide`, `POST .../supervisor/coordinate`, `GET /api/v1/supervisor/review-queue`, `POST .../supervisor/grievances/{ref_or_id}/decision`, `GET /api/v1/supervisor/disputes`, `POST .../supervisor/disputes/{dispute_id}/decision` | `ApprovalDecisionRequest`, `SupervisorCoordinateRequest`, `SupervisorDisputeDecisionRequest` | `PostgresPhase4Repository` (`_Phase4ApprovalRepoMixin`, `_Phase4WorkRepoMixin`), `SupervisorCoordinationService`, `supervisor_review/service` | `app.ai_task_assignments` delegation tree, deterministic approved case effects & supervisor-gated dispute reopen/reject decisions | Expired approvals transition `EXPIRED` (`409`); dispute reopen requires staff supervisor acceptance (no direct citizen bypass) |
| `/officer/performance`, `/officer/trends`, `/officer/scorecards`, `/officer/pivot`, `/officer/workload`, `/officer/priority`, `/officer/sla`, `/officer/audit`, `/officer/calendar`, `/officer/corrections`, `/officer/governance`, `/officer/field-capture` | `GET /api/v1/officer/analytics/*`, `POST /api/v1/reports/exports`, `GET /api/v1/reports/exports/{id}/download`, `POST /api/v1/retention/legal-hold`, `POST /api/v1/notifications/*`, `POST /api/v1/field-capture/sync` | Export/Retention/Notification/Field-Capture schemas | `report_export_service`, `retention_policies/service`, `notifications/service`, `field_capture_service` | Durable `app.report_export_jobs` + StorageGateway bytes; active-hold update on release; department-scoped outbox RLS; encrypted offline draft sync | Cross-worker SHA-256 verification (`503` on mismatch), `410` expiry, `403` scope re-check, `422` unsupported retention category |

### E. Admin Department AI, Knowledge RAG, Mailboxes, Operations & Splits

| UI Route (`App.tsx`) | API Endpoint(s) | Request / Contract | Service Command | Persisted / External Effect | Failure & Recovery Path |
|---|---|---|---|---|---|
| `/admin`, `/admin/ai-employees` | `GET /api/v1/admin/{me,summary,users,options}`, `POST /api/v1/admin/officers/{appoint,invite}`, `POST /api/v1/access/provision-staff`, `POST /api/v1/admin/ai/employees/{id}/{validate,publish,lifecycle,rollback}`, `GET/POST /api/v1/admin/ai/operations` | Admin user/officer schemas (`admin.py`), staff assignment, `DepartmentEmployeeDraftInput`, `RollbackRevisionRequest` | `admin_service`, `access_hierarchy/service`, `DepartmentAiService`, `DepartmentOperationsService` (`operations_lifecycle_repository`) | Admin session gate, officer invite + appointment with recovery ID on partial TX failure, immutable `department_agent_revisions`, pause/resume/rollback, DLQ retry & run cancel | Concurrent `expected_draft_version` conflicts return `409`; `verifyAdminMe` separates `401`/`403` from retryable `5xx`; active runs stay pinned |
| `/admin/ai-employees` (`knowledge`) | `GET/POST/PUT/DELETE /api/v1/admin/ai/knowledge*`, `POST /api/v1/officer/ai/knowledge/retrieve` | `DepartmentKnowledgeCreateInput`, `DepartmentKnowledgeSearchRequest` | `DepartmentKnowledgeService` + `KnowledgeRepository` | Versioned chunks & embeddings scoped by `department_id`, `jurisdiction_id`, `access_classification` | Optimistic `expected_version` + `content_sha256` (`409` before delete); ACL-scoped cache invalidation |
| `/admin/ai-employees` (`connectors` / Gmail) | `POST /api/v1/admin/ai/mailboxes/oauth/*`, `POST /api/v1/webhooks/gmail/push`, `POST /api/v1/officer/ai/mailboxes/{id}/sync`, `POST .../email-intake/{id}/convert`, `POST /api/v1/citizen/email-intake/claim`, `POST .../email-outbound/{id}/{send,reconcile}` | OAuth state hash, Pub/Sub push token, claim token, `OutboundEmailView` | `DepartmentEmailService` (`email_sync_service`, `email_outbound_service`), `PostgresEmailRepository` | Multi-page Gmail history sync, verified attachment bytes in StorageGateway, staged intake -> grievance (`UNCLASSIFIED_<DEPT>` if uncertain), outbound RFC822 send/reconcile | Fail-closed webhook (`503` if unconfigured); halted cursor on fetch error; `UNCERTAIN` outbound requires RFC822 lookup or explicit resend ack |
| `/admin/ai-employees` (`departments` / Splits) | `POST /api/v1/admin/ai/departments`, `POST /api/v1/admin/ai/departments/splits/preview`, `POST .../splits/{id}/apply` | `CreateDepartmentRequest`, `PreviewDepartmentSplitRequest`, `ApplyDepartmentSplitRequest` | `PostgresOperationsRepository` (`operations_split_repository`) + `workflow_worker` auto-activation | Atomic department + jurisdiction + category creation; `SCHEDULED` vs immediate split; successor employee provisioning; explicit work-item `keep_pinned`/`migrate`/`cancel` decisions | Conflict preview blocks invalid routing targets, running work migration, and pending approval hazards (`409` / `422`) |

---

## 4. Phase G Responsibility-Based Module Divisions

- **Backend splits (`backend/app/`):**
  - `features/department_ai/router.py` (`442` lines) -> `dependencies.py`, `email_routes.py`, `knowledge_incident_routes.py`, `operations_routes.py`
  - `features/department_ai/email_repository.py` (`268` lines) -> `email_mailbox_repository.py`, `email_intake_repository.py`, `email_outbound_repository.py`
  - `features/department_ai/email_service.py` (`318` lines) -> `email_sync_service.py`, `email_outbound_service.py`
  - `features/department_ai/operations_repository.py` (`118` lines) -> `operations_lifecycle_repository.py`, `operations_split_repository.py`
  - `features/department_ai/phase4_repository.py` (`33` lines) -> `phase4_work_repository.py`, `phase4_approval_repository.py`
  - `features/department_ai/agent_runtime.py` -> extracted checkpoint stores & serialization to `checkpoint_store.py`
  - `features/ai_support/langgraph_agent.py` -> extracted `GuidanceLoopLangGraphRunner` & DOM helpers to `guidance_graph.py`
  - `services/citizen_service.py` -> extracted intake command to `grievance_intake_service.py` and PostGIS geo queries to `citizen_geo_service.py`
- **Frontend splits (`frontend/src/`):**
  - `features/public/AuthPages.tsx` -> extracted registration, confirmation & password recovery into `RegisterAndRecoveryPages.tsx`
  - `components/LocationMapPicker.tsx` -> extracted Leaflet helpers & subcomponents into `locationMapHelpers.ts` & `LocationMapSubcomponents.tsx`
  - `features/department-ai/AdminAiEmployeesPage.tsx` -> extracted draft builders & tab section forms into `adminAiDraftHelpers.ts` & `components/AdminEmployeeEditorSections.tsx`
  - `features/citizen-portal/NewGrievanceScreen.tsx` -> extracted validation/evidence staging & policy summary into `newGrievanceHelpers.ts` & `GrievancePolicySummaryCard.tsx`
  - `features/ai-support/CitizenSupportCompanion.tsx` -> extracted types, human-handoff panel & bubble list into `supportCompanionTypes.ts`, `SupportHandoffPanel.tsx`, and `SupportMessageBubbleList.tsx`

---

## 5. Verification Boundaries

- **Verified locally in isolated test harnesses:** Backend Ruff (`E`, `F`, `I`, `UP`, `B`, zero `E501` or logic findings), isolated `pytest` unit/contract/API suites (`Settings.model_config['env_file'] = None`), TypeScript (`tsc -b --pretty false`), ESLint (`eslint .`, zero errors and zero warnings), Vitest (`maxWorkers: 2`, all 76 suites / 229 tests), and Vite production build (`vite build`).
- **Environment-gated / external checks not run against production:** The 15 PostgreSQL-gated live DB / restricted-role concurrency tests (`pytest` skipped without live disposable Postgres URL), live Gmail OAuth / Pub/Sub delivery, live Gemini / OpenAI / embedding / CNN evaluation endpoints, and headless browser E2E against deployed servers.
