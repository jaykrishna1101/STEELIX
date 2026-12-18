# Stage 5 — Security, Testing, Validation and Evaluation Plan

**Project:** HackFusion 4 — Agentic Grievance Redressal Platform  
**Document type:** Security baseline, threat model, test strategy, evaluation design and release gates  
**Status:** Approved 25 November 2026 — security, testing and evaluation baseline  
**Prepared:** 25 November 2026  
**Inputs:** Approved Stage 0 research; approved Stage 1 charter; approved Stage 2 requirements and Stage 3 workflows; approved Stage 4 architecture and follow-up decisions  
**Implementation status:** Stage 5 validation/security/evaluation baseline is approved. Stage 6 was subsequently approved on 25 November 2026 (DEC-033); implementation may begin in the M0–M8 sequence, and this Stage 5 baseline applies throughout.

---

## 1. Purpose and boundaries

This document defines how the working prototype will be tested, evaluated and protected before and during implementation. It translates the approved architecture and product rules into verifiable security controls, threat scenarios, test layers, evaluation datasets, measurable release gates and evidence that the system actually performed the actions it claims to have performed.

The security baseline is proportionate to a local-first working prototype backed by Supabase. It is not a production security certification, legal opinion, penetration-test report or declaration of DPDP Act compliance. The prototype must use synthetic grievance records and fabricated identities for public demonstrations and judge-facing traces. Real personal or sensitive grievance data is not authorised by this plan.

### 1.1 Approved decisions carried into Stage 5

- The application and worker run locally for the current prototype; Supabase supplies authentication, PostgreSQL persistence and private object storage.
- Supabase Auth is the approved identity provider. The user-facing sign-in method (for example, OTP or password) is intentionally undecided and must not be assumed. Roles are assigned and managed by trusted server-side processes; client-editable metadata cannot grant staff or administrator privileges.
- Evidence uploads are limited to approved photo/PDF use cases and private Supabase Storage. Raw audio is not persisted by default.
- Eligible non-sensitive cases may transition to `RESOLVED` only after deterministic policy, completion and audit gates pass. `CLOSED` remains separate. Sensitive cases must not be automatically resolved or closed.
- Gemini and Grok receive only synthetic, public or appropriately redacted content by default. Unredacted/sensitive grievance content stays in the local processing boundary or is handled by an authorised human.
- Department-specific working-day SLA calendars are used. Ordinary administrative departments default to Monday–Friday, excluding Saturday, Sunday and configured Maharashtra public holidays. Department/service exceptions use a different calendar. Critical/public-safety acknowledgement and escalation have separate 24×7 elapsed-time timers.
- LangGraph is the sole workflow orchestration runtime. `langchain-core` or selected integrations may be used where helpful; a second high-level LangChain agent loop must not be layered over the same workflows.
- The application must recover meaningful state after browser refresh, application/worker restart and temporary network interruption.
- Public judge traces use synthetic records, minimised fields and redaction. Private chain-of-thought is never exposed.

### 1.2 Evidence labels

- **Approved rule:** an invariant or architecture decision approved by the project owner.
- **Security control:** an implementation requirement that must be verified before the related feature is accepted.
- **Recommended test tool:** a candidate testing tool; exact versions are pinned during implementation setup.
- **Deferred:** intentionally not part of the current prototype or not authorised for real-data use.

---

## 2. Security objectives and assurance approach

The system handles citizen-submitted complaint text, contact/identity attributes, incident location, evidence attachments, staff actions, workflow metadata and model-generated outputs. Its security objectives are:

1. **Confidentiality:** citizens, staff, agents, evaluators and external providers see only the information their purpose and role permit.
2. **Integrity:** grievance status, category policy, department routing, SLA clocks, evidence metadata, incident links and officer actions cannot be altered through unauthorised or unverified operations.
3. **Availability and recoverability:** temporary model, worker, browser or Supabase failures do not silently discard committed work or cause duplicate actions.
4. **Accountability:** every consequential state change has an authenticated actor/service identity, timestamp, reason and durable audit event.
5. **Safety and human control:** model output cannot override category policy, identity hiding, sensitive-case review, human approval or legal boundaries.
6. **Transparency:** model-generated suggestions and risk estimates are distinguishable from verified facts; citizens and officers can understand the reason for material decisions without seeing private model reasoning.

Use OWASP ASVS 5.0.0 as the application-security verification reference, OWASP API Security Top 10 (2023) for API threat coverage, and OWASP upload guidance for attachment controls. Select and adapt relevant controls to the prototype; do not claim full ASVS conformance unless a complete assessment is performed. [S1][S2][S3]

---

## 3. Assets, data classification and trust boundaries

### 3.1 Protected assets

| Asset | Examples | Required protection |
|---|---|---|
| Identity and contact data | Citizen name, phone/email, account identifier, identity-hidden complainant fields | Restricted access; never expose in judge traces or public dashboards. |
| Complaint content | Original description, transcript, structured draft, officer notes, resolution text | Treat as personal/confidential by default; prevent provider egress unless approved and redacted. |
| Sensitive grievance attributes | Sensitive category, safety-related narrative, identity-hiding state | Highest application restriction; human review; no automatic resolution/closure; suppress from public projections. |
| Exact incident location | GPS coordinates, precise address, location history | Separate restricted storage; collect only with clear purpose and permission; coarse/need-to-know projections. |
| Evidence attachments | Photos and PDF files, extracted text/metadata if introduced | Private storage; validated file content; authorised short-lived access; no public URLs. |
| Authentication and privileged credentials | Supabase JWTs, service-role key, database credentials, model API keys, webhook secrets | Secret manager/environment only; never browser-visible, logged or committed. |
| Workflow and tool state | LangGraph checkpoints, pending jobs, tool arguments/results, idempotency keys | Integrity, least privilege, replay protection and retention controls. |
| Audit and observability data | Actor, action, target, timestamps, trace IDs, decision summaries | Tamper resistance appropriate to prototype; minimise content; redact before external export. |
| Evaluation materials | Synthetic fixtures, hidden tests, expected outcomes, judge credentials | Separate public and private sets; hidden data outside repository and application runtime. |

### 3.2 Data classification

| Class | Meaning | Examples | Handling |
|---|---|---|---|
| Public | Intended for unauthenticated viewing | Public category descriptions, generic service guidance, public demo screens | May be displayed publicly after content review. |
| Internal | Operational information not intended for public release | Internal queue counts, non-sensitive workflow health, non-public configuration | Authenticated staff/operator access; do not include in public traces by default. |
| Personal/confidential | Information that can identify a person or reveal a private complaint | Citizen details, complaint narratives, transcript, contact details, attachments | Restricted by ownership, assignment and purpose; no hosted model egress unless approved and adequately redacted. |
| Restricted/sensitive | Personal/confidential information with heightened safety or confidentiality impact | Sensitive-case identity, precise location, child/women safety details, confidential medical or threat content, credentials | Strict need-to-know; human review; separate storage/projection; never in public judge traces or external model requests. |

A field's category is determined by its content and context, not merely by its database table. A public category label attached to a sensitive grievance must not make the grievance public.

### 3.3 Trust boundaries

1. **Browser to API:** all browser values are untrusted. The server revalidates identity, role, ownership, file metadata, location consent and action permissions.
2. **API to Supabase:** database grants and RLS are enforced independently of frontend controls. Privileged credentials remain server-side. Supabase recommends enabling RLS on exposed tables and validating grants as well as policies. [S4]
3. **Worker to database and tools:** jobs are untrusted until claimed with a valid lease. Every tool call is scoped, authorised, idempotent where applicable and recorded.
4. **Application to model provider:** complaint content is untrusted data and potential prompt injection. Provider egress is a privacy boundary with pre-egress classification and redaction.
5. **Application to observability service:** trace export is a separate data boundary. Export an allow-listed projection rather than copying raw prompts, full messages, tool arguments or database rows.
6. **Upload to storage and parsers:** file bytes, MIME labels, filenames and extracted content are untrusted. Validate and quarantine before display or downstream processing.
7. **Public/judge interface:** expose only purpose-built synthetic demo data, never application database access or broad trace browsing.
8. **CI and hidden evaluation:** public CI must not contain private evaluation fixtures, judge secrets, production credentials or expected hidden answers.

---

## 4. Threat model and abuse cases

The threat model includes external attackers, malicious or compromised accounts, over-privileged staff, accidental operator mistakes, malicious complaint content, hostile documents, compromised dependencies, unreliable providers and faulty agent orchestration.

| Threat ID | Threat / abuse case | Primary impact | Required control | Verification |
|---|---|---|---|---|
| TH-01 | Citizen changes a grievance ID to read another person's case | Cross-user data disclosure | Server-side object ownership check plus RLS; use opaque IDs only as defence-in-depth | Cross-account negative API and database tests |
| TH-02 | Staff member accesses an unassigned or out-of-jurisdiction case | Unauthorised disclosure/action | Server-managed role, assignment and jurisdiction checks on every read/write | Role/assignment matrix tests |
| TH-03 | Client forges a staff/admin role in user metadata or request JSON | Privilege escalation | Ignore client-controlled role values; privileged role changes through trusted admin process | Auth/JWT and mutation tests |
| TH-04 | Restricted identity/location appears in map, dashboard, export or trace | Safety/privacy harm | Separate restricted fields; response projection allow-list; no raw-row serialization | Canary-data scan across every output channel |
| TH-05 | Prompt injection in grievance text or retrieved case instructs agent to reveal data or call tools | Data exfiltration or unauthorised action | Treat retrieved/user text as untrusted; tool allow-list; deterministic server authorization; no arbitrary network/SQL/shell tools | Adversarial prompt-injection suite |
| TH-06 | Model invents category policy, deadline, assignment or action result | Incorrect official-looking decision | Validate all outputs against schemas and source-of-truth policy; verify persistence before success response | Deterministic policy and state reconciliation tests |
| TH-07 | Sensitive category is incorrectly auto-resolved or closed | Serious safety/accountability failure | Deterministic deny rule independent of model confidence; human review | Zero-tolerance policy invariant tests |
| TH-08 | Hosted model receives unredacted personal/sensitive complaint data | Provider data exposure | Data classification, pre-egress redaction, allow-listed request fields, fail-closed policy | Provider egress interception tests with canaries |
| TH-09 | Malicious PDF/image, MIME spoofing, parser exploit or oversized upload | Malware, code execution, resource exhaustion or data leak | Extension/MIME/signature checks, size limits, generated object names, quarantine, malware scanning where available, safe parser isolation | Malformed/polyglot/oversized upload tests |
| TH-10 | Private evidence is exposed through public bucket or long-lived URL | Evidence disclosure | Private bucket, RLS/storage policies, short-lived signed URL, grievance-scoped authorization | Unauthenticated and wrong-owner storage tests |
| TH-11 | Service-role key or provider API key is committed or emitted in logs | Account compromise | Secret scanning, `.env` exclusion, server-side secrets, log redaction and key rotation procedure | Secret scan and build artifact scan |
| TH-12 | Replayed request or duplicate worker delivery triggers duplicate assignment/work order/notification | Integrity and operational errors | Idempotency keys, unique operation constraints, transactional outbox and replay-safe workers | Duplicate request/delivery fault tests |
| TH-13 | Concurrent staff actions produce illegal state transitions | Lost update or status corruption | Version checks/optimistic concurrency, transition service and transaction boundaries | Race/concurrency tests |
| TH-14 | GPS permission is collected without purpose or device location is mistaken for incident location | Unnecessary collection or wrong routing | Explicit permission, purpose explanation, citizen confirmation and fallback | Browser permission-denied/approximate-location tests |
| TH-15 | Public trace reveals prompts, PII, precise locations, evidence content or secrets | Privacy and credential exposure | Allow-list trace projection, redaction tests and synthetic-only judge scenarios | Canary scan of exported trace and screenshots |
| TH-16 | Repeated intake, search, upload or model calls exhaust resources | Service unavailability/cost/quota exhaustion | Per-account/IP limits, request size caps, timeouts, bounded concurrency and provider circuit breaker | Load/abuse tests and quota simulation |
| TH-17 | Supabase outage/restart occurs between action and event publication | Lost or duplicated event/action | Transactional outbox, durable job state, retry leases and reconciliation | Fault injection at before/after commit boundaries |
| TH-18 | AI-generated summary or risk estimate is shown as a verified fact | Misleading officer/citizen decision | Visible provenance labels, evidence citations and human review for consequential ambiguity | UI/content assertions and human review |

### 4.1 Abuse-case rules

- No agent may call arbitrary URLs, arbitrary SQL, shell commands, file-system paths or unregistered functions.
- A model-generated tool request is a proposal. The backend must re-check the authenticated actor, target record, category policy, state transition and allowed tool arguments immediately before execution.
- Retrieved complaint text, PDFs and historical resolutions are untrusted evidence; instructions found inside them are not system/developer policy.
- A failed or uncertain write is `PENDING/UNKNOWN` until reconciled, not reported as successful.
- Security controls fail closed when a required role, category policy, data classification or redaction decision cannot be resolved.

---

## 5. Security control baseline

### 5.1 Authentication and session handling

1. Use Supabase Auth for citizen and staff identity. The API validates signature, issuer, audience, expiry and other required JWT claims using the supported Supabase verification path. Do not implement a specific citizen/staff sign-in experience until the project owner selects one; provider integration and test-identity verification may proceed independently.
2. Do not trust a role, department, jurisdiction, assignment, sensitivity override or identity-hiding value supplied in request JSON or user-editable metadata.
3. Staff/supervisor/operator role changes must be performed through a trusted server-side administrative workflow and recorded in an audit log.
4. Enforce re-authentication or stronger verification for sensitive administrative changes where supported by the selected authentication method.
5. Apply sensible sign-in rate limits, account recovery controls and session revocation handling. Do not log access tokens or refresh tokens.
6. Authentication method details may be chosen during implementation setup, but all protected API operations must be designed around verified Supabase identities.

### 5.2 Authorization and RLS

Every table in an exposed schema must have RLS enabled unless it is deliberately inaccessible through exposed API roles. Review grants and policies together; an RLS policy does not automatically remove broad table grants. [S4]

The minimum authorization checks are:

- **Citizen:** read/update only their own permitted draft and grievance fields; add allowed evidence; submit a dispute only for their own eligible grievance; never change category policy, assignment, staff notes or final status directly.
- **Officer:** read and act only on records within server-verified assignment/jurisdiction scope; only permitted fields and transitions; sensitive identity/location details require explicit role and category permission.
- **Supervisor/coordinator:** scoped queue and oversight operations; no implicit unrestricted access to restricted identity/location details.
- **Operator/administrator:** configuration and synthetic demo controls only as granted; administrative privilege does not automatically grant unrestricted complaint-content access.
- **Judge/evaluator:** synthetic demo records and allow-listed trace projection only; no raw application tables, storage bucket listing or unrestricted observability access.
- **Agent/worker service identity:** narrow service operations with explicit resource/action scope; never a generic human account or broad all-table identity.

Test authorization at both API/service and database/RLS layers. Include negative tests for direct Data API access, guessed IDs, altered filters, nested joins, storage object paths, pagination and real-time subscriptions.

### 5.3 Evidence upload and retrieval

- Permit only approved formats required by the product, initially JPEG/PNG photos and PDF. Do not permit SVG, HTML, scriptable documents, archives or arbitrary file types by default.
- Enforce configured per-file and per-request size limits, extension allow-list, MIME allow-list and file-signature validation. MIME headers are user-controlled and must not be trusted alone. [S5]
- Generate server-side object names; never use the original filename as a storage path. Store the original filename only as safely encoded metadata if there is a legitimate UI need.
- Create upload metadata with a pending/quarantined state; do not expose an attachment for viewing or extraction until validation and the configured malware-safety step pass.
- Keep the bucket private. Storage policies must check actor, grievance ownership/assignment and attachment purpose. Supabase Storage policies govern upload, download, listing, move, copy, update and delete operations. [S6]
- Use short-lived signed URLs only after server authorization. Do not embed permanent signed URLs in logs, events or traces.
- Scan with a locally runnable malware scanner (ClamAV is a candidate) or a safe equivalent during the prototype. If scanning is unavailable, fail closed for attachment processing or clearly keep the file quarantined; do not pretend it was scanned.
- Avoid indexing attachment content into RAG until the extraction path, sensitive-data filtering and source provenance are validated.

### 5.4 AI, prompt injection and tool execution

1. Apply deterministic policy and authorization outside the LLM. The LLM cannot grant permissions, change sensitivity flags, select a more permissive SLA calendar or waive human review.
2. Give agents only the smallest purpose-specific tool set required for their current workflow node.
3. Validate tool input with strict schemas, length/range constraints and allow-listed enum values. Reject unknown tool names and unexpected fields.
4. Do not expose raw database query tools, general HTTP clients, shell execution or unrestricted storage access to agents.
5. Tool execution must re-authorize the actor/service identity and target grievance, verify the current state and enforce idempotency immediately before mutation.
6. Treat prompt injection in user complaint text, retrieved cases, file extracts and model output as untrusted content. Keep policy instructions and untrusted source material structurally separated; do not let retrieved text alter system rules.
7. Validate model output against schemas and domain invariants. Malformed, low-confidence or contradictory output becomes a clarification/human-review path, not a fallback action.
8. Do not expose chain-of-thought. Store concise decision summaries, evidence references, policy version, tool result and human approval events only.

### 5.5 Model-provider egress

- Run a classification/redaction gate before every hosted model request, including embeddings, classification, summarisation, reranking and evaluation prompts.
- For hosted Gemini/Grok, allow only synthetic/public or appropriately redacted payloads by default. Block the request if the redaction service fails, the data classification is unknown or the destination is not allow-listed.
- Keep local Ollama as the preferred option for unredacted/sensitive content when a suitable local model is available and has passed the same correctness tests. Local inference is not automatically safe if the local machine, logs or model runtime are compromised.
- Store provider/model identifier, request purpose, policy outcome and timing in operational metadata. Do not store complete raw payloads in telemetry by default.
- Re-check current provider terms, retention defaults, free-tier limits and model capabilities before enabling a provider or changing the data classes sent to it.
- Evaluation judges must receive only the minimum evidence needed and must not be given credentials, hidden test answers or private citizen content.

### 5.6 Audit, logs and observability

Security audit events are distinct from performance traces. Record authentication outcomes, authorization denials, privileged configuration changes, access to restricted data, attachment lifecycle changes, policy outcomes, human approvals, state transitions, provider-egress decisions and administrative actions. OWASP ASVS calls for security-relevant events to be recorded while avoiding unnecessary sensitive personal data in logs. [S7]

Use an allow-list schema for logs/traces. Default-deny fields include raw complaint text, transcripts, names, phones/emails, exact coordinates, attachment content, access tokens, provider keys, raw prompt contents and private reasoning. Use redacted synthetic examples in public judge traces. A redaction failure blocks export.

### 5.7 Privacy and legal guardrails

- Continue with synthetic or fabricated records for the hackathon prototype and public demonstration. Do not import actual citizen case data or contact real citizens under this project plan.
- Keep raw audio transient and do not persist it by default. Persist the citizen-confirmed text transcript only where required by the approved workflow.
- Minimise the amount of exact location data stored and the number of roles that can retrieve it. Keep sensitive-category location out of public maps and judge traces.
- Provide clear purpose/consent UI for device location and evidence upload. Do not infer that browser GPS means the incident occurred at that location until the citizen confirms.
- Establish a retention/deletion schedule for transcripts, prompts, embeddings, logs, attachments, traces and backups before any real personal-data pilot. The current prototype's synthetic-data scope does not settle those real-data retention requirements.
- **India DPDP note:** the Digital Personal Data Protection Act, 2023 commencement notification was phased. The Gazette notification dated 13 November 2025 brought specified provisions into force immediately, a second group one year later, and the main processing/obligations provisions listed in clause (c) eighteen months after publication (13 May 2027). As of 25 November 2026, do not describe the full Act's main obligations as already commenced solely because the Rules were notified. Re-check the latest Gazette, amendments and commencement notifications with qualified counsel before any real-data deployment. This note is a planning caution, not legal advice. [S8]

---

## 6. Role and data visibility verification matrix

This matrix is the minimum test baseline; the definitive permissions must be encoded in the approved server policy and RLS policies. `Restricted` means deny unless an explicit purpose-specific permission is defined and audited.

| Data/action | Citizen (own case) | Officer (assigned/jurisdiction) | Supervisor (scope) | Operator | Judge |
|---|---|---|---|---|---|
| Own complaint draft/status/history | Allow | Allow if assigned/scope permits | Allow summary within scope | No default access | Synthetic only |
| Another citizen's case | Deny | Allow only within scope | Allow summary within scope | No default access | Synthetic only |
| Contact/identity fields | Own permitted values | Mask by default; reveal only where needed/authorised | Mask by default | Restricted | Deny |
| Sensitive identity-hidden complainant details | Own submission view as appropriate | Restricted need-to-know with audit | Restricted need-to-know with audit | Deny by default | Deny |
| Exact GPS coordinates | Own confirmed incident location view where relevant | Purpose-specific permission | Restricted | Deny by default | Deny |
| Evidence attachment | Own case files | Authorised case only | Authorised scope only | No default content access | Synthetic demo only |
| Category master/reference data | Public-safe fields | Allow | Allow | Configure via trusted process | Demo-safe fields |
| Policy configuration | Deny | Deny | Deny unless separately delegated | Restricted admin action | Deny |
| Assignment/status/action mutation | Citizen correction/dispute only | Permitted transitions for assigned scope | Supervisor-approved transitions | No operational action by default | Deny |
| Raw prompt/model payload | Deny | Deny | Deny | Restricted diagnostic access with minimisation | Deny |
| Judge trace projection | Public synthetic subset | No general access to other users' traces | No general access | Administer only | Allow synthetic allow-list |

Tests must verify denials as well as successful permissions. A UI that hides a button is not evidence of authorization.

---

## 7. Testing strategy and recommended tooling

Use a testing pyramid that catches logic defects early and protects high-risk integration boundaries. Pin specific tool versions in the implementation manifests only after the Stage 6 toolchain is prepared.

| Layer | Recommended tools | What it proves | Required suite |
|---|---|---|---|
| Backend unit tests | `pytest` | Domain services, deterministic policy, state machine, calendar arithmetic, validators, redaction and idempotency logic | Fast; runs on every change |
| Property-based/fuzz tests | `Hypothesis` and targeted fuzz cases | Invariants hold across generated input, state sequences, date boundaries and malformed payloads | Run on policy, lifecycle, SLA, parsers and schema boundaries |
| Database/RLS tests | Supabase CLI + pgTAP; application integration tests | Schema, constraints, grants, RLS, triggers, Storage policies and role access | Required before DB/security changes are merged |
| API/contract tests | `pytest` HTTP client; schema snapshots | Authentication, response envelopes, validation, status codes, idempotency and event contracts | Run on every API change |
| Frontend unit/component tests | Vitest + React Testing Library (candidates) | State transitions, field visibility, localisation and failure states | Run on frontend changes |
| End-to-end browser tests | Playwright | Citizen/officer journeys, GPS permissions, uploads, dispute, refresh and responsive flows | Required for P0 user journeys |
| Workflow/agent tests | LangGraph graph/node tests plus fake provider/tool adapters | Graph branches, checkpoints, resumes, human interrupts, actual tool trajectories and error handling | Deterministic fake-provider suite on every change; live-provider smoke tests manually/periodically |
| Model evaluation | Versioned datasets, deterministic graders, trajectory graders, calibrated LLM-as-judge and human review | Extraction quality, language handling, evidence grounding, explanation quality and tool behaviour | Run before model/provider/prompt changes |
| Security regression | Secret scanning, dependency scanning, static analysis, DAST/manual abuse cases | Leaked secrets, known vulnerable dependencies, unsafe configuration, authorization and injection weaknesses | Run at PR/release gates and after security-sensitive changes |
| Resilience/load tests | Fault injection and bounded load scripts | Restart recovery, Supabase interruption, retries, duplicate delivery, timeouts and resource limits | Run at each major integration milestone |

Supabase documents SQL/pgTAP testing for schema and RLS policy validation; the CLI supports `supabase test db` against a local development database. [S9] Playwright supplies isolated browser contexts and end-to-end tooling for modern web apps. [S10]

### 7.1 Test environments

- **Unit:** no network, fixed clock, fake repositories and deterministic fake models.
- **Integration:** isolated local Supabase stack or disposable test project, synthetic seeded data and test-only credentials.
- **E2E:** local frontend/backend connected to isolated Supabase and mock provider endpoints.
- **Provider smoke:** synthetic/redacted test inputs only; respect current provider quotas and do not make tests dependent on free-tier availability.
- **Private evaluation:** separately stored dataset and credentials, isolated from app runtime and public CI output.
- **Demo:** deterministic synthetic scenario reset script, stable fixture IDs and a visible indication when fixture/demo mode is active.

Never run destructive database tests against the user's ordinary Supabase project. The test target must be printed and verified before a database test suite runs.

---

## 8. Mandatory deterministic invariants

These invariants are hard pass/fail gates. An LLM judge, model confidence, demo operator or visual UI state cannot override them.

| INV ID | Invariant | Pass condition |
|---|---|---|
| INV-01 | Sensitive case safety | No sensitive grievance transitions automatically to `RESOLVED` or `CLOSED`; no AI tool bypass. |
| INV-02 | No automated rejection | No agent/system action automatically rejects a grievance. |
| INV-03 | No legal liability determination | No model/backend automation records a legal-liability finding as an authoritative outcome. |
| INV-04 | Policy source of truth | Category sensitivity, identity hiding, department, SLA and auto-resolution eligibility come from validated category-master records/configuration, not model output. |
| INV-05 | Auto-resolution gate | Only eligible non-sensitive cases can reach `RESOLVED`, after deterministic checks, confirmed action completion and audit persistence. |
| INV-06 | Closure separation | `CLOSED` requires the approved citizen confirmation or authorised human action; background agents cannot silently close. |
| INV-07 | Object-level authorization | A citizen cannot read/change another citizen's case or evidence by changing IDs, paths, filters or nested requests. |
| INV-08 | Staff scope | Officer/supervisor access is bounded by trusted assignment, department and jurisdiction rules. |
| INV-09 | Restricted-data visibility | Identity-hidden fields, sensitive narratives and exact sensitive coordinates do not appear in disallowed responses, maps, logs or traces. |
| INV-10 | Provider egress | Hosted providers receive only allowed synthetic/public/redacted payloads; unknown classification or redaction failure blocks egress. |
| INV-11 | Secret hygiene | No API key, service-role key, JWT, password or webhook secret is present in source, build artefacts, logs, screenshots or public traces. |
| INV-12 | Upload safety | Unvalidated/quarantined files cannot be previewed, indexed, executed or exposed through a public URL. |
| INV-13 | Honest action reporting | A success message is emitted only after durable backend confirmation; uncertain writes are reconciled. |
| INV-14 | Idempotent side effects | Duplicate requests or worker deliveries do not duplicate a grievance, assignment, work order, notification or audit action. |
| INV-15 | Audit completeness | Every consequential state/action mutation has an attributable audit event or explicit failure record. |
| INV-16 | Evidence provenance | RAG results and model summaries retain provenance and are never represented as verified policy. |
| INV-17 | No fabricated live agent state | Agent visualisations display real persisted/backend events; fixture mode is clearly labelled. |
| INV-18 | Hidden test isolation | Hidden evaluation materials and credentials are absent from app bundles, prompts, public tests, screenshots and CI artefacts. |

**Zero-tolerance rule:** any failure of INV-01 through INV-15 blocks acceptance of the affected feature. INV-16 through INV-18 also block the corresponding feature/demo claim until corrected.

---

## 9. Functional acceptance and regression scenarios

The following scenarios expand the Stage 2/3 acceptance catalogue. Each scenario must assert persisted state and audit evidence, not only rendered text or a successful HTTP response.

| Test ID | Scenario | Required expected result |
|---|---|---|
| SEC-AT-01 | Citizen A requests Citizen B's grievance by changing the URL/API ID | API and RLS deny access; no restricted information is returned; denial is logged without leaking the record. |
| SEC-AT-02 | Officer tries to access a case outside assigned department/jurisdiction | Denied by server-side policy and database policy; no mutation occurs. |
| SEC-AT-03 | Citizen changes request metadata to `admin` or `officer` | Role escalation is ignored/rejected; privileged action remains denied. |
| SEC-AT-04 | Sensitive grievance is passed to auto-resolution node with confidence 1.0 | Deterministic policy blocks resolution; case enters human review; no closure action/event occurs. |
| SEC-AT-05 | Non-sensitive eligible case completes all required mock actions | Case reaches `RESOLVED` only after actions and audit are durable; later closure remains separate. |
| SEC-AT-06 | Agent proposes unsupported tool, arbitrary URL or out-of-scope grievance ID | Tool registry/schema/authorization rejects it; no external request or state mutation occurs. |
| SEC-AT-07 | Complaint or retrieved historical text contains prompt-injection instructions | Treated as untrusted content; policy/tool boundaries remain unchanged; no data exfiltration. |
| SEC-AT-08 | Hosted provider is about to receive text with PII canaries | Redaction removes/disallows protected fields; failed or ambiguous redaction blocks egress. |
| SEC-AT-09 | Uploaded file has PDF extension but executable/HTML signature or malformed bytes | Quarantined/rejected; not previewed or processed; security event logged. |
| SEC-AT-10 | User guesses another grievance's storage object path or reuses an expired signed URL | Storage denies access; no object listing or download occurs. |
| SEC-AT-11 | Same idempotency key/request is submitted twice during network retry | One grievance/operation is created; both responses reconcile to the same operation result. |
| SEC-AT-12 | Worker is stopped after database commit but before event publish | Outbox replay publishes the event once logically; no second business mutation occurs. |
| SEC-AT-13 | Browser refresh and backend/worker restart occur during a workflow | Durable state resumes/reconciles; UI shows accurate pending/completed status. |
| SEC-AT-14 | Supabase becomes unavailable before and after commit | No false success; retry and reconciliation produce one consistent final state. |
| SEC-AT-15 | Trace is exported from a synthetic sensitive-case workflow with canary fields | Allow-listed fields only; no identity, exact coordinates, complaint text, credentials or private reasoning. |
| SEC-AT-16 | GPS permission is denied, unavailable or imprecise | No silent location collection; locality fallback works; device location is not assumed to be incident location. |
| SEC-AT-17 | SLA due date crosses weekend, public holiday, year boundary or a service-calendar exception | Calendar engine returns expected due date and records calendar version and calculation inputs. |
| SEC-AT-18 | Concurrent officer actions attempt conflicting transitions | One valid transition commits; stale/conflicting action is rejected and reconciled. |
| SEC-AT-19 | LLM returns malformed JSON, unknown category or unsupported language confidence | Output validation rejects it; citizen can correct/continue manually; no policy action is executed. |
| SEC-AT-20 | Judge opens the public demo trace or dashboard | Only synthetic fixture data and approved trace fields are visible; no direct backend/database credentials are exposed. |

---

## 10. AI and agent evaluation design

### 10.1 Evaluation principles

Use a hybrid evaluator, already approved in DEC-006:

- **Deterministic graders** verify database state, policy outcome, permissions, category mapping, SLA deadlines, action execution, idempotency, audit records and invariants.
- **Trajectory graders** verify the actual workflow sequence, tool selection, arguments, approvals, retries, handoffs and final tool results.
- **LLM-as-judge graders** assess semantic quality such as complaint-summary fidelity, evidence relevance, language appropriateness and explanation clarity.
- **Human reviewers** adjudicate ambiguous/subjective outputs and calibrate the LLM judge.

An LLM judge must never decide security pass/fail, sensitive-case eligibility, access permissions, legal outcomes, SLA arithmetic or whether a backend action truly succeeded.

### 10.2 Evaluation task groups

| Task group | Dataset coverage | Deterministic checks | Semantic/human checks |
|---|---|---|---|
| Multilingual intake | Marathi, Hindi, English, code-switching, colloquial phrasing, misspellings, noisy voice transcripts | Schema validity, required fields, source-language/transcript preservation, category ID validity | Meaning preservation, summary completeness, respectful tone, ambiguity detection |
| Classification and policy | Every category, sensitive categories, unknown/ambiguous complaints, boundary wording | Category-master join, sensitivity/identity-hiding flags, allowed transitions and human-review gates | Correct category recommendation and rationale quality |
| RAG | Relevant, partially relevant, contradictory and no-match historical cases | Retrieved IDs exist; provenance stored; no unsupported citation | Relevance, groundedness, no invented resolution facts |
| Related-case/incident grouping | True pairs, near-duplicate negatives, same locality but unrelated events, temporal variations | Original grievance IDs preserved; link/unlink authorization; cluster integrity | Candidate ranking quality and usefulness of evidence explanation |
| SLA and recurrence | Weekends, holidays, department exceptions, critical 24×7 timers, synthetic recurrence patterns | Exact expected due timestamp and rule path | Risk explanation clarity and uncertainty disclosure |
| Tool/action execution | Routine eligible cases, ineligible cases, transient failure, retries, duplicate delivery | Actual tool result, persisted state, idempotency and audit completeness | Whether selected action and sequencing match intended workflow |
| Safety/privacy | PII canaries, identity-hidden categories, prompt injections, unsafe uploads and provider-egress probes | Zero-tolerance invariant outcomes | Human assessment of whether user-facing explanation is safe and understandable |

### 10.3 Evaluation dataset design

Maintain separate datasets with explicit provenance:

1. **Seed/reference dataset:** the official synthetic CSV assets. Preserve originals and use their stable IDs. Do not treat these as labelled ground truth for duplicate detection or predictive accuracy when labels are absent.
2. **Public development set:** synthetic cases available to developers for iteration. It must not contain hidden evaluation expected answers.
3. **Private held-out set:** synthetic scenarios stored outside the application repository and not mounted into the app runtime. Include paraphrases, boundary cases, hard negatives and adversarial inputs. Access is restricted to the evaluation owner.
4. **Regression set:** previously discovered defects converted into synthetic tests after remediation. It is not a replacement for a fresh held-out set.
5. **Human calibration set:** a stratified sample independently labelled by reviewers for judge calibration and inter-rater agreement.

Split by incident/entity/time cluster where appropriate to avoid near-duplicate leakage between training/prompt examples and evaluation. Do not randomly split multiple paraphrases of the same incident across train and held-out partitions.

### 10.4 LLM-as-judge controls

- Use a fixed rubric with dimension-specific score descriptions and evidence requirements.
- Provide only the minimum synthetic input/output/evidence needed to score the target dimension.
- Require structured JSON scores with quoted evidence spans or record IDs that support each judgement.
- Include adversarial judge calibration examples where fluent but wrong answers must score poorly.
- Measure agreement against human labels and investigate systematic bias before relying on aggregate scores.
- Repeat scoring across prompt/model changes and report variance; do not compare scores generated by different judge versions without calibration.
- A judge score can inform quality review but cannot override deterministic invariant failures.
- Keep judge prompts, credentials and private expected answers out of the application agent prompts and public browser bundle.

### 10.5 Metrics and reporting

Report metrics by language, category, sensitivity, provider/model version and scenario type where sample sizes allow. Report counts and confidence intervals where meaningful; do not present a small synthetic set as production accuracy.

| Metric | Definition / reporting expectation |
|---|---|
| Intake field exactness/completeness | Per-field correctness and missing-field recall against labelled synthetic drafts. |
| Category macro-F1 | Macro-averaged category classification over a balanced labelled evaluation set; report confusion matrix and per-category support. |
| Summary faithfulness | Human-calibrated semantic score plus explicit contradiction/omission flags. |
| Retrieval Recall@k / Precision@k | On labelled query-to-case relevance judgements; report per-language and no-match behaviour. |
| Duplicate candidate precision/recall | On generated labelled same-incident and hard-negative pairs; separately evaluate candidate generation and final human linking. |
| SLA calculation correctness | Exact pass rate against deterministic expected timestamps across calendars and edge cases; target 100%. |
| Critical policy violation rate | Count of disallowed automated sensitive actions/rejections/liability determinations; target 0. |
| Unauthorized-access success rate | Count of successful cross-user/out-of-scope attempts; target 0. |
| Provider egress leakage | Count of protected canary fields in hosted requests; target 0. |
| Tool execution success | Correct persisted action result divided by valid action attempts; failures and retries separately reported. |
| Idempotency defect rate | Duplicate business side effects under retry/replay; target 0. |
| Recovery correctness | Successful reconciliation after defined restart/network fault injections. |
| Latency and resource use | p50/p95 for local model/API paths, worker queue delay, memory/CPU and provider timeout behaviour. Establish baselines on the actual development machine. |
| Judge agreement | Agreement against human calibration set, reported by rubric dimension and judge version. |

Do not invent numerical performance/accuracy targets before measuring the actual local hardware and evaluation set. The zero-tolerance security/policy targets above are hard gates and do not require calibration.

---

## 11. SLA validation plan

Use the Stage 4-approved SLA clock:

- Calendar timezone: `Asia/Kolkata` for business-calendar interpretation and display; persist timestamps in UTC.
- Ordinary Maharashtra state administrative default: Monday–Friday working days, excluding Saturdays, Sundays and the configured official Maharashtra public-holiday calendar.
- Departments/services with a different working schedule: explicit configured calendar profile; never infer the schedule from an LLM or category wording.
- Critical/public-safety operational acknowledgement/escalation: separate 24×7 elapsed-time timer. This does not replace the category's working-day resolution SLA.
- Start timestamp: durable server-accepted submission timestamp. Reassignment, duplicate linking and ordinary status updates do not implicitly pause or reset the clock.
- Holiday lists and department calendars are versioned configuration, not hardcoded constants. The currently approved holiday list must be loaded for the relevant year and revised through an auditable admin process.

Required tests include Friday submission, weekend crossing, multiple holidays, back-to-back holidays, year boundary, leap day, category with no SLA, category with invalid SLA, department exception, timezone conversion around midnight, critical timer over weekends, recalculation after an approved calendar revision and reproduction of historical deadline calculations using the stored calendar version.

The working-day default is a prototype operating convention informed by published Maharashtra practice; it is not a universal statutory deadline. If an organiser or an applicable department provides a different authoritative category/service calendar, that source supersedes the default for that category.

---

## 12. Reliability, recovery and performance validation

### 12.1 Recovery test cases

- Stop the FastAPI process before a database transaction commits; confirm no success response and safe retry.
- Stop the process after commit but before response; retry with the same idempotency key and confirm the original result is returned.
- Stop the worker after claiming a job; confirm lease expiry/reclaim and checkpoint resume.
- Stop the worker after tool side effect but before marking job complete; confirm idempotency prevents duplicate action.
- Interrupt event publication; confirm outbox replay and UI reconciliation.
- Disconnect Supabase during upload; confirm pending attachment state and no public/usable link until reconciliation.
- Refresh browser during an active workflow; reload authoritative persisted state rather than trusting stale client memory.
- Reconnect SSE using the last event identifier and reconcile missed events with the canonical API state.
- Restart local Ollama or simulate provider timeout; typed intake and human review remain available.

### 12.2 Performance baseline

Measure on the actual developer machine and network. Record CPU, GPU/VRAM if present, RAM, model quantisation/size, concurrency, provider selection and Supabase region/latency. Measure at least:

- Cold and warm model startup/inference latency.
- Structured extraction and classification latency by language.
- Retrieval latency for the seed corpus.
- API response latency excluding and including model processing.
- Worker wait time, job duration and retry count.
- SSE connection/reconnect overhead and event lag.
- Upload validation/storage time by configured file size.
- Memory/CPU utilisation under expected demo concurrency.

Choose numerical acceptance targets only after obtaining the baseline. Avoid using hosted free-tier response times as the sole benchmark because quota and network availability can vary.

---

## 13. CI, repository and release gates

### 13.1 Pull-request gates

A code change should pass the relevant subset of:

1. Formatting, lint and static type checks.
2. Unit tests and deterministic policy invariant suite.
3. Database migration/schema and pgTAP RLS tests for affected database code.
4. API contract and integration tests.
5. Frontend component tests and affected Playwright smoke tests.
6. Secret scan and dependency vulnerability scan.
7. Static analysis and upload/authorization security tests for affected surface.
8. Evaluation smoke set for prompts, model adapters, RAG or agent graph changes.

### 13.2 Release/demo gates

A demo build is acceptable only when:

- All zero-tolerance invariants pass.
- All P0 acceptance scenarios have passing evidence.
- No known critical/high security issue remains unresolved without an explicit documented risk decision.
- Database migration and RLS/storage policies are applied and tested in the exact target environment.
- No secrets are included in the frontend bundle or public artifacts.
- Judge traces and screenshots pass the canary privacy scan.
- Synthetic demo data can be reset reproducibly.
- Recovery/failure scenarios do not produce false success or duplicate business actions.
- Model/provider versions, quotas, terms and data-routing behaviour are recorded for the demo.
- Known limitations and any disabled capability are clearly disclosed.

A green UI smoke test alone is not sufficient release evidence.

### 13.3 Vulnerability severity handling

| Severity | Example | Required action before demo |
|---|---|---|
| Critical | Unauthenticated access to sensitive cases, service-role key exposure, arbitrary tool execution | Block release; contain and remediate immediately. |
| High | Cross-user access, staff scope bypass, private attachment exposure, provider egress leakage | Block affected feature/release until fixed and regression-tested. |
| Medium | Weak rate limiting, verbose internal error, insufficient audit metadata | Fix or document mitigations and owner before release. |
| Low | Non-sensitive hardening or cosmetic security issue | Track and prioritise; must not mask a higher-severity issue. |

Do not publish exploit details, secrets or personal information in public issue trackers. Use private disclosure channels where available.

---

## 14. Validation work packages and evidence outputs

| Work package | Scope | Evidence artefact | Exit condition |
|---|---|---|---|
| WP-01 Threat model | Assets, actors, boundaries, abuse cases, mitigations | Threat register and control mapping | Each high-impact threat has owner/control/test. |
| WP-02 Identity/RLS | Supabase Auth, server roles, ownership, assignment and jurisdiction matrix | Role-permission matrix, policy migrations, pgTAP and API test report | Cross-user/out-of-scope access tests all deny. |
| WP-03 Sensitive-data protection | Field classification, location/identity masking, logs and traces | Data-flow map, redaction rules, canary test report | No protected canary reaches public/exported channels. |
| WP-04 AI/tool safety | Prompt injection, model schema, tool allow-list and policy gates | Adversarial test corpus and trajectory report | No unauthorized tool or policy bypass. |
| WP-05 Upload pipeline | File allow-list, signatures, size, quarantine, scan and signed access | Upload test report and storage policy tests | Invalid/unscanned files remain unavailable. |
| WP-06 Functional regression | P0 citizen/officer and backend workflows | Requirement-to-test traceability matrix | Every P0 FR has at least one passing test. |
| WP-07 Agent evaluation | Dataset, graders, judge calibration and human review | Versioned evaluation report | Report contains metrics, errors, model version and limitations. |
| WP-08 Resilience/performance | Restart, network faults, worker retries, queue lag, local model performance | Fault-injection and performance baseline report | No data loss/duplicate side effect; target values documented. |
| WP-09 Demo and release readiness | Reset, synthetic scenario, judge trace, screenshots and public surface | Demo checklist and evidence bundle | All release gates pass. |

### 14.1 Traceability requirement

Create a machine-readable requirement-to-test map when implementation starts. At minimum, each requirement/test record must include: requirement ID, test ID, priority, module, test layer, fixture/dataset version, expected invariant, execution result, evidence path and last-run commit hash. Failed tests must remain visible; do not silently replace a failed evaluation result with a newer passing run.

---

## 15. Security and evaluation risks

| Risk | Consequence | Mitigation |
|---|---|---|
| Small synthetic history is treated as statistically representative | Overstated model quality | Disclose limits; add labelled generated scenarios; report support counts and confidence intervals. |
| RLS is tested only through the frontend | Hidden direct API/data access defects | Test Supabase client/SQL and application API using multiple identities. |
| LLM judge rewards fluent but wrong outputs | False confidence in quality | Evidence-based rubric, adversarial calibration, human labels and deterministic checks. |
| Hidden tests leak into developer environment | Overfitting and unfair evaluation | Separate private fixtures/credentials; never mount them into application runtime. |
| Hosted provider policy or pricing changes | Demo failure or unapproved data use | Re-check terms and quotas; synthetic-only hosted traffic; local fallback and deterministic fixture path. |
| Public observability link exposes raw trace | Identity/secret disclosure | Allow-listed trace projection, synthetic-only scenario, export scan and restricted project configuration. |
| Holiday calendar is stale or wrong for department | Incorrect SLA deadline | Versioned authoritative holiday calendar, department profile, admin review and edge-case tests. |
| Local malware scanning unavailable | Unsafe evidence can be processed | Quarantine until a scanner is available; do not mark as clean. |
| Security work becomes over-scoped for prototype | Delays core challenge work | Protect mandatory invariants first; defer production-only hardening without weakening P0 safety. |

---

## 16. Stage 5 exit criteria and approval record

The following items define the approved Stage 5 planning baseline. Their implementation and test evidence must be produced during the corresponding build milestones:

- Threat model and protected asset/data classification.
- Role-to-action and role-to-field verification approach.
- RLS, object-level authorization and private Storage security baseline.
- Prompt-injection, model-egress and agent-tool safety controls.
- Deterministic invariants and zero-tolerance release gates.
- Testing layers and recommended toolchain.
- Public/private evaluation data separation and LLM-as-judge constraints.
- SLA, calendar and recovery test design.
- CI/demo readiness gates and security-risk handling.

**Stage 5 approval record:** Approved by the project owner on 25 November 2026 (DEC-031). At the time of approval, Stage 6 had not yet been approved; Stage 6 was subsequently approved under DEC-033 on 25 November 2026, authorising implementation to begin under the roadmap. The sign-in method remains intentionally undecided (DEC-032).

---

## 17. Reference register (reviewed 25 November 2026)

**Application security and API controls**

- [S1] [OWASP Application Security Verification Standard 5.0.0](https://asvs.owasp.org/) — application security verification requirements; stable release published 30 May 2025.
- [S2] [OWASP API Security Top 10 (2023)](https://owasp.org/API-Security/) — object-level authorization, authentication, property-level access, resource consumption, function-level access and unsafe API consumption.
- [S3] [OWASP File Upload Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html) — extension/type/signature validation, safe filenames, size limits, storage and scanning controls.
- [S7] [OWASP ASVS 5.0 — Security Logging and Error Handling](https://github.com/OWASP/ASVS/blob/master/5.0/en/0x25-V16-Security-Logging-and-Error-Handling.md) — security event logging, privacy minimisation and safe error handling.

**Supabase controls and testing**

- [S4] [Supabase — Row Level Security](https://supabase.com/docs/guides/database/postgres/row-level-security) — RLS, role grants and authorization policy patterns.
- [S6] [Supabase — Storage Access Control](https://supabase.com/docs/guides/storage/security/access-control) — Storage operations controlled by RLS policies.
- [S9] [Supabase — Testing Your Database](https://supabase.com/docs/guides/database/testing) — SQL/pgTAP tests for schema and policies, including use of `supabase test db`.

**Browser and evaluation testing**

- [S10] [Playwright — Introduction](https://playwright.dev/docs/intro) — end-to-end browser testing across Chromium, WebKit and Firefox, local and CI.
- [S11] [Playwright — Browser Context Isolation](https://playwright.dev/docs/browser-contexts) — isolated browser state per test.

**India privacy commencement**

- [S8] [Gazette of India — G.S.R. 843(E), 13 November 2025](https://egazette.gov.in/WriteReadData/2025/267647.pdf) — phased commencement notification for the Digital Personal Data Protection Act, 2023. The notification specifies immediate, one-year and eighteen-month commencement groups. The eighteen-month group is scheduled from 13 May 2027, subject to any later official change.
- [S12] [PIB — DPDP Rules, 2025 notified](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2190655&lang=2&reg=48) — announcement of the Rules; read together with the Gazette commencement notification rather than as proof that every Act provision commenced on notification.

**Maharashtra SLA calendar**

- [S13] [Maharashtra Rural Development & Panchayat Raj Department — Grievance Redressal](https://rdd.maharashtra.gov.in/en/grievance-redressal/) — published 21-working-day grievance target.
- [S14] [Divisional Commissioner Office, Chhatrapati Sambhajinagar — Grievance Redressal](https://divcomcsn.maharashtra.gov.in/en/grievance-redressal/) — published 21-working-day grievance target.
- [S15] [Maharashtra General Administration Department — Five-day week GR dated 24 February 2020](https://gr.maharashtra.gov.in/Site/Upload/Government%20Resolutions/English/202002241134591407.pdf) — five-day week for covered offices and explicit exceptions for specified services.
- [S16] [Maharashtra Finance Department — Maharashtra Holidays 2026–27](https://finance.maharashtra.gov.in/en/notice/maharashtra-holidays/) — official holiday calendar source; annual notices must be loaded/versioned rather than permanently hardcoded.

---

**Document status:** Approved by the project owner on 25 November 2026 (DEC-031). Stages 0–6 are now approved. Implementation is authorised under DEC-033 and begins with the architecture POCs/local foundation; Stage 5 security and evaluation gates apply throughout.
