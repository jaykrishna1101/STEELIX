# Stage 1 — Project Charter and Scope

**Project:** HackFusion 4 — Agentic Grievance Redressal Platform  
**Document type:** Project charter and scope baseline  
**Status:** Approved 25 November 2026 — full project charter and scope baseline  
**Prepared:** 24 November 2026  
**Inputs:** Approved Stage 0 Parts 1–3; project-owner technical answers recorded in DEC-011–DEC-017  
**Approval:** Full Stage 1 charter approved by the project owner on 25 November 2026. DEC-021 records approval.

---

## 1. Executive summary

The project will deliver a **working, locally operated prototype** of an agentic grievance-redressal platform. It will help citizens submit and track grievances, help officers review and process them, and use AI agents to assist with interpretation, evidence retrieval, routing, duplicate identification, SLA-risk monitoring and permitted backend actions.

This is not intended to be a static chatbot or a slideware demonstration. The prototype must persist meaningful grievance and workflow state in Supabase, execute its supported backend actions, record audit events, and show the results in citizen and officer-facing interfaces. The application and agent services may run locally; Supabase provides the database and storage services, so the current setup still depends on network access to Supabase.

The prototype will use synthetic challenge data and fabricated test records. It will not connect to live government systems, contact the placeholder addresses or webhook endpoints in the supplied files, or make legally authoritative decisions.

## 2. Product vision

Make grievance handling more understandable, traceable and proactive by combining accessible citizen intake, policy-controlled agent assistance, evidence-backed officer workflows and transparent case tracking—while preserving human accountability and each citizen's individual grievance record.

## 3. Problem statement

Traditional grievance workflows can leave citizens with a submit-and-wait experience and officers with fragmented descriptions, repeated reports, manual routing and limited early warning of delays. The challenge is to demonstrate how an agentic system can help move a grievance from natural-language intake to structured, policy-checked and trackable action without treating model output as authority.

The project is based on the current HackFusion grievance-redressal problem statement and its participant guide. The previous-year pharmacy/healthcare challenge is explicitly outside this project's scope.

## 4. Project objectives

The prototype will:

1. Let citizens submit grievances in Marathi, Hindi and English through text and a voice-to-text intake path, review the generated structured draft, confirm it and receive an individual reference number.
2. Use the supplied grievance category master as the authoritative source for category policy, sensitivity, identity-hiding, responsible department, SLA and automatic-action eligibility.
3. Keep safety-critical policy enforcement in deterministic backend logic rather than allowing an LLM to override it.
4. Retrieve relevant historical grievances as supporting evidence and show officers which cases informed an AI-generated recommendation.
5. Identify possible duplicate or related reports using semantic, geographic and temporal signals while preserving every original grievance and its independent status history.
6. Calculate SLA deadlines and surface transparent risk indicators and recurrence signals early enough for officer attention.
7. Execute supported prototype actions—such as assignment, status updates, work-order creation, escalation and simulated notification—against persisted application state.
8. Provide citizen tracking and dispute/reopen capabilities, alongside officer and supervisor workspaces.
9. Record consequential actions and agent execution events so that a reviewer can inspect what ran, which tool was called, what policy gate applied and whether the backend confirmed the result.
10. Demonstrate the system with synthetic scenarios, including a routine case, a sensitive case requiring human review, and a related/duplicate case.

## 5. Intended users and stakeholders

| User / stakeholder | Primary need | Prototype capabilities |
|---|---|---|
| Citizen / complainant | Submit a grievance in accessible language, confirm what is being submitted, track progress and dispute an outcome. | Multilingual text/voice-assisted intake, confirmation, reference number, status history, updates, feedback and reopen/dispute path. |
| Department officer | Understand assigned cases, assess evidence and recommendations, take accountable action. | Work queue, case summary, category/policy context, retrieved examples, duplicate suggestions, SLA indicators, action controls and audit history. |
| Supervisor / coordinator | Monitor workload, delays, escalations and related incidents. | Overview dashboard, SLA-risk queue, incident groups, assignment/escalation oversight and trend summaries. |
| Prototype administrator / operator | Configure and operate the local prototype safely. | Manage synthetic seed data, provider configuration, category/dept reference data and operational settings. |
| Judge / evaluator | Verify that workflows execute and that safety and traceability are real. | Controlled access to synthetic scenarios, demonstration workflows and a judge-facing, minimised observability trace. This is an evaluation stakeholder, not a citizen or government authority role. |

Supabase Auth is the approved identity provider for citizen and staff accounts; the user-facing sign-in method remains intentionally undecided. Application roles and jurisdiction/assignment scope are stored in trusted server-managed records; users cannot self-assign privileged roles. The detailed role-to-action and role-to-field matrix is maintained in the Stage 4 architecture and validated under the approved Stage 5 plan.

## 6. Scope baseline

### 6.1 In scope for the working prototype

**A. Citizen intake and tracking**

- Text intake in Marathi, Hindi and English.
- A voice-assisted path that converts speech to editable text. The corrected transcript may be stored; raw audio is not to be retained by default.
- An editable structured complaint draft covering category, description, incident location, urgency and missing details.
- Explicit citizen confirmation before final submission.
- A distinct grievance ID and citizen-facing status/history.
- Feedback and a dispute/reopen request when the citizen disagrees with a resolution.

**B. Evidence attachments**

- Citizens and authorised officers may attach supporting photographs and PDF documents to a grievance.
- Evidence objects are stored in private Supabase Storage buckets and are accessible only through authenticated, grievance-scoped authorisation.
- Uploads must pass server-side file-size, extension, MIME/signature and malware-safety checks. Public buckets and permanent public object URLs are prohibited.
- Raw voice recordings are not retained by default; photo/PDF evidence is a separate, explicitly supported attachment class.

**C. Location capture**

- Do not ask citizens to discover, copy or type latitude/longitude coordinates.
- When incident location is needed and the citizen agrees, offer a clear device GPS/live-location permission flow.
- Ask the citizen to confirm that the detected current location is the location of the reported issue. A person's current location must not silently be assumed to be the incident location.
- Provide a human-readable locality/address/landmark fallback when GPS is denied, unavailable or inappropriate, including for desktop use.
- Do not block a complaint solely because location permission was denied unless a later approved category rule establishes that location is essential.
- Restrict exact location visibility for sensitive cases and do not expose precise complainant locations in public views or public traces.

**D. Policy and safety controls**

- Load and validate the supplied category master as the policy source of truth.
- Enforce sensitive, identity-hiding, confidence and automatic-action restrictions in deterministic backend logic.
- Route sensitive, uncertain and low-confidence cases to human review.
- Never automatically close a sensitive grievance.
- Never automatically reject a grievance or determine legal liability.
- For eligible non-sensitive categories only, the system may transition a case to `RESOLVED` automatically after deterministic policy and completion checks pass and the permitted prototype action is durably confirmed. `CLOSED` is a separate state requiring explicit citizen confirmation or authorised human approval under the configured rule. Sensitive cases must always follow the required human-review path and must never be auto-closed.

**E. Historical case retrieval and recommendations**

- Ingest the supplied synthetic grievance history without altering the original source files.
- Retrieve top-k relevant historical cases for officer context.
- Display case IDs, relevant fields and a concise explanation of relevance.
- Treat retrieved history as supporting evidence, not policy authority or proof that a new case has the same cause or outcome.

**F. Related-case and incident grouping**

- Generate possible related/duplicate candidates from semantic similarity, location similarity/proximity and time-window signals.
- Use live GPS-derived location for new reports only with explicit permission and confirmation; allow a non-coordinate locality fallback.
- Preserve each citizen's grievance ID, individual status, history and notifications even when reports are linked to a common incident.
- Provide an officer review/confirmation path for grouping. Do not silently discard, merge away or auto-close a report because it resembles another report.
- Clearly disclose that the supplied historical CSV has no coordinates or pre-labelled duplicate groups; historical records cannot be treated as spatially verified duplicates.

**G. SLA and recurrence intelligence**

- Calculate the configured SLA deadline separately from any predicted breach risk. The recommended default is a department-specific working-day calendar in `Asia/Kolkata`: ordinary Maharashtra state administrative offices use Monday–Friday, excluding Saturdays, Sundays and applicable Maharashtra public holidays; essential-service departments require their own configured calendar. This convention was approved for the prototype by DEC-027; service-specific exceptions remain configurable.
- Display overdue status as overdue, not as a prediction.
- Provide a transparent baseline risk indicator and recurrence/incident signals using available data.
- Label AI/model-derived risk as an estimate and show the relevant factors or evidence.
- Do not claim that the 800-row synthetic history alone is sufficient to train and validate a reliable predictive model. More robust predictive modelling is conditional on data adequacy and evaluation.

**H. Backend actions and workflow**

- Build a functioning mock backend that reads and writes the prototype's own records.
- Support approved prototype operations such as create grievance, assign/reassign, status transition, create work order, escalate and issue simulated notification/webhook events.
- Persist the result of an operation before the interface reports it as successful.
- Record the actor as an officer, supervisor, citizen or reserved `AI_SYSTEM` actor as applicable.
- Do not contact real people, real departments, placeholder email addresses or non-operational webhooks from the challenge files.

**I. Officer, supervisor and agent-operations interfaces**

- Citizen portal for intake, tracking and dispute/reopen.
- Officer workspace for assigned cases, recommendations, policy outcomes, related cases, SLA signals and actions.
- Supervisor view for workload, escalations and recurring incident patterns.
- Agent execution timeline and workflow visualisation driven by actual structured backend events.
- Pixel Workspace may be included as a visual layer over real events; it must never fabricate agent activity or action success.

**J. Persistence, observability and evaluation**

- Use Supabase for the operational database and storage services; run the application and agent services locally for the current prototype.
- Use synthetic challenge records and fabricated test scenarios.
- Evaluate candidate model providers through a provider-agnostic integration approach. Initial candidates are local models via Ollama, Gemini Flash free tier and Grok; no default model is selected yet.
- Provide a judge-facing observability trace using synthetic data and allow-listed/minimised fields.
- Persist important state so the prototype can recover meaningfully after browser refresh, application restart and temporary network interruption.
- Keep private evaluation fixtures and expected answers outside the public application repository.

### 6.2 Explicitly out of scope for the current prototype

- Production deployment or a public citizen service launch. Local execution is sufficient for the current project phase.
- Live integration with CPGRAMS, state or municipal government portals, real department systems or government identity databases.
- Actual dispatch of work orders to government teams or real external agencies.
- Sending real SMS, WhatsApp, email, phone calls or any message to a real complainant or official. Notifications and webhook execution are simulated within the prototype unless a separately approved safe test integration is introduced.
- Automatic rejection, automatic legal-liability determination, or automatic closure of sensitive grievances. Eligible non-sensitive cases may reach `RESOLVED` under the deterministic auto-resolution policy; `CLOSED` remains a separate explicit confirmation/approval step.
- Autonomous final decision-making on disputed, sensitive or low-confidence cases.
- Public display or unrestricted sharing of citizen identities, complaint text, exact locations or sensitive case details.
- Persistent storage of raw voice recordings as a default behaviour.
- A production-grade, regulator-certified predictive model trained solely on the supplied synthetic dataset.
- A claim that the prototype is an official government service or provides legally authoritative redressal.
- Expanding into the previous-year pharmacy/healthcare challenge.

### 6.3 Conditional / later-version capabilities

These are not commitments for the first working prototype unless Stage 2 explicitly brings them into scope:

- Comprehensive automatic and manual PII redaction across every stored text, derived record, log and external trace. Basic protection and minimised judge traces are required from the beginning; expanded redaction coverage can mature later.
- A fully specified retention schedule for transcripts, prompts, embeddings, logs and traces. Raw audio should not be persisted by default while this is unresolved.
- Broader speech/accent benchmarking beyond the language and acceptance cases established for the prototype.
- Advanced model training for SLA breach prediction or recurrence forecasting, subject to data sufficiency and validated labels.
- Additional integrations, channels, deployment environments and operational-scale hardening.

## 7. Core product principles and non-negotiable constraints

1. **Human accountability:** AI assists, recommends and executes only explicitly permitted operations. It does not replace the accountable officer.
2. **Deterministic policy enforcement:** category-master policy and safety restrictions are enforced by backend code and cannot be overridden by an LLM or confidence score.
3. **No prohibited outcomes:** no automatic grievance rejection, no legal-liability determination and no automatic closure of a sensitive grievance.
4. **Individual grievance identity:** every citizen report retains its own ID, lifecycle and audit history even when linked to an incident group.
5. **Evidence is not authority:** RAG results, summaries, sentiment, priority suggestions and predictions are labelled as AI-generated/supporting information, not verified facts.
6. **Action truthfulness:** the system reports success only after receiving and persisting a confirmed backend result.
7. **Location consent:** GPS/live location is requested clearly and purposefully; the citizen confirms whether it represents the incident location; fallback is available.
8. **Privacy by minimisation:** only necessary data is collected and shown to each role. Public judge traces use synthetic records and allow-listed fields.
9. **Traceability without chain-of-thought disclosure:** record tool calls, policy IDs, evidence references, handoffs, outcomes and concise rationales; do not expose private model reasoning.
10. **No fabricated agent activity:** the Pixel Workspace, graph and timeline reflect actual events from the backend.
11. **Unseen-input generalisation:** implement general rules and evaluate unseen cases; do not hardcode known sample phrases, IDs or evaluator scenarios.

## 8. Success criteria for the prototype

The following are proposed project-level exit criteria. Detailed thresholds, test data and verification procedures will be specified in Stages 2 and 5.

| ID | Success criterion | Evidence required |
|---|---|---|
| CHR-SC-01 | A citizen can submit and confirm a structured grievance in each supported language path. | Repeatable text/voice intake tests, editable transcript/draft and persisted grievance record. |
| CHR-SC-02 | Each submitted grievance receives an independent identifier and retains its own status history. | Database evidence and tests covering related/duplicate reports. |
| CHR-SC-03 | Mandatory policy invariants are enforced for all tested inputs. | Deterministic tests proving no sensitive auto-closure, no automatic rejection and no legal-liability determination. |
| CHR-SC-04 | Historical case retrieval provides relevant evidence without overriding policy. | Retrieval evaluation set, visible case references and tests showing policy source precedence. |
| CHR-SC-05 | Related-case detection uses semantic, location and temporal signals where available and requires safe grouping behaviour. | Candidate/group tests, officer confirmation record and preserved individual grievance histories. |
| CHR-SC-06 | SLA deadlines and estimated breach-risk signals are distinguishable and useful. | Tests for due/overdue calculation plus evaluation of labelled risk indicators. |
| CHR-SC-07 | Supported backend actions actually change persisted state and create audit records. | Integration tests and event/audit records for assignment, status, work-order/escalation and simulated notification. |
| CHR-SC-08 | Citizens and officers can complete the principal workflows in the interface. | End-to-end tests for submission, tracking, officer processing, dispute/reopen and human review. |
| CHR-SC-09 | The prototype recovers meaningful application state after refresh/restart and handles transient Supabase/network failure safely. | Recovery and fault-injection test results; no false success message on failed persistence. |
| CHR-SC-10 | Judges can inspect a useful trace without access to real personal data or secrets. | Public/demo trace review using synthetic data, redaction checks and trace-to-audit correlation. |
| CHR-SC-11 | At least three end-to-end scenarios demonstrate routine handling, sensitive human review and related/duplicate grouping; SLA-risk and dispute paths are also demonstrable. | Recorded scenario runs with persisted backend state and event/audit evidence. |

## 9. Project constraints and assumptions

### 9.1 Confirmed planning inputs

- The current HackFusion grievance problem statement is the governing challenge source; the prior-year pharmacy problem is excluded.
- The supplied category master, history and department directory are synthetic demonstration assets.
- The application and agent services may run locally; deployment is not required at this stage.
- Supabase is the intended database and storage provider.
- Initial model candidates are Ollama-hosted local models, Gemini Flash free tier and Grok; provider choice remains open pending benchmark and policy review.
- GPS/live location is preferred over asking citizens to enter coordinates, subject to explicit permission, confirmation and fallback.
- The prototype must be a functioning system with persisted state and actual supported actions, not a static presentation.
- Raw audio is not to be persisted by default; corrected transcript text may be retained.
- TQ-08 speech test distribution and TQ-09 detailed retention schedule remain deferred.

### 9.2 Assumptions to verify

- The development machine can run at least one suitably sized local model and the required development stack with acceptable latency.
- The team has or can obtain the Supabase project, credentials and quotas needed for development and the event demonstration.
- Supabase connectivity will be available during the intended demonstration; local services alone do not make the prototype fully offline.
- The category master and department directory can be versioned and loaded as controlled reference data.
- The team can create sufficiently diverse synthetic scenarios to test language, ambiguity, duplicate signals, SLA boundaries and sensitive-case handling.
- The organizers' unspecified test scenarios will be addressed through extensible contracts rather than assumptions about exact hidden inputs.

### 9.3 Constraints

- Supplied historical records lack latitude/longitude and duplicate-group labels; historic spatial matching and ground-truth duplicate evaluation are therefore limited.
- The synthetic history is not sufficient evidence for production-grade predictive accuracy.
- Department contact details and webhook identifiers in the supplied directory are placeholders and must not be treated as operational endpoints.
- Free-tier model quotas, provider terms, current model availability and privacy conditions may change; verify before selecting a runtime default.
- A local application backed by Supabase requires internet connectivity for database/storage access.
- Full retention, deletion and role-to-field visibility policies need to be specified before any real personal grievance data is considered.

## 10. High-level dependencies

| Dependency | Needed for | Handling |
|---|---|---|
| Official HackFusion problem statement and data guide | Scope and policy baseline | Re-check if organisers publish a revision; record the source/version. |
| Category master and department directory | Classification, routing, SLA and policy enforcement | Validate schema and references at startup/import; do not silently edit originals. |
| Synthetic grievance history | RAG, baseline patterns and demo cases | Preserve source files; build reproducible indexed derivatives. |
| Supabase project | Persistence and storage | Establish schema, access policies, backup/export and failure behaviour in Stage 4. |
| Local development environment | Frontend, backend, agent runtime and local models | Record hardware/runtime requirements and benchmark. |
| Model-provider access | Extraction, language processing, embeddings or agent reasoning as selected later | Use a provider adapter; validate quotas, terms, privacy and fallback. |
| Observability provider | Required trace and evaluation | Minimise/redact data before export; judge-facing data is synthetic. |
| GPS-capable browser/device | Location capture where relevant | Request permission, validate accuracy, provide a non-GPS fallback. |

## 11. Main project risks at charter level

| Risk | Potential effect | Charter-level response |
|---|---|---|
| Overreliance on free-tier hosted models | Quota exhaustion, rate limits or unavailable model during demo | Keep local Ollama option, provider abstraction and deterministic fallbacks; benchmark actual quota limits. |
| Local model hardware limitations | Slow inference or poor voice/embedding performance | Benchmark early and reduce model size or use hosted inference selectively without sending sensitive data. |
| GPS does not represent incident location | Incorrect geo-matching or routing | Ask for confirmation and provide locality/landmark correction; never silently treat device location as incident location. |
| Historical data lacks spatial labels | False confidence in geo-duplicate performance | Evaluate spatial matching on newly generated synthetic records with known coordinates; disclose historic limitation. |
| Weak SLA labels or small synthetic dataset | Unreliable predictive claims | Separate rule-based deadline computation from estimated risk; disclose model limitations and validate with synthetic held-out cases. |
| Trace or storage leaks personal data | Privacy and judging risk | Synthetic judge scenarios, allow-listed trace payloads, minimisation and redaction tests. |
| UI reports an action before persistence | Incorrect citizen/officer trust | Show success only after backend confirmation; surface pending and failure states explicitly. |
| Scope expands into real government integration | Schedule and safety exposure | Keep external integrations simulated and out of scope for this prototype. |

## 12. Prioritisation approach

The project will use three scope levels during requirements planning:

- **P0 — Challenge-critical:** citizen intake/confirmation, deterministic policy gates, RAG evidence, related-case detection, SLA monitoring, persisted mock actions, audit/observability, citizen/officer workflows and human review.
- **P1 — Prototype quality and demonstration value:** supervisor analytics, dispute/reopen path, agent event timeline/workflow graph, Pixel Workspace, broader recovery/fault handling and stronger evaluation instrumentation.
- **P2 — Conditional enhancements:** advanced predictive modelling, extensive audio evaluation, comprehensive retention automation, further integrations and production-grade deployment hardening.

This is a prioritisation proposal, not permission to drop an official mandatory challenge capability. Any conflict between schedule and a P0 capability must be raised explicitly and recorded as a scope change rather than silently omitted.

## 13. Open decisions and deferrals carried forward

The following are the remaining decisions that are genuinely deferred or awaiting later validation. Supabase Auth, photo/PDF evidence uploads, the non-sensitive `RESOLVED` automation rule and full charter approval have been decided and are recorded in the decision log.

| ID | Remaining decision | Current position | Planned resolution |
|---|---|---|---|
| S1-OD-06 | Default model, embedding model and voice/ASR provider | Ollama, Gemini Flash and Grok are candidates; hosted providers are restricted to synthetic/redacted inputs by default. | Benchmark and verify current terms/quotas in Stage 5. |
| S1-OD-07 | Final SLA working-calendar default, pause rules and alert thresholds | Working-day, department-specific calendar is recommended; project-owner confirmation is pending. | Confirm in Stage 4 review; validate date arithmetic and edge cases in Stage 5. |
| S1-OD-08 | Speech-language/accent acceptance distribution | Deferred. | Set a minimum practical test set in Stage 5; raw audio retention remains off by default. |
| S1-OD-09 | Retention periods for transcripts, prompts, embeddings, logs and traces | Detailed retention schedule deferred. | Define before introducing real personal data; apply minimisation and deletion capability. |
| S1-OD-10 | Exact judging scenarios and external action contracts | Unseen judging scenarios remain unknown. | Implement extensible internal mock contracts based on the official brief; revise only on authoritative organiser updates. |
| S1-OD-11 | Numerical performance targets and evaluation thresholds | Not yet measured. | Establish from baseline hardware/provider tests and evaluation design in Stages 5–6. |


## 14. Scope governance and change control

The approved charter is the baseline for later requirements. A proposed feature or change must state: the user problem it addresses, the relevant challenge requirement, the effect on P0/P1/P2 scope, affected data/policy/workflow/API/security/test artefacts, the cost or schedule impact, and any new risk. The project owner must approve a material scope change before it is treated as committed work.

Do not reinterpret a deferred question as an approved feature or a reason to block all progress. Use the documented interim assumption, keep the implementation configurable, and revisit the question at the stage identified above.

## 15. Stage 1 exit criteria

Stage 1 is complete when the project owner approves:

- The product vision and problem statement.
- Intended users and their principal needs.
- The working-prototype definition and overall objectives.
- In-scope, out-of-scope and conditional capabilities.
- Non-negotiable policy, privacy and accountability principles.
- High-level success criteria and P0/P1/P2 prioritisation.
- The assumptions, constraints, dependencies, risks and open decisions carried into Stage 2.

Stage 1 approval does not approve detailed functional requirements, the database schema, the final technology stack, API contracts or implementation. These are addressed by later stages.

## 16. Review and approval record

| Review item | Status | Notes |
|---|---|---|
| Product vision and problem definition | Approved 25 November 2026 | Full charter approved by the project owner. |
| User groups and stakeholder needs | Approved 25 November 2026 | Citizen, officer, supervisor/coordinator, operator and judge/evaluator roles accepted. |
| Prototype objectives and success criteria | Approved 25 November 2026 | Project-level outcomes accepted; detailed measurable test thresholds remain for Stage 5. |
| In-scope and out-of-scope boundaries | Approved 25 November 2026 | Includes private photo/PDF evidence uploads and the approved non-sensitive auto-resolution rule. |
| Policy, privacy and human-accountability principles | Approved 25 November 2026 | Sensitive cases remain human-reviewed; no automatic rejection or legal-liability decision. |
| Assumptions, constraints, risks and dependencies | Approved 25 November 2026 | Remaining deferred items are listed in Section 13. |
| Open decisions carried forward | Approved as recorded | Only the specific deferred items in Section 13 remain open. |
| P0/P1/P2 prioritisation | Approved 25 November 2026 | High-level priority bands approved by the project owner. |
| Overall Stage 1 charter approval | Approved 25 November 2026 | Full charter approval recorded as DEC-021. |

**Approval record:** The project owner explicitly approved the full Stage 1 charter on 25 November 2026. This approves the product vision, user groups, scope, exclusions, success criteria, assumptions and P0/P1/P2 prioritisation. Detailed requirements, architecture validation, security testing and implementation sequencing remain governed by their respective stages.
