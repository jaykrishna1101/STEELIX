# Department AI employee implementation plan

## Implementation addendum — agent workflow, reuse and phased delivery

This addendum refines the implementation sequence below. Each phase ends in a working, testable vertical slice. Use real configured providers and integrations for acceptance. Synthetic database fixtures and test doubles are limited to automated tests, never production fallback responses. AI plans, classifications, summaries, tool choices and answers must come from the configured model. Deterministic code enforces permissions, state integrity and policy, and must not manufacture AI outputs.

### Observed working code and required migration

* `backend/app/features/ai_case/provider.py` accepts a fallback factory and emits `deterministic-fallback-v1` both when configuration is absent and after provider errors. Replace this behavior with typed unavailable, timeout or invalid-output errors and recoverable queued/human-review states. Find and migrate every caller and UI handling `used_fallback`; never report a fabricated assessment as successful.
* `backend/app/features/ai_case/triage_service.py` contains `OFFICIAL_CATEGORY_CATALOGUE`, `OFFICIAL_JURISDICTIONS` and keyword fallback. Replace the catalogue with authorized database queries against `category_master`, `departments` and `department_jurisdictions`; use model-generated structured recommendations validated against those records. Preserve current response contracts through an adapter until callers move.
* `backend/app/features/ai_case/runtime.py` has a typed tool registry, prompt registry and process-local `BoundedCaseMemory`. Reuse and extend the contracts and existing business handlers, replace process-local persistence for new department runs with durable storage, and remove old paths only after callers and tests migrate. `related_incidents_service.py` uses lexical and geographic scoring with caller-supplied candidates; switch candidate retrieval to authorized server-side queries and introduce evaluated semantic and image matching.
* `backend/app/features/ai_support/langgraph_agent.py` uses `MemorySaver` and contains keyword draft synthesis. Keep the citizen domain independently owned, audit its live entry points and remove mock or keyword-generated AI responses through a separately verified migration. Do not silently break citizen support while building department employees.
* The admin interface is `frontend/src/features/admin/AdminDashboardPage.tsx`, using `WorkspaceShell` and `adminApi`. Extend its navigation and existing authentication rather than constructing a second admin application. `frontend/src/features/agent-operations` currently contains placeholder files, so audit routes and imports before reusing it.

### Ylar transfer register

The following are source paths in `D:\DEKSTOP_\PROJECT\FYNC_AI\YLAR\ylar`. First inspect imports, tests, dependency versions and license headers. Copy isolated React components into a clearly attributed local module only when their props and dependencies can be adapted cleanly. Port TypeScript backend behavior into the existing Python service, preserving test cases and source attribution. If a component has tight Ylar store or runtime dependencies, extract a small presentational part and adapt it instead of carrying those dependencies into LokSuno.

| Ylar source | Apply to LokSuno | Validation |
| --- | --- | --- |
| `src/components/BotSettingsDialog.tsx`, `bot-settings/` and `server/bot-profile.ts` | Employee profile, role, instructions, provider/model, validation and settings screen | Two departments save distinct configurations, version history and reload after restart |
| `src/components/McpServerEditor.tsx`, `McpServersPanel.tsx`, `McpSecretRows.tsx` and `server/mcp-gate.ts`, `mcp-bot-rules.ts` | Connection management, per-employee tool selection, secret references and gated invocation | Same connector grants different tools to two employees; denied calls fail on server |
| `src/components/ApprovalCard.tsx`, `PendingApproval.tsx`, `server/drivers/chat-tool-approval.ts` | Human decision UI and pause/resume contract | Approval expires on changed case version; duplicate approval executes at most once |
| `src/components/ActivityPanel.tsx`, `ActivityRun.tsx`, `ToolActivity.tsx` | Actual run progress and tool outcomes in officer view | Streamed activity matches persisted execution events after reconnect |
| `server/runtime/runtime.ts`, `store.ts`, `tree.ts`, `types.ts` | Assignment hierarchy, budgets, wakeups and interrupted-work reconciliation | Kill worker at every step and confirm restart state and no duplicated action |
| `server/email/client.ts`, `service.ts`, `tools.ts` | Email validation, bounded payload, send result and network-guard ideas | Use fake provider in tests; real OAuth sandbox for acceptance; uncertain send is reconciled |
| `server/memory-store.ts`, `memory-capture.ts` | Bounded memory, provenance and conflict handling concepts | Department isolation, revision conflicts, deletion and retention |

The department-facing capability page is a read-only view of the effective published configuration: employee identity, purpose, enabled tools, connected services and connection health, knowledge sources, scope, permitted autonomous actions, approval requirements and last successful activity. It must display actual grants and runtime health, with department and jurisdiction authorization on the API. Admins see the editable draft, validation errors, configuration diff, test results and published version. Never display credentials.

### Execution workflow

Admin creates a department and jurisdictions, selects a template, then customizes employee instructions, model, capabilities, tool grants, connector bindings, knowledge sources, escalation conditions, permitted actions and budgets. Backend validates the effective configuration, simulates against selected real authorized records or test fixtures, and publishes an immutable revision. Officers open the employee capability view and see the resulting effective access.

On a new complaint, the intake service persists source metadata and produces an idempotent job. The classifier receives the current authorized category and department catalogue, produces a structured model recommendation with evidence and uncertainty, and the server validates it. The department employee receives a task scoped to the chosen department. The model decides which allowed tools to call, receives their actual outputs, decides the next action and stops or delegates when needed. Each call goes through a policy gate. The supervisor can request scoped updates, delegate an investigation or route a dispute; its task tree and results persist. Required approval pauses execution, then resumes after a fresh permission and case-version check. Status pages read persisted events and confirmed results.

Example: an emailed pothole complaint arrives at Public Works. The intake job stores the provider message ID once. The classifier uses database categories and recommends the road-maintenance category. The employee retrieves the case and approved repair procedure, searches permitted related complaints, proposes a link to an incident and drafts an acknowledgement. It can proceed with a policy-authorized action and requests approval for any action configured to require it. A supervisor sees the real proposal and outcome. A model or connector outage leaves a visible failed or waiting task, with retry or human handling.

### Phase gates and cleanup

**Phase 0 — Baseline and decisions.** Record the active branch, exact commit, deployed migration state, existing provider entry points, route consumers and Ylar revision. Run current checks and capture failures. Produce a reuse matrix with owners for every shared service and explicit compatibility decisions. Verify production schema read-only when credentials are available; migrations alone are not live-state proof. Acceptance is a trace from an existing citizen request to database and from an officer queue to its service, plus a signed-off action policy.

**Phase 1 — Configuration and visible capabilities.** Add migrations for immutable template revisions, department employees and grants, with server-side authorization and config version checks. Build admin create/edit/publish and officer read-only capabilities views. Use existing admin APIs and workspace shell. Acceptance: configure water and roads with distinct prompts and tool grants, restart service, verify both persisted and an officer cannot read another department's configuration.

**Phase 2 — Real model and durable employee conversation.** Introduce a provider interface supporting tool calls, timeouts, structured results and real provider configuration. Use LangGraph where durable branching and interrupt/resume are required. Persist state and use bounded turn/tool/time budgets. Remove the case provider's fallback only after migrating all call sites. Acceptance: an officer asks an employee a case question, the configured model calls an authorized read tool and responds from its real result. Provider outage produces a visible typed failure, no fake summary.

**Phase 3 — Database-backed classification and case actions.** Replace hard-coded triage catalogue and keyword fallback with live catalog retrieval and validated model outputs. Adapt current triage endpoints and UI. Connect case read, assignment proposal, status proposal, incident proposal and existing policy services. Acceptance: introduce a database category and department, classify a previously unseen complaint without source edits, reject invalid model IDs and verify persisted audit.

**Phase 4 — Approvals, supervisor and recovery.** Port assignment-tree and restart principles from Ylar into existing job and event infrastructure. Add delegation, approval cards, pause/resume and human exception queues. Acceptance: demonstrate a multi-department handoff and a worker crash after an external action, then prove recovery avoids duplicate execution. Verify revocation and stale approval behavior.

**Phase 5 — Mailbox and identity.** Add OAuth connector management, durable message synchronization, staging, deduplication, safe attachment processing and an explicit account-claim or officer-mediated identity flow. Implement outgoing draft and policy-gated send with provider reconciliation. Acceptance: a real sandbox mailbox receives an email once and a user or officer can complete the approved claim flow. Revoke connection and confirm processing stops.

**Phase 6 — Department knowledge and matching.** Add versioned, permission-filtered knowledge indexing and citations. Add server-side candidate retrieval and evaluated multilingual semantic and image matching. Select a CNN only if labeled evaluation demonstrates value. Acceptance: related and unrelated labeled cases are ranked and reviewed, individual records survive linking, and deleted or unauthorized sources are inaccessible.

**Phase 7 — Operations and department changes.** Complete operational controls, limits, metrics, dead-letter handling, version rollback and audited split/merge migration. Acceptance: split a department with active jobs, preserve existing case and SLA history, route new work to successors by effective date, and demonstrate suspension and rollback.

For each phase, deliver migration, API, UI, end-to-end tests and a runnable demonstration. Search all callers before deleting an old path; replace rather than duplicate an existing capability when its contracts remain valid. Remove dead fallback code, stale flags, unused imports, obsolete endpoints and inaccurate documentation only after their last consumer migrates. Do not claim real integrations were tested unless actual sandbox credentials and provider results were available. Changes to policy authority, email identity or existing security invariants require the project's architecture review.

## Goal and boundaries

Provide a configurable AI employee for each department, a classification service, and a supervisor team. Administrators provision departments and employees through the portal using versioned templates. A department addition or split uses data and policy configuration, not a new agent implementation. Existing citizen support remains a separate domain. This is a proposed design and requires the project's normal architecture and policy review before implementation.

## Findings from the existing code

Ylar is at `D:\DEKSTOP_\PROJECT\FYNC_AI\YLAR\ylar`. Its `server/runtime/runtime.ts` models parent and child assignments, limits, wakeups, persisted status and restart reconciliation. Its runtime distinguishes interrupted work from an outward action already performed. `server/mcp-gate.ts` filters exposed tools and bounds results, and `server/mcp-bot-rules.ts` separates ownership and secret references. `server/bot-profile.ts` validates per-bot instructions, while `server/memory-store.ts` bounds file paths and uses conflict checks. `server/email/service.ts` guards mail destinations and connection handling. These are concrete design references. Ylar is Node/TypeScript and local-first; LokSuno is Python/FastAPI with Postgres. Port the semantics into Python and Postgres. Extract isolated TypeScript only if its dependencies, security model, deployment and tests justify a separate service. Do not paste the whole desktop runtime. Preserve Apache-2.0 attribution, NOTICE and third-party licensing when copying code.

LokSuno already declares LangGraph `>=1,<2` in `backend/pyproject.toml`. Database migrations define `app.departments`, `department_jurisdictions`, `category_master`, `grievances`, `incidents`, `incident_grievance_links`, `workflow_runs`, `workflow_jobs`, `execution_events`, `outbox_events`, `audit_events` and `policy_decisions`. Reuse their services and constraints after checking the deployed schema. Migrations show intended schema, not proof of a live database state. `grievances.citizen_user_id` is non-null and category policy sets department on category change. Email intake therefore needs an intake staging model and an explicit ownership/routing decision; it cannot safely create arbitrary grievance rows under a shared citizen. Department contacts marked demo must never be contacted.

## Architecture

1. Intake normalizes portal, email, field and API events into a durable source item. The classifier proposes category, department and jurisdiction with evidence and uncertainty. Deterministic category and jurisdiction policy validates the proposal. Ambiguous or restricted items go to review.
2. A department employee executes a bounded LangGraph workflow: load authorized context, retrieve policy, select tools, propose actions, execute approved actions, record results and schedule follow-up. Graph state contains IDs and minimal task context, not a full mailbox or unbounded private conversation. Use durable checkpoints and a stable thread identifier per task. Confirm the installed LangGraph version and its current persistence and interrupt documentation before coding.
3. A supervisor graph receives scoped tasks, reviews exceptions and delegates across departments through persisted assignments. Delegate by IDs, permitted scope, objective and deadline. Return structured evidence, outcome and links. Supervisor access does not bypass department or case restrictions. Human supervisors resolve conflicts and restricted decisions.
4. A worker leases `workflow_jobs`, records transitions, heartbeats and retries, and writes outbox events transactionally with domain changes. Use stable idempotency keys per source message and action. On worker restart reconcile uncertain external actions before retrying. A timeout after sending email requires provider reconciliation or human review, not an automatic second send.

## Templates and configuration

Create versioned `agent_templates`, `agent_template_versions`, `department_agents` and `agent_tool_grants`. Templates describe role, approved prompt sections, workflow type, model profile, tool names, knowledge collection, budgets, escalation rules and policy version. Each employee records department, jurisdiction scope, template version, status, effective dates, config revision and permitted connector IDs. Server validation rejects unknown tools, unsupported models and overrides that relax global policy. Store secret references only in a vault. Publish immutable versions; runs pin the version and rollback changes only future runs. Admin can draft, validate, simulate with synthetic cases, publish, suspend and inspect health.

New department flow: create department and jurisdiction mappings, create or update approved category mappings, select a template, bind its authorized mailbox and knowledge, simulate routing and permissions, then publish. Split flow: create successors and effective-dated routing, freeze old employee for new work, inventory in-flight runs, apply reviewed migration of open cases through a dedicated authorized command, and preserve past run, category, SLA and department history. Active runs finish under their pinned configuration or are explicitly cancelled and restarted with recorded handoff. No mass rewrite of old grievances.

## Tool and policy contracts

Implement a server-side registry with versioned JSON schemas, input validation, output limits, timeout, idempotency and a permission descriptor. A dispatcher checks service identity, employee status, department and jurisdiction, case sensitivity, action policy and approval immediately before execution. A prompt or MCP server's own tool list is not authorization. Avoid general SQL, arbitrary shell and unrestricted network access. External MCP endpoints require approved registration, OAuth scopes, egress restrictions, schema validation and independent authorization at the backend.

| Tool | Purpose | Authority |
| --- | --- | --- |
| `case.get` / `case.search` | Read scoped case facts | Department and jurisdiction checks; sensitive fields separately gated |
| `policy.retrieve` | Search approved versioned guidance | ACL-filtered retrieval with source IDs and dates |
| `case.summarize` / `classify.propose` | Draft a sourced summary and routing proposal | Model output labeled and validated against category master |
| `incident.propose_link` | Suggest related cases | Human or configured policy approves link; preserve individual IDs and SLA |
| `assignment.propose` / `status.propose` | Prepare an assignment or valid transition | Existing assignment and transition services, version check and policy |
| `communication.draft` / `communication.send` | Prepare and send a citizen update | Scoped connector; outbound recipient and content checks, approval according to policy |
| `sla.inspect` / `followup.schedule` | Read authoritative deadlines and queue reminders | Existing SLA service, deduplicated job and approved communication policy |
| `supervisor.delegate` | Request another employee's work | Explicit target scope, bounded depth and execution budget |

Track every tool request, policy result, approval, provider response and audit reference. Never report success until the authoritative service confirms it. Sensitive cases cannot be automatically closed, grievances cannot be automatically rejected, and models do not decide legal liability. Prevent prompt injection by treating emails, files and retrieved documents as untrusted data. Human approval decisions carry actor, scope, action digest, expiry and case version; recheck all of them on resume.

## Email, identity and duplicate detection

Connect each department mailbox through a dedicated OAuth connection and approved scope. Gmail watch notifications trigger `history.list` synchronization; persist cursor only after durable intake, renew watch, and recover from expired history using a bounded full resync. See https://developers.google.com/workspace/gmail/api/guides/push and https://developers.google.com/workspace/gmail/api/guides/sync. Deduplicate `(connector_id, provider_message_id)` and preserve thread IDs. Validate attachments and quarantine unsafe files. Keep raw content encrypted with retention controls. Auto-replies and bounce loops require explicit filtering.

Introduce `intake_items` and `intake_attachments` with source, verified connector, provider IDs, timestamps, status, privacy classification and a safe summary. Email sender address is not proof of platform account ownership. Support an unclaimed intake and verified claim workflow, or officer-mediated conversion through a specifically approved schema change. Never manufacture a citizen login. Track duplicate suggestions using text embeddings, spatial/time signals and image similarity. A CNN can extract image features when an evaluated model is chosen; calibrate thresholds on labeled multilingual, real-world data. Show candidate scores and reasons, keep uncertain cases separate, and never collapse a citizen's record into another.

## Memory and retrieval

Separate immutable platform policy, versioned department guidance, approved operational knowledge and short-lived task memory. Index documents with department, jurisdiction, classification, effective dates and source version. Filter authorization before retrieval, cite source chunks, and abstain when evidence is weak or stale. Do not embed secrets or mix private complaints into a public index. Deletion, correction, retention and access revocation must propagate to stored chunks, embeddings and caches. Record model and embedding versions and reindex on changes.

## Frontend and API work

Extend the existing admin portal with Departments, AI Employees, Templates, Tools and Connections, Knowledge, Approvals, Runs and Audit. The creation wizard selects a department, scope and template, previews effective permissions, binds an authorized connection, tests with synthetic input and publishes. Show model, cost limits, lifecycle and health, with pause, version history and rollback. Officer views show case summary, evidence links, proposed next actions, approvals and execution results. Supervisor views show delegated tasks, blocked work and department handoffs. Citizen pages show only confirmed case updates and ownership-safe information.

Proposed API groups under `/api/admin/ai`: templates and versions; department employees and lifecycle; connector bindings; simulation; runs and approvals. Officer endpoints expose scoped proposals and decisions. Use existing authentication dependencies, typed request/response models, pagination, optimistic revision checks and audit events. Add migrations, RLS and contract tests before UI use. Never place OAuth secrets or privileged service tokens in browser state.

## Delivery sequence and acceptance

1. Inventory live schema, deployed migrations, API services and dependency versions. Record design decisions and reconcile existing AI contracts.
2. Build versioned registry, employee identity, grants and administrative simulation. Test provisioning two departments from one template without code changes and verify cross-department denial.
3. Implement durable workflow, classifier and validated dispatch. Crash between each step, replay events and verify one domain mutation and complete audit.
4. Add case tools, approval/resume, policy retrieval and supervisor delegation. Test expired approvals, permission revocation, sensitive cases, loops and stale versions.
5. Add Gmail staging, identity/claim and reconciliation. Test duplicate notifications, expired cursor, sender spoofing, attachments and uncertain send outcome with a fake provider.
6. Add duplicate detection and image similarity with labeled evaluation, then officer review. Test different incidents at one location and same incident across channels.
7. Add admin and officer interfaces, feature flags, monitoring, budgets, retry/dead-letter operations and staged rollout. Exercise department split with queued and running jobs and verify history and SLA preservation.

Use deterministic integration tests for database state, authorization and idempotency; evaluate model summaries, routing and retrieval separately against multilingual labeled examples. Run existing formatting, lint, types, migrations and relevant tests. Treat operational metrics as actual events, not generated activity. Obtain policy decisions for autonomous actions and email identity before enabling production writes.
