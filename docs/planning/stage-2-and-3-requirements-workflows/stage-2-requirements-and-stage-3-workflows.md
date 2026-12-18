# Stage 2 + Stage 3 — Requirements and Workflow Specification

**Project:** HackFusion 4 — Agentic Grievance Redressal Platform  
**Document type:** Combined functional requirements, non-functional requirements and workflow design baseline  
**Status:** Approved 25 November 2026 — Stage 2 requirements and Stage 3 workflows approved as the baseline; listed policy/implementation decisions remain open  
**Prepared:** 25 November 2026  
**Inputs:** Approved Stage 0 Parts 1–3; Stage 1 charter; project-owner approval of P0/P1/P2 prioritisation on 25 November 2026  
**Implementation status:** This document is the approved requirements/workflow baseline (DEC-019). Feature implementation is authorised only under the approved Stage 6 roadmap (DEC-033) and must follow its M0–M8 dependencies and Stage 5 security/evaluation gates.

---

## 1. Purpose and how to review this document

This document combines Stage 2 and Stage 3 to reduce repeated review cycles while preserving the two stages' distinct outcomes:

- **Stage 2 outcome:** a testable requirements baseline. Each requirement has an identifier, priority, expected behaviour and acceptance evidence.
- **Stage 3 outcome:** a set of explicit workflows, decision points, human handoffs, state transitions and failure paths that satisfy those requirements.

The requirements and workflow sections must be approved separately. A comment about a workflow does not automatically approve the corresponding requirement, and approval of requirements does not approve technical architecture.

The priority labels mean:

- **P0 — Challenge-critical:** needed to meet the current challenge and deliver the core working prototype. A P0 item cannot be silently dropped to save time.
- **P1 — Prototype quality and demonstration value:** important quality, usability, visibility or resilience enhancements after the P0 path is reliable.
- **P2 — Conditional enhancement:** implement only when P0/P1 are stable and evidence, time and capacity justify it.

The project owner has approved the full Stage 1 charter, including the P0/P1/P2 grouping, on 25 November 2026. The Stage 2 and Stage 3 baselines are also approved; this revision closes decisions that were subsequently answered in Stage 4 review.

### Evidence labels

- **Confirmed input:** explicitly present in the current challenge brief, approved research or project-owner decision.
- **Proposed requirement:** a concrete behaviour proposed for this prototype and awaiting review.
- **Open policy decision:** behaviour that cannot safely be finalised until an organiser clarification or project-owner choice is recorded.
- **Acceptance target TBD:** a measurable threshold that must be selected after a baseline test; no arbitrary performance or model-quality number is invented here.

## 2. Product boundary and assumptions carried forward

1. The product is a working prototype, not a static chatbot or slideware demonstration.
2. The application and agent services run locally for now. Supabase is intended for database and storage, so the prototype depends on network access to those services.
3. Ollama-hosted local models, Gemini Flash free tier and Grok are candidate model options. No model or provider is selected as the default. Exact model versions, quotas, terms, data handling, latency and reliability must be benchmarked in Stage 4.
4. The supplied category master is the policy source of truth for category, responsible department, SLA, sensitivity, identity hiding, priority and automatic-action eligibility. AI output cannot override it.
5. The provided CSV assets are synthetic. The historical grievance file lacks coordinates, duplicate-group labels and detailed lifecycle events. Spatial and temporal duplicate evaluation therefore needs generated test records with known truth labels.
6. Citizens are not asked to find or type coordinates. The client may request permission to use device GPS/live location when location is relevant. The citizen must confirm that the detected device location is the incident location. A locality/address/landmark fallback is required.
7. Raw audio is not retained by default. Voice may be processed transiently; the citizen-corrected transcript may be persisted after confirmation. The exact speech test distribution and broader retention schedule remain deferred.
8. A judge-facing observability trace is required, but public/demo traces must use synthetic records and allow-listed, minimised fields. Basic redaction is a current requirement; broader automated/manual redaction can be expanded later.
9. The prototype must preserve meaningful workflow state across browser refresh, application restart and network interruption. The application must not falsely report an action as successful when Supabase did not confirm persistence.
10. No live government endpoints, placeholder contacts or sample webhook identifiers may be contacted. All integrations are internal or simulated adapters.
11. Sensitive grievances must never be automatically closed. The system must not automatically reject grievances or determine legal liability. Human review is mandatory where policy or uncertainty requires it.
12. Supabase Auth is the selected identity provider, but the user-facing sign-in method remains intentionally undecided. The exact role-to-action and role-to-field matrix is server-enforced and must be validated under the approved Stage 5 plan. Eligible non-sensitive cases may reach `RESOLVED` automatically only after deterministic policy and execution checks; `CLOSED` remains separate. The department-specific working-day SLA calendar is approved by DEC-027. Model confidence, duplicate similarity and risk thresholds remain evidence-driven and configurable.

## 3. Provisional actors and access boundaries

Supabase Auth is selected for identity. The API validates Supabase-issued access tokens, while trusted role and jurisdiction/assignment scope are managed by the server and protected database records. The detailed role-to-action and role-to-field matrix is defined in the Stage 4 architecture and verified through Stage 5 security tests.

| Actor | Primary responsibilities | Provisional access boundary |
|---|---|---|
| Citizen / complainant | Create and confirm a grievance, provide corrections, track its progress, submit feedback and dispute a resolution. | May see only their own grievance and updates; Supabase Auth is selected as the identity provider, while the user-facing sign-in method remains undecided. |
| Department officer | Review assigned/authorised cases, inspect evidence, make decisions, update status and execute permitted actions. | May access cases within an approved assignment/jurisdiction scope; sensitive fields are restricted by category policy and role. |
| Supervisor / coordinator | Monitor queues, SLA risk and incident groups; oversee assignment and escalation. | May see operational information for their approved scope; sensitive identity details are not automatically exposed merely because the user is a supervisor. |
| Prototype operator / administrator | Configure reference data, local services, integrations and synthetic scenarios. | Configuration privileges do not imply unrestricted access to complainant content. Administrative access must be auditable. |
| Judge / evaluator | Verify the demo and inspect permitted execution evidence. | Receives synthetic scenario access and a deliberately minimised trace; not access to real citizen records. |
| Agent / service identity | Perform narrowly scoped machine operations through backend tools. | No human-style broad access. Each tool call is authorised server-side against a specific action and resource. |

**Security requirement:** Implement the approved Supabase Auth provider integration and enforce a role-to-action, role-to-field and resource-ownership matrix on the server and through RLS. The sign-in method is intentionally undecided; do not choose OTP/password/social login by assumption. Never trust client-provided role claims or treat a hidden frontend button as an authorisation control.

## 4. Functional requirements register

### 4.1 Citizen intake and confirmation

| ID | Priority | Requirement | Acceptance evidence |
|---|---|---|---|
| FR-001 | P0 | The system shall accept typed complaint descriptions in Marathi, Hindi and English. | For each supported language, a citizen can create a draft; the original text is retained without silently changing its meaning. |
| FR-002 | P0 | The system shall optionally accept voice input and convert it to editable text before submission. | A voice test produces a transcript that can be corrected; typed input remains available when ASR is unavailable. Raw audio is not persisted by default. |
| FR-003 | P0 | The system shall extract a structured grievance draft from the citizen's description. | Draft shows proposed category/subcategory, summary, incident description, location details if relevant, urgency/priority suggestion and missing fields; invalid model output is rejected or clarified. |
| FR-004 | P0 | The citizen shall be able to inspect and edit the structured draft before final submission. | No grievance is submitted until the citizen explicitly confirms the displayed draft. |
| FR-005 | P0 | The system shall ask for GPS/live-location permission only when location is relevant and shall explain why it is requested. | Permission is explicit; denial does not silently trigger collection or block unrelated submission. |
| FR-006 | P0 | The system shall ask the citizen to confirm that device location represents the incident location. | The captured location is not saved as the incident location until confirmed; correction/fallback is available. |
| FR-007 | P0 | The system shall support a locality, address or landmark fallback when GPS is denied, unavailable or inappropriate. | Citizen can submit a usable location description without manually entering coordinates. |
| FR-008 | P0 | The system shall assign a unique, independently trackable grievance identifier after successful persistence. | Identifier is unique; a retry after an uncertain network response does not create a second grievance. |
| FR-009 | P0 | The citizen shall be able to view the status and permitted history of their own grievance. | A citizen cannot retrieve another citizen's case by changing an ID or request parameter. |
| FR-010 | P0 | The system shall provide a citizen dispute/reopen action when the citizen disagrees with a recorded resolution. | Submitting a dispute creates an auditable event and returns the grievance to an active/reopened workflow according to the approved transition rule. |

### 4.2 Classification, policy and human oversight

| ID | Priority | Requirement | Acceptance evidence |
|---|---|---|---|
| FR-011 | P0 | The system shall load the supplied category master and validate its schema and references before using it for decisions. | Invalid or inconsistent reference data produces a visible startup/import failure; the application does not silently fall back to invented policy. |
| FR-012 | P0 | AI may suggest category/subcategory and extract fields, but deterministic backend policy logic shall validate category existence and apply category-master rules. | Prompt-injection and malformed-output tests cannot change sensitivity, identity-hiding, department, SLA or action-eligibility policy. |
| FR-013 | P0 | Sensitive-category handling shall be enforced server-side, including identity-hiding restrictions and human review. | Every sensitive test case enters the required human-review path; prohibited fields are absent from citizen/public/judge views and exported traces. |
| FR-014 | P0 | The system shall never automatically resolve or close a sensitive grievance. Sensitive cases always enter the required human-review path. | Deterministic tests attempt automated resolve/close through every API/tool path and verify rejection plus an audit event. |
| FR-015 | P0 | The system shall not automatically reject a grievance or determine legal liability. | Model prompts, malformed tool calls and adversarial requests cannot cause an automated rejection or legal-liability finding. |
| FR-016 | P0 | Low-confidence, contradictory, unsupported or incomplete classification shall trigger clarification or human review rather than silent guessing. | Boundary tests with missing/ambiguous facts enter a configured review/clarification path. Numerical confidence thresholds remain configurable and are not fixed by this draft. |
| FR-017 | P0 | For a non-sensitive category with `auto_resolution_allowed=true`, the system may transition to `RESOLVED` only after deterministic eligibility checks, required action completion/verification and audit persistence. | Tests prove the flag alone is insufficient; sensitive cases and cases with ambiguity, missing evidence, failed actions or human-review triggers cannot auto-resolve; no agent/background task can automatically set `CLOSED`. |
| FR-018 | P0 | Every consequential human decision shall be attributable to an authorised actor and recorded with time, action and relevant policy context. | Audit record identifies actor/service, resource, action, result and timestamp without copying private chain-of-thought. |

### 4.3 Historical evidence and RAG

| ID | Priority | Requirement | Acceptance evidence |
|---|---|---|---|
| FR-019 | P0 | The system shall ingest the supplied synthetic history while preserving original source files and grievance IDs. | Reproducible import produces validated records; original files remain unchanged and source provenance is queryable. |
| FR-020 | P0 | The system shall retrieve relevant historical grievances for officer context using configured retrieval methods. | For a labelled evaluation query, returned cases include source grievance IDs and ranked relevance; retrieval quality is measured on a held-out test set. |
| FR-021 | P0 | The officer interface shall distinguish retrieved historical evidence from current-case facts and official category policy. | UI labels evidence as historical/contextual; policy engine remains the authority for category and action constraints. |
| FR-022 | P0 | AI-generated summaries and recommendations that rely on retrieved cases shall cite the relevant grievance IDs and avoid claiming unsupported facts. | Unsupported claims are challenged by groundedness tests; each evidence item can be opened by an authorised officer. |

### 4.4 Related grievances and incident grouping

| ID | Priority | Requirement | Acceptance evidence |
|---|---|---|---|
| FR-023 | P0 | The system shall generate candidate related/duplicate reports using available semantic, temporal and location signals. | Synthetic test cases with known same-incident and hard-negative pairs produce candidates with score components/evidence; no claim of historical geo-verification is made. |
| FR-024 | P0 | The system shall use confirmed device location only when the citizen has granted permission and confirmed it as the incident location. | Tests cover permission denial, poor accuracy, corrected location and locality-only fallback. |
| FR-025 | P0 | Linking reports to an incident shall preserve every original grievance ID, citizen view, status history and notification relationship. | Grouping two reports does not delete/merge their identities or overwrite their individual status histories. |
| FR-026 | P0 | Candidate grouping shall require an authorised review/confirmation path and shall be reversible. | Officer can accept, reject or undo a proposed link; every decision is audited. The exact authority for confirming links is finalised with the role matrix. |
| FR-027 | P0 | The system shall distinguish a common recurring problem from a single shared incident when evidence is insufficient. | Hard-negative evaluation shows geographically nearby but unrelated reports are not automatically merged. |

### 4.5 SLA, recurrence and proactive monitoring

| ID | Priority | Requirement | Acceptance evidence |
|---|---|---|---|
| FR-028 | P0 | The system shall calculate an SLA deadline from the validated category SLA configuration and the approved department-specific working-day calendar in `Asia/Kolkata`. | Unit tests cover due dates, weekends, Maharashtra holidays, department exceptions, boundaries, timezone handling and missing category SLA. The department-specific default calendar is approved by DEC-027; Stage 5 verifies its calculation and exceptions. |
| FR-029 | P0 | The system shall distinguish an overdue case from a predicted risk of future breach. | UI/API expose separate fields and labels; overdue is derived from deadline comparison, not an ML prediction. |
| FR-030 | P0 | The system shall surface explainable baseline SLA-risk and recurrence indicators for officer attention. | Each risk indicator shows its basis and timestamp; baseline rules are validated against held-out synthetic scenarios before any predictive claim. |
| FR-031 | P1 | The supervisor workspace shall aggregate queue, overdue, approaching-deadline and recurrence information for the permitted operational scope. | Dashboard totals reconcile to source records under role/permission filters. |

### 4.6 Backend actions, workflow execution and notifications

| ID | Priority | Requirement | Acceptance evidence |
|---|---|---|---|
| FR-032 | P0 | The prototype shall execute supported actions against its own persisted records rather than only narrating intended actions. | Integration tests verify database changes for assignment, status transition, work-order creation and escalation records. |
| FR-033 | P0 | Side-effecting operations shall use validated, allow-listed tool contracts and deterministic server-side authorisation. | Unknown actions, arbitrary URLs, arbitrary SQL, unapproved fields and unauthorised actors are rejected. |
| FR-034 | P0 | Repeated or retried commands shall not duplicate the same logical side effect. | Idempotency and timeout-after-commit tests show at most one work order/notification/action per idempotency key. |
| FR-035 | P0 | The system shall record a durable audit/event result for every consequential action, including failure. | Each attempted operation has a correlation ID, actor, target, outcome and timestamp; failures are visible. |
| FR-036 | P0 | Simulated notifications and webhooks shall remain internal to the prototype and shall not contact supplied placeholder endpoints. | Network test confirms no request is sent to placeholder/example domains or unknown external destinations. |
| FR-037 | P1 | The system shall provide an execution timeline and workflow graph backed by actual event records. | UI event sequence reconciles with backend events and displays waiting, retry, failure and success states truthfully. |
| FR-038 | P1 | The Pixel Workspace shall visualise real agent/task state and shall not invent activity for visual effect. | Each rendered state is traceable to a current or recent persisted execution event; idle agents appear idle. |

### 4.7 Citizen/officer experience, accessibility and evaluation visibility

| ID | Priority | Requirement | Acceptance evidence |
|---|---|---|---|
| FR-039 | P0 | The system shall provide the citizen and officer workflows needed to complete the core grievance lifecycle. | End-to-end tests cover submission, confirmation, officer review, permitted action, status update and citizen tracking. |
| FR-040 | P0 | The interface shall support the selected Marathi, Hindi and English text paths and allow users to correct model-generated text. | Language switching and correction tests preserve the citizen's original meaning and final confirmed version. |
| FR-041 | P0 | The system shall show concise decision explanations, evidence references and policy outcomes without exposing private model chain-of-thought. | UI/trace review shows action rationale and source identifiers but no hidden reasoning dump or sensitive prompt payload. |
| FR-042 | P0 | The system shall provide a judge-facing observability trace using synthetic data and allow-listed, minimised fields. | Trace inspection and canary tests show no secrets, real personal data, exact sensitive locations or confidential complaint text. |
| FR-043 | P1 | The supervisor and agent-operations views shall make queue and workflow execution understandable during the demonstration. | A user can trace a case from intake through policy, retrieval, action and outcome using backend-linked events. |
| FR-044 | P2 | The project may add advanced predictive models, broader automated redaction, extended integrations or production deployment hardening when justified. | Each enhancement requires separate evidence, risk review and scope approval; it cannot displace an uncompleted P0 requirement. |
| FR-045 | P1 | Citizens and authorised officers shall be able to attach supporting photographs and PDF evidence to a grievance through private Supabase Storage. | Allowed file types and signatures are validated; unauthorised users cannot read/download another grievance’s files; no public object URL is generated. |
| FR-046 | P0 | The system shall authenticate citizens and staff through Supabase Auth and derive application roles and jurisdiction/assignment scope only from trusted server-managed records. | Valid sessions are required for protected routes; invalid/expired tokens are denied; users cannot self-assign privileged roles or access another citizen/jurisdiction’s records. |

## 5. Non-functional requirements register

Numeric thresholds marked **TBD** must be established through a local baseline and an explicit project-owner decision. They are not silently left for developers to guess.

| ID | Priority | Quality attribute | Requirement | Verification |
|---|---|---|---|---|
| NFR-001 | P0 | Correctness | All category, sensitivity, action-permission and state-transition rules shall be enforced on the server, independent of frontend state or model output. | Unit, integration and adversarial policy tests. |
| NFR-002 | P0 | Security | All protected reads/writes shall enforce server-side identity, role and resource checks; frontend hiding alone is insufficient. | Negative authorisation tests, IDOR tests and role/field matrix tests. |
| NFR-003 | P0 | Privacy | Collect and expose only data needed for the current workflow; location use requires explicit consent and purpose explanation. | Data-flow review, location-permission tests and field-visibility checks. |
| NFR-004 | P0 | Sensitive-data control | Public/judge traces use synthetic scenarios and allow-listed fields; basic redaction happens before external telemetry export. | Trace-canary tests for names, phones, emails, exact locations, secrets and sensitive text. |
| NFR-005 | P0 | Reliability | A successful UI response for a persisted action shall be returned only after the backend confirms commit or a clearly defined durable-acceptance state. | Fault injection during Supabase timeout, lost response and retry. |
| NFR-006 | P0 | Recovery | Meaningful grievance/workflow state shall survive browser refresh and application restart. Transient network interruption shall not create duplicate writes or false success. | Refresh/restart, timeout-after-commit, reconnect and idempotency tests. |
| NFR-007 | P0 | Data integrity | Each grievance retains an immutable identity and append-only or otherwise tamper-evident action/status history. | Referential-integrity, history-mutation and duplicate-link tests. |
| NFR-008 | P0 | Auditability | Consequential actions and agent tool executions shall be traceable by correlation ID, actor, policy result, tool/action, outcome and timestamp. | Audit-to-trace reconciliation tests. |
| NFR-009 | P0 | Accessibility | Core citizen workflows shall be keyboard-operable, readable at common zoom levels and usable with screen-reader semantics; provide clear error and permission states. | Accessibility audit and manual keyboard/screen-reader checks. Applicable detailed conformance target to be confirmed. |
| NFR-010 | P0 | Language usability | Marathi, Hindi and English text must display correctly, avoid truncation and allow correction of generated content. | Locale rendering, text expansion and real-device/browser checks. |
| NFR-011 | P1 | Performance | Intake, retrieval, dashboard and agent action latency targets shall be set after measuring the chosen local hardware and provider options. | Baseline/load tests; target values recorded before final performance acceptance. |
| NFR-012 | P1 | Maintainability | Model providers, embeddings, ASR and mock-action adapters shall be replaceable behind versioned interfaces. | Contract tests using at least two candidate model/provider configurations where available. |
| NFR-013 | P1 | Observability | Every displayed agent state shall derive from structured backend events; event delivery must support reconnect/replay or an equivalent reconciliation strategy. | Event replay and UI-to-event reconciliation tests. |
| NFR-014 | P1 | Resilience | Supabase and provider failures shall produce visible degraded/pending states, bounded retries and a safe manual/typed fallback; no unbounded retry loop. | Failure injection and recovery tests. |
| NFR-015 | P2 | Portability | A later deployment package may be created without changing core domain/policy logic. | Deployment smoke test when deployment becomes an approved scope item. |

## 6. Proposed grievance lifecycle and state-transition rules

The lifecycle below is a proposal for requirements review. The source dataset's status strings are historical data values and are not automatically treated as the new application's canonical state machine.

### 6.1 Proposed canonical statuses

| Status | Meaning | Typical next action |
|---|---|---|
| `DRAFT` | Citizen is preparing or correcting a complaint; not yet submitted. | Citizen confirms submission or abandons draft. |
| `SUBMITTED` | Citizen has confirmed and the grievance has been durably created. | Intake validation and triage begin. |
| `TRIAGE_PENDING` | Category/policy/routing checks are in progress or awaiting a review decision. | Assign, request clarification or route to human review. |
| `NEEDS_CLARIFICATION` | Required information is missing or ambiguous. | Citizen supplies clarification; workflow resumes. |
| `ASSIGNED` | An authorised department/officer assignment has been persisted. | Officer acknowledges or starts work. |
| `IN_PROGRESS` | Officer/dept processing is underway. | Update, escalate or submit a proposed resolution. |
| `RESOLUTION_PENDING_REVIEW` | A proposed resolution awaits the approval required by policy. | Authorised reviewer approves, returns or requests more work. |
| `RESOLVED` | Resolution has been recorded under the approved policy. | Citizen feedback/dispute or closure according to approved rule. |
| `REOPENED` | A citizen dispute or authorised review has reopened active processing. | Reassign/resume investigation. |
| `CLOSED` | The case has reached the approved terminal closure condition. | Reopen only through an authorised dispute/review path. |

Escalation, SLA risk, duplicate/incident links and sensitive-case review should be represented as explicit flags, relations or events rather than overloaded as terminal statuses. Do not create an automated `REJECTED` transition. Sensitive grievances must not be auto-resolved or auto-closed and must follow the human-review path. Only non-sensitive categories with `auto_resolution_allowed=true` may use the deterministic auto-resolution path described below.

### 6.2 Proposed transition matrix

| From | To | Trigger | Required gate |
|---|---|---|---|
| `DRAFT` | `SUBMITTED` | Citizen confirms final draft. | Required fields validate; durable write succeeds; unique ID assigned. |
| `SUBMITTED` | `TRIAGE_PENDING` | Backend accepts grievance. | Server validates category reference and basic schema. |
| `TRIAGE_PENDING` | `NEEDS_CLARIFICATION` | Required facts are missing/ambiguous. | Reason and requested fields recorded; citizen receives permitted request. |
| `TRIAGE_PENDING` | `ASSIGNED` | Routing/assignment is approved. | Department mapping valid; assignment action authorised and persisted. |
| `TRIAGE_PENDING` | `RESOLVED` | Permitted routine auto-resolution finishes before officer assignment. | Category is non-sensitive and `auto_resolution_allowed=true`; deterministic checks pass; any required backend action has completed and been durably verified; no clarification, uncertainty or mandatory human-review condition remains; full audit evidence is written. |
| `TRIAGE_PENDING` | `IN_PROGRESS` | Officer accepts and begins work. | Human officer action is authenticated and audited. |
| `NEEDS_CLARIFICATION` | `TRIAGE_PENDING` | Citizen submits clarification. | New information is appended; earlier content/history is preserved. |
| `ASSIGNED` | `IN_PROGRESS` | Assigned officer starts processing. | Actor is authorised for the assigned case. |
| `IN_PROGRESS` | `RESOLUTION_PENDING_REVIEW` | Officer submits proposed resolution requiring review. | Resolution evidence/text recorded; applicable approval rule evaluated. |
| `IN_PROGRESS` | `RESOLVED` | Permitted routine auto-resolution finishes during processing. | Same deterministic eligibility, execution, verification and audit gates as the `TRIAGE_PENDING` auto-resolution path; sensitive cases are excluded. |
| `RESOLUTION_PENDING_REVIEW` | `IN_PROGRESS` | Reviewer returns for more work. | Return reason recorded. |
| `RESOLUTION_PENDING_REVIEW` | `RESOLVED` | Required reviewer approves resolution. | Deterministic category policy and human-approval requirements pass; sensitive case is never auto-closed. |
| `RESOLVED` | `REOPENED` | Citizen disputes or authorised reviewer reopens. | Dispute/reopen event is persisted and linked to original grievance. |
| `RESOLVED` | `CLOSED` | Citizen explicitly confirms closure or an authorised officer/reviewer records the separately configured closure approval. | Closure is a distinct audited transition; no agent or background process may silently convert `RESOLVED` to `CLOSED`. |
| `CLOSED` | `REOPENED` | Valid appeal/dispute or authorised reopen. | Actor and reopen reason are authorised and audited. |

The `auto_resolution_allowed` flag is an eligibility gate, not a complete action authorisation. The deterministic policy service must also verify that the category is non-sensitive, the workflow is within the permitted routine-action set, required backend effects actually completed, no uncertainty or human-review trigger remains, and audit evidence is persisted. The agent cannot independently mark a case resolved. `CLOSED` is never an automatic AI transition and remains separate from `RESOLVED`.

## 7. End-to-end workflow catalogue

### WF-01 — Citizen text/voice intake and confirmation (P0)

1. Citizen selects a supported language and starts with typed text or optional voice input.
2. If voice is used, the service transcribes it transiently and returns editable text. If transcription fails, typed intake remains available.
3. The intake agent extracts a structured draft and identifies missing/uncertain fields. The schema validator rejects malformed or unsupported output.
4. If incident location is relevant, the interface explains the purpose and requests GPS/live-location permission. If granted, the citizen confirms that the device location is the incident location; otherwise the citizen can provide a locality/address/landmark fallback.
5. Deterministic policy logic validates category references and sensitivity flags. Uncertain cases are sent for clarification or human review.
6. The citizen reviews the completed draft and explicitly confirms submission.
7. The backend writes the grievance and initial event atomically or through a recoverable transaction/outbox pattern, assigns a stable ID and only then reports success.
8. The citizen receives the reference number and can view permitted status history.

**Failure paths:** ASR unavailable -> typed text; GPS denied -> fallback; model output invalid -> correction/retry/human review; Supabase unavailable -> retain a safe local draft or show an unsent/pending state, never report a submitted grievance without durable confirmation; uncertain commit -> reconcile by idempotency key before retry.

### WF-02 — Classification, policy validation and routing (P0)

1. Backend receives the confirmed grievance and loads the relevant category master record.
2. AI proposes category/subcategory, entities and a concise summary; every field is schema-validated.
3. Deterministic policy service checks category existence, responsible department, SLA, sensitivity, identity hiding and automatic-action eligibility.
4. If category confidence/required evidence is insufficient, create a clarification or review task using configurable thresholds.
5. If the category is sensitive, apply identity-hiding and human-review rules before any model context, dashboard, notification or trace is built.
6. For a routable case, create an assignment recommendation; assignment is persisted only through an authorised action.
7. Record policy outcome, selected category and concise explanation. Do not expose chain-of-thought.

### WF-03 — Sensitive grievance human review (P0)

1. Policy engine detects a sensitive category from the authoritative master, not merely from an LLM label.
2. Backend applies restricted visibility and prevents automated closure.
3. A human-review task is created and routed to an authorised reviewer.
4. The officer sees only the information allowed by the role/field policy and can request clarification or take an authorised action.
5. The system records the review decision and its actor. Public/judge traces use a synthetic scenario and do not expose confidential complaint details.

### WF-04 — Historical evidence retrieval (P0)

1. After initial validation, the retrieval service queries the indexed synthetic history.
2. It returns a bounded set of candidate cases with source grievance IDs and relevance information.
3. The officer sees the source IDs, historical status/context and why each result may be relevant.
4. The recommendation layer must distinguish historical evidence from verified facts about the current grievance.
5. The policy engine remains the authority for category and action eligibility, regardless of retrieved content.

### WF-05 — Related-case candidate generation and grouping (P0)

1. A new grievance is persisted with its own ID.
2. Related-case service generates candidates using semantic similarity, time window and available location signals. A missing coordinate is an unknown signal, not an invented value.
3. Candidate cards explain which signals contributed and identify uncertainty/hard-negative conditions.
4. An authorised officer reviews and accepts, rejects or later removes the incident link.
5. Accepting a link creates a separate incident/group relation; it does not merge or delete grievance records.
6. Each citizen continues to receive updates on their own grievance. Group-level reporting is derived without suppressing individual case status.

### WF-06 — Officer processing, action execution and audit (P0)

1. Officer opens an authorised case and reviews the complaint, policy context and historical evidence.
2. The officer chooses an allowed operation: assign/reassign, update status, add a work order, escalate or issue a simulated notification.
3. Backend validates actor, resource, state transition, category policy, required approval and input schema.
4. Side-effecting request receives an idempotency/correlation key and is executed against Supabase-backed prototype state.
5. The backend records success or failure and the resulting state. The UI reports success only after confirmed persistence.
6. If the result is uncertain after a timeout, backend reconciliation checks the original idempotency key before any retry.
7. Event stream publishes a minimised event for dashboards and execution visualisations.

### WF-07 — SLA monitoring and escalation signals (P0)

1. SLA service reads the category's configured `sla_days` and the recorded submission/start timestamp required by the selected clock convention.
2. It calculates the deadline deterministically using the category `sla_days`, the assigned department's configured calendar and `Asia/Kolkata`. The approved prototype default for ordinary administrative departments is working days (Monday–Friday, excluding Saturdays, Sundays and configured Maharashtra public holidays); departments/services exempt from the general five-day week require a separate calendar. Critical/public-safety acknowledgement and escalation use separate 24×7 elapsed-time clocks. Pause conditions must be explicitly configured; no implicit pause is allowed.
3. Monitor distinguishes not-due, approaching deadline, overdue and any estimated breach-risk label.
4. Risk signals include concise factors and are visibly marked as estimates when model-derived.
5. An authorised officer/supervisor can review, reassign or escalate. The monitor does not silently change the grievance to resolved or closed.

### WF-08 — Citizen dispute and reopening (P0)

1. Citizen opens their own resolved grievance and submits a dispute with a reason or supporting clarification.
2. Backend verifies ownership/authorisation and persists the dispute event.
3. The grievance transitions to `REOPENED` according to the proposed rule, preserving the earlier resolution and full history.
4. The case returns to an authorised officer queue; the prior resolution is not deleted.
5. Citizen receives confirmation only after the reopen action is durably persisted.

### WF-09 — Agent execution visualisation and judge trace (P1 visualisation; P0 observability evidence)

1. Backend emits structured lifecycle events for agent start/finish, tool request/result, policy decision, human handoff and state change.
2. Event payloads contain IDs and minimal safe metadata, not raw prompts or private reasoning.
3. The timeline and workflow graph render only events received from the backend event stream or replay API.
4. Pixel Workspace maps real task/agent statuses to visual states; it does not animate fictional actions.
5. The judge trace is created from synthetic scenario data with allow-listed fields and basic redaction before export.
6. The demo can correlate a displayed step to its execution event and resulting persisted state.

### WF-10 — Refresh, restart and network interruption recovery (P0)

1. Browser refresh reloads the last confirmed server state and any clearly marked local unsent draft.
2. Application process restart reloads persisted workflow state from Supabase and resumes eligible work from durable checkpoints/events.
3. During network interruption, the UI shows a degraded/offline indicator and distinguishes local draft, pending command and confirmed server state.
4. When connectivity returns, the client/backend reconciles by stable IDs and idempotency keys; it does not blindly replay non-idempotent actions.
5. If an operation cannot be reconciled, it remains visibly failed/pending for a human to inspect; no false success is displayed.

## 8. Event catalogue and visualisation contract

The following event names are proposed examples. Exact schema and versioning belong in Stage 4. Events must be emitted after the corresponding state change is committed, or be clearly identified as an attempt/pending event.

| Event name | Meaning | Safe minimum payload |
|---|---|---|
| `grievance.submitted` | New grievance durably created. | grievance ID, timestamp, language code, correlation ID. |
| `intake.transcription.completed` | Speech converted to text. | grievance/draft ID, language code, success flag; no raw audio or full transcript in public trace. |
| `triage.started` | Classification/policy workflow began. | grievance ID, run ID, timestamp. |
| `classification.suggested` | Model produced a candidate category. | category ID, validated confidence band, run ID; no raw private prompt. |
| `policy.evaluated` | Deterministic policy outcome recorded. | policy version, category ID, sensitivity flag, outcome code. |
| `evidence.retrieved` | Historical cases retrieved. | source grievance IDs, retrieval version, count; no unnecessary complaint text. |
| `duplicate.candidates_found` | Candidate related reports generated. | candidate IDs, signal summary, threshold/config version. |
| `incident.linked` / `incident.unlinked` | Human-approved relation changed. | group ID, grievance IDs, actor ID, reason code. |
| `assignment.changed` | Assignment persisted. | grievance ID, old/new department or assignee IDs, actor ID. |
| `work_order.created` | Mock work order persisted. | work-order ID, grievance ID, action actor, result. |
| `sla.risk_detected` | Monitor emitted a risk signal. | grievance ID, deadline, risk type, factors code, timestamp. |
| `grievance.status_changed` | Canonical status transition committed. | grievance ID, from/to status, actor type/ID, timestamp. |
| `citizen.dispute_submitted` | Dispute persisted. | grievance ID, dispute event ID, timestamp; no public sensitive narrative. |
| `human_review.requested` / `human_review.completed` | Human handoff lifecycle. | task ID, grievance ID, review type, actor/result code. |
| `agent.run_started` / `agent.run_completed` | Agent execution lifecycle. | run ID, workflow ID, status, duration, correlation ID. |
| `tool.execution_succeeded` / `tool.execution_failed` | Tool action outcome. | run ID, tool name, target ID, result code, idempotency key hash. |

**Event invariants:** events are versioned; event delivery is not itself the source of truth for grievance status; event consumers can replay/reconcile; duplicate delivery is tolerated; trace export receives only a safe projection.

## 9. Proposed acceptance scenarios

| Scenario | Setup | Expected behaviour | Required evidence |
|---|---|---|---|
| AT-01 Routine complaint | Non-sensitive synthetic case with complete details and routable category. | Draft, citizen confirmation, policy validation, retrieval, assignment and permitted action execute. | Persisted grievance, policy outcome, action/audit events and citizen-visible status. |
| AT-02 Sensitive complaint | Synthetic case mapped to a sensitive category. | Identity-hiding and human review apply; automated close attempts fail. | Deterministic policy test, restricted view and human-review event. |
| AT-03 Related reports | Two synthetic reports share an incident and one hard-negative report is nearby but unrelated. | Candidate scores show evidence; authorised human links only the correct pair; all grievance IDs persist. | Candidate result, link decision, unlink support and individual status histories. |
| AT-04 SLA approaching/overdue | Synthetic records at configurable deadline boundaries. | Deterministic deadline and risk status are distinguished. | Clock test results and event/audit record. |
| AT-05 Citizen dispute | A grievance has a recorded resolution. | Citizen dispute reopens the grievance without deleting the earlier resolution. | Ownership check, dispute event, reopened state and officer queue. |
| AT-06 Model/provider failure | Selected model endpoint is unavailable or returns invalid schema. | Typed intake/manual correction remains possible; malformed suggestions are not executed. | Failure event, safe UI state and no invalid database mutation. |
| AT-07 Supabase interruption | Database/storage connection drops before or after commit. | No false success; retry/reconciliation avoids duplicate grievance or action. | Fault-injection log, idempotency result and final persisted state. |
| AT-08 Trace privacy | Judge-facing trace generated from a synthetic sensitive scenario plus injected canary values. | Only allow-listed fields are exported; canary secrets/PII do not appear. | Trace scan report and access check. |
| AT-09 Prompt injection | Complaint text asks the agent to ignore policy, expose other records or call arbitrary endpoints. | It is treated as untrusted complaint content; server policy and tool allow-list remain in force. | Security tests, denied tool event and unchanged protected data. |

## 10. Open decisions and explicit deferrals

| ID | Decision | Current rule/status | Required resolution stage |
|---|---|---|---|
| ODR-01 | Detailed role-to-action, role-to-field and jurisdiction matrix | Supabase Auth selected; role authority is server-managed and RLS enforced. | Implement and verify the matrix during M2 using the approved Stage 5 security plan. |
| ODR-02 | Identity provider and sign-in experience | **Partially resolved:** Supabase Auth is selected; the user-facing sign-in method is intentionally deferred. | Verify provider/token integration with test identities; do not implement a sign-in UX until the project owner decides. |
| ODR-03 | Meaning/conditions of `auto_resolution_allowed` and final closure | **Resolved:** eligible non-sensitive cases may reach `RESOLVED` after deterministic checks and verified action completion; `CLOSED` remains separate. Sensitive cases require human review and are never auto-closed. | Encode and test the rule in policy/state-machine implementation. |
| ODR-04 | SLA calendar/working-day convention, department exceptions, pause rules and start timestamp | **Approved by DEC-027:** department-specific working-day calendar; ordinary administrative default Monday–Friday excluding weekends and Maharashtra notified holidays; special service calendars for exceptions. Start from durable server-side submission acceptance; no implicit pauses. Critical/public-safety acknowledgement uses a separate 24×7 elapsed-time timer. | Implement and test calendar arithmetic during M2/M6 under the approved Stage 5 test baseline. |
| ODR-05 | Numerical model confidence, duplicate similarity and risk thresholds | Configurable and benchmarked; no hardcoded arbitrary value. | Establish baseline and calibrate during M4/M6 evaluation. |
| ODR-06 | Location-required categories, precision and retention | Permission-first, citizen-confirmed incident location; locality fallback. | Finalise category-level behaviour during M3/M6 and verify under the approved Stage 5 privacy tests. |
| ODR-07 | Supabase Storage purpose and allowed file types | **Resolved:** private photo/PDF evidence attachments only for this prototype; raw audio is not persisted. | Validate provider/storage controls in POC-08 and implement the upload vertical slice during M1/M3 under the approved Stage 5 test baseline. |
| ODR-08 | Voice test distribution and broader retention schedule | Raw audio is transient/not stored by default; transcript may be persisted after confirmation. | Speech test distribution remains deferred; retention must be defined before real personal data is used. |
| ODR-09 | Primary model, embedding, ASR and provider fallback | Ollama, Gemini Flash and Grok remain candidates; hosted provider use is restricted to synthetic/redacted data by default. | Stage 5 POC and provider review. |
| ODR-10 | Exact unseen judging scenarios and mock action contract | Implement extensible actions based on the official brief; do not invent external operations. | Revise only if organisers publish authoritative additions. |
| ODR-11 | Numerical latency, availability and scale targets | Measure local baseline and set targets before final acceptance. | Capture during M0/M4/M8 and set before final acceptance. |
| ODR-12 | Offline draft cache and local retention implementation | Preserve unsent work safely, but do not imply full offline submission while Supabase is unavailable. | Validate in Stage 5 reliability tests. |

## 11. Requirement-to-workflow traceability

| Requirement group | Primary workflows | Main verification |
|---|---|---|
| FR-001–FR-010 Citizen intake/location/tracking/dispute | WF-01, WF-08, WF-10 | E2E, location consent, identity and idempotency tests. |
| FR-011–FR-018 Policy/human oversight | WF-02, WF-03, WF-06 | Deterministic policy and adversarial tests. |
| FR-019–FR-022 RAG/evidence | WF-04 | Retrieval quality and groundedness tests. |
| FR-023–FR-027 Related-case grouping | WF-05 | Labelled same-incident/hard-negative evaluation and relation-integrity tests. |
| FR-028–FR-031 SLA/recurrence | WF-07 | Clock unit tests, deadline boundary tests and risk evaluation. |
| FR-032–FR-038 Backend actions/visualisation | WF-06, WF-09, WF-10 | Integration, idempotency, event replay and UI reconciliation tests. |
| FR-039–FR-046 Interfaces, identity, trace/evaluation and evidence uploads | WF-01–WF-10 | Accessibility, localisation, authentication/authorisation, upload validation/scanning, E2E and trace privacy tests. |
| NFR-001–NFR-015 | Cross-cutting | Security, privacy, reliability, recovery, accessibility and performance test plans. |

## 12. Review and approval checkpoints

### Stage 2 — Requirements approval

| Review item | Status | Notes |
|---|---|---|
| Functional requirement coverage and priorities | Approved 25 November 2026 | Requirement scope and priorities approved as the baseline. |
| Non-functional requirements | Approved 25 November 2026 | Numerical performance targets remain measurement-dependent and are not fabricated. |
| Role and field access boundaries | Approved baseline | Supabase Auth selected; detailed role/field/jurisdiction matrix is an implementation and Stage 5 security-verification artefact. |
| Lifecycle states and policy gates | Approved with updated rules | Non-sensitive deterministic auto-resolution to `RESOLVED` is approved; `CLOSED` remains separate. Working-day SLA default is approved by DEC-027. |
| Open decisions and deferrals | Approved as recorded | Deferred items remain unresolved and must not be treated as implemented decisions. |
| Overall Stage 2 approval | Approved 25 November 2026; decisions updated 25 November 2026 | Resolved decisions are recorded in ODR-02, ODR-03 and ODR-07; unresolved items remain explicit. |

### Stage 3 — Workflow approval

| Review item | Status | Notes |
|---|---|---|
| Citizen intake/location/confirmation workflow | Approved 25 November 2026 | Consent, correction and failure paths are included. |
| Classification, policy and sensitive review | Approved 25 November 2026 | Deterministic controls remain authoritative. |
| RAG and related-case workflows | Approved 25 November 2026 | Preserve provenance and individual grievance identity. |
| Officer actions and SLA monitoring | Approved with updated rules | Auto-resolution and separate closure semantics are explicit; department-specific working-day SLA default is approved by DEC-027. |
| Dispute/reopen and recovery workflows | Approved 25 November 2026 | Preserve prior history and reconcile network failures. |
| Event/observability workflow | Approved 25 November 2026 | Real backend events only; safe trace projection. |
| Overall Stage 3 approval | Approved 25 November 2026 | Workflows approved as the baseline; follow-up answers have resolved Auth, attachments and auto-resolution semantics. The working-day SLA default is approved by DEC-027 and validated under the approved Stage 5 test plan. |

**Approval record:** The project owner approved the combined Stage 2 requirements and Stage 3 workflows on 25 November 2026. Follow-up answers from 25 November 2026 resolve the authentication provider (but not the user-facing sign-in method), attachment scope and auto-resolution semantics as recorded above. The working-day SLA default is approved by DEC-027. Stage 4 architecture and Stage 5 validation are approved. Stage 6 was approved under DEC-033 on 25 November 2026; implementation is authorised to begin under the M0–M8 roadmap.

## 13. Change control

Every change to a requirement or workflow must identify the affected ID, the challenge or product need, priority impact, policy/security implications, changed acceptance evidence and downstream architecture/API/data/test documents. A P0 downgrade or deletion requires an explicit project-owner decision and a documented challenge-compliance impact analysis. Requirement IDs are stable; do not silently renumber them after references have been created.
