# Combined Antigravity prompt: implementation validation, repairs, and file division

Paste the text below into Antigravity with `LokSuno_Code_Review.md` available. This is one combined prompt, not a replacement specification for a new application.

---

I want you to review and finish the actual LokSuno implementation we have built. Please treat the attached review as a set of evidence-backed concerns to investigate, not as instructions to blindly rewrite the project. Some findings may have been fixed since the review, some may depend on deployment settings, and some may turn out to be wrong. I want you to verify them yourself and keep only improvements that demonstrably help.

The review was made against the mounted working files on 4 December 2026. Git branch/commit verification was unavailable in that environment. Could you first establish the real current branch, commit, working changes, and migration state? Earlier we intended to work on `integration-losuno-conolidation`; please verify the actual branch name rather than assume it or discard current changes to switch branches.

What we are building is a real grievance platform, not just an AI chat interface. Citizens should be able to file and track complaints, supply evidence, communicate, correct information, and receive meaningful help from their own AI companion. Every department should have its own uniquely configured AI employee, maintained from the admin portal, and officers should be able to see the employee's actual available capabilities. A supervisor system should coordinate permitted cross-department work and human approvals. New departments and department splits should work through validated configuration without writing department-specific code.

The employees should use real models and authorized tools, Gmail, knowledge retrieval, and the connectors we actually support. They should classify, summarize, help identify duplicates, propose or execute permitted work, recover from failures, and retain a truthful audit trail. We wanted to reuse useful Ylar techniques and existing code without creating a second competing implementation. Could you check the porting provenance and current architecture before deciding to copy anything else?

Could you preserve a genuinely model-driven agent workflow while keeping authorization, transaction integrity, approvals, budgets, SLA calculations, and other hard business rules deterministic? I do not want fake AI answers, generated official tracking numbers without a case, fake delivered emails, invented statistics, made-up locations, or mock success fallbacks in production. Unit-test mocks and explicitly isolated test fixtures are fine; they must not become runtime substitutes or evidence that a real integration works. A truthful unavailable state and a real manual path are better than fabricated success.

## How I would like you to investigate

- Could you read the project instructions and relevant documentation, inventory every first-party source/configuration/migration/test file, and follow the complete workflows? I want UI → request contract → authorization → service → database/provider effect → response → UI state, including the failure and retry paths. Please include citizen, officer, admin, supervisor, both AI systems, field/offline capture, Open311, communication, evidence, maps/reports, privacy/consent/retention, and deployment. Could you explicitly identify what you inspected deeply, what you only scanned, and what you could not test?
- Could you create a validation table for each concern below with current file/line evidence, confirmed/rejected/partially valid status, a reproduction or reason it cannot reproduce, impact, minimal appropriate fix, and proof of the final behavior? If a concern is wrong, could you explain why and leave correct code alone?
- Before changing a behavior, could you demonstrate the current failure where practical? After a fix, could you verify the persisted or external effect, rather than just an HTTP 200, a green badge, or a mocked response?
- Could you keep the existing Supabase deployment architecture unless a measured requirement justifies a change? A Python worker can use Supabase Postgres; please do not introduce Docker, a second database, Redis, microservices, or a new framework merely because they are common patterns.
- Could you use a disposable database or isolated test environment for migrations/concurrency tests, with the actual restricted runtime roles? Please avoid production data writes, actual citizen email, broad permission changes, or printing credentials as part of diagnosis. If an external capability cannot be tested, could you mark it unverified rather than simulate success?
- Could you work phase by phase, leaving each phase useful and testable, while making responsibility-based extractions alongside the relevant fixes? I do not want one giant rewrite or a phase that only creates empty interfaces.

## Phase A — Establish the baseline and reconcile contracts

- I noticed the TypeScript app check reported 24 diagnostics. In `NewGrievanceScreen.tsx`, categories are read using `name`/`id` although the API shape uses `category_name`/`category_id`. What happens when the AI prefill reaches `c.name.toLowerCase()`? Could you verify and fix the actual contract, including the tests, without hiding the error behind casts or `any`?
- Could you check the other disagreements: officer context `actor_user_id`/`staff_ref`, messages `messages` versus `items`, evidence request fields, resolution summary, support `conversation_state`, template fields, and shell `headerAction`? Are these only stale tests, or do the pages themselves send/read the wrong structure?
- The review found 34 failing frontend tests, one unhandled error, and 202 Ruff line-length findings. Could you separate functional defects, stale fixtures/selectors, test timeouts, and formatting? Could you preserve meaningful assertions instead of making the suite green by weakening it?
- Four backend provider-test failures disappeared when the review process removed a SOCKS-proxy environment setting; two secret checks matched a literal identifier in a test fixture. Could you reproduce the current baseline and avoid mistaking those observations for real provider defects or leaked secrets?
- Could you verify fresh migration installation and actual deployment/schema differences before using the database as the source of truth? Some SQL lives in documentation as well as canonical migrations; which is really deployed and reproducible?

Could this phase finish with a reliable baseline, a route/contract inventory, and an accepted/rejected findings table, rather than an unsupported declaration that everything is complete?

## Phase B — Make the core case lifecycle consistent and real

- I think seven officer services insert `actor_role` and `metadata` into `app.audit_events`, but the migration defines `actor_kind`, `safe_metadata`, and required `outcome`. What happens to the assignment/status/note transaction when that insert runs on a fresh database? Could you check assignment, bulk assignment, reassignment, internal notes, status transition, escalation, and supervisor review using the intended restricted roles, and consolidate on the correct audit append interface?
- I noticed `ai_case/drafting_service.py` can mark an in-memory draft submitted and return `LS-AI-...`. Where is the real grievance committed, and can the citizen retrieve that reference after a restart? Could you trace all consumers and either connect this to canonical intake with idempotency or retire it safely?
- In field capture, I saw `staff-local`, a hardcoded roads category, a non-UUID jurisdiction string, and a query for `category_master.is_sensitive`. Could you check what an actual officer can capture and sync? After acceptance, where are the full private description, coordinates, evidence, SLA, status history, and classification job? What happens if two devices replay or overwrite the same draft?
- Open311 appears to insert a roads category regardless of service, and email conversion does not create all the same associated records as manual intake. Could you compare equivalent complaints submitted through every channel and decide whether they should call one shared intake command? Could you preserve channel-specific identity/validation without duplicating business SQL?
- The manual citizen request appears to wait for classification after committing the grievance. What happens if the model times out and the citizen retries the request? Could you validate a transactionally enqueued job and stable request idempotency so retries cannot create a second case?
- I think SLA creation skips weekends while the SLA explanation uses department holidays/calendars and still trusts the already stored deadline. Which deadline is authoritative? Could you unify this behavior, test holidays and department work schedules, and identify existing records needing a reviewed correction?
- There are two staff-provisioning paths. One omits jurisdiction for officers and revokes all assignments for the user. Could you check the intended platform-admin authority and the effect on a person assigned to multiple departments? Could one canonical provisioning/revocation implementation also recover from a successful invite followed by failed appointment?
- `open_backend_service_transaction` uses the ordinary database URL without selecting a role or actor context. How do its email, knowledge, and operations writes work under the restricted NOINHERIT role? Could you prove the minimum grants or narrow service functions needed without changing runtime to an RLS-bypassing account?

Could this phase finish with real cases and officer operations that work against canonical migrations, consistent atomic audit/history, and cross-department authorization tests?

## Phase C — Make both AI systems durable and approvals trustworthy

- The citizen support manager calls `create_session/get_session/save_session`, while the Postgres repository implements `create/get/save`. What happens when production actually selects that repository? Could you check protocol compatibility, required schema migrations, hydration fields, expiry persistence, ownership, and simultaneous turns?
- I found different in-memory handoff repositories in dependency wiring and the model tool registry. If the model creates a support ticket, can the representative queue see the same ticket from another process after a restart? Could you make that one durable workflow?
- I can see workflow jobs, leases, retry controls, and checkpoints, but I could not find the independent job consumer. Could you identify the actual worker entry point and prove that a committed complaint is processed without someone opening an admin page? If it is missing, could you implement the smallest reliable worker around the existing Postgres queue?
- Classification can dispatch using the citizen actor, followed by a staff-restricted work-item read. Could you test that path under RLS and define a properly scoped worker identity instead of depending on a staff user's request?
- In `phase4_repository.py`, `applied: true` is initialized before an action handler is selected. What happens for an assignment, verification, or delegation action without a matching executor? Could you map every advertised action to an actual executor and require proof of its effect before marking it executed?
- AI-approved status transitions update the grievance directly, then read its already updated status as `from_status`. Could you check the history and resolved/closed timestamps, and reuse the same corrected transition rules as manual officer actions?
- I noticed work is marked complete when an email is merely approved. What happens if Gmail later fails? And after the first approval in a multi-step task, where does execution resume? Could you separate decision state, execution state, and task completion, preserving the remaining continuation and tool receipts?
- What happens when a job is retried while its old attempt is still running, or when an officer cancels a run just before a tool returns? Could you test lease/version fencing, duplicate tool receipts, stale completion, and cancellation at effect boundaries?
- Could you also test revoking an officer or pausing an employee during an active work run? The conversation runtime rechecks authorization, but work execution appears to retain its claimed context. Is there a shared gate that enforces current permissions immediately before effects?
- `max_tokens_per_run` seems to be supplied independently to each model call. Could you check whether the actual total respects the configured budget across multiple calls and resume, and persist usage with explicit handling for missing provider usage?

Could this phase finish with restart/retry/approval/cancel demonstrations where official state is correct, duplicate effects are prevented where the application can guarantee that, and external uncertainty is represented honestly?

## Phase D — Make email and evidence dependable

- The notification dispatcher appears to mark messages `SENT` unless the recipient contains `fail`, without calling a provider. Could you verify whether this code is reachable, replace runtime simulation with a real delivery adapter if needed, and make enqueue return the actual persisted item on duplicate or failure?
- Gmail push verification only runs when the configured expected token is nonempty. What happens with a missing setting on an internet-facing deployment? Could you validate authenticated delivery, expected identity/audience, replay, and fail-closed behavior?
- Gmail history processing stops after five pages, and message fetch failures are skipped before the history cursor advances. What happens to page six or a message that failed to fetch? Could you prove complete/resumable paging, durable retry staging, concurrent-sync control, and an explicit history-expiry/backfill policy?
- Email attachments appear to get validated metadata and storage keys without a byte upload. Redacted/derived images seem to have the same problem. Could you retrieve the actual bytes from storage in a new process, check their hashes, and verify that redaction really belongs to the authoritative source attachment?
- What happens if storage succeeds but the DB transaction fails, or metadata commits but upload fails? Could you reuse the existing storage gateway, stage/verify effects, and provide recoverable cleanup without losing evidence? Could you also test two simultaneous uploads against file-count limits?
- Email conversion appears to choose the first category/jurisdiction when classification is missing. Why is that a legitimate fact about the complaint? Could you preserve needs-clarification/review instead of guessing, unless an explicit approved routing rule applies?
- An empty Gmail Sent search is described as confirmed non-delivery and safe to retry. What guarantee supports that? Could you test timeout-after-provider-acceptance and keep uncertain delivery distinct from proved failure when a duplicate send remains possible?
- Could you check notification outbox/suppression RLS using two different departments? The policy currently appears to permit any active staff member. Should that person be able to see recipient addresses, bodies, or change dispatch state for other departments?

Could this phase finish with real provider/storage receipts and fault-tested intake, rather than success labels generated by application code alone?

## Phase E — Make dynamic departments, tools, and retrieval match the admin's configuration

- A split seems to retire/pause the source immediately even when routing has a future effective date, and successor employees are provisioned after the split commits. What happens if that provisioning fails? Could you validate a staged activation/recovery design and demonstrate a scheduled split without an early outage?
- The routing catalogue appears to ignore jurisdiction-specific overrides. Could you check new complaints from two different jurisdictions before and after a split and use one date/scope-aware resolver across intake, classification, and database triggers?
- Migrating queued work seems to change only `department_id`. What happens to its pinned employee/revision, grievance routing, workflow, approvals, and RLS visibility? Could you explicitly define keep-pinned, migrate, and cancel semantics and prove the migrated work can actually execute?
- The admin can save tool `scope_patterns` and `constraints`, but I could not find their runtime enforcement. Could you demonstrate a denied scope/argument constraint? For a staff member authorized in multiple departments, does the employee still remain inside its narrower published scope?
- `incident.propose_link` is listed as a read-only tool even though it creates a proposal, and read-tool execution only accepts `allow`. What should `require_approval` mean here? Could you make the tool catalogue, capability view, publication checks, and actual effect/approval/idempotency behavior agree?
- Could you trace each advertised connector, including MCP, from saved configuration to real health verification, permitted tool discovery, secret resolution, execution, revocation, and audit? If a connector is not executable, can the UI show that accurately instead of presenting it as active capability?
- What happens if an old knowledge-indexing job finishes after a newer edit? The replacement method locks the row but does not appear to compare the version it embedded. Could you prevent stale chunk publication and validate cache invalidation on source change, ACL change, revocation, deletion, and embedding-version change?
- Retrieval loads all permitted chunks/vectors into Python. At realistic departmental volume, is that still acceptable? Could you measure it and justify any scoped database top-k/index change while retaining ACL filtering and citation accuracy?
- Incident results can advertise image matching while `image_similarity` is always `None`. Is a real image/CNN model actually used? Could you separate synthetic test evaluation from production capability and keep the feature unavailable until representative evaluation supports it? Could you preserve each citizen's reference and SLA when linking related incidents?

Could this phase finish with an admin-created department and uniquely configured employee that works without code edits, an officer capability view that matches actual execution, and safe split/retrieval/connector demonstrations?

## Phase F — Finish the real citizen/officer experience and governance behavior

- Password reset sends an email, but where does the recovery session collect and submit a new password? Could you test the complete Supabase recovery flow, including expired/reused links, wrong browser/project, and successful login after the change?
- Officer digest/alert/queue settings appear to be device-local values with no consumers elsewhere. What do those switches actually change? Could you implement meaningful supported preferences or clearly mark unavailable behavior, and isolate per-user data on shared devices?
- What happens when Supabase returns no token but `loksuno_token` still exists, or sign-out fails and the app redirects anyway? Could you consolidate the auth source and test logout, account switching, cached drafts/avatars/memory, and expired sessions?
- Legal-hold release appears to insert another inactive row rather than release the existing active hold. Retention also returns zero-effect success for unsupported categories, and the frontend constructs results on API errors. Could you check each advertised operation's actual effect and remove fabricated result objects? Could policies and legal statements be reviewed by the responsible policy owner instead of being treated as verified compliance because they are hardcoded?
- A public-safe projection still returns raw titles unless the case is marked sensitive. What happens if a person puts their phone/address/name in a normal title? Could you verify text-level disclosure controls, identity-hidden cases, export audience, and honest disclosure-audit status without exposing raw tables to anonymous users?
- The whole-page Google translator runs in the app's DOM. Could you check whether authenticated complaint content is processed externally and whether that matches the intended privacy boundary? Could controlled interface translation and explicit content-translation rules avoid accidental disclosure and React DOM interference?
- Export files are process-local. What happens when a download reaches another worker or the API restarts? Could you implement the durability actually promised to the user, with ownership and expiry, and reconcile report/map totals with the authoritative case/SLA data?
- Could you check every production synthetic/demo data option and every unknown/error state? Explicit test fixtures are fine, but operational dashboards must not silently substitute demo data, default zeros, invented geography, or stale values for unavailable real data.
- Could you test all actual routes with realistic response shapes, narrow/mobile/desktop widths, long translations, keyboard navigation, empty/error/forbidden/loading states, and map resize/lifecycle behavior? What happens for unknown routes, lazy-chunk failure, a runtime component error, offline deep links, or an application upgrade with the service worker enabled?

Could this phase finish with complete user journeys and truthful unavailable/recovery states, not just attractive screenshots or mocked happy paths?

## File division and consolidation — part of every relevant phase

I also want you to check whether large files should be divided. I am not asking you to split every file into exactly two files or satisfy an arbitrary line limit. Could you decide based on responsibility, coupling, testability, and change risk?

- `email_repository.py` is about 1,569 lines and `email_service.py` about 1,090. Would mailbox/OAuth, inbound staging/claim/conversion, and outbound delivery/reconciliation be clearer separate responsibilities? Could you keep their state transitions and transactions coherent?
- `operations_repository.py` is about 1,474 lines. Could job recovery, employee lifecycle/revisions, and department provisioning/splits be separated without scattering the split transaction across helpers that commit independently?
- `citizen_service.py` is about 1,426 lines. Would profile/catalogue, shared intake commands, case queries, and geospatial queries be sensible boundaries? Could this remove duplicate intake SQL instead of creating another version of it?
- `phase4_repository.py` is about 1,247 lines. Could work claims, approval persistence, supervisor tasks, and effect executors have clearer ownership? Could manual and AI actions reuse corrected business services?
- The department router is about 1,063 lines. Would domain routers for configuration, conversations/work, approvals, email, knowledge/incidents, and operations help while preserving URLs and authentication dependencies?
- The two graph/runtime files exceed 1,000 lines. Could state contracts, provider adapters, nodes, gates, and persistence be separated selectively while leaving graph flow readable? If conversation and work execution have different semantics, could you avoid forcing them into a misleading universal abstraction?
- `CitizenSupportCompanion.tsx` is about 1,776 lines. Could session/conversation state, voice lifecycle, guidance/draft integration, and display components be separated with explicit ownership and cleanup?
- `AdminAiEmployeesPage.tsx` is about 1,500 lines. Could its configuration/revision/grants/connectors/knowledge/mailbox/operations sections use focused components/hooks and the panels already present, without duplicate fetching/state?
- Would `NewGrievanceScreen.tsx` (about 1,089 lines), `AuthPages.tsx` (about 1,015), and `LocationMapPicker.tsx` (about 933) benefit from form/contract, auth-flow, and map-lifecycle boundaries? Could you preserve one request mapper/auth service/map instance owner?
- Could you assess large API/type files and repeated scope/audit/status code too? Would contract generation or domain-sized modules reduce the actual drift we found?
- Before each extraction, could you document the existing inputs/outputs and transaction boundary, move behavior without changing it, migrate all consumers, and run focused regression checks? Could you avoid circular imports, barrel-import surprises, pass-through wrappers, new global state, or leaving old and new implementations active together?
- Could you leave cohesive small modules and applied SQL migrations alone unless there is a concrete reason to change them? Could you remove dead code only after checking imports, routes, scripts, tests, and documented external consumers?

## Completion evidence

For each phase, could you return:

- What you confirmed, rejected, or found already fixed, with current paths/lines and the reason.
- What changed and why that was the smallest adequate solution; any file division with its actual benefit.
- The exact checks run and their outcomes, separating real DB/provider/browser evidence from mocks, skips, unavailable checks, and environmental failures.
- A short end-to-end demonstration of the useful behavior delivered by the phase.
- Remaining risks and unresolved integration requirements, without claiming “100% complete” from test counts alone.

At the end, could you rerun the agreed full checks, update the architecture/workflow/operations documentation, remove superseded code safely, and produce one final route → contract → command → effect → recovery map? I want a reliable system we can explain and operate, not a larger collection of disconnected feature modules.

Could you begin with Phase A and the highest-impact confirmed failures, then proceed through the accepted fixes in these valuable, testable slices?

---

## Baseline command reference for the IDE

These commands describe checks, not authorization to change production data. Run them from the verified repository root. The installed local backend interpreter is Python 3.14; the system Python used during review was different.

```powershell
git branch --show-current
git rev-parse HEAD
git status --short

& .\backend\.venv\Scripts\python.exe -m ruff check --no-cache backend/app backend/tests

pnpm --dir frontend lint
pnpm --dir frontend typecheck
pnpm --dir frontend test
pnpm --dir frontend build
```

If pnpm is unavailable but dependencies are installed, the review used these direct frontend equivalents from the `frontend` directory:

```powershell
node node_modules/eslint/bin/eslint.js .
node node_modules/typescript/bin/tsc -p tsconfig.app.json --noEmit --incremental false
node node_modules/vitest/vitest.mjs run --reporter=dot
```

The direct TypeScript command checks the app configuration; it is not a substitute for every configured project/build check. Build writes normal generated artifacts and should follow the relevant repairs.

Before running the full backend suite, could you inspect its live-test gates and loaded settings, separate unit/contract/integration tests, and point integration tests at a disposable verified database? The review found tests that attempt DB access despite an otherwise isolated run. A plain `pytest` against a workspace carrying live credentials is not an appropriate read-only database check.

Once that isolation is established, the backend test command from `backend` is:

```powershell
& .\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider
```

Could you record the exact environment and test selection so a different IDE or developer can reproduce the result without production credentials or hidden local schema changes?
