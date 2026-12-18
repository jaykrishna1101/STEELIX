# LokSuno portal issue handoff for Antigravity

Review date: 6 December 2026, Asia/Kolkata.

Repository root: `D:/DEKSTOP_/PROJECT/Hackfusion_4/Project/hackfusion-grievance-platform`.
All source locations below are relative to that root. Line numbers are discovery anchors, not permanent identifiers; use the accompanying function or expression if lines move.

## Scope, evidence and instructions

This is an investigation handoff, not authorization to deploy or a claim that every application defect has been discovered. It categorizes 26 current findings/verification items by the portal where they are encountered, reconciles all 40 findings in the 4 December review, and retains additional older leads separately. Shared backend problems are listed under one primary portal with their other affected portals identified.

- **C — Code-confirmed:** the behavior or mismatch is present in current source. It has not necessarily been reproduced in the deployed application.
- **V — Verify:** source indicates a plausible failure, but concurrency, RLS, configuration, runtime wiring or product policy must be checked before declaring an incident.
- **G — Gap:** an implementation or acceptance-evidence gap; not necessarily a regression or a feature approved for immediate implementation.
- **High / Medium / Low:** proposed investigation priority, not a claim of a production incident.

Antigravity: read AGENTS.md, README.md and the relevant approved documents first. Establish the actual current branch, commit and existing changes without switching branches or discarding work. Re-check every item against current code. Record Confirmed, Partially valid, Already fixed, Not reproducible, or Blocked, with evidence. Make only minimal in-scope repairs after confirming the issue. Do not invent new role rules, endpoints or media policies. Where documents conflict, identify the decision required. Preserve existing work; do not stage credentials, .env files or unrelated images. If subsequently instructed to repair, keep commits focused and do not push without authorization.

For each confirmed repair, provide the reproduction, source locations, implementation change, relevant tests and persisted/backend outcome. Passing a mocked UI test is not proof that database permissions, delivery, evidence storage or agent continuation works. Use isolated synthetic records and provider fakes/sandboxes; do not contact dataset placeholder recipients.

## User / citizen portal

### U01 — Original complaint attachments are counted as resolution proof

- **Priority/status:** High, C. Also affects the officer resolution workflow.
- **Screen:** `/portal` → grievance detail → Check Resolution with AI.
- **Location:** `frontend/src/features/citizen-portal/GrievanceDetailScreen.tsx:301-312`; search `resolution_evidence_attached: currentAttachments.length > 0`. Backend: `backend/app/features/ai_case/resolution_service.py:59`.
- **Evidence/impact:** any attachment sets the flag, including the citizen's original complaint photo or a PDF. The backend interprets that flag as post-resolution evidence. There is no resolution-specific attachment selection in this request and no image/video content is supplied to this verifier.
- **Verify:** create a complaint with only a before-repair photo; resolve it without an officer proof upload; run verification. It must not claim post-resolution proof exists.
- **Acceptance:** distinguish authorized resolution evidence from original evidence using the approved contract, and verify accessible stored evidence before asserting its presence. Photo/PDF support and a future video capability are separate decisions; do not silently expand accepted upload types.

### U02 — Citizen feedback is submitted as officer resolution notes

- **Priority/status:** High, C.
- **Screen:** same citizen detail verifier.
- **Location:** `frontend/src/features/citizen-portal/GrievanceDetailScreen.tsx:305-311`; `officer_resolution_notes`, `initialResolutionOverview?.feedback?.feedback_comment`.
- **Evidence/impact:** the citizen's feedback is the first choice for the officer-notes field; otherwise the code uses a status-history note or status string. The request does not populate `citizen_feedback_note`. The backend can attribute the citizen's complaint about the repair to the officer and omit the dissatisfaction signal from its intended field. The overview prop may also remain stale after feedback is submitted inside the child panel.
- **Verify:** load an existing dissatisfied feedback entry, then invoke verification; inspect the payload and attribution. Repeat immediately after submitting new feedback.
- **Acceptance:** obtain officer notes from their authoritative source; keep citizen feedback separate and current; label missing resolution notes as missing.

### U03 — “AI resolution verification” is a word-overlap heuristic with fixed confidence

- **Priority/status:** High, C.
- **Screen:** citizen resolution verification; any other consumer of the same endpoint.
- **Location:** `backend/app/features/ai_case/resolution_service.py`, `_handle_verify_resolution`, `_tokenize`, `confidence = 0.82 if not unresolved else 0.58`; `backend/app/features/ai_case/router.py`, `/resolution/verify`.
- **Evidence/impact:** this path compares text tokens, trusts a boolean evidence flag and checks a small feedback keyword list. It does not inspect proof media or call a model in the handler. Fixed confidence values are returned. This is not evidence-backed visual verification, and alternate wording/languages can alter the result without any change in whether work was actually completed.
- **Verify:** use equivalent English/Marathi/Hindi resolutions, unrelated notes containing overlapping words, and original-only evidence. Record the differing conclusions and confidence.
- **Acceptance:** either accurately disclose the limited deterministic check and its uncertainty, or implement the approved verification capability. Never represent attachment presence, token overlap or a model suggestion as verified completion; preserve human/citizen decisions and sensitive-case restrictions.

### U04 — Resolution-verification request failures lack visible recovery

- **Priority/status:** Medium, C.
- **Screen:** citizen detail → Check Resolution with AI.
- **Location:** `frontend/src/features/citizen-portal/GrievanceDetailScreen.tsx:301-315`; `.then(setAiVerification).finally(...)` without a rejection handler.
- **Evidence/impact:** a rejected request resets the spinner but has no local error/retry state. An earlier result can remain on screen after a later verification attempt fails.
- **Verify:** return 503 or disconnect the API during verification, including after one successful result.
- **Acceptance:** show a useful error and retry action, and distinguish any retained old result from the failed latest attempt.

### U05 — Disputes remain on the pending adapter; the connected adapter is not wired into citizen routes

- **Priority/status:** High, C for the integration gap. Also officer/supervisor.
- **Screens/endpoints:** citizen disputes and the corresponding officer review journey; `POST /api/v1/grievances/{ref_or_id}/disputes`.
- **Locations:** `backend/app/services/feedback_dispute_service.py`, `DEFAULT_O3_TRANSITION_PORT = PendingO3TransitionAdapter()`; `backend/app/api/v1/citizen.py:424-432`; `backend/app/features/status_transitions/transition_port.py`, `CanonicalTransitionAdapter`; `backend/app/features/supervisor_review/service.py`.
- **Evidence/impact:** the citizen route supplies no transition port and therefore uses the pending implementation. A connected adapter exists, but the application-source search found its declaration without an injection/usage. The supervisor queue inspected filters case status rather than providing a dispute-decision workflow. Do not infer that manual case reopening also updates the dispute's review state.
- **Verify:** submit a dispute, find it as an authorized reviewer, accept/reject it and reload the citizen history. Check the dispute row, reviewer, decision, status-history link and canonical status together.
- **Acceptance:** implement/wire the approved human-review flow transactionally. Do not simply inject the current adapter into citizen submission: it attempts immediate citizen-role reopening, whereas `docs/architecture/c9-resolution-feedback-dispute.md` describes a pending request followed by staff review. Resolve that contract conflict before changing behavior.

### U06 — Citizen and admin logout ignore a failed sign-out result

- **Priority/status:** High, C. Also admin.
- **Screens:** citizen Sign Out; admin Sign Out.
- **Locations:** `frontend/src/features/citizen-portal/CitizenPortal.tsx:446-451`; `frontend/src/features/admin/AdminDashboardPage.tsx:179-182`; `frontend/src/services/authService.ts:616-635`.
- **Evidence/impact:** the helper returns `{ok:false}` on failure. These callers clear the UI or navigate away without checking it. The separately implemented `signOutAndRedirectToLogin` correctly checks `ok`, but these callers do not use that protection.
- **Verify:** force signOut to return an error while retaining the session; click logout and reload the page.
- **Acceptance:** do not imply successful logout until local session invalidation is confirmed; provide a failure/retry path and test persisted session state after reload.

### U07 — Delayed previous-account responses can overwrite current citizen state

- **Priority/status:** High, V; missing response fencing confirmed in source.
- **Screen:** citizen profile, dashboard/list and detail during account changes.
- **Location:** `frontend/src/features/citizen-portal/CitizenPortal.tsx:249-271`, `loadProfile`, `loadGrievances`; auth subscription at approximately 382-388.
- **Evidence/impact:** loaders set results without comparing the initiating user/session generation. The auth listener resets data on a null session but not every non-null identity change. Clearing state alone cannot invalidate an already pending request.
- **Verify:** delay account A's response, change to account B, then release A's response; repeat with filter/detail changes and another-tab sign-out.
- **Acceptance:** obsolete requests cannot render data for another identity or overwrite a newer selection. Verify cancellation or session/request-generation checks, not only clearing the screen.

### U08 — An authentication-provider 429/5xx becomes “expired session”

- **Priority/status:** High, C. Shared by protected portals using this auth path.
- **Location:** `backend/app/core/auth.py:72-88`, Supabase Auth `/auth/v1/user` verification; `CitizenPortal.tsx:228-236` signs out on 401.
- **Evidence/impact:** transport exceptions become 503, but every received non-200 response becomes unauthorized, including rate limiting and provider server errors. The citizen caller treats that as an expired session.
- **Verify:** return provider 401, 429 and 503 separately using an otherwise valid token.
- **Acceptance:** distinguish credential rejection from retryable dependency failure and preserve a valid session during an outage. Verify the exact token verification path enabled in the target environment.

### U09 — Public grievance services have no usable non-test shared rate limiter

- **Priority/status:** High, G.
- **Screens:** public tracking/search/transparency consumers of the affected public endpoints; determine the exact rendered routes before changing UI.
- **Location:** `backend/app/services/public_rate_limiter.py:133-145`, `get_public_rate_limiter`.
- **Evidence/impact:** the resolver returns an in-memory limiter only for test+memory configuration. Every other branch returns `UnavailableSharedRateLimiter`. Enabling public disclosure flags alone does not supply a deployable limiter.
- **Verify:** call affected public routes under intended non-test settings with disclosure authorized and inspect dependency resolution and response.
- **Acceptance:** provide the approved shared implementation or honestly expose unavailable capability. Preserve fail-closed protection; do not broaden anonymous table grants or bypass rate limits to make the page load.

### U10 — Intake idempotency needs a concurrent first-request test

- **Priority/status:** High, V. Also alternate intake callers using the same transaction helper.
- **Location:** `backend/app/services/grievance_intake_service.py:532-622`, `create_manual_grievance_idempotent`; lines 429-448 inside `create_grievance_record_in_tx`.
- **Evidence/impact:** the manual path looks up the key before creating a grievance. The key is inserted after case creation with `ON CONFLICT ... DO NOTHING`; the code shown does not resolve a losing concurrent request back to the winning case. Missing-table/permission failures are also swallowed for this persistence step. Sequential replay support exists and must be preserved.
- **Verify:** synchronize two requests after both initial lookups miss, then commit both with the same actor/key/payload. Also test same key with different payloads and timeout-after-commit retry. Inspect cases, references and jobs, not just HTTP responses.
- **Acceptance:** one logical submission yields one case/reference; conflicting payload reuse is rejected. Establish whether any database mechanism already serializes this path before changing it.

### U11 — Invalid-email errors can be classified as expired-link errors

- **Priority/status:** Low, C.
- **Screen:** authentication form error messages.
- **Location:** `frontend/src/services/authService.ts:120-138`, `mapFriendlyAuthError`.
- **Evidence/impact:** a broad `rawMessage.includes('invalid')` branch precedes the more specific invalid-email branch, so a matching provider error never reaches the intended email message.
- **Verify:** pass representative provider invalid-email and invalid-token errors through the mapper.
- **Acceptance:** actionable email validation messages without breaking expired/invalid-link handling.

## Officer portal, including supervisor and governance screens

### O01 — Encrypted offline drafts cannot survive a new crypto-provider instance

- **Priority/status:** High, C.
- **Screen:** `/officer/field-capture`.
- **Locations:** `frontend/src/features/field-capture/fieldCaptureCrypto.ts:40-55`; `fieldCaptureStorage.ts:128,156,172,209`; `frontend/src/features/officer-portal/OfficerFieldCapturePage.tsx:20`.
- **Evidence/impact:** ciphertext is persisted in IndexedDB but its AES key exists only in a provider-instance variable. Reload/remount constructs a new provider/key. The page describes these drafts as saved in an encrypted outbox, but encryption without recoverable key management can make those saved records unreadable.
- **Verify:** save an offline draft, fully reload/restart the browser, reconnect and sync. Include one unreadable record among valid records and an account switch.
- **Acceptance:** authorized drafts remain recoverable across restart; an unreadable item does not abort the whole queue; keys and drafts remain appropriately user-scoped. Do not solve this by storing credentials or exposing private drafts.

### O02 — Listed transition permissions and direct mutation checks disagree on closure

- **Priority/status:** High, C mismatch; effective database enforcement requires V.
- **Screen/endpoint:** officer case status control and direct status transition API.
- **Location:** `backend/app/features/status_transitions/service.py:64-84`, `compute_allowed_options`; `apply_status_transition_in_tx:193-207`.
- **Evidence/impact:** the listing hides restricted `RESOLUTION_PENDING_REVIEW -> CLOSED` from an ordinary officer. The mutation's additional reviewer guard covers `RESOLVED`, not `CLOSED`. A direct request therefore reaches a different application-policy decision. Database RLS/triggers may still reject it; a live bypass is not established.
- **Verify:** same actor/case through options and direct mutation, using restricted runtime DB roles; include sensitive and non-auto-resolution categories.
- **Acceptance:** one policy decision governs options and execution, with explicit human closure rules and no sensitive-case automatic closure.

### O03 — Status-transition actor role is selected globally rather than for the target case

- **Priority/status:** High, V. Also multi-department admin provisioning implications.
- **Location:** `backend/app/features/status_transitions/service.py`, staff-role lookup around lines 34-53; chooses the highest role across all active assignments.
- **Evidence/impact:** a person who is supervisor in department A and officer in B may be evaluated as supervisor when operating on a B case. Whether RLS or an approved global-supervisor policy prevents/allows this must be established.
- **Verify:** create that exact two-department role arrangement; test restricted resolution/closure in B through the real runtime role.
- **Acceptance:** effective privileges match approved department/jurisdiction scope. Do not assume every supervisor is globally empowered or silently remove intended global privileges.

### O04 — Event replay reconstructs creation from present-day state

- **Priority/status:** High, C.
- **Screen:** officer governance/event replay.
- **Location:** `backend/app/features/event_replay/service.py:33-54,84,114,148,161`, timeline generation and state-at-time reconstruction.
- **Evidence/impact:** the synthesized creation event uses the grievance's current status/department/assignee. Failed source-history queries are swallowed while storage mode remains `persisted`. State before creation starts as `SUBMITTED`. Historical views can consequently represent a state that never existed or present partial history as complete.
- **Verify:** replay before creation, after initial submission, between assignments and after resolution. Independently fail each history source.
- **Acceptance:** reconstruct from authoritative historical events, represent pre-creation correctly and disclose incomplete history/source failures.

### O05 — PDF exports destroy Marathi/Hindi text and truncate cells

- **Priority/status:** Medium, C.
- **Screen:** officer analytics/report export; any admin consumer of the export service.
- **Location:** `backend/app/services/report_export_service.py:225-229`, `_safe_pdf_text`; PDF cells around 350-356.
- **Evidence/impact:** non-ASCII characters become `?`; cells are sliced to 22 characters. This changes meaningful names and report values rather than merely changing layout.
- **Verify:** export approved synthetic Marathi/Hindi and long English report values; inspect displayed and extracted PDF text against source data.
- **Acceptance:** preserve supported scripts and meaningful cell content using an approved font/shaping/layout path; do not weaken formula/control-character safety.

### O06 — Existing export downloads do not re-check original report scope

- **Priority/status:** High, V; limited checks confirmed in source.
- **Location:** `backend/app/services/report_export_service.py:724-813`, artifact retrieval.
- **Evidence/impact:** retrieval checks active staff, artifact ownership and expiry. It does not visibly reauthorize the original department or cross-department scope, including when returning an artifact from `_EXPORT_STORE`. A transferred/demoted staff member may retain access until expiry. Storage/RLS behavior and the approved retention-of-access policy must be verified.
- **Verify:** export a supervisor-only or department-A report, transfer/demote the same owner, then download on both the original and a different worker.
- **Acceptance:** artifact download follows current approved access policy and survives worker changes only for still-authorized users.

### O07 — Approval execution can complete a work item without resuming remaining work

- **Priority/status:** High, V. Also admin operations visibility.
- **Screen:** `/officer/ai-supervisor` and AI workbench.
- **Locations:** `backend/app/features/department_ai/phase4_approval_repository.py:685-738`; `work_execution_service.py`, pending tool calls / waiting-for-approval handling.
- **Evidence/impact:** after an executed approval, SQL marks the work item/assignment completed when no other pending/approved approvals exist. That condition does not itself prove remaining model steps or unissued tool calls are finished. The prior incorrect email-is-already-sent behavior has been changed: email approval now remains APPROVED pending delivery. Verify broader continuation separately.
- **Verify:** a multi-step run requiring approval midway, with another required action afterward; approve, restart and inspect checkpoints, events and final effects.
- **Acceptance:** resume remaining authorized work or explicitly scope the work item to a single action. Do not mark an entire multi-step objective complete solely because its current approval executed.

### O08 — `require_approval` on gated read/proposal tools does not enter the approval workflow

- **Priority/status:** High, C for the inspected execution path; verify publication/reachability.
- **Screen:** officer AI workbench; configured from admin AI employees.
- **Locations:** `backend/app/features/department_ai/tools.py:605-620`; `work_execution_service.py`, `is_read_only` and `PHASE6_PROPOSE_TOOLS` branches versus the `PHASE4_OPERATIONAL_TOOLS` approval branch.
- **Evidence/impact:** the gate returns `APPROVAL_REQUIRED`, but the read/proposal branches record the result as denied and continue. They do not create the persisted approval used by the operational-tool branch. An administrator's supported-looking grant can leave no actionable human approval ticket.
- **Verify:** publish a permitted configuration with `require_approval` for `incident.propose_link` and a gated read tool; invoke each and inspect the approval queue and stored receipts. If publication intentionally rejects these combinations, document that and downgrade/close this issue.
- **Acceptance:** either support the full request/approve/resume path or reject unsupported grant modes during configuration/publication with a clear explanation.

### O09 — Retention simulation can show zero eligible records for an error or unsupported category

- **Priority/status:** Medium, C. Governance belongs to the officer route in the current route map; administrators may also operate it.
- **Locations:** `backend/app/features/retention_policies/service.py:82-147`, `simulate_retention_run`; `frontend/src/features/retention-policies/RetentionPolicyDashboard.tsx`.
- **Evidence/impact:** simulation implements the evidence-attachments branch; otherwise counters remain zero. Database exceptions also reset all counters to zero and return a normal simulation response. Execution now explicitly rejects unsupported categories, and frontend fake success fallbacks have been removed: those old claims must not be repeated as current defects.
- **Verify:** simulate an unsupported advertised category and inject a permission/missing-table failure for evidence. Distinguish both from a genuine empty eligible set.
- **Acceptance:** unsupported/unavailable/error states are explicit; a zero result means an actual successful evaluation found zero records.

### O10 — Knowledge retrieval loads every permitted chunk before ranking

- **Priority/status:** Medium, V for performance; not grounds for an unsolicited rewrite.
- **Screen:** officer department knowledge/AI retrieval; source management is admin.
- **Locations:** `backend/app/features/department_ai/knowledge_repository.py`, `list_permitted_indexed_chunks_for_staff` around 550-615; `knowledge_service.py` ranking path.
- **Evidence/impact:** permitted sources and their chunks/embeddings are fetched into Python before selection. Latency and memory can grow with the authorized corpus. Stale-index/version checks and cache fingerprinting have been added since the old review; this remaining scaling concern is distinct.
- **Verify:** benchmark representative authorized corpus sizes and concurrent queries; measure p95 latency/memory and permission correctness.
- **Acceptance:** meet approved scale targets with bounded work. Optimize only if measurements justify it, preserving ACL filtering; do not introduce a new vector stack solely because one exists.

## Admin portal

### A01 — Admin startup dependency failures become “forbidden”

- **Priority/status:** Medium, C.
- **Screen:** `/admin` initialization.
- **Location:** `frontend/src/features/admin/AdminDashboardPage.tsx:102-120`.
- **Evidence/impact:** verification and options loading share a catch block. Any non-401 error sets `forbidden`, including a failed options request after successful admin authorization. A server/network outage is presented as a permissions problem.
- **Verify:** successful `verifyAdminMe` followed by failing `fetchAdminOptions`; separately return real 403 and 503 from verification.
- **Acceptance:** distinguish unauthorized/forbidden from retryable initialization failure and provide retry without discarding valid authorization unnecessarily.

### A02 — Invitation and local appointment still need partial-failure recovery

- **Priority/status:** High, V; external-effect ordering confirmed.
- **Screen:** `/admin` → Add/Invite Officer.
- **Location:** `backend/app/services/admin_service.py`, `invite_and_appoint_officer`, prevalidation around 272-290, Auth invite around 308 and appointment/audit transaction around 352-388.
- **Evidence/impact:** department/jurisdiction prevalidation has been added. However, the external invite still precedes the local appointment/audit transaction. A later failure can leave an invited account without its intended role. Existing error messages acknowledge some partial outcomes; durable retry/reconciliation still needs proof.
- **Verify:** inject appointment failure and audit failure after successful fake-provider invitation; retry and inspect account, role, audit and invite count.
- **Acceptance:** recover the same appointment without repeated invitations or misleading completion. Do not send real mail to test this.

### A03 — Gmail pagination limits can repeatedly revisit the same backlog

- **Priority/status:** High, V. Also officers using mailbox sync and citizens submitting by email.
- **Location:** `backend/app/features/department_ai/email_sync_service.py:159-214,263-285`; `email_mailbox_repository.py`, `update_mailbox_watch_and_cursor` (`COALESCE` preserves the old history ID when null is supplied).
- **Evidence/impact:** sync now correctly withholds cursor advancement on fetch failure/truncation. However, history processing starts at the stored cursor and stops after 100 pages; full backfill is capped at at most 2,000 messages. Page tokens are local. A backlog exceeding the cap can cause subsequent attempts to start at the same beginning rather than reach later pages. An explicit onboarding cutoff may be intended and must be distinguished from recovery of all missing mail.
- **Verify:** fake-provider history beyond 100 pages and full-sync backlog beyond the configured message cap; run sync repeatedly with restart and show that the oldest unprocessed eligible message is eventually staged.
- **Acceptance:** durable progress/checkpoints or an approved explicit window that reports excluded history honestly. Preserve the new protection against acknowledging failed fetches.

### A04 — External translation privacy protection still requires verification

- **Priority/status:** High, V. Shared by user and officer portals.
- **Locations:** `frontend/src/i18n/googleTranslate.ts`, private-content selector near 33, mutation observer near 48 and external script insertion around 206-215; locale activation and protected screens.
- **Evidence/impact:** exclusions/private markers now exist, so the old claim that no boundary exists is stale. Nonetheless, a third-party script still executes in the document, and translated/skipped DOM coverage and data handling have not been measured. A `notranslate` marker does not by itself demonstrate isolation from third-party script access.
- **Verify:** in an isolated browser with synthetic complaints, inspect script activation and network behavior before/after protected-page navigation, language switching, dynamic messages and logout. Review against the approved privacy/consent policy.
- **Acceptance:** controlled UI translation and any complaint-content processing match approved policy; do not claim a data leak without evidence or claim safety solely from CSS attributes.

### A05 — Deployment readiness and regression coverage remain unverified

- **Priority/status:** High, G. All portals.
- **Locations:** `.github/workflows/ci.yml`; `backend/tests`; `frontend/tests`; root `README.md`; `docs/architecture/route-command-effect-recovery-map.md`; earlier review reports.
- **Evidence/impact:** README still describes an unimplemented scaffold, while newer documents describe completed phases. New architecture notes explicitly leave live restricted-role database/concurrency, provider and deployed browser checks unverified. This review's passing frontend checks cannot settle those boundaries. Git metadata was inaccessible from the mounted environment, so branch/commit were not certified.
- **Verify:** pin a real revision and migration state, run a disposable migrated DB under actual runtime roles, and execute citizen/officer/admin browser journeys with restart/failure cases. Inspect current CI triggers and jobs instead of assuming the 4 December CI findings still apply.
- **Acceptance:** an evidence-based readiness record states the revision, schema, successful commands, skipped/blocked tests and external capabilities actually exercised. No completion claim based only on mock tests or historical deployment notes.

## Reconciliation of every finding in the 4 December review

Original source: `review-output/LokSuno_Code_Review.md`. Numbers below are that report's original IDs, not the new portal IDs. “Documented repair” means the newer route/architecture document claims the repair; it is not independent live verification. “Source changed” means the specific corrective structure was observed in current source, not that the entire old finding has passed acceptance.

| Old ID | Concern | Primary portal(s) | Current disposition / next check |
|---|---|---|---|
| 01 | Frontend compile failures | All | Current TypeScript check passed. Do not repeat the 24 old diagnostics as current. Full production build not run in this review. |
| 02 | Seven incorrect audit writes | Officer | Source changed in status transitions; wider repair documented. Verify all seven operations against canonical migrations and immutable audit append permissions. |
| 03 | Fictional AI draft reference | User | Source now calls `create_grievance_record_in_tx`. Verify returned reference after restart and idempotent replay. |
| 04 | Simulated notifications / false enqueue success | Officer/admin; user receives mail | Provider/outbox repair documented; service now has changed persistence/delivery paths. Exercise provider confirmation, duplicate enqueue and uncertain send; do not assume old address-string simulation remains. |
| 05 | Missing backend service identity | All | Source now switches to `loksuno_service_worker`. Verify deployed grants/RLS under that role, not privileged credentials. |
| 06 | Support repository interface/schema mismatch | User | Current create/get/save-session methods align and persist expiry; migration repair documented. Verify two-worker session continuity and ownership. |
| 07 | Separate volatile handoff stores | User; representative workflow | Source now injects a shared dependency and selects Postgres handoffs. Verify assistant-created tickets in representative APIs after restart. |
| 08 | Incomplete field capture | Officer | Intake/UI/schema repairs documented. Remaining definite key-persistence issue is O01; verify full narrative, location, evidence, replay and conflict behavior end to end. |
| 09 | Open311/email bypass intake | User; officer/admin integrations | Unified intake documented. Verify valid service mapping, private data, attachments and SLA for both channels. |
| 10 | Synchronous intake AI / no idempotency | User | Shared intake and durable enqueue now exist. U10 covers concurrent idempotency; also verify job creation is not silently skipped by permission/schema fallback. |
| 11 | No independent worker | Officer/admin; user processing | Worker entry point now documented at `backend/app/jobs/workflow_worker.py`. Prove a running consumer processes queued/retried work after process death. |
| 12 | Unsupported approval reports execution | Officer/supervisor | Current approval repository has action branches and explicit unsupported-action rejection. Verify every allowed action's persisted postcondition. |
| 13 | AI transition bypass / incorrect history | Officer/supervisor | Current approval code calls canonical transition service. O02/O03 concern remaining shared policy checks; verify old/new history and timestamps. |
| 14 | Approval/work completion mismatch | Officer/supervisor | Email approval remains APPROVED pending delivery now. Multi-step continuation remains O07. |
| 15 | Optional Gmail webhook verification | Admin/integration | Fail-closed verification repair documented. Verify unconfigured, invalid and replayed push requests against intended provider authentication. |
| 16 | Gmail cursor skips unseen messages | Admin/officer | Source now halts cursor on failed fetch/truncation. Remaining pagination progress risk is A03. |
| 17 | Evidence metadata without stored bytes | User/officer/admin email | Storage-gateway repair documented. Verify durable uploaded bytes, source binding, hash and compensation for all three paths: email attachments, derivatives, redaction. U01 is a separate resolution-evidence association defect. |
| 18 | Invented email classification/location defaults | Admin/officer email; user impact | Explicit unclassified behavior documented. Verify uncertain category/location retains truthful provenance and human clarification. |
| 19 | Uncertain mail treated as definitely unsent | Admin/officer | Source now retains UNCERTAIN and requires explicit `confirm_resend_risk`. Verify timeout/reconciliation and no automatic duplicate sends. |
| 20 | Non-atomic/future department split | Admin | SCHEDULED/activation structures observed. Verify future effective date, successor provisioning failure, restart and rollback under real role. |
| 21 | Inconsistent identity after split migration | Admin/officer | Explicit keep/migrate/cancel logic observed. Verify grievance, work, pinned revision, task and permissions remain coherent. |
| 22 | Saved permissions not enforced | Admin configuration / officer execution | Constraint and pinned department/jurisdiction enforcement now present. Test multi-department actor and forbidden arguments; do not repeat “no enforcement exists.” |
| 23 | Incident mutation classified read-only | Officer/admin | Proposal moved into `PHASE6_PROPOSE_TOOLS`; classification repaired. Approval-mode handling remains O08. |
| 24 | Retry/cancel/revocation races | Admin operations / officer runs | Fencing and repeated checks documented; pause/revocation checks visible. Requires concurrent old-worker/new-worker and mid-tool revocation tests. |
| 25 | Per-run token budget used per call | Admin configuration / officer AI | Remaining-token accounting now present. Verify usage persistence across resumed runs, input/output semantics and missing provider usage. |
| 26 | Configured generic connector is not executable | Admin/officer | New docs explicitly disclose non-executable MCP/webhook/database connectors. Treat as capability backlog if approved, not false success unless current UI claims execution. |
| 27 | Stale indexing/cache | Admin knowledge / officer retrieval | Source version/hash checks and cache source fingerprinting added. Verify overlapping ingestion and revocation. O10 is separate scale concern. |
| 28 | Retrieval scale / image-matching claims | Officer/admin | O10 covers scaling. CNN/image capability is documented unavailable until configured/verified; do not claim a trained production detector exists. |
| 29 | Inconsistent SLA calendars | User/officer | Shared intake now delegates calendar/version handling. Verify holiday, nonstandard workweek, critical acknowledgment and historical deadline policy. |
| 30 | Retention/hold false effects | Officer governance/admin | Active-hold UPDATE, unsupported-execution rejection and frontend failure handling now present. Remaining simulation issue is O09. Verify hold release and object-store effects, and interpret `migration_pending` as unavailable rather than successful mutation. |
| 31 | Global staff notification RLS | Officer/admin | Scoped migration repair documented. Inspect applied policies and directly test cross-department access, including suppression operations. |
| 32 | Public free-text disclosure | User/public; officer exports | Redaction/projection repair documented. Verify names/contact details in title/locality, identity hiding, sensitive cases and truthful disclosure-audit status. |
| 33 | Translation privacy boundary | All | Private markers/observer added, but external-script handling still requires A04. No measured disclosure asserted. |
| 34 | Missing password update recovery step | User | `updateRecoveredPassword`/`updateUser` and reset route now exist. Verify callback modes, expired links and login with changed password. |
| 35 | Conflicting staff provisioning paths | Admin | Source now uses scoped canonical provisioning RPC and jurisdiction validation. A02 covers remaining invite/appointment recovery; verify multi-department revoke semantics. |
| 36 | Settings/session cleanup | Officer/user/admin | Preferences now user-scoped and unsupported digest is disclosed. Legacy-token removal documented. U06/U07/U08 cover remaining auth/session concerns. |
| 37 | Volatile exports / history provenance | Officer/admin | Durable export fallback exists. Remaining O04/O05/O06 cover replay, text fidelity and authorization; verify fresh-worker download and actual report provenance. |
| 38 | No route/error/offline recovery | All | App error boundary/not-found repair documented and boundary import exists. Verify deep links, chunk failure, service-worker upgrade and browser/mobile journeys. |
| 39 | Insufficient integration/CI evidence | All | A05. Prior passing counts and previous failures are historical; rerun current suites with explicit environments. |
| 40 | Oversized/duplicate modules | All engineering | Responsibility-based extraction documented. File size alone is not a bug; do not perform broad rewrites under this issue handoff. |

## Additional older audit leads: not certified as still open

Source: `docs/reports/integration-code-audit-d252355.md`. Its line references refer to an old revision. These are retained so Antigravity does not lose concerns outside the 40-item review, but they must not be treated as current confirmed defects.

| Portal | Earlier concern and starting location | Revalidation required |
|---|---|---|
| User/officer | Login destination and role-service failures: `frontend/src/services/authService.ts`, `CitizenPortal.tsx`, officer guard | Current citizen code redirects detected officers. Verify same-browser callback and distinguish role lookup outage from a citizen role result. |
| User | Callback promise lifetime / OTP cooldown: `frontend/src/services/authService.ts`, citizen sign-in form | Verify external sign-out/token expiry and initial-send versus resend cooldown. |
| User/public and officer | Department/history SQL column mismatch: `backend/app/services/public_grievance_service.py`, transparency and officer queue services | Execute current live/historical queries on the current migration chain. Do not reintroduce already-corrected department columns. |
| User/public | Anonymous projection permissions and raw-title search | Verify a narrow approved projection and no raw private free-text matching; coordinate with U09 rather than granting raw-table access. |
| Officer | Assignee validation: `backend/app/features/assignments/service.py`, reassignment, bulk assignment | Reject inactive, citizen-only and out-of-scope recipients inside the mutation transaction. |
| Officer/user | Correction approval audit writer: `backend/app/services/correction_service.py`, `backend/app/api/v1/corrections.py` | Default/wiring may have changed. Verify approve commits correction and audit atomically; injected audit failure must preserve pending state. |
| Officer governance | Redaction payload limits / bounding boxes: evidence-redaction schemas and service | Verify decoded dimensions, request size, box count, nonempty effective masking, authorization and actual source/object binding. |
| Officer exports | Anonymized batch audit outcome: `backend/app/features/identity_anonymisation/service.py` | Verify a failed audit cannot be labeled persisted and identifiers in all released text are handled. |
| Officer reports | Data-source label / row-byte budget / historical metrics | Verify labels describe the actual data selected and limits apply before excessive materialization, not only after rendering. |
| All engineering | Dataset newline/digest portability and broken documentation links | Verify checkout/archive checksums and links against current files; these are maintenance concerns, not portal incidents. |

## Suggested investigation sequence

1. User-visible completion and data correctness: U01-U05; offline draft recovery O01.
2. Access/session integrity: U06-U08, O02-O03, O06, A04.
3. Durable processing/recovery: U10, O07-O08, A02-A03; prove relevant role/migration behavior under A05.
4. Availability and truthful reporting: U09, O04-O05, O09, A01.
5. Lower-priority messaging and measured scaling: U11, O10.

Required per-issue return format:

`ID | Current verdict | Actual portal/route | Current file:function:line | Reproduction | Minimal fix or decision needed | Tests run/results | Persisted/provider evidence | Remaining limitation`

## Verification performed in this review

- Read root AGENTS.md and README.md, docs/AGENTS.md, current route/architecture map, C9 resolution/dispute architecture, both older review documents, dependency manifests and targeted frontend/backend source paths.
- Used targeted PowerShell/Python source reads/searches. `rg` was unavailable; Git status failed because the mounted parent Git path was inaccessible. No verified branch/commit is claimed.
- `cd frontend; pnpm exec tsc -b --pretty false --noEmit` completed with exit code 0.
- `cd frontend; pnpm exec vitest run src/services/authService.test.tsx src/features/status-transitions/statusTransitions.test.tsx src/features/retention-policies/retentionPolicies.test.tsx --maxWorkers=2` completed with **3 files passed, 11 tests passed**. jsdom emitted HTMLCanvasElement `getContext` not-implemented warnings; these were warnings, not failed tests.
- Workspace connection interruption occurred during supplementary checks. After reconnecting, focused reads/tests above completed. No result is claimed for the interrupted broader test attempt.
- No live database migration/RLS/concurrency run, provider request, browser journey, full backend suite, full frontend suite, lint/format run or production build was completed in this review. These are review boundaries, not passing checks.
- No application source, migrations, environment files or data were edited. The only intentional deliverable change is this handoff document. No commit, push or deployment was performed.
