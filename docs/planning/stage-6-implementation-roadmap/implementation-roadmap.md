# Stage 6 — Implementation Roadmap

**Project:** HackFusion 4 — Agentic Grievance Redressal Platform  
**Document type:** Build sequence, dependency plan, milestones, engineering gates and IDE handoff specification  
**Status:** Approved 25 November 2026 — implementation roadmap baseline (DEC-033)  
**Prepared:** 25 November 2026  
**Inputs:** Approved Stage 0 research, Stage 1 project charter, Stage 2 requirements, Stage 3 workflows, Stage 4 architecture and Stage 5 security/testing/evaluation plan  
**Implementation status:** Stage 6 was approved by the project owner on 25 November 2026 (DEC-033). Implementation is authorised to begin at M0, following the POC-first sequence and milestone gates in this roadmap. This approval does not authorise production deployment or claim that any feature has already been implemented.

---

## 1. Purpose

This roadmap converts the approved product scope, requirements, workflows, architecture and security/evaluation baseline into a practical development sequence for a working local-first prototype. It defines what must be proven first, what is built in each milestone, what each milestone depends on, how work is accepted, and what must be ready before the project is handed to an IDE coding agent.

The plan intentionally favours **vertical, testable slices** over building the entire frontend, backend and agent layer independently. Each milestone should leave the repository in a runnable, testable state. The team should be able to demonstrate a real persisted workflow at the end of each relevant increment rather than discovering integration problems at the final demo.

This is a sequence, not a calendar estimate. No delivery dates or person-day estimates are invented because team capacity, local hardware and available working hours have not been provided.

## 2. Approved baseline and unresolved boundaries

### 2.1 Decisions that implementation must follow

1. The current HackFusion grievance-redressal problem statement is the governing challenge. The previous-year pharmacy/healthcare challenge is excluded.
2. The prototype is a working application, not a static chatbot or simulated workflow presentation.
3. The application, FastAPI service and durable worker run locally for the current prototype. Supabase provides hosted PostgreSQL, Auth and private Storage unless a local Supabase stack is used for development/test runs.
4. Use a modular monolith with a separate worker process from the same backend codebase. Do not introduce microservices, Redis, Kubernetes or a separate broker without a measured requirement and explicit decision.
5. Use React + TypeScript + Vite for the frontend and FastAPI/Python for the backend, subject to dependency/version verification during setup.
6. Use LangGraph as the only workflow orchestration runtime. `langchain-core` and selected integrations are allowed when justified; do not layer a separate LangChain agent loop over the same workflows.
7. Keep Ollama, Gemini Flash and Grok behind a provider-neutral model interface. No provider/model is the default until the POC benchmark is complete. Gemini/Grok receive synthetic, public or appropriately redacted data only by default.
8. Supabase Auth is the approved identity provider. The user-facing sign-in method is deliberately undecided (DEC-032). Do not assume email OTP, mobile OTP, password or social login. Provider/token integration and security verification can proceed using provisioned test identities; the sign-in UI waits for a separate decision.
9. Private Supabase Storage is approved for photo/PDF evidence. Raw audio is not persisted by default; the corrected transcript may be stored after citizen confirmation.
10. Category-master policy is authoritative. Sensitive grievances require human review and must never auto-resolve or auto-close. Eligible non-sensitive cases can reach `RESOLVED` only after deterministic eligibility, completion and audit checks. `CLOSED` is separate. No automatic rejection or legal-liability determination is allowed.
11. SLA uses department-specific working calendars. Ordinary administrative departments default to Monday–Friday, excluding Saturdays, Sundays and configured Maharashtra public holidays. Department/service exceptions use separate calendars. Critical/public-safety acknowledgement and escalation use separate 24×7 elapsed-time timers. Timezone is `Asia/Kolkata`.
12. Every citizen grievance retains an independent ID and lifecycle, even when related reports are linked to a shared incident.
13. Agent visualisations must consume real backend execution events. No fake agent activity or unverified action-success display is allowed.
14. Public/judge traces use synthetic scenarios and allow-listed, minimised fields. Hidden evaluator fixtures and secrets remain outside the application repository and runtime.
15. Stage 5 is approved. Its deterministic security invariants and release gates apply throughout implementation, not only at the end.

### 2.2 Deliberately undecided or deferred

| Item | Current disposition | Roadmap treatment |
|---|---|---|
| User-facing sign-in method | Deliberately undecided by project owner (DEC-032) | Build the Auth provider adapter, token verification and test-identity support only. Do not implement the login/registration UX until a separate choice is made. This is a gate for citizen-facing authenticated E2E/demo paths. |
| Default LLM and exact model versions | Candidate evaluation only | Benchmark on the team's machine and current provider accounts; record model IDs, terms, quota, latency and quality before selection. |
| Embedding model and speech provider | Not frozen | Compare candidates in POC and task evaluation; use provider interfaces so the implementation is replaceable. |
| Exact performance and quality thresholds | Baseline not yet measured | Capture baseline first, then set measurable targets before acceptance; do not invent values. |
| Detailed retention schedule for transcripts/prompts/embeddings/logs/traces | Deferred | Do not use real personal data. Keep raw audio transient. A retention schedule is required before any real-data pilot. |
| Speech/accent evaluation distribution | Deferred | Build the minimum challenge-relevant speech test set during P1/P2 evaluation work; typed intake remains available. |
| Production hosting/deployment | Not required for this prototype | Local execution is the target. Do not spend time on production deployment hardening unless a judging requirement changes. |
| Unseen judging actions | Exact scenarios unknown | Implement extensible, internal mock adapters from the official brief; do not invent real external integrations. |

## 3. Delivery strategy

### 3.1 Build in this order

The implementation sequence is:

1. Prove the highest-risk integrations with small architecture spikes.
2. Establish reproducible local development, contracts, database migrations and synthetic seed data.
3. Implement deterministic domain rules, state transitions, permissions and audit before exposing agent tools.
4. Deliver a basic end-to-end citizen-to-officer case path using persisted data.
5. Add retrieval, classification and LangGraph orchestration behind explicit tool boundaries.
6. Add related-case matching and SLA monitoring using validated data/calendar services.
7. Build operational visualisation from real events.
8. Integrate, test unseen cases, harden, rehearse and verify the judge-facing demo.

### 3.2 Vertical-slice rule

A feature is not considered complete when only its UI or model node is ready. A vertical slice must include the relevant API/domain path, persisted state, permission check, audit/event evidence, user-visible state and automated tests. For example, an assignment action is complete only when an authorised actor can execute it, the backend validates the target and transition, the database records the assignment, an audit/event record is committed, retries do not duplicate it, and the UI reflects the confirmed result.

### 3.3 Priority execution

- **P0 first:** all challenge-critical citizen intake, policy, human review, RAG evidence, related-case candidates, SLA, actual mock actions, officer/citizen processing, audit and observability must work as a coherent path.
- **P1 next:** supervisor analytics, dispute/reopen polish, workflow graph/timeline, Pixel Workspace and stronger resilience UX are added after the core path passes.
- **P2 only with remaining capacity and evidence:** advanced predictive models, broader speech/accent evaluation, comprehensive retention automation and production hardening. Do not let P2 work delay P0 correctness.

P0 is not a single monolithic delivery at the end. Each P0 capability is introduced in the earliest milestone where its dependencies exist and is covered by tests from the first implementation.

## 4. Architecture proof-of-concept sequence

The eight Stage 4 POCs are mandatory readiness checks. They should be short, reproducible spikes, not polished product features. Store each result under `docs/architecture/poc/` with a small README, exact tested versions/configuration, commands, evidence, pass/fail outcome and any decision change.

| Order | POC | When | Required evidence and exit condition |
|---:|---|---|---|
| 1 | POC-01 — Supabase data/security | First | Apply migrations to an isolated Supabase project/local stack; verify Postgres extensions required for geo/vector work, RLS grants/policies, private Storage and that privileged keys never enter the frontend bundle. Record which extensions are actually available. |
| 2 | POC-02 — Supabase Auth integration | First | Create provisioned test identities without selecting a citizen sign-in UX. Verify access-token validation in FastAPI, session expiry/rejection, trusted server-side role mapping, RLS scope and cross-user denial. The login/registration UI remains deliberately deferred under DEC-032. |
| 3 | POC-08 — Evidence storage | Early foundation | Upload, validate, quarantine, scan or fail closed, authorise, download using short-lived access and delete a synthetic photo/PDF. Demonstrate guessed-path and expired-link denial. If a malware scanner is unavailable, the file remains quarantined and cannot be processed. |
| 4 | POC-05 — Durable workflow | Before agent actions | Stop/restart the local worker during a job and interrupt Supabase connectivity before/after commit. Prove lease recovery, idempotent side effects, no lost committed job and no false success. |
| 5 | POC-03 — Local model | Before choosing default LLM | Benchmark at least one Ollama model available on the actual development machine using representative synthetic Marathi/Hindi/English cases. Record hardware, model tag, latency, memory, structured-output validity, task quality and failure behaviour. |
| 6 | POC-04 — Hosted-model privacy gateway | Before enabling Gemini/Grok | Prove classification/redaction allow-listing with synthetic PII canaries. Show that unknown classification or redaction failure blocks egress. Record current provider model, quota, terms and relevant retention/data-use conditions. |
| 7 | POC-06 — SSE replay | Before operational live view | Commit structured events, disconnect the browser, restart API/worker where applicable, reconnect and replay from event IDs. Prove duplicates are ignored and unauthorised events are not streamed. |
| 8 | POC-07 — Geo duplicate candidates | Before incident grouping release | Create a labelled synthetic set with same-incident positives and nearby-but-unrelated hard negatives. Compare semantic, temporal and PostGIS signals. Report precision/recall and failure cases; suggestions only, never auto-link or merge. |

**POC policy:** A failed POC must result in a documented fallback or revised design before the dependent feature proceeds. Do not quietly mark a POC complete because a happy-path screenshot exists.

## 5. Implementation milestones

### Milestone M0 — Repository and local toolchain baseline

**Purpose:** Make the repository reproducible and safe for coordinated IDE-assisted development before implementing product behaviour.

**Build:**

- Confirm the actual GitHub remote, protected `main` branch and private-repository setting. Do not recreate or overwrite an existing remote.
- Establish the frontend and backend package manifests with pinned compatible versions, lockfiles and documented runtime versions.
- Add local environment setup instructions, `.env.example`, configuration validation and startup scripts for frontend, API and worker.
- Establish formatting, linting, typing, unit-test and secret/dependency-scan commands in CI.
- Add a local-only development profile and a separate isolated test profile. Make the active Supabase target visible before migrations or destructive test commands.
- Add code ownership/module boundaries and a pull-request template that asks for requirement IDs, tests, migrations, privacy impact and screenshots/log evidence where relevant.
- Verify the source-data downloader and dataset manifest; source CSV/PDF files remain unchanged and are never edited in place.

**Exit evidence:** a fresh clone can be configured using documented steps; frontend/API/worker start independently; CI executes baseline checks; secrets are not committed; no feature behaviour is claimed complete.

**Dependencies:** Stage 6 approval (satisfied by DEC-033) and an available private GitHub repository.

### Milestone M1 — Supabase and shared contract foundation

**Purpose:** Establish the canonical persistence and contract layer used by every later feature.

**Build:**

- Complete POC-01 against a clearly named development Supabase project or local Supabase stack.
- Create versioned migrations for reference data, grievance records, category/department masters, assignments, lifecycle/status events, incident relationships, work orders, attachments metadata, workflow jobs/checkpoints, outbox events, audit events and configuration required by approved architecture.
- Add constraints, foreign keys, indexes, transaction boundaries and unique/idempotency constraints. Keep each grievance independent while incident relationships are represented separately.
- Define and validate shared API/event schemas under `contracts/` before frontend and backend modules consume them.
- Import the three official synthetic CSV assets via a repeatable idempotent seed/import script. Preserve source files and record source hash/import version. Do not treat the 800-row dataset as a statistically representative production training corpus.
- Add department SLA calendar records and versioned holiday calendar data/configuration. The calendar must be explicit and testable; do not hardcode weekend logic in unrelated code.
- Confirm required PostGIS/pgvector extensions with POC-01. If an extension is unavailable in the selected Supabase plan, record a fallback design before depending on it.

**Exit evidence:** migrations apply from an empty database; seed import is repeatable; joins/reference constraints validate; RLS and grants have allow/deny tests; schema contracts validate; rollback/recovery procedure is documented.

**Dependencies:** M0; POC-01.

### Milestone M2 — Domain core, identity boundary and security primitives

**Purpose:** Implement the deterministic business core before giving agents the ability to act.

**Build:**

- Implement domain services for category policy, grievance lifecycle, identity hiding, department routing rules, SLA calendar evaluation, action eligibility, human-review requirements and incident-link integrity.
- Implement explicit state-transition commands. Reject invalid transitions in the backend even when the frontend or an agent asks for them.
- Implement an audit service and transactional outbox pattern so a consequential state change cannot be acknowledged without its durable audit/event record.
- Implement idempotency keys and action reconciliation for submissions, assignments, work orders, notifications and retries.
- Complete POC-02 using provisioned test identities. Implement Supabase Auth token verification, server-managed role mapping and RLS enforcement. Do not build the user-facing sign-in form, OTP screen, password-reset UX or registration journey until the sign-in method is decided.
- Implement role/field/jurisdiction enforcement in the API and database. UI visibility is supplementary only.
- Implement the provider-egress classification/redaction boundary and secret/configuration validation, even before a hosted provider is enabled.

**Exit evidence:** unit/property tests cover every allowed and denied state transition; all Stage 5 INV-01–INV-15 applicable to domain/auth are green; cross-user and out-of-scope RLS/API tests deny; audit and outbox records are durable; no model can call an unrestricted database or network tool.

**Dependencies:** M1; POC-02; relevant POC-05 design decisions.

### Milestone M3 — Citizen grievance intake and evidence vertical slice

**Purpose:** Deliver the first real citizen journey from a draft to a persisted, trackable grievance.

**Build:**

- Implement typed complaint intake for Marathi, Hindi and English, structured draft review, correction and explicit citizen confirmation.
- Keep original citizen text and corrected structured fields distinct and traceable. Do not silently overwrite the submitted source text with model-generated summaries.
- Implement explicit location permission. Treat device location as a candidate incident location until the citizen confirms it. Provide locality/address/landmark fallback and handle denied, unavailable or inaccurate GPS without blocking unrelated complaint submission.
- Implement photo/PDF upload using POC-08, private Storage, file validation, quarantine/scan state, grievance-scoped access and lifecycle audit. A failed/unavailable scanner must fail closed.
- Implement grievance creation with stable ID, submission timestamp, initial status and event/audit write. Use idempotency to prevent duplicate submissions after retry.
- Provide citizen case status/history through the approved ownership boundary. Until sign-in UX is decided, validate the journey using provisioned test identities and a protected development harness; do not ship a guessed login UX.
- Keep voice processing behind an adapter. If speech is implemented in this milestone, audio is transient, transcript is editable and only the citizen-confirmed transcript may be stored. Do not expand raw-audio retention.

**Exit evidence:** E2E submission succeeds and persists; retry creates no duplicate; citizen can view only their own record; location consent/fallback cases pass; upload negative tests pass; citizen confirmation is required; test flow works without selecting a production sign-in method.

**Dependencies:** M2; POC-08; identity provider token path verified in POC-02.

### Milestone M4 — Classification, deterministic policy and evidence retrieval

**Purpose:** Add model assistance without giving model output authority over the system.

**Build:**

- Create the provider-neutral `ModelProvider` interface and adapters for the candidates that pass POC review. Do not hardcode a provider into domain logic.
- Run POC-03 and compare Ollama candidates on actual team hardware. Run POC-04 before enabling any Gemini/Grok request path.
- Implement structured complaint extraction/classification with schema validation, uncertainty handling, citizen correction and human-review fallback.
- Load category/department policy from validated reference data. The backend re-derives sensitivity, identity hiding, SLA and automatic-action eligibility from the authoritative master after model output.
- Implement RAG ingestion/retrieval over the supplied synthetic grievance history, with provenance, access filtering, top-k evidence and explicit no-result/low-relevance behaviour. Retrieved resolutions are examples, never authoritative policy.
- Keep embeddings and complaint text within the approved data boundary. Hosted embeddings/rerankers are subject to the same pre-egress restrictions as chat/completion requests.
- Add prompt-injection handling for complaint text, attachments and retrieved records. Treat all retrieved/user content as untrusted data.

**Exit evidence:** representative multilingual test set passes agreed baseline; structured output is schema-valid or safely rejected; policy flags always come from the master; RAG references resolve to source grievance records; unsupported claims and prompt-injection attempts do not trigger tools; provider data-egress tests pass.

**Dependencies:** M1, M2, M3; POC-03 and POC-04.

### Milestone M5 — LangGraph workflows and real prototype actions

**Purpose:** Make the agentic system execute real, controlled workflows against persisted application state.

**Build:**

- Implement LangGraph workflows for intake processing, classification/policy review, RAG support, sensitive human review, officer action and follow-up.
- Implement an explicitly registered tool catalogue. Each tool calls a domain service and accepts a narrow validated schema; no arbitrary SQL, shell, URL, unrestricted filesystem or arbitrary webhook tool is exposed to the model.
- Implement assignment/reassignment, permitted status transition, work-order creation, escalation and simulated notification adapters. All remain internal to the prototype; no real authority, citizen or sample placeholder contact is called.
- Enforce deterministic sensitive-case and `auto_resolution_allowed` gates outside the LLM. The graph may request an action; backend policy authorises/denies it.
- Implement non-sensitive automatic transition to `RESOLVED` only after deterministic completion, persisted actions and audit checks. Keep `CLOSED` as separate citizen confirmation/authorised human approval.
- Implement human interrupt/approval/resume and failure/retry paths for uncertain, sensitive, disputed or policy-restricted cases.
- Complete POC-05 and test worker leases, checkpoints, retry, idempotency and restart recovery before treating workflows as durable.
- Record concise decision reasons, tool inputs/outputs metadata and policy/evidence references. Never expose private chain-of-thought.

**Exit evidence:** the routine scenario performs at least one genuine persisted backend action; the sensitive scenario routes to human review and cannot auto-resolve; a denied tool call causes no side effect; retries do not duplicate actions; interrupted workflows resume or reconcile honestly; every consequential action is auditable.

**Dependencies:** M2, M4; POC-05.

### Milestone M6 — Officer operations, related-case intelligence and SLA monitoring

**Purpose:** Deliver the officer-facing operational loop and challenge-critical incident/SLA capabilities.

**Build:**

- Implement officer queues, case details, authorised evidence access, category/policy context, RAG evidence, recommended actions, assignments and audit history.
- Implement supervisor-level scope only where the approved role matrix grants it; do not reveal sensitive identity fields merely because a person is a supervisor.
- Implement semantic, temporal and available-location candidate generation for related grievances. Use PostGIS when POC-01/POC-07 confirm support; otherwise use the documented fallback. Keep missing location as unknown, not an invented coordinate.
- Preserve each grievance's stable ID, status and history. Link/unlink incident relationships with an authorised officer decision. Never auto-merge or auto-discard a grievance.
- Implement the deterministic working-day SLA service using department calendars, configured Maharashtra public holidays, versioned calendar rules and `Asia/Kolkata`. Include separate 24×7 critical acknowledgement/escalation timers.
- Treat `sla_days` in the category master as the configured duration unit under the selected category/department calendar; record the calendar version and calculation inputs. Reassignment, duplicate linking and ordinary updates do not reset/pause clocks unless an explicit approved rule says so.
- Implement SLA breach/recurrence risk indicators as estimates with explainable factors. Do not imply predictive accuracy from the small synthetic history.
- Complete POC-07 with synthetic labelled positives and hard negatives and document the operating threshold before exposing candidate links.

**Exit evidence:** officer-only actions are authorised and audited; cross-scope cases deny; duplicate candidates show contributing signals and hard negatives; links preserve individual case histories; department calendar tests cover weekend/holiday/year-boundary/exemption cases; critical timer uses elapsed 24×7 time; risk indicator is clearly labelled as estimate.

**Dependencies:** M1, M2, M5; POC-01 and POC-07.

### Milestone M7 — Frontend experience, event-driven operations and observability

**Purpose:** Present the real system clearly to citizens, officers and judges.

**Build:**

- Complete the citizen portal for draft review, confirmation, tracking, feedback and dispute/reopen where authorised.
- Complete the officer dashboard for queues, case review, permitted actions, SLA risk and related-case review.
- Add supervisor/analytics elements after the core officer workflows are stable.
- Implement structured domain/execution events and authorised SSE subscriptions. Complete POC-06 for replay, deduplication, reconnect and role-scoped event streams.
- Build the workflow graph and execution timeline from actual event schemas and persisted events.
- Build Pixel Workspace only as a presentation layer over real event state; use explicit idle/unknown states when no event exists. Do not animate fabricated agent work.
- Add judge-facing trace projection with a strict field allow-list, synthetic scenario ID, canary scan and export block on redaction failure. A public trace must never expose raw application traces.
- Implement local trace retention/export configuration consistent with the Stage 5 plan; full long-term retention policy remains out of scope until separately decided.

**Exit evidence:** live UI matches persisted backend state; refresh/reconnect replays without duplicate actions; role boundaries hold for SSE and dashboards; Pixel Workspace displays no unsupported activity; judge trace contains synthetic, minimised data only and passes canary scanning.

**Dependencies:** M3, M5, M6; POC-06.

### Milestone M8 — End-to-end evaluation, security hardening and demo readiness

**Purpose:** Prove the integrated prototype against approved requirements and unseen scenarios, then prepare a repeatable demonstration.

**Build:**

- Complete the Stage 5 unit, property-based, API/contract, RLS/Storage, workflow, frontend and Playwright acceptance suites.
- Add public synthetic regression datasets and graders under `evaluation/`. Keep hidden fixtures, expected answers and evaluator secrets outside this repository and application runtime.
- Run the approved hybrid evaluation: deterministic state/policy graders, trajectory/tool-use graders, calibrated LLM-as-judge for semantic quality and human adjudication for ambiguous cases.
- Calibrate model judges against a human-labelled sample; report disagreement and confidence rather than treating the judge as ground truth.
- Run adversarial cases: sensitive category, prompt injection in user/history/attachment text, duplicate hard negatives, PII canary egress, GPS denial, fake PDF, expired signed URL, cross-user IDOR, stale/conflicting officer action, worker crash and Supabase interruption.
- Run dependency/secret scanning and security regression. Confirm no API key, JWT, service-role key, private prompt, hidden evaluator or actual personal data is in source, build artefacts, CI logs, trace links or screenshots.
- Record baseline latency/quality/resource use on the actual machine and current model/provider versions. Set thresholds only after reviewing those measurements.
- Create deterministic synthetic demo reset/seed scripts and rehearse the required 2–5 minute story: routine eligible case, sensitive human review and related/duplicate/escalation/SLA path. Confirm that the exact event/audit records are visible for each claim.
- Prepare a manual fallback path for provider quota/network failure using local model or deterministic fixtures, clearly labelling fixture mode.

**Exit evidence:** all mandatory invariants pass; no open critical/high security issue remains without explicit owner acceptance; each P0 requirement maps to test evidence; demo script can be reset and replayed; public trace privacy scan passes; results and known limitations are documented.

**Dependencies:** M0–M7; approved Stage 5 plan.

## 6. Requirement coverage map

This table links the approved Stage 2/3 requirement groups to their main implementation milestones. The requirement register remains authoritative for detailed behaviour and acceptance criteria.

| Requirement group | Primary milestones | Supporting evidence |
|---|---|---|
| FR-001–FR-010 — Citizen intake, location, tracking and dispute | M3, M7 | Typed/voice intake tests, GPS permission/fallback, confirmation, ownership, status/history and dispute E2E. |
| FR-011–FR-018 — Policy, classification and human oversight | M2, M4, M5 | Deterministic policy tests, schema validation, sensitive-case human review and prohibited-action tests. |
| FR-019–FR-022 — RAG and evidence | M4 | Retrieval evaluation, provenance, source references and access-filter tests. |
| FR-023–FR-027 — Related-case/incident grouping | M6 | Labelled pair evaluation, hard negatives, human link confirmation and ID/history preservation. |
| FR-028–FR-031 — SLA and recurrence | M2, M6 | Working-calendar unit tests, 24×7 critical timer, breach/risk tests and calendar-version audit. |
| FR-032–FR-038 — Backend actions and visualisation | M5, M7 | Actual persisted actions, idempotency, audit/outbox, SSE replay and event-driven UI tests. |
| FR-039–FR-046 — Interfaces, identity, trace/evaluation and uploads | M0–M8 | Auth provider/token tests, deferred login UX, role/RLS tests, accessibility/localisation, file validation, privacy and E2E tests. |
| NFR-001–NFR-015 — Cross-cutting non-functional requirements | M0–M8 | Security, privacy, reliability, recovery, accessibility, performance and evaluation evidence. |

## 7. Dependency and sequencing rules

The dependency chain is deliberately explicit:

```mermaid
flowchart TD
    M0[ M0 Local toolchain and CI ] --> M1[ M1 Supabase and contracts ]
    M1 --> M2[ M2 Domain core, policy and security ]
    M2 --> M3[ M3 Citizen intake and evidence ]
    M2 --> M4[ M4 Classification, RAG and providers ]
    M3 --> M4
    M4 --> M5[ M5 LangGraph workflows and actions ]
    M5 --> M6[ M6 Officer operations, duplicates and SLA ]
    M5 --> M7[ M7 Realtime UI and observability ]
    M6 --> M7
    M7 --> M8[ M8 Integrated evaluation and demo readiness ]
```

Some work can proceed in parallel after contracts are agreed, but teams must not create competing definitions of shared state. The database schema, API/event contracts, category policy and status-transition service are owned by the backend domain boundary.

### 7.1 Work that may proceed in parallel

- Frontend wireframes and design-system primitives may begin while M1/M2 APIs are being developed, but must use approved contracts and synthetic fixtures.
- Evaluation dataset authoring may proceed while application modules are built, provided test oracles do not leak hidden evaluator fixtures.
- Provider benchmarking may run independently after POC-03/04 prerequisites, but model decisions must not be embedded into domain policy.
- Pixel Workspace visual design may begin early, but event-driven implementation waits for the real event schema and POC-06.

### 7.2 Work that must not be parallelised prematurely

- Frontend and backend must not independently invent grievance status or API contracts.
- Agents must not be built before deterministic domain rules, tool allow-lists and audit contracts exist.
- Public traces must not be connected directly to raw prompts or provider traces before the allow-list/redaction boundary is tested.
- Auto-resolution must not be implemented before policy and state-transition tests pass.
- Incident auto-linking or automatic merge must never be introduced as a shortcut; human review remains required for relationship confirmation.
- The user-facing authentication flow must not be built until the sign-in method is selected.

## 8. Engineering workflow for IDE-assisted development

1. Every implementation task must cite one or more approved IDs from the Stage 2 requirement register, workflow register, Stage 5 invariant/test catalogue or Stage 4 architecture.
2. Create small issues or task cards at the module/milestone level. Each task states the intended behaviour, permitted files/modules, dependencies, acceptance tests, security/privacy impact and documentation to update.
3. Give the IDE agent only the relevant approved specification, this roadmap and `AGENTS.md`; do not ask it to infer the product from the README alone.
4. Ask the agent to inspect current code and official documentation before editing. It must report assumptions or contradictions before implementing any unapproved behaviour.
5. Implement one vertical slice or bounded module at a time. Do not ask for the entire product to be generated in one prompt.
6. Require tests alongside implementation. A task is not complete because code compiles or a UI appears.
7. Review migrations, authorization, provider egress and state-transition changes manually before merge.
8. Run the relevant test suites and record the exact commands, outputs and limitations in the pull request.
9. Update API/event/schema docs and decision log in the same change when contracts or approved choices change.
10. Merge only after CI is green, code review is complete and no Stage 5 hard invariant is bypassed.

### 8.1 Recommended task completion report

Every IDE task should finish with:

- Requirement/workflow/security IDs implemented.
- Files and modules changed.
- New dependencies and exact versions, with the official docs checked.
- Database migrations and rollback implications.
- Commands/tests executed and their actual results.
- Security/privacy implications and any data-egress change.
- Known gaps, follow-up tasks and whether any decision is needed from the project owner.

The coding agent must not claim a test, external integration, upload scan, provider call or deployment succeeded unless it actually ran and verified it.

## 9. Branching, integration and repository hygiene

- Keep `main` releasable; use short-lived feature branches named by milestone or requirement (for example, `feat/fr-001-citizen-intake`).
- Each pull request should be a reviewable vertical slice and link its issue/task, requirement IDs and tests.
- Keep migrations versioned and additive where possible. Destructive migrations require a backup/export plan and explicit review.
- Keep source challenge assets immutable; all transformed/cleaned/indexed derivatives go to processed/generated paths with reproducible scripts and manifests.
- Never commit `.env`, local database volumes, provider credentials, hidden evaluation assets or raw private traces.
- Do not check in generated embeddings or large model binaries unless explicitly approved and necessary; document how to reproduce them.
- Keep `docs/` current with material implementation changes. The approved documents are the baseline; actual deviations require an explicit change record.

## 10. Definition of done

A feature or milestone is complete only when all applicable conditions are met:

1. It satisfies the relevant approved requirement and workflow IDs without silently changing their meaning.
2. The backend validates input and enforces policy, identity, role, ownership and jurisdiction rules.
3. State changes and consequential actions are durable, idempotent and auditable.
4. Failure, retry, duplicate delivery, timeout and restart behaviour are tested where relevant.
5. The UI displays backend-confirmed state and accessible, localised user feedback.
6. Privacy classification and provider-egress rules are respected; traces/logs contain only approved fields.
7. Unit, integration, contract, RLS/Storage, property-based or E2E tests appropriate to the feature pass.
8. No mandatory Stage 5 invariant is weakened, suppressed or bypassed.
9. Documentation, schemas, migrations and decision records are updated in the same change where needed.
10. The task's completion report is honest about actual evidence and remaining limitations.

## 11. Global release gates

Feature development may begin only after Stage 6 is approved. The prototype may be presented as demo-ready only when every relevant gate below passes:

| Gate | Required evidence | Blocking condition |
|---|---|---|
| G-01 Scope and traceability | Every P0 requirement mapped to an implementation module and test | Any mandatory P0 requirement has no owner, module or acceptance test. |
| G-02 Architecture POCs | POC-01–POC-08 pass or have an explicitly approved fallback/disposition | Unverified security/data/provider/workflow assumption is treated as fact. |
| G-03 Identity and access | Supabase Auth token verification, trusted roles, RLS, object ownership and staff scope tests | Any cross-user or out-of-scope access succeeds. User-facing sign-in UX remains blocked until DEC-032 is resolved. |
| G-04 Policy safety | INV-01–INV-06 plus all applicable Stage 5 hard invariants pass | Sensitive auto-resolution/closure, auto-rejection, legal-liability automation or policy override. |
| G-05 Action integrity | Real persisted tool action, idempotency, audit/outbox and honest success reporting | UI claims success without durable backend confirmation. |
| G-06 Privacy/provider egress | PII canary tests, trace allow-list scan, synthetic-only public trace and secret scan | Real personal/sensitive data or secret enters public trace/unauthorised hosted provider. |
| G-07 Recovery | Restart/network/retry/replay tests pass | Lost committed work, duplicate irreversible action or false success. |
| G-08 Evaluation | Deterministic, trajectory and calibrated semantic evaluation reports | LLM judge is used to override security/policy or evidence of poor P0 behaviour is concealed. |
| G-09 Demo reproducibility | Resettable synthetic scenarios, trace/audit evidence and rehearsed fallbacks | Demo depends on unrepeatable manual database changes or fabricated agent activity. |

## 12. Risks and mitigations during implementation

| Risk | Likely impact | Mitigation / trigger |
|---|---|---|
| Local machine cannot run chosen Ollama model | Latency or unavailable local inference | Benchmark early; use a smaller approved local model or explicitly allowed synthetic-only hosted route. |
| Free-tier hosted provider quota/rate limit | Model call fails during demo | Provider adapter, graceful fallback, cache only safe synthetic outputs, deterministic fixture mode clearly labelled. |
| Supabase free/project limits or connectivity | Persistence and storage operations fail | Local Supabase for tests, bounded retries, durable outbox/job state, no false success. |
| Sign-in UX is chosen late | Citizen E2E flow blocked | Keep provider/token boundary modular; use provisioned test identities until owner decides; do not build a guessed UX. |
| Calendar data is incomplete or wrong | SLA deadline miscalculation | Versioned calendar source, explicit department exceptions, admin review and calendar-boundary test fixtures. |
| Synthetic data is too small for ML claims | Inflated quality claims | Synthetic labelled scenario generation, hard negatives and clear limits; deterministic baseline first. |
| Agent visualisations get ahead of backend | Misleading demo | Consume only persisted events; unknown/no-event states are explicit. |
| Scope grows into production platform | P0 delivery slips | Keep deployment, real notification channels and production hardening out of scope unless formally changed. |

## 13. Required outputs and documentation locations

| Output | Required location | Owner/producer |
|---|---|---|
| POC reports 01–08 | `docs/architecture/poc/` | Engineer/IDE agent; reviewed by project owner for changed decisions |
| API and event schemas | `contracts/api/`, `contracts/events/`, `contracts/schemas/` | Backend contract owner |
| Database migrations and seed/import scripts | `infrastructure/database/`, `scripts/data-validation/` | Backend/data owner |
| Backend tests and reports | `backend/tests/`, `evaluation/reports/` | Module implementer and evaluator |
| Frontend and E2E tests | `frontend/`, `evaluation/` | Frontend implementer and evaluator |
| Public synthetic evaluation assets | `evaluation/public/`, `evaluation/graders/` | Evaluation owner |
| Hidden evaluation assets | Separate private location/repository, not this repository | Evaluation owner |
| Security review and trace-scan evidence | `docs/security/`, `evaluation/reports/` | Security owner |
| Milestone demo script/reset instructions | `docs/testing/` or `docs/user-guides/` | Product/demo owner |
| Final known-limitations report | `docs/testing/` | Project owner/team |

## 14. Stage 6 exit criteria and approval record

The project owner has accepted the following implementation-planning conditions on 25 November 2026:

- The POC sequence and required evidence for all eight Stage 4 POCs.
- The milestone order, dependencies and P0-first vertical-slice approach.
- The planned treatment of authentication: Supabase Auth remains selected, while the user-facing sign-in method remains deferred and must not be assumed.
- The module boundaries, requirement traceability and task-level IDE workflow.
- The definition of done, CI/PR expectations and Stage 5 security gates.
- The scope boundary between P0, P1 and P2, including what will not be built for this prototype.
- The final implementation-readiness conditions and demo-release gates.

**Stage 6 approval record:** Approved by the project owner on 25 November 2026 (DEC-033). This closes the planning phase and authorises implementation to begin in the sequence above. It does not mean that every feature is implemented, that architecture POCs have passed, or that a public/production deployment is authorised.

---

## 15. Quick project-owner review checklist

The short review questions belong in chat; this document retains the detailed engineering sequence and rationale.

- POC-first, vertical-slice sequence — approved.
- M0–M8 milestone order — approved.
- User-facing sign-in method remains undecided under DEC-032.
- Implementation begins at M0; demo readiness still requires all applicable release gates to pass.

**Document status:** Approved 25 November 2026 (DEC-033). The planning phase is closed. Implementation is authorised in the M0–M8 sequence, beginning with the architecture POCs and local foundation. Production deployment remains out of scope.
