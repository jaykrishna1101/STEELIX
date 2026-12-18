# LokSuno: repository-wide implementation review

Review date: 4 December 2026 (Asia/Kolkata).

**Assessment:** this is a substantial application with useful foundations, but the implemented phases do not yet establish a dependable end-to-end grievance system. The largest problems are inconsistent business rules between entry points, mismatches between SQL and application code, misleading success states, and incomplete execution/recovery paths. Adding more agents before correcting those boundaries would amplify the problems.

No application code, configuration, migrations, or database data was intentionally changed during this review. Ordinary test caches may have been produced. This document and its companion prompt are separate review deliverables.

## Scope and limits

Working directory: `D:/DEKSTOP_/PROJECT/Hackfusion_4/Project/hackfusion-grievance-platform`.

The mounted files were reviewed. Git metadata was not usable, so **the branch name and commit could not be verified**. In particular, this report does not certify that the mount is `integration-losuno-conolidation`.

The inventory covers 987 nondependency text/configuration/source files. It records file sizes, hashes, and top-level Python definitions. Application scope includes 235 backend Python files (59,348 physical lines), 324 frontend TypeScript/TSX/CSS files (69,382 lines), and 28 canonical SQL migrations (8,101 lines). Generated dependencies, build output, credential files, and binary design assets were excluded from source review. Counts include tests/styles where located inside frontend source.

Documentation headings and file structure were indexed; project instructions and relevant architecture, product, implementation, and security documents were read. Deep review followed the main workflows across UI, API, services, repositories, migrations, and tests. **This is not a claim that every one of the roughly 137,000 application/migration lines received equally deep manual inspection.** An inventory or passing test does not establish that a file is correct. The inventory explicitly preserves that distinction.

The review covered citizen authentication/intake/tracking/evidence/messages/corrections/feedback; officer queues/assignment/status/SLA/review/field capture; admin provisioning; both AI systems; supervisor approvals; email; knowledge/incidents; reporting/maps; consent/privacy/retention; build/test/deployment configuration. It did not perform live Supabase writes, send email, invoke paid model providers, or certify deployed storage/RLS behavior. An isolated database and provider sandbox are still needed for acceptance evidence.

Labels below: **Confirmed** means the mismatch or behavior is visible in the reviewed source or local check. **Risk to validate** means the failure depends on concurrency, deployment state, configuration, or a live integration and needs a focused reproduction. Severity describes impact if the path is used; it is not a claim of an observed production incident.

## What is already valuable

- Auth verifies JWT signatures/issuer/audience/expiry rather than trusting frontend roles. Database access has transaction-local identity context, and canonical migrations contain RLS and restricted administrative functions.
- Department employee drafts, published revisions, configuration snapshots, typed tool inputs, tool receipts, and approval digests are useful foundations. Preserve them.
- Real model/provider adapters exist. Not every fallback is fabricated: a typed unavailable response, manual grievance submission, or explicitly disclosed retrieval degradation is legitimate.
- The ordinary evidence path performs real payload validation and metadata stripping. The department email implementation has useful OAuth and delivery-state foundations.
- Classification, incident proposals, scoped retrieval, audit, and human-review structures provide a strong starting point. The main need is to connect them consistently and prove their effects.

## Findings

### 01 — Frontend compile gate is currently broken — High, confirmed

Evidence: TypeScript produced 24 diagnostics. Examples: `frontend/src/features/citizen-portal/NewGrievanceScreen.tsx:209` reads `c.name`/`c.id` although the category contract exposes `category_name`/`category_id`; line 210 calls `c.name.toLowerCase()`. `OfficerCaseWorkspace.tsx:293` reads `messagesPage.messages` instead of the response's `items`. `OfficerFieldCapturePage.tsx:31` reads nonexistent `actor_user_id`. `AdminAiEmployeesPage.tsx:619` passes `headerActions` where the shell expects `headerAction`.

Impact: the normal build pipeline is blocked; bypassing type checking leaves actual page crashes or missing content. Other failures include support-session state, evidence request fields, resolution summaries, and test fixtures.

Validation/improvement: repair the canonical API contracts and their consumers together. Do not use `any`, casts, optional chaining everywhere, or weakened compiler settings to conceal disagreement. Exercise AI-prefilled grievance creation, officer messages/evidence, field capture, and the admin employee screen with real response shapes.

### 02 — Seven officer workflows write the wrong audit schema — Critical, confirmed

Evidence: `backend/app/features/status_transitions/service.py:270` inserts `actor_role` and `metadata`. The canonical table in `supabase/migrations/20261127000700_app_ai_workflow_audit_notifications.sql:112` defines `actor_kind`, `safe_metadata`, and required `outcome` instead. The same incorrect insert occurs in `assignments/service.py:273`, `bulk_assignment/service.py:286`, `internal_notes/service.py:154`, `reassignment/service.py:185`, `sla_escalation/service.py:242`, and `supervisor_review/service.py:246`.

Impact: against the checked-in schema, otherwise valid operations fail at audit insertion and their transactions roll back. Existing tests that replace SQL execution do not detect this. Renaming two fields alone would still omit required fields and may violate intended append-only privileges.

Validation/improvement: exercise all seven operations against a database created from canonical migrations using the actual restricted runtime roles. Reuse the approved audit append interface, keeping the business change and audit in one transaction. Verify status, assignment, history, and audit after commit and after injected audit failure.

### 03 — AI draft submission can return a fictional official reference — Critical, confirmed

Evidence: `backend/app/features/ai_case/drafting_service.py:289` updates an in-memory draft and returns a generated `LS-AI-...` reference without inserting a grievance. The submission endpoint is registered at `ai_case/router.py:179`.

Impact: an API consumer can receive apparent submission success with no recoverable official case. Current frontend usage of this endpoint must be established; the existence of another real submission path does not make this endpoint correct.

Validation/improvement: submit, restart the process, and retrieve the returned reference from the authoritative citizen API/database. Route submission through the existing intake transaction with idempotency, or retire the endpoint after verifying consumers. A draft identifier must never be represented as a submitted grievance reference.

### 04 — Notification delivery is simulated, and enqueue errors can look successful — Critical, confirmed

Evidence: `backend/app/features/notifications/service.py:127` treats email addresses containing `fail` as failures; other items become `SENT` without a provider send. Enqueue uses a savepoint and can return a generated outbox identifier after insertion failed or conflicted (`service.py:20`).

Impact: operators believe citizens were notified when no delivery attempt occurred; returned IDs may not exist. This is production-path simulation, unlike a mock confined to a test.

Validation/improvement: use a real configured transport with durable outbox receipts, stable idempotency, suppression, retry, and uncertain-delivery handling. Distinguish queued, provider-accepted, and delivered where delivery evidence exists. Share transport/recovery primitives with department email where appropriate, while preserving their different business permissions.

### 05 — Backend service transactions do not establish a usable service identity — High, confirmed mismatch; deployed effect unverified

Evidence: `backend/app/core/database.py:45` opens `DATABASE_URL` directly without selecting a role or setting actor claims. The intended `hackfusion_app` role is restricted/NOINHERIT; many knowledge/email/operations repository methods use this helper for direct table writes. Other approval code directly updates tables whose checked-in authenticated grants are restricted.

Impact: code may pass tests with fake connections or privileged developer credentials and fail under the documented production role. Changing the connection to a superuser would conceal the defect and bypass intended protection.

Validation/improvement: build a method-to-role/grant/RLS matrix and test each repository operation under exactly the deployed role. Use narrowly authorized service functions or a dedicated least-privilege worker identity. Keep migration credentials out of runtime. Inspect the deployed grants before declaring a live permissions incident.

### 06 — Citizen support's persistent repository does not implement its interface — High, confirmed

Evidence: `backend/app/features/ai_support/session_manager.py:30` expects `create_session`, `get_session`, and `save_session`. `postgres_sessions.py:41,66,123` implements `create`, `get`, and `save`. `dependencies.py:52` selects that repository when the schema is present. The canonical migration directory does not create the support-session/message tables; standalone documentation SQL is not a deployment migration. The save query also omits the extended expiry value.

Impact: enabling the persistent path can cause method-not-found errors; a fresh canonical deployment cannot provide the required schema. Development can appear functional through in-memory sessions while production fails or loses continuity.

Validation/improvement: align the protocol, implementation, hydration fields, expiry updates, ownership checks, and migration chain. Test concurrent turns, restart recovery, expiration, and two API processes against the same store. Do not substitute an in-memory success path in production.

### 07 — Human handoff has separate, volatile stores — High, confirmed

Evidence: `ai_support/dependencies.py:76` returns an in-memory handoff repository, while `tool_registry.py:209` constructs another default in-memory repository. The registry is instantiated without injecting the dependency-managed repository (`dependencies.py:71`).

Impact: a ticket created by a model tool may not be visible in the representative API's queue; tickets disappear after restart or differ between processes.

Validation/improvement: inject one durable repository into both paths. Create a handoff through the assistant, read/update it through the representative route, restart, and repeat from another process. Persist status transitions and audit ownership, not just the displayed ticket text.

### 08 — Officer field capture is incomplete across UI, SQL, and case persistence — Critical, confirmed

Evidence: `frontend/src/features/officer-portal/OfficerFieldCapturePage.tsx:31` uses the wrong actor field and falls back to `staff-local`; lines 57–63 hardcode a roads category, a subcategory, `NANDED-CENTRAL` as a UUID-valued jurisdiction, and empty location/attachments. `backend/app/services/field_capture_service.py:137` queries `category_master.is_sensitive`; the actual column is `sensitive`. The creation path around line 300 stores a truncated public summary without the canonical private details/location/evidence/SLA/history pipeline.

Impact: sync fails or creates incomplete cases after superficial fixes; full complaint text and evidence are not reliably retained. Raw descriptions can enter a public-summary field. The overwrite path also lacks an atomic version predicate/row lock around conflict resolution.

Validation/improvement: choose category/jurisdiction from the officer's real allowed catalogue, bind drafts to the actual user, and reuse a shared intake service with an explicit submitting-staff identity. Distinguish case accepted from attachments uploaded. Test offline reload, account switching, two simultaneous syncs, duplicate replay, version conflict, sensitive text, and upload failure.

### 09 — Open311 and email conversion bypass the authoritative intake pipeline — High, confirmed

Evidence: `backend/app/features/open311/service.py:23` defines a hardcoded service list; the insert around line 119 uses `CAT-ROADS-01` for requests regardless of service. Status output also uses a fixed service code. `department_ai/email_repository.py:1190` creates cases without the same private-details/evidence/SLA/history flow as manual submission.

Impact: integrations can create incorrectly categorized or incomplete cases that behave differently in citizen tracking, SLA dashboards, and officer review.

Validation/improvement: share the transaction that persists a real grievance and associated records; retain source-specific validation and identity rules in adapters. Compare a semantically equivalent manual, email, Open311, and field case through tracking, assignment, evidence, messaging, and SLA. Do not merely copy the manual SQL into four more files.

### 10 — Manual intake is coupled to slow AI execution after commit — High, confirmed; duplicate outcome needs fault test

Evidence: `backend/app/api/v1/citizen.py:120` commits creation and then invokes classification synchronously. `department_ai/classification_service.py` suppresses dispatch/classification exceptions on the integration path. The manual create path has no equivalent durable request-idempotency boundary to the field-sync mechanism.

Impact: the HTTP request can time out after the case already exists, leading to a retry and duplicate case. Model/provider outages can be hidden from the workflow's recovery path.

Validation/improvement: commit the case and durable job/outbox event together, return the stable reference, and process AI asynchronously. Add a caller-generated idempotency key bound to payload/user. Test timeout immediately after commit and a retry with both identical and changed payloads.

### 11 — Durable jobs exist, but an independent recovery worker was not found — High, implementation gap

Evidence: workflow job tables, leases, dashboards, and retry controls exist; `backend/app/jobs` is a placeholder. Registered endpoints and development startup invoke request-bound work. No runnable consumer/scheduler was found that continuously claims the queued jobs, renews leases, recovers abandoned work, and resumes after process death. Classification dispatch constructs work execution with the citizen actor; `phase4_repository.py:309` then selects staff-restricted work data and asserts it exists.

Impact: jobs can remain queued until a manual/API action occurs; automatic intake execution may fail under citizen RLS. A dashboard with Retry does not prove anything consumes the retried job.

Validation/improvement: demonstrate the actual running worker command and full job lifecycle. If absent, implement a bounded Postgres-backed worker using the existing job model, dedicated identity, leases/fencing, backoff, and dead letters. Kill/restart it at each persistence boundary. **Supabase can remain the database; Docker is not a requirement for a Python worker.**

### 12 — Approval can report execution for an action with no executor — Critical, confirmed

Evidence: `backend/app/features/department_ai/phase4_repository.py:656` initializes `applied: true`; only status transition, citizen reply, and department email have action branches. Other supported approval types, including assignment/verification/delegation variants, fall through to `EXECUTED` at line 713.

Impact: an approved proposal can be recorded as executed without its promised effect.

Validation/improvement: enumerate every allowed action type against a registered executor and postcondition. Unknown/unimplemented actions must be unavailable or fail explicitly. Tests must verify database/provider effects, not just approval status. Keep decision approval separate from actual execution completion.

### 13 — AI status execution bypasses canonical transitions and corrupts history — Critical, confirmed

Evidence: `phase4_repository.py:659` directly updates status/version instead of calling the existing transition service. At line 673 it reads `status` after the update to insert `from_status`, making the history's before/after values equal. It does not apply the canonical resolved/closed timestamps.

Impact: manual and AI-approved changes follow different invariants; SLA/performance reports and audit reconstruction can become incorrect. Policy-sensitive transitions need the same restrictions on every path.

Validation/improvement: reuse one corrected transactional transition implementation. Test allowed/forbidden transitions, sensitive cases, optimistic conflicts, timestamps, notifications, and truthful old/new history for manual and AI-approved actions.

### 14 — Approval completion is disconnected from actual work completion — High, confirmed

Evidence: `phase4_repository.py:720` marks the work item and assignment completed even when email approval merely changes the outbound row to `APPROVED` and actual sending remains pending. The approval path does not resume the remaining model/tool sequence. The migration approval-expiry branch updates status then raises an exception, so persistence of that expiry needs transaction-aware verification.

Impact: dashboards can show completion before external work happened; multi-step work can stop after its first approval. Expired items may remain apparently pending.

Validation/improvement: model requested/approved/executing/waiting/executed/failed/uncertain states distinctly. Resume from durable continuation state, preserving remaining tool calls and limits. Verify approval expiry is committed deliberately, and do not make an exception roll back the state you intend to retain.

### 15 — Gmail webhook verification is optional — High, confirmed

Evidence: `department_ai/email_service.py:329` checks the push verification token only if the expected setting is nonempty. `department_ai/router.py:609` exposes the push endpoint without the normal staff authentication dependency.

Impact: an unconfigured verification setting allows unauthenticated requests into a privileged mailbox-sync path, subject to finding a matching mailbox/payload. Exposure depends on deployed configuration.

Validation/improvement: fail closed when verification is unavailable; validate the chosen authenticated Pub/Sub delivery mechanism and expected audience/identity. Rate-limit and durably enqueue verified events. Test missing/wrong/expired authentication, replay, unknown mailbox, and revoked connection.

### 16 — Gmail sync can acknowledge messages it has not durably processed — Critical, confirmed

Evidence: `email_service.py:389` caps history pagination at five pages, then persists a new history ID. Failed message fetches are counted and skipped at lines 424–432; the cursor is still advanced and the error cleared at lines 447–451. History-expiry/initial fallback fetches only 25 recent IDs.

Impact: a busy inbox or transient fetch error can permanently skip complaints. A small recent-message window must be an explicit onboarding policy, not an implied complete recovery.

Validation/improvement: checkpoint pagination and durably stage each ID or a retryable failure before advancing the acknowledgement boundary. Recover expired history with a deliberate complete/backfill policy. Test more than five pages, fetch failures, duplicate notifications, worker restart, and concurrent sync. Google's sync guide supports full/partial synchronization and explicit history-expiry recovery; it does not justify silently dropping unseen work.

### 17 — Several evidence paths persist object names without storing the object — Critical, confirmed

Evidence: `email_service.py:517–540` validates bytes and records a storage key/`VALIDATED` status, but does not upload those bytes. `evidence_derivatives/service.py:200` and `evidence_redaction/service.py:92` similarly insert derivative/redacted object keys without durable object upload. Redaction accepts caller-provided image bytes rather than fetching and binding the authoritative source attachment.

Impact: metadata says evidence exists while the object cannot be retrieved. Redaction provenance can describe bytes unrelated to the source attachment.

Validation/improvement: use the existing storage gateway with explicit staged/uploaded/verified states, byte hashes, source ownership/version checks, cleanup/reconciliation, and immutable redaction provenance. Verify downloaded bytes after a fresh process restart. Test storage success/DB failure, DB success/storage failure, concurrent upload limits, and altered source bytes.

### 18 — Email conversion invents missing classification/location facts — High, confirmed

Evidence: `department_ai/email_repository.py:1119` falls back to the first department category, then the first global category; locality/jurisdiction defaults can become the first mapped jurisdiction or `District HQ`.

Impact: valid database IDs are used as though they were correct facts about the citizen's complaint. This can misroute work and assign the wrong SLA.

Validation/improvement: retain an explicit unclassified/needs-clarification state with provenance and confidence. An approved department-specific default may be valid only if it is a declared rule, visibly recorded and tested. Do not infer legitimacy merely because the default exists in the database.

### 19 — Uncertain email delivery is treated too confidently — High, risk to validate

Evidence: `email_service.py:1005` searches Sent by RFC822 ID; an empty result becomes `FAILED`, with text saying delivery was confirmed not to have happened and a reviewed retry is safe (`line 1044`).

Impact: a provider timeout followed by an inconclusive search can lead to duplicate mail if the first send actually succeeded. The repository does use locked/expected-status transitions, so a simple missing-lock claim about outbound send would be incorrect.

Validation/improvement: prove the provider guarantees available for this reconciliation. Until then, preserve uncertainty, use repeated bounded reconciliation and a stable message identity, and distinguish operator-authorized resend risk from proved non-delivery. Do not promise exactly-once external delivery without provider support.

### 20 — Department split application is not an atomic operational transition — Critical, confirmed

Evidence: `department_ai/operations_repository.py:1395` retires/pauses the source immediately even when rules have a future effective date. The split is committed before successor employees are provisioned around line 1456. Provisioning failure can leave the split applied without working successors. `classification_repository.py:193` considers only overrides with `jurisdiction_id IS NULL`.

Impact: scheduled splits can disable a department early; locality-specific splits may not route correctly; partial setup can strand complaints.

Validation/improvement: implement a staged/validated/ready/activated transition with retryable provisioning and an effective-date boundary. Use one resolver for category, jurisdiction, lifecycle, and date across every intake/classification path. Test future activation, scoped overrides, partial provisioning failure, restart, and rollback before/after activation.

### 21 — Moving work during a split changes only part of its identity — High, confirmed

Evidence: `operations_repository.py:1375` changes a queued work item's `department_id` without updating or explicitly reconciling its pinned agent/revision, related grievance routing, workflow, and task context. Existing category-based intake/trigger behavior can still select the original responsible department.

Impact: a work item may belong to the successor in one table while executing the predecessor's employee configuration or becoming inaccessible through RLS joins.

Validation/improvement: define whether old work stays pinned, is cancelled/recreated, or is explicitly migrated. Preserve provenance and align all required ownership references transactionally. Test both read access and actual execution after a split, not only migration counts.

### 22 — Saved tool permissions are stronger than runtime enforcement — High, confirmed

Evidence: `department_ai/schemas.py:55` accepts `scope_patterns` and `constraints`; repositories persist them, and `PinnedToolExecutionContext` carries patterns. Searches of the runtime show no enforcement of those patterns/constraints. Incident tool branches at `tools.py:694` reconstruct only the caller actor and omit the employee's pinned department/jurisdiction context.

Impact: an admin may configure a restriction that has no effect. A staff member authorized in multiple departments may let one employee act beyond that employee's intended scope even while user-level RLS passes.

Validation/improvement: evaluate user permissions, employee scope, tool-specific restrictions, and current lifecycle together at every tool boundary. Reject unsupported constraints at publication. Test a multi-department officer using a narrowly scoped employee and explicitly forbidden argument values.

### 23 — A mutating incident tool is classified as read-only — High, confirmed classification problem

Evidence: `department_ai/tools.py:156` places `incident.propose_link` in `PHASE2_READ_TOOLS`, although it creates a proposal. The executor only accepts permission mode `allow` (`line 525`); `require_approval` on these tools is denied rather than entering an approval flow.

Impact: publication/capability labels, retry assumptions, and approval semantics do not agree. Duplicate effects under crash/retry depend on downstream deduplication and need testing.

Validation/improvement: give every tool explicit effect class, supported permission modes, argument schema, idempotency policy, and execution handler. Share that catalogue between publication, capability UI, runtime, and tests. Do not describe proposal creation as a pure read.

### 24 — Cancellation/retry and authorization changes need fencing — High, risk to validate

Evidence: `operations_repository.py:415` reads job state and later resets it without an atomic state/version condition on the update. `work_execution_service.py` uses the claimed tool context during the run, unlike conversation execution's repeated authorization callback. Cancellation updates persisted states but does not itself stop an already running local loop.

Impact: retry can overlap an active attempt; stale completion can overwrite cancellation; revoked permissions may remain usable for an in-flight work run.

Validation/improvement: use atomic claim/version/lease fencing, check cancellation/current authorization at effect boundaries, and condition finalization on the active attempt. Test retry-versus-complete, cancel during a tool, expired lease with a resumed old worker, and mid-run staff/employee revocation. Cancellation should have explicit behavior for already-started external effects.

### 25 — The per-run token limit is passed as a per-call limit — Medium/high, confirmed

Evidence: `agent_runtime.py` and `work_execution_service.py:240` send the configured `max_tokens_per_run` value to each successive model call without accounting for cumulative usage across the run/resume.

Impact: an admin's apparent total budget can be multiplied by model steps. Runtime semantics and capability UI are misleading.

Validation/improvement: define whether the budget covers input/output tokens or estimated spend, accumulate provider usage, persist it through resume, and reserve/check remaining budget before each call. Keep step/time/tool limits as independent bounds. Verify behavior when the provider omits usage.

### 26 — Generic connector/MCP configuration does not establish an executable capability — Medium/high, implementation gap

Evidence: connector types including MCP are represented in schemas/repository/publication UI, but a generic MCP discovery/client/dispatch lifecycle was not found. Native Gmail/knowledge adapters and a tool catalogue are not equivalent to arbitrary MCP connectivity.

Impact: administrators can mistake configuration for a usable employee tool. The user's intended uniquely configurable employees require operational capability state, not only stored settings.

Validation/improvement: trace each connector from configuration through secret resolution, connectivity, allowed tool discovery, schema validation, runtime execution, timeout/revocation, and audit. Show configured/verified/unavailable/revoked distinctly. Add only the integrations actually required; do not build unrestricted remote-tool access just to satisfy an MCP label.

### 27 — RAG can publish stale indexing results; cache validity is incomplete — High for indexing, conditional for cache

Evidence: `knowledge_repository.py:388` locks the source at chunk replacement but does not compare the expected source version/content hash against the version that was embedded. A slow old index operation can overwrite newer chunks. `knowledge_service.py:295` caches by query/scope/model inputs and rechecks source IDs, not source content/version. Actual cache exposure depends on service instance lifetime.

Validation/improvement: bind ingestion to immutable source version/hash and reject stale completion. Key/invalidate caches using source/index generation and embedding dimensions/model version. Test update/revoke/delete during embedding and an old worker finishing after a newer index. Establish cache lifetime before asserting a production stale-cache incident.

### 28 — Retrieval and incident matching have scale/feature limits that need honest presentation — Medium, confirmed

Evidence: `knowledge_repository.py:536` fetches all permitted chunks/vectors into Python before ranking. Incident candidate selection is bounded to a small set; `incident_service.py:237` sets `image_similarity=None` even when the response can advertise image matching enabled. The CNN evaluation uses synthetic evaluation fixtures and is not evidence of a trained production duplicate detector.

Impact: retrieval memory/latency grows with source volume; limited candidate recall misses duplicates; capability claims can exceed actual execution.

Validation/improvement: benchmark before changing the retrieval stack; evaluate DB-side scoped top-k/vector search with the same ACL guarantees. Measure duplicate precision/recall on representative, authorized labelled data. Keep image/CNN functionality unavailable until a real model is wired and evaluated; preserve individual cases, references, deadlines, and human review when linking incidents. Synthetic test data is acceptable as test data, never as proof of production model quality.

### 29 — SLA creation and SLA explanation use different calendars — High, confirmed

Evidence: `backend/app/services/citizen_service.py:53` computes due dates by skipping weekends. `features/sla/service.py:153` uses department calendars/state holidays, but prefers an already stored due date around line 163. Alternative intake paths also omit corresponding SLA setup.

Impact: users, agents, and reports can rely on the wrong deadline even though the SLA breakdown appears calendar-aware.

Validation/improvement: use one versioned policy/calendar calculation for all intake and transitions. Define timezone, holidays, department working schedules, start-day rules, pauses, and policy changes explicitly. Reconcile existing dates with a reviewed migration/backfill rather than silently changing historical commitments.

### 30 — Retention and legal-hold controls can report effects they did not perform — Critical, confirmed

Evidence: `features/retention_policies/service.py:229` always inserts a new hold; `is_active=false` does not release an existing active hold. Execution at line 148 only implements attachment soft deletion, while other advertised categories can return zero-effect success. Broad exception handling rolls back and returns `migration_pending`; counters can survive the rollback. `frontend/src/features/retention-policies/RetentionPolicyDashboard.tsx:32,52` manufactures results, including a zero UUID, after API failure.

Impact: operators may believe holds were released or retention actions completed. Soft deletion is not physical storage deletion or proof of legal compliance.

Validation/improvement: explicitly identify and transition holds; implement only approved supported policies with durable jobs/audit and accurate object-store effects. Unsupported/unavailable actions must say so. Use policy-owner-reviewed retention schedules; this code review does not validate the hardcoded legal citations/durations or certify DPDP compliance.

### 31 — Notification RLS is global to all staff — High, confirmed

Evidence: `supabase/migrations/20261201000600_notification_outbox_i3.sql:41` grants authenticated active staff access through a policy that only asks whether any active staff assignment exists. Outbox rows have no department ownership field; recipient addresses and message bodies are included. Suppression access has the same broad staff rule.

Impact: one department's officer can potentially inspect/change another department's notifications through the database API when the app schema is exposed. This is a policy defect even if the current UI only lists a subset.

Validation/improvement: define citizen/system/department ownership and separate dispatch authority from read authority. Test direct DB/API access with staff from different departments, not just router checks. Consider the intended global suppression semantics separately from permission to add entries.

### 32 — Public-safe projection does not ensure free-text safety — High, confirmed gap; live exposure unverified

Evidence: `features/identity_anonymisation/service.py:126` returns raw titles for nonsensitive cases, even when a title itself contains identifying information. The returned redaction claims do not demonstrate text sanitation. `services/public_grievance_service.py:123` also maps raw titles; statistical small-cell suppression is a different protection. Batch safe-export hardcodes audit mode `persisted` despite the disclosure audit helper being able to return `migration_pending`.

Impact: a supposedly safe export/projection can include personal details and overstate its audit trail. Public endpoint enablement/grants were not verified live.

Validation/improvement: define a separately approved safe public projection with provenance, scope, text redaction/review, and honest audit status. Test PII placed in titles/locality fields, identity-hidden cases, sensitive categories, failed audit persistence, and direct anonymous access. Do not broaden anonymous grants on raw grievance tables to make a public page work.

### 33 — Authenticated-page translation introduces a privacy boundary — High, risk to validate

Evidence: `frontend/src/i18n/googleTranslate.ts:26` loads the Google website-translation script and mounts a whole-page translation widget. `LocaleContext.tsx` activates it without a distinct private-content translation boundary.

Impact: third-party script execution/page translation on complaint screens can involve private DOM content. This review did not capture network payloads, so it does not claim a measured disclosure incident.

Validation/improvement: verify exactly which page content is processed and whether that matches the product's consent/data-handling commitments. Prefer controlled UI-string translation; explicitly govern any translation of complaint data. Test that protected fields are not supplied to external translation unintentionally and that DOM rewriting does not break React interactions.

### 34 — Password recovery does not complete the password-reset workflow — High, confirmed missing client step

Evidence: `frontend/src/features/public/AuthPages.tsx:931` requests a reset email to `/auth/callback`. `services/authService.ts` processes general sign-in callbacks but has no recovery-specific new-password flow; no password update call was found. A valid recovery session alone does not update the password.

Validation/improvement: support the actual Supabase recovery callback modes and a new-password form calling the authorized update operation. Test same/different browser, expired/reused link, wrong project, login after change, and accessible error states. Supabase's official password guide describes both reset-email initiation and the subsequent password update.

### 35 — Duplicate staff-provisioning paths disagree — High, confirmed

Evidence: `features/access_hierarchy/service.py:149` implements a separate provisioning path from `services/admin_service.py`. Its insert at line 176 omits jurisdiction, while `20261127000400_app_users_and_staff.sql:70` requires jurisdiction for an officer. Revoke at line 167 disables every assignment for the target user rather than the selected department/assignment. Its role resolution also differs from platform-admin checks elsewhere.

Impact: officer provisioning fails against constraints/privileges, or revocation has wider effect than the chosen department implies. Administrative behavior depends on which page/API is used.

Validation/improvement: consolidate around one explicit provisioning/revocation command with platform-admin authority and precise target assignment. Test multi-department users and partial invite/appointment failure. A successful external invite followed by failed appointment needs a recoverable pending state rather than a misleading all-or-nothing message.

### 36 — Settings and session cleanup contain misleading or stale client behavior — Medium, confirmed

Evidence: `OfficerProfileSettingsPage.tsx:19` stores preferences in one device-wide key; digest/alert preferences are not consumed elsewhere in the searched application. `sharedAuthFetch.ts:18` falls back to legacy `loksuno_token` after Supabase returns no token. `authService.ts` redirects after sign-out without acting on a sign-out failure.

Impact: settings can appear functional without changing behavior, users on a shared browser share preferences, and authentication state has two competing sources. Backend JWT verification still exists; this is not a claim of an authentication bypass.

Validation/improvement: wire supported preferences to actual queue/notification behavior, clearly label device-only settings, scope user data correctly, and remove legacy token fallback after a consumer audit. Test logout failure, token expiry, account switching, offline drafts, cached avatar/memory, and re-login.

### 37 — Reporting/export and operational history require durability and provenance checks — Medium, confirmed limitation

Evidence: `backend/app/services/report_export_service.py:127` manages exports in a process-local store; the create/download path uses those artifacts. A database governance migration contains export-job structures that do not make this in-memory implementation durable. Public/reporting modules also explicitly support `SYNTHETIC_DEMO`; their provenance separation is valuable but conflicts with any expectation that every production data option is operational.

Impact: downloads can disappear after restart or when routed to another worker. Demo datasets can be mistaken for real operational history if deployment/UI controls are weak. Event replay cannot compensate for missing or inconsistent authoritative audit/history writes.

Validation/improvement: decide whether export links promise cross-process durability; if they do, use persisted metadata and private stored artifacts with ownership/expiry. Keep demo datasets disabled or explicitly isolated in production. Verify report totals, calendar semantics, public suppression, replay accuracy, and export authorization using the same authoritative case transitions.

### 38 — Frontend recovery/offline/deployment behavior needs browser validation — Medium, mixed confirmed/risk

Evidence: `frontend/src/App.tsx` uses lazy routes and Suspense without a global error boundary; unknown route handling falls back to landing content. `frontend/public/sw.js` uses a fixed `loksuno-shell-v1` cache and cache-first logic for nearly every same-origin GET not matching its exclusions, despite its static-assets-only description. Registration/deployment of that worker was not established during this review.

Impact: page/runtime/chunk-load errors may leave unusable screens; if that service worker is active, upgrades can serve stale HTML and responses beyond an explicit static allowlist. Do not report the conditional worker issue as a reproduced live failure.

Validation/improvement: add appropriate route/error recovery, intentional not-found behavior, and test current-to-next-build upgrades. If offline support uses the worker, scope caching to versioned static assets, preserve authentication/data boundaries, and verify deep-link reloads and failed chunk loads. Check forms/maps/tables at narrow and wide widths with real content and keyboard access; no visual browser sweep was completed in this review.

### 39 — Test/CI coverage is stronger on local behavior than integration contracts — High, confirmed

Evidence: 318 backend tests passed in the guarded full run even while source-defined SQL and persistent-repository mismatches remained. Many tests use mocked repositories/connections. Two secret-identifier tests fail because a frontend test fixture contains the literal `DATABASE_URL`; this is not evidence that a real secret was exposed. Hosted DB tests are skipped or require external access. CI triggers target `main` and PRs to it; standalone pushes to the integration branch do not receive the same trigger.

Validation/improvement: keep useful unit mocks, add migration/role/provider-contract suites, and ensure feature-branch/integration validation is intentional. Do not remove tests, loosen assertions, blindly regenerate fixtures, or count skipped tests as passed. Distinguish secret identifiers in test strings from actual credential/bundle exposure while preserving real scanning.

### 40 — Oversized files and duplicate ownership are increasing defect risk — Medium, confirmed structure

Evidence: the files below mix unrelated responsibilities, and the reviewed bugs repeatedly cross those boundaries. Size alone is not a defect and splitting into exactly two files is not a goal.

Improvement: split where ownership, invariants, dependencies, and test surfaces become clearer. First establish behavior/contracts, then extract one responsibility at a time. Keep a single transaction coordinator where atomicity is required. Do not move the same broken SQL into several new files.

## File division assessment

Physical line counts include comments and blank lines. These are candidates, not automatic change instructions.

| Current file | Lines | Worth splitting? | Candidate boundaries and expected benefit |
|---|---:|---|---|
| `backend/app/features/department_ai/email_repository.py` | 1,569 | Yes | Mailbox/OAuth persistence; inbound staging/claims; outbound state/receipts. Keeps separate state machines understandable. |
| `backend/app/features/department_ai/operations_repository.py` | 1,474 | Yes | Employee lifecycle/revisions; job recovery; department provisioning/split plans. Preserve one split coordinator and its invariants. |
| `backend/app/services/citizen_service.py` | 1,426 | Yes | Profile/catalogue; shared intake command; case queries; geospatial queries. Intake should become reusable, not copied. |
| `backend/app/features/department_ai/phase4_repository.py` | 1,247 | Yes | Work/run claims; approval persistence; action executors; supervisor assignments. Share business commands with officer workflows. |
| `backend/app/features/department_ai/email_service.py` | 1,090 | Yes | OAuth/mailbox lifecycle; paginated inbound sync; complaint conversion; outbound delivery/reconciliation. |
| `backend/app/features/ai_support/langgraph_agent.py` | 1,079 | Selectively | Graph/state contracts, model/tool nodes, guidance policy, persistence adapter. Keep graph topology readable in one place. |
| `backend/app/features/department_ai/router.py` | 1,063 | Yes | Admin configuration, staff conversation/work, approvals, email, knowledge/incidents, operations. Preserve routes/dependencies. |
| `backend/app/features/department_ai/agent_runtime.py` | 1,054 | Selectively | Provider adapters, state/serialization, graph orchestration, runtime policies. Share with work execution only where semantics match. |
| `frontend/src/features/ai-support/CitizenSupportCompanion.tsx` | 1,776 | Yes | Session/conversation hook, voice lifecycle, guidance/draft bridge, message/composer/panels. Keep cross-feature ownership explicit. |
| `frontend/src/features/department-ai/AdminAiEmployeesPage.tsx` | 1,500 | Yes | Configuration form/hook, revision publishing, tool/connector grants, knowledge/mailbox/operations panels. Reuse existing panels. |
| `frontend/src/features/citizen-portal/NewGrievanceScreen.tsx` | 1,089 | Yes | Form state/validation, catalogue loading, location, evidence, review/submit. One canonical request mapper. |
| `frontend/src/features/public/AuthPages.tsx` | 1,015 | Yes | Login/signup/reset/callback screens around one shared auth service and shared validation components. |
| `frontend/src/components/LocationMapPicker.tsx` | 933 | Selectively | Map lifecycle, selection/geocoding, overlays, accessible controls. Preserve map instance lifecycle and cleanup. |

Also assess domain-sized API/type files in `frontend/src/features/department-ai` and duplicate authorization/status/audit implementations across `features` and `services`. Generated contracts can reduce drift, but avoid replacing validated runtime checks with static types alone.

**Do not split** applied SQL migrations just to reduce length, cohesive small modules, generated lockfiles/types, or simple components into pass-through wrappers. Do not introduce circular barrel imports, duplicate API clients, additional global state, or more layers without a concrete benefit. Preserve existing imports via short-lived compatibility exports only when needed, and remove them after consumers migrate.

## Verification performed

| Check | Observed result | Interpretation |
|---|---|---|
| Python AST parse of backend application | 235 files parsed with project Python 3.14 | Syntax inventory only; not execution/schema validation. |
| TypeScript app check | Failed: 24 diagnostics | Production build's TypeScript gate is blocked. Some diagnostics are fixtures; others are real contract mistakes. |
| Frontend ESLint | Passed, exit 0 | Does not imply runtime/type correctness. |
| Frontend Vitest | 60 files passed, 14 failed; 188 tests passed, 34 failed; 1 unhandled error | Failures include stale selectors/fixtures and timeouts. Not 34 established production defects. Unhandled triage catalogue access deserves robust contract handling. |
| Backend Ruff | Failed: 202 E501 line-length violations | All reported issues in this check were E501; do not portray them as 202 behavioral bugs. |
| Backend pytest, external I/O blocked | 318 passed, 8 failed, 14 skipped | 4 provider-related failures came from an environment SOCKS-proxy dependency; 2 security-scanner failures concerned identifier strings; 2 attempted real DB access blocked by the review harness. |
| Provider subset after clearing proxy environment in the child process | 13 passed | Confirms the four provider failures were environmental under this test setup. |
| Live migration/RLS/Gmail/model/storage/browser E2E acceptance | Not run | No claim of deployment acceptance, secret rotation, real email delivery, production CNN quality, or complete UI responsiveness. |

The first attempted backend isolation method also blocked Windows asyncio loopback setup. That run was discarded; its failures are not findings. The corrected harness blocked external database/HTTP transports without blocking the event loop. No external database changes were authorized or performed for these tests.

## Phased correction and proof plan

These are repair workstreams, not assertions about how many earlier project phases were completed. Antigravity should validate and adjust the ordering based on reproducible evidence.

| Phase | Valuable deliverable | Required proof before calling it complete |
|---|---|---|
| A. Establish a truthful baseline | Verified branch/commit, reproducible checks, route-to-contract map, issue decisions | Build/type check and fixture problems understood; accepted/rejected findings have evidence; no swallowed failure presented as success. |
| B. Repair authoritative data/security boundaries | Correct migrations, restricted-role behavior, shared audit/intake/transition/provisioning commands | Fresh-migration DB tests for seven officer workflows, all intake channels, ownership and cross-department denial; no runtime superuser workaround. |
| C. Make execution durable | Independent worker, coherent approvals, cancellation/retry fencing, persistent citizen support/handoff | Kill/restart, concurrent worker, duplicate request, approval resume, revoke/cancel races; completion requires verified effects. |
| D. Make email/evidence dependable | Authenticated webhook, lossless sync, real storage, real outbox transport and reconciliation | More than five history pages, expiry recovery, partial fetch/upload failures, uncertain send, restart retrieval and source-bound redaction. |
| E. Make dynamic departments and AI capabilities truthful | Safe scheduled split, coherent work migration, enforced tool grants, verified connectors, versioned RAG | Create a department without code edits; uniquely configure and publish employee; prove officer capability view matches execution; split/fail/recover and ACL/race tests. |
| F. Complete citizen/officer product and governance behavior | Password recovery, functioning settings, consistent SLA/maps/reports, honest retention/privacy states | Browser flows with real API shapes, narrow/wide layouts, account switching, proper public disclosure and hold lifecycle, report reconciliation. |
| G. Consolidate and release with evidence | Responsibility-based file splits, dead-code cleanup, accurate docs, stable CI | Before/after public behavior preserved, no duplicate commands, import/dependency checks, isolated integration tests plus agreed provider acceptance tests. |

File extraction can accompany each relevant repair; there is no need for a separate whole-project rewrite first. Every phase should leave a useful, testable vertical slice.

## Product improvements with the highest practical value

1. **One case lifecycle shared by every entry point.** Source adapters translate requests into canonical commands; they do not independently invent routing, SLA, privacy, or audit rules.
2. **Effects backed by receipts.** A completed action links to the committed case/version, persisted object/hash, provider response, or explicit pending/uncertain state. Human approvals record decisions, not imagined outcomes.
3. **Capabilities explain what is usable now.** Officers see allowed actions, scope, approval requirements, active revision, connection health, and why an action is blocked. Admins cannot publish restrictions the runtime ignores.
4. **Operational recovery visible to humans.** Staff can distinguish awaiting input, queued, executing, awaiting approval, retrying, blocked, failed, and uncertain external delivery. Give safe next actions tied to durable state.
5. **Measured agent quality.** Evaluate routing, multilingual comprehension, cited retrieval, duplicate linking, prompt-injection resistance, and task completion on authorized representative cases. Separate model choice from deterministic authorization, SLA calculations, and transactional invariants.
6. **Useful live monitoring.** Track queue age, oldest unprocessed mailbox history, lease recovery, failed evidence upload, stale knowledge index, approval age, actual tool effects, token use, and SLA backlog. Avoid logs containing raw complaint bodies or secrets.

No percentage or “100x” improvement can honestly be guaranteed. These changes target correctness, recoverability, trust, and maintainability rather than adding architecture for its own sake.

## External reference checks

The local-code findings above are based on the mounted source. These official references were consulted to verify integration expectations, not as evidence that the project implements them:

- Gmail synchronization: https://developers.google.com/workspace/gmail/api/guides/sync — full/partial synchronization and recovery when history is unavailable.
- Supabase password auth: https://supabase.com/docs/guides/auth/passwords — reset-email initiation followed by authorized password update.
- LangGraph persistence: https://docs.langchain.com/oss/python/langgraph/persistence — checkpointed thread state and durable stores; a LangGraph import alone does not establish application recovery.

Use `LokSuno_Antigravity_Combined_Prompt.md` with this report. It asks the IDE to independently confirm or reject the findings and combine robustness repairs with justified file division.
