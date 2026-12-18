# Stage 0 — Part 3: Technical Feasibility and Implementation Pattern Research

**Project:** HackFusion 4 — Agentic Grievance Redressal Ecosystem  
**Document type:** Technical feasibility research / candidate technology assessment  
**Status:** Approved 25 November 2026 (TQ-01–TQ-07 answered provisionally; TQ-08–TQ-09 deferred)  
**Prepared:** 24 November 2026  
**Research cut-off:** 24 November 2026  
**Depends on:** Stage 0 Part 1 — Official Problem Statement and Data Asset Analysis (Approved); Stage 0 Part 2 — Civic-Tech Landscape and Governance Research (Approved)

---

## 1. Purpose

This document examines how the capabilities required by the current HackFusion grievance-redressal problem statement can be implemented, what the supplied data can and cannot support, which current tools are credible candidates, and which engineering risks must be resolved before architecture is frozen.

It is a feasibility assessment, not an implementation specification. It does not authorise feature coding, select a final technology stack, commit the project to a hosting provider, or establish a production-ready government integration. Candidate tools are included because their documented capabilities appear relevant; they must still pass a focused proof of concept, version review, licence review and deployment test before adoption.

The project's working distinction is:

- **Deterministic application logic** owns permissions, policy enforcement, workflow state transitions, SLA arithmetic, data access and whether an action may execute.
- **AI capabilities** assist with language understanding, extraction, classification suggestions, summarisation, retrieval ranking, duplicate-candidate discovery and risk signals.
- **Human officers and citizens** retain the decisions and confirmations specified by the approved policy and workflow.

An AI agent is not an independent authority. A generated explanation, classification, confidence score, retrieved precedent or trace must not be treated as proof that a department acted or that a grievance is resolved.

## 2. Evidence labels and decision boundaries

This document uses the following labels:

- **Verified capability:** A feature described by the cited project's current official documentation or repository.
- **Dataset finding:** A constraint established by the Part 1 inspection of HackFusion's supplied synthetic CSV files.
- **Engineering inference:** A reasoned design implication for this project; it is not a statement made by the vendor or organiser.
- **Candidate recommendation:** A proposed direction for later requirements and architecture review. It is not yet approved.

The current HackFusion problem statement, participant guide and category master remain authoritative for challenge behaviour. External frameworks, libraries, model cards and examples cannot override those sources.

## 3. Feasibility summary

| Required capability | Feasibility for a hackathon prototype | Main dependency or constraint | Recommended implementation posture |
|---|---|---|---|
| Marathi/Hindi/English text intake and structured complaint draft | High | Language coverage, prompt quality, schema validation and human correction | Implement with structured extraction and explicit citizen confirmation. |
| Voice intake and speech transcription | Medium–High | Audio quality, accents, code-switching, model latency, hosted API access or local compute | Compare a hosted speech API with a locally runnable ASR model; retain editable transcript and typed fallback. |
| Category, sensitivity and policy enforcement | High | Category-master accuracy and unresolved organiser questions | Keep enforcement deterministic; let AI propose, never override policy. |
| Historical grievance retrieval (RAG) | High for demonstration | Synthetic and small history; retrieval relevance and privacy | Use hybrid retrieval and return source grievance IDs; treat results as evidence, not policy. |
| Duplicate detection and grouping | Medium | Missing coordinates and event-group labels; ambiguity between recurring issue and same incident | Create candidate links using text/category/time/location evidence; preserve each grievance ID and allow review. |
| SLA monitoring and predictive alerts | High for transparent rules; low–medium for a validated ML predictor | Missing event history and labels; SLA calendar semantics unresolved | Start with explainable deadline/risk rules; only add a trained predictor after prospective validation. |
| Mock backend actions and notifications | High | Organiser-provided action semantics and safe mock endpoints | Use typed tool contracts, allow-listed actions, approval gates, idempotency and an append-only audit trail. |
| Officer/citizen dashboards | High | Role-specific access, multilingual UX and accessibility | Build conventional accessible UI first; separate public/sensitive information boundaries. |
| Pixel Workspace, workflow graph and execution timeline | Medium–High | Reliable structured execution events and performance discipline | Make them read actual backend events; visual polish must not create fake agent activity. |
| Observability and evaluation | High for a controlled demo | Trace redaction, public-link controls, test data and evaluator calibration | Instrument traces from the start, redact before transmission and combine deterministic and semantic evaluation. |

**Overall assessment:** The requested feature set is achievable as a controlled prototype if the team focuses on a narrow end-to-end path and keeps uncertain or unsafe decisions behind explicit policy and review gates. The highest technical risks are not the number of agents or the visual interface; they are correct state management, privacy boundaries, duplicate ambiguity, external side-effect reliability, and evaluation against unseen scenarios.

## 4. Technical feasibility by capability

### 4.1 Multilingual text and voice intake

**Verified capabilities.** AI4Bharat's IndicConformer project describes ASR models for all 22 scheduled Indian languages and lists separate Hindi and Marathi checkpoints as well as a multilingual model. Its documented inference path uses the AI4Bharat NeMo fork and model checkpoints. The project's repository states an MIT licence. Bhashini's published API surface exposes ASR, text normalisation, translation, transliteration and speech synthesis endpoints.

**Engineering inference.** These are two different operating approaches:

- A hosted Bhashini-compatible API reduces the need to host large speech models and manage inference hardware, but introduces credentials, provider availability, network latency, request limits, data-transfer review and service-dependency risks.
- A locally hosted IndicConformer model gives greater control over audio processing and data egress, but introduces model download size, runtime dependencies, compute requirements, deployment packaging and inference-latency work. The published repository's setup instructions use NeMo and model checkpoints; a local model should not be described as lightweight until it is benchmarked on the team's actual machine or host.

**Candidate recommendation.** First implement a language-neutral complaint-intake contract that accepts typed text and an optional audio attachment. Speech transcription should produce an editable transcript, a detected or selected language, and transcription metadata. A citizen must be able to correct the transcript before the system creates the confirmed grievance. The pipeline should tolerate English/Marathi/Hindi code-switching, names of localities and departments, numerals, and common ASR errors. If transcription confidence is low or the model cannot identify a critical location or issue, the system should request clarification instead of silently guessing.

**Proof-of-concept requirement.** Prepare a separately labelled evaluation set with consented or synthetic Marathi, Hindi, English and mixed-language recordings, covering multiple speakers, accents, background noise and domain vocabulary. Measure word/entity error for critical fields, end-to-end latency, failure rate and correction effort. The supplied CSVs contain no audio or language-labelled utterances, so they cannot establish ASR quality.

References: [AI4Bharat IndicConformer repository](https://github.com/AI4Bharat/IndicConformerASR); [AI4Bharat IndicConformer model page](https://ai4bharat.iitm.ac.in/areas/model/ASR/IndicConformer/); [Bhashini API documentation](https://tts.bhashini.ai/openapi/ui/).

### 4.2 Category classification and deterministic policy enforcement

The category master provides the controlled category/subcategory, department mapping, default assignee, SLA, sensitivity, identity-hiding, priority and auto-resolution fields. Part 1 also established that all sampled history rows match their category-master policy flags and that the five sensitive categories are marked for identity hiding and not automatic resolution.

**Candidate recommendation.** Use an AI model to extract a structured complaint draft and recommend a category/subcategory, but validate the result in a deterministic policy service. That service should load the authoritative category configuration, verify the category exists, apply sensitivity and identity-hiding behaviour, determine whether the proposed action is allowed, and choose whether human review is mandatory. A model must not be able to alter category policy, increase its own permissions, write arbitrary database fields or invoke an action that the policy service has rejected.

Use typed request/response schemas and strict enum validation. Unknown categories, contradictory flags, low-confidence classification, conflicting evidence and incomplete required fields should lead to a clarification or human-review state. The numeric confidence thresholds and ambiguous auto-closure semantics remain open from Part 1; do not invent them in application code.

### 4.3 Case memory and retrieval-augmented generation

**Dataset finding.** The supplied history contains 800 synthetic grievance rows with complaint text, category, location fields, status and resolution text. It is useful for a demonstration search corpus, but it is not a large or independently adjudicated body of official legal or administrative guidance.

**Verified capabilities.** PostgreSQL full-text search provides lexical search within the relational database. The pgvector extension adds vector storage and nearest-neighbour search, including exact search and approximate HNSW/IVFFlat indexes. Its documentation also describes combining vector search with PostgreSQL full-text search for hybrid retrieval. The BGE-M3 model card describes multilingual retrieval and dense, sparse and multi-vector representations.

**Candidate recommendation.** Keep the source grievance records in relational tables and retrieve by a hybrid strategy: exact category/location/status filters where appropriate, lexical search for important terms and multilingual semantic search for paraphrases. With only 800 demonstration records, begin with exact vector search and benchmark before introducing approximate indexes or a separate vector database. Approximate indexes trade recall for speed, and the current small corpus does not justify accepting that trade without measured benefit.

Each result should carry its original `grievance_id`, relevant text passage, category and status metadata, plus a clear indication of why it was retrieved. Retrieved resolutions are examples of past handling, not a rulebook. The policy engine remains the authority for sensitivity, action eligibility and closure. Sensitive records must be excluded or redacted according to the access policy before retrieval results are shown to an unauthorised user or placed in an observability trace.

**Proof-of-concept requirement.** Build a labelled retrieval set containing paraphrases, code-switched complaints, short/noisy descriptions, rare categories and misleading near-matches. Compare lexical-only, dense-only and hybrid retrieval on recall@k, precision@k, category consistency and retrieval latency. Do not treat a high semantic similarity score as proof that two complaints refer to the same incident.

References: [pgvector documentation](https://github.com/pgvector/pgvector); [BGE-M3 model card](https://huggingface.co/BAAI/bge-m3).

### 4.4 Semantic, geographic and temporal duplicate detection

The challenge asks for duplicate grouping while preserving unique grievance records and updates. This is a candidate-linking problem, not a licence to collapse separate citizen submissions into one case.

**Dataset limitation.** The supplied files contain broad taluka/locality strings but no latitude/longitude, geocoded points, explicit incident IDs or pre-existing duplicate-cluster labels. There is also no structured event chronology describing when an incident began, was observed, changed or was repaired.

**Candidate recommendation.** Compute a duplicate-candidate score from independent evidence dimensions:

1. Semantic similarity between the complaint descriptions.
2. Category/subcategory compatibility.
3. Geographic agreement at the precision actually provided and authorised.
4. Temporal proximity using submission and any separately captured incident time.
5. Optional structured evidence such as a shared asset, road segment, pole number or work-order reference, if collected and validated.

Do not manufacture coordinates from locality names. Locality-level matching can be used as weak evidence but is not equivalent to spatial proximity. If a later approved workflow collects coordinates, store the precision and collection source, minimise retention, and make access role-dependent. Sensitive cases should never be exposed on a public incident map merely because spatial clustering is technically possible.

Represent the result as a reversible candidate relationship or incident group, with a confidence band, evidence summary and review state. Keep original grievance IDs, separate citizen timelines and independent dispute/reopen paths. A false merge can conceal an additional hazard or deprive a citizen of a distinct response; automatic destructive merging is therefore not recommended.

**Proof-of-concept requirement.** Create a balanced labelled set of true duplicates, recurring-but-distinct complaints, same-category nearby issues, copied text at different locations, and the same incident described in different languages. Evaluate precision and recall separately by category and sensitivity. Prioritise precision for any action that links or groups records; send ambiguous results to review.

### 4.5 SLA monitoring and predictive intelligence

**Dataset finding.** Part 1 identified historical submission and resolution dates and category `sla_days`, but no detailed status-event history, assignment timestamps, officer workload history, pause reasons, work-order timestamps or external factors. The historical data does not establish the official SLA calendar/clock rules. The prototype convention was subsequently approved in DEC-027: department-specific working-day calendars, with a separate 24×7 critical-response timer; source history still lacks the event data needed to reconstruct all historical pauses or assignments.

**Candidate recommendation.** Separate three functions:

- **Deadline computation:** deterministic calculation from the approved SLA rules and recorded timestamps.
- **Operational warning:** transparent rules such as elapsed-time percentage, time remaining, unresolved age, missed milestones or repeated failed actions.
- **Predictive estimate:** a calibrated model that estimates the likelihood of breach or recurrence only when sufficient representative labels and features exist.

For the initial prototype, implement deadline tracking and explainable warning bands. Display the contributing reasons (for example, current age, time remaining, missing information or an overdue dependency). Do not claim that a threshold rule is a trained predictor. Do not display a probability as a calibrated risk score until validation supports that interpretation. When suitable data is later available, compare a simple baseline with more complex models using temporal holdouts, calibration, subgroup analysis and drift monitoring.

For recurrence prediction, distinguish a repeated issue in a known incident area from a complaint that merely uses similar words. The current sample's missing incident labels and exact coordinates limit what can be learned.

### 4.6 Workflow orchestration and human review

**Verified capabilities.** LangGraph documents thread-level checkpoints and persistence, supports persistent checkpointers such as PostgreSQL-backed savers, and offers dynamic interrupts that pause execution for external input and resume from saved state. Its documentation warns that in-memory savers lose state across process restarts. Temporal documents durable workflow execution, preserving workflow progress and replaying event history after worker failure, with configurable retries and timeouts.

**Engineering comparison.** These tools solve related but not identical problems:

- LangGraph is the approved sole workflow orchestration runtime (DEC-028) for this project because the central abstraction is an agent/workflow graph with model calls, stateful branches, tool calls, persistence and explicit human approval interrupts.
- Temporal is a strong alternative when durable long-running business workflows, timers, retries and recovery across worker failures are the dominant need. It introduces a separate workflow service and its operational model must be understood.

**Approved project decision.** Use LangGraph as the single workflow orchestration runtime. Add `langchain-core` types or selected integrations only when they reduce adapter complexity; do not add a separate LangChain high-level agent loop for the same workflows. Temporal remains an alternative only if later proof-of-concept evidence identifies a material durability/timer gap that LangGraph plus the Postgres worker cannot meet. Do not run two orchestrators in parallel without an explicit future architecture decision.

The application database remains the source of truth for grievance state. Workflow checkpoints are execution state, not a replacement for domain records. Every pause/resume must re-check current authorisation and policy, because the user's role or the grievance's state may have changed while the run was waiting.

References: [LangGraph persistence](https://langchain-ai.github.io/langgraph/cloud/concepts/threads/); [LangGraph interrupts and human-in-the-loop](https://langchain-ai.github.io/langgraph/concepts/human_in_the_loop/); [Temporal durable execution](https://docs.temporal.io/durable-execution).

### 4.7 Mock backend actions, tool execution and side-effect safety

The challenge requires demonstrable actions such as assignments, status changes, work orders and notifications. A tool call is not complete merely because an LLM emitted a function name or a UI animation played.

**Candidate recommendation.** Define a small allow-list of backend actions with typed schemas. Each action should declare the required role, allowed target states, required approval, validation rules, idempotency key, audit metadata, timeout, retry behaviour and expected result. The application server—not the browser or LLM—must enforce these conditions. Tool results must be persisted and reflected in the citizen/officer view only after the backend confirms them.

Make actions safe under retries. A repeated delivery of the same command must not create duplicate work orders, duplicate assignment events or conflicting status changes. Use a durable action record and a unique idempotency key. For actions that change domain state and publish an event, use a transactionally safe publication pattern (for example, an outbox written in the same database transaction and delivered asynchronously). External systems may deliver at least once, so consumers should also be idempotent.

The HackFusion directory's webhook identifiers and contact addresses are demo placeholders. The prototype should use a local mock adapter with visible simulated results and must never call those placeholder contacts as if they were real operational endpoints.

### 4.8 Events, live updates and agent visualisation

The Pixel Workspace, workflow graph and execution timeline must be separate views over the same structured event stream. The event stream should be produced by real backend transitions and tool observations, not by frontend timers or fabricated agent progress.

**Candidate visualisation split:**

- **Pixel Workspace:** PixiJS is a candidate renderer for a small interactive 2D office scene, where rooms/agent stations reflect actual states such as idle, processing, waiting for human approval, executing a mock action, failed or completed. It should remain an optional visual layer; core case handling must work without it.
- **Workflow graph:** React Flow (`@xyflow/react`) is a candidate for rendering nodes and edges, including branching and tool-call relationships. The graph should display the actual run state and allow users to inspect an event or span.
- **Execution timeline/replay:** conventional React components over stored event records are likely sufficient. The timeline should support timestamps, actor, event type, status, correlation IDs and a safe summary.

FastAPI's current documentation includes a native Server-Sent Events response class, event IDs and reconnection with `Last-Event-ID`. SSE is a suitable first candidate for one-way server-to-browser updates from the event stream. WebSockets should be considered only if the requirements include sustained bidirectional collaboration or other capabilities SSE cannot handle. The browser must be able to reconnect and recover missed events from the durable event store; a live connection itself is not the audit log.

**Candidate recommendation.** Define a versioned event envelope before building the visualisations. At minimum, consider fields for `event_id`, `event_type`, `occurred_at`, `aggregate_type`, `aggregate_id`, `correlation_id`, `causation_id`, `actor_type`, `actor_id`, `visibility`, `schema_version` and a redacted payload. Final names and schemas belong in Stage 4. Public-facing visualisations must never reveal private reasoning, personal identifiers, sensitive complaint text or exact protected locations.

References: [FastAPI Server-Sent Events](https://fastapi.tiangolo.com/tutorial/server-sent-events/); [React Flow: building a flow](https://reactflow.dev/learn/concepts/building-a-flow); [PixiJS v8 events](https://pixijs.com/8.x/guides/components/events).

### 4.9 Observability, evaluation and hidden testing

**Verified capabilities.** Langfuse documents datasets and experiments for repeatable offline evaluation, observation-level evaluators, online scoring and score analytics. It also documents client-side data masking before telemetry leaves the application. Its self-hosting documentation identifies server-side ingestion masking as an Enterprise feature; therefore, the project should not assume that a central server-side masking callback is available in the open-source/self-hosted setup.

**Candidate recommendation.** Instrument meaningful workflow boundaries from the first vertical slice: request intake, classification, retrieval, policy evaluation, human pause/resume, mock tool execution, state persistence and citizen update. Trace records should capture model/provider/version, prompt identifier, retrieval references, structured outputs, policy decision codes, action IDs and timing—but not hidden chain-of-thought or raw sensitive citizen content. Redact at the application/SDK boundary before transmission. The public demonstration trace should contain only synthetic or explicitly sanitised data and should be separately permissioned.

Use a layered evaluation system:

1. **Deterministic graders** verify invariants such as correct category references, sensitive-case restrictions, valid state transitions, no forbidden action, preserved grievance IDs, idempotency and actual persisted side effects. An LLM judge cannot override these results.
2. **Trajectory graders** verify that the workflow used the expected tools and checkpoints in a safe order, and did not skip required human review.
3. **Calibrated semantic judges** assess properties such as summary fidelity, language quality, evidence-groundedness and duplicate-candidate usefulness. Calibrate them against human-labelled examples and monitor agreement; do not use them as security or policy decision-makers.
4. **Human review** adjudicates ambiguous or high-impact failures and maintains the reference labels.

Keep private hidden acceptance scenarios, fixture data and expected outputs outside the public application repository. Public tests may contain representative examples, but must not reveal private benchmark seeds or secret evaluation logic. Add generated edge cases and property-based checks to challenge assumptions beyond hand-written examples.

References: [Langfuse evaluation overview](https://langfuse.com/docs/evaluation/overview); [Langfuse LLM-as-a-Judge](https://langfuse.com/docs/evaluation/evaluation-methods/llm-as-a-judge); [Langfuse datasets](https://langfuse.com/docs/evaluation/experiments/datasets); [Langfuse data masking](https://langfuse.com/self-hosting/security/data-masking); [Hypothesis property-based testing](https://github.com/HypothesisWorks/hypothesis/).

## 5. Candidate technology comparison — not a final stack decision

| Concern | Candidate | Why it is relevant | Main trade-off / validation needed | Current position |
|---|---|---|---|---|
| Agent/workflow orchestration | LangGraph | Graph state, checkpointing and human interrupts fit branched AI workflows. | Verify persistent checkpoint setup, replay semantics, retries and state compatibility. | Approved sole orchestration runtime (DEC-028); POC required. |
| Durable business workflows | Temporal | Durable progress, timers and retry policies support long-running workflows. | Separate service and operational learning curve; may be unnecessary for a short hackathon. | Comparator only if LangGraph gaps are material. |
| Relational database | PostgreSQL | Natural fit for grievance records, category/department joins, audit events and transactions. | Need schema/migration discipline, indexes, backup and access controls. | Strong baseline candidate. |
| Vector retrieval | pgvector | Keeps embeddings next to relational records and supports exact and approximate search. | Benchmark query quality and filters; avoid introducing vector indexes before needed. | Strong initial candidate. |
| Multilingual embeddings | BGE-M3 | Model card describes multilingual dense, sparse and multi-vector retrieval. | Test Marathi/Hindi/code-switching on project-specific examples, memory/latency and licence/version details. | Candidate to benchmark. |
| Speech-to-text | Bhashini API | Published API offers ASR and related Indic language services. | Network, credentials, quotas, provider/data handling and latency. | Hosted candidate. |
| Speech-to-text | IndicConformer | Open model suite lists all 22 scheduled languages, including Hindi and Marathi. | NeMo setup, model size, compute, runtime and accuracy benchmark. | Local candidate. |
| Backend API | FastAPI | Python backend aligns with candidate ASR/RAG/agent libraries; current docs include SSE. | Confirm exact pinned version and operational deployment behaviour. | Candidate; validate in Stage 4. |
| Frontend application | React + TypeScript | Mature UI ecosystem and typed event-driven components. | Avoid oversized UI framework stack and monitor bundle/performance. | Candidate; not frozen. |
| Workflow visualisation | React Flow | Node/edge graph suitable for real workflow topology and inspection. | Must consume real event data; not conflate graph layout with orchestration. | Candidate. |
| Pixel visualisation | PixiJS v8 | Canvas renderer/event system suited to a 2D interactive office view. | Asset pipeline, accessibility alternative, rendering load and interaction tests. | Optional candidate. |
| Observability/evaluation | Langfuse | Traces, datasets, experiments, scores and judge workflows. | Redaction must happen before transmission; check version, licence and public trace permissions. | Strong candidate; validate masking plan. |
| Development-time documentation | Context7 | Supplies version-specific library documentation to coding agents. | Retrieved/community-contributed docs still require verification against official vendor docs. | Recommended developer aid, not runtime dependency. |
| Development-time React guidance | Vercel Agent Skills | Includes React best-practice and UI guideline skills for coding agents. | Skills are guidance, not proof of correctness; review generated code and tests. | Recommended developer aid, not runtime dependency. |

### 5.1 Development-time support for AI coding agents

Two repositories are relevant to the previously identified risk of coding agents generating plausible but outdated library APIs:

- **Context7 (`upstash/context7`):** the project describes CLI/skills and MCP modes for retrieving version-specific library documentation. Its current setup instructions specify Node.js 22.13 or newer for the `ctx7` CLI and provide `npx ctx7 setup`. Its own documentation cautions that community-contributed library documentation may be incomplete or inaccurate. Treat it as a retrieval aid, and verify critical APIs against the official library documentation for the pinned version.
- **Vercel Agent Skills (`vercel-labs/agent-skills`):** the repository includes React performance guidance and web-interface design/accessibility guidance intended for coding agents. The published Vercel documentation gives the Skills CLI installation form `npx skills add <owner/repo>`.

These tools belong to the developer workflow. They should not be bundled into the citizen-facing runtime or treated as replacements for code review, tests, accessibility checks or secure design.

References: [Context7 repository](https://github.com/upstash/context7); [Vercel Agent Skills repository](https://github.com/vercel-labs/agent-skills); [Vercel Agent Skills documentation](https://vercel.com/docs/agent-resources/skills).

## 6. Data prerequisites and gaps before advanced features

| Capability | Additional data or contract needed | Why it matters | Interim safe behaviour |
|---|---|---|---|
| Voice intake | Audio test corpus, language label, transcript correction, ASR confidence and audio retention rule | The supplied CSVs cannot validate speech recognition. | Typed intake always available; audio transcript is editable. Interim persistence preference is transcript text only; raw audio is transient and not stored. |
| Category confidence | Human-labelled complaint-to-category examples across languages and ambiguous cases | A model score alone is not a calibrated confidence threshold. | Configurable conservative threshold; uncertain cases request clarification or review. |
| Sensitive identity hiding | Role-to-field visibility matrix, redaction rules and allowed trace fields | One boolean flag does not define every user's access. | Use synthetic demo records for judge-visible traces; apply basic allow-listing/redaction now, fail closed for public views, and never expose exact sensitive locations. |
| RAG | Approved fields/passages, access filters, provenance and relevance labels | Historical synthetic resolution text is not authoritative policy. | Return source IDs and caveat retrieved examples. |
| Duplicate groups | Labelled duplicate/non-duplicate pairs and a permitted location precision | No coordinates or duplicate labels are supplied. | Similarity produces reviewable candidates; no destructive merge. |
| SLA predictor | Definitive SLA semantics, status/assignment/work-order event history, workload/context features and labelled outcomes | Current data is too limited for a trustworthy prospective predictor. | Rule-based deadlines and explainable warnings. |
| Recurrence model | Incident identity, reoccurrence labels and time/location evidence | Same-category complaints are not necessarily recurrence of the same incident. | Display recurring category/locality trends only with explicit uncertainty. |
| Real tool actions | Organiser-approved action schema, allowed state transitions, idempotency and mock endpoint contract | Existing directory values are placeholders. | Use internal mock adapters and visibly label results as simulated. |
| Public trace link | Visibility policy, synthetic demo records, trace redaction and access controls | A public link could expose private complaint data or prompts. | Public demo trace contains synthetic data only, with basic redaction and allow-listed fields implemented in the current prototype. |

## 7. Recommended proof-of-concept sequence for the later architecture stage

These are proposed validation spikes, not immediate coding tasks. Each spike should have a short question, a reproducible fixture, a metric, a time limit and a documented go/no-go decision.

| POC ID | Question to answer | Minimum experiment | Evidence required before adoption |
|---|---|---|---|
| POC-01 | Can a chosen speech path transcribe Marathi/Hindi/English reliably enough for citizen correction? | Compare Bhashini and IndicConformer on the same labelled audio set. | Accuracy on critical fields, latency, failure handling, infrastructure/cost and data-handling review. |
| POC-02 | Does hybrid retrieval outperform lexical-only or dense-only retrieval? | Benchmark BGE-M3/another shortlisted multilingual model plus PostgreSQL full-text against labelled queries. | Recall@k, precision@k, category filtering correctness, latency and inspectable source references. |
| POC-03 | Can duplicate candidates distinguish same incident from recurring/similar issues? | Evaluate labelled duplicate, near-duplicate and hard-negative examples using text/category/time/location fields. | Precision/recall by sensitivity and category; no forced merge; reviewer override works. |
| POC-04 | Can orchestration pause and resume safely for officer review? | Persist a workflow, pause before a sensitive action, restart the worker, then resume after authorised input. | State survives restart; current policy/role is rechecked; no action happens before approval. |
| POC-05 | Are mock actions safe under retries and duplicate event delivery? | Simulate timeout after action commit, retry with same idempotency key and replay the event. | Exactly one domain side effect; audit trail and resulting state remain consistent. |
| POC-06 | Can the event stream drive all visualisations without fabricated status? | Persist events, connect via SSE, disconnect/reconnect with last event ID and render the same run in three views. | No lost/duplicated display state after reconnect; no PII in public event payloads. |
| POC-07 | Can the evaluation system detect policy failures and semantic quality regressions? | Run deterministic, trajectory and calibrated semantic graders on a held-out scenario set. | Deterministic policy failures cannot be overruled; judge agreement is measured against human labels. |

Do not begin all seven spikes simultaneously. Stage 4 should prioritise the spikes that resolve the largest architectural uncertainty, likely persistent human review, mock-action idempotency, and multilingual retrieval/speech feasibility.

## 8. Key technical risks and mitigations

| Risk | Consequence | Mitigation to carry forward |
|---|---|---|
| LLM output is treated as an authorised decision | Unsafe closure, reassignment or disclosure | Server-side deterministic policy checks and explicit role/approval gates. |
| Workflow state is only in process memory | Restart loses a paused case or repeats work | Durable checkpointing plus authoritative domain state in the database. |
| Retried tool call repeats side effects | Duplicate work orders, notifications or status transitions | Idempotency keys, durable action records, unique constraints and retry-safe adapters. |
| RAG returns a misleading historical precedent | Wrong classification or action justified by a similar-looking case | Source provenance, hybrid retrieval evaluation and policy engine as authority. |
| Duplicate detector over-links complaints | Distinct incidents become hidden under one record | Non-destructive candidate groups, evidence display and manual correction. |
| Predictive model overclaims accuracy | Officers/citizens are misled by uncalibrated risk scores | Transparent baseline first; calibration and temporal validation before ML claims. |
| Sensitive data enters traces or public visualisations | Privacy breach and loss of trust | Application-side redaction, role-based trace access, safe synthetic public traces. |
| Pixel view implies activity that never occurred | Misleading demo and inaccurate operational understanding | Event-driven visual states only; show failures and idle/waiting states honestly. |
| External provider becomes unavailable | Intake or workflow stalls | Timeouts, retries, fallback to typed intake and a visible degraded state. |
| Coding agent uses outdated or invented API | Build breakage and subtle framework misuse | Pin versions, retrieve versioned docs, verify against vendor sources and run tests. |

## 9. Candidate technical principles

The following are candidate principles for later requirements and architecture review.

| ID | Candidate principle | Rationale | Later verification |
|---|---|---|---|
| TFP-01 | The relational grievance database is the source of truth for grievance identity and state. | Agent checkpoint state and UI state must not become competing authorities. | Integration test comparing persisted state, workflow checkpoint and API response. |
| TFP-02 | Every model-generated structured object is schema-validated before use. | Constrains hallucinated fields and invalid category/state values. | Negative tests for invalid enums, extra properties and malformed outputs. |
| TFP-03 | Policy evaluation is deterministic and server-side. | Protects sensitive-case and action rules from prompt/model override. | Adversarial tests for every hard safety invariant. |
| TFP-04 | Human approval is persisted and bound to an authenticated actor and a specific action/version. | Prevents ambiguous or stale approvals. | Approval replay, role-change and state-change tests. |
| TFP-05 | All side-effecting actions are idempotent and auditable. | Retries and network failures must not duplicate effects. | Repeated-command and timeout-after-commit tests. |
| TFP-06 | Workflow execution can pause, resume and recover after process restart. | Human review and long-running grievance workflows outlive one request. | Worker restart/resumption test. |
| TFP-07 | Historical retrieval is evidence with provenance, never policy authority. | Synthetic precedent must not override category policy. | Retrieval-grounding tests plus deterministic policy assertions. |
| TFP-08 | Duplicate detection creates reversible candidate links and preserves original grievance IDs. | False merges can conceal distinct reports and citizen updates. | Hard-negative test set and unlink/review test. |
| TFP-09 | Geographic precision is never fabricated or silently inferred. | The supplied source data has no coordinates. | Schema and API tests rejecting unsupported coordinates. |
| TFP-10 | SLA deadlines and predictive risk estimates are separate fields and services. | Exact clock semantics and predictive features are not yet settled. | Unit tests for deadlines; separate model calibration report if ML is added. |
| TFP-11 | Event records are durable and versioned; visualisations consume those events. | Enables audit, replay, reconnection and consistent views. | Event replay/reconnect integration test. |
| TFP-12 | Trace redaction occurs before telemetry leaves the application boundary. | Central masking may not be available in the chosen observability edition. | Canary PII tests against exported traces and public links. |
| TFP-13 | Hard policy/safety assertions are deterministic and cannot be overridden by an LLM judge. | Semantic scoring is not a substitute for policy enforcement. | Test harness demonstrates hard-failure precedence. |
| TFP-14 | Private acceptance tests and expected results remain outside the public repository. | Reduces the chance that implementation memorises the benchmark. | Repository/CI secret scan and independent hidden evaluation. |
| TFP-15 | Developer documentation tools are advisory and version-scoped. | Coding agents can retrieve stale or community-edited content. | PR checklist records pinned version and official-doc verification for risky APIs. |

## 10. Open technical questions

| ID | Question | Why it matters | Planned resolution |
|---|---|---|---|
| TQ-01 | What model/provider can be used within the team's budget, account limits and data-handling constraints? | **Answered provisionally:** use locally run models through Ollama, Gemini Flash on its available free tier, and Grok as candidate model/provider options. Exact model IDs, quotas, rate limits, terms and data-handling conditions remain to be checked. | Stage 4 benchmark the actual candidate models on the same task set; record latency, structured-output validity, tool-call reliability, quality, quotas and data-handling constraints. Do not send real sensitive grievance data to hosted models during the prototype. |
| TQ-02 | Is a GPU-capable deployment available for local ASR/embedding, or must the prototype use hosted inference? | **Answered provisionally:** no deployment is currently required; the application can run locally. Local Ollama models are planned, with Gemini Flash and Grok as hosted alternatives. This does not yet establish whether the team's local machine can run the selected model sizes or ASR models at acceptable latency. | Record local hardware and benchmark selected model/ASR workloads in Stage 4. Keep the runtime configurable so hosted inference can be used where deliberately chosen. |
| TQ-03 | May the citizen provide coordinates or a map pin, and what location precision is justified for each category? | **Answered with a revised interaction:** citizens should not be expected to find or manually enter coordinates. Where location is relevant, request permission to use the device's GPS/live location; provide a manual locality/address fallback when permission is denied or GPS is unavailable. The application must not silently collect location. | Define category-specific location need, consent, precision, fallback and retention in Stage 2. Test permission denial, inaccurate GPS, desktop browsers and sensitive-category location masking. |
| TQ-04 | What exact mock actions and state transitions will unseen judging scenarios exercise? | **Deferred as an organiser unknown.** The team intends to build a working prototype, not a static demo. | Define a useful, extensible set of real prototype actions and legal state transitions from the official brief. Keep external/mock adapters configurable; revise when organisers provide additional scenarios. Never claim an unexecuted action succeeded. |
| TQ-05 | What hosting limits, database services and persistent storage are available during the event? | **Answered provisionally:** the application and other services are intended to run locally, while Supabase will provide the database and storage. This means the prototype is not fully offline and depends on network access to Supabase. The user has not selected Supabase Auth or other Supabase products. | Validate Supabase Postgres, Storage, network access, quotas, access policies, backup/export and connection behaviour in Stage 4. Do not assume Supabase Auth is in scope unless separately approved. |
| TQ-06 | How will the required public observability trace be shared without exposing private or sensitive data? | **Partially answered:** a trace link will be shared with judges for the demo. The team expects later versions to add broader automatic or manual sensitive-information redaction. **Important constraint:** the current prototype must still use synthetic demo records and prevent secrets or real personal/sensitive information from entering public traces. Basic redaction and allow-listed trace fields are required now; advanced redaction can be improved later. | Build a judge-facing trace using synthetic data and a deliberately minimised payload. Test that names, phone numbers, exact locations, credentials, tokens and sensitive complaint content cannot leak into the public trace. Define more complete redaction policy in Stage 2/4. |
| TQ-07 | Does the final demo require continued operation after browser refresh, application restart or network interruption? | **Answered: yes.** The prototype should preserve meaningful workflow and grievance state across refresh/restart and handle network interruptions. | Convert this into explicit Stage 2 non-functional requirements and validate persistence, recovery and event reconnection in Stage 4. |
| TQ-08 | What language/accent distribution and audio quality should be represented in the speech acceptance set? | **Deferred.** The representative language/accent/audio test distribution is not yet defined. The team may keep only the text transcript rather than retaining raw audio. | The broader language/accent/audio test distribution remains deferred beyond the approved Stage 5 baseline. Interim design assumption: if voice intake is implemented, process audio transiently and persist the corrected text transcript only; do not persist raw audio unless explicitly approved later. |
| TQ-09 | What is the approved retention period for audio, transcripts, prompts, embeddings and traces? | **Deferred.** The current preference is to retain text rather than raw audio. This does not yet specify retention periods for transcripts, prompts, embeddings, application logs or observability traces. | Keep raw audio out of persistent storage by default. Define retention/deletion periods and data lifecycle for every persisted text/derived-data class in Stage 2/4 before using real personal data. |

## 11. Project-owner responses and current working assumptions

The following captures the project owner's answers received on 24 November 2026. These are planning inputs, not claims that the corresponding implementation has been tested.

1. **Model options:** locally run models through Ollama, Gemini Flash on its free tier, and Grok are the candidate options. The team will benchmark actual model versions and check current quotas, terms and data-handling requirements before choosing a default.
2. **Execution environment:** the project can run locally for now; deployment is not currently required. Local hardware capability still needs to be measured.
3. **Location interaction:** do not ask citizens to find coordinates. Offer an explicit GPS/live-location permission flow when location is needed, plus a manual fallback. Permission denial must not block unrelated complaint submission, and sensitive cases require stricter location visibility.
4. **Prototype intent:** build a working prototype rather than a static presentation demo. Since exact unseen judging actions are unknown, implement a coherent extensible action set grounded in the official brief and keep adapters configurable.
5. **Persistence services:** run the application locally but use Supabase for the database and storage. Treat this as a network-dependent architecture; validate database/storage access policies and availability. Supabase Auth was subsequently approved as the identity provider on 25 November 2026 (DEC-022); the user-facing sign-in method remains undecided under DEC-032.
6. **Judge-facing observability:** share a trace link with judges for the demo. Use synthetic demo data and basic redaction/allow-listed trace fields in the current prototype. More comprehensive automatic/manual redaction can be expanded in later versions, but protection against real personal data, secrets and sensitive complaint details is not deferred.
7. **Recovery expectation:** the prototype must preserve meaningful state across browser refresh, application restart and network interruption. The exact recovery behaviour and measurable targets must be written as Stage 2 NFRs.
8. **Speech test distribution:** deferred. The current preference is not to retain raw audio. If voice intake is included, the working assumption is transient audio processing with only the corrected transcript text persisted.
9. **Retention policy:** deferred. Retaining text rather than raw audio is the current preference, but retention periods for transcripts, prompts, embeddings, logs and traces remain to be specified before real personal data is used.

**Privacy and demo-data boundary:** The supplied challenge assets are synthetic. Continue using synthetic or deliberately fabricated records for public judge traces. Do not interpret “demo only” as permission to publish real personal information. Public trace content must be minimised and must not contain credentials, tokens, private prompts containing personal data, exact sensitive locations or confidential complaint details.

## 12. Research conclusion

A feasible HackFusion prototype should be built around a deterministic grievance domain model and policy layer, with AI components assisting specific bounded tasks. A persistent workflow engine can coordinate model calls and human review; a relational database can own case state and events; hybrid retrieval can search synthetic history; speech services can support multilingual intake; mock adapters can demonstrate real backend side effects; and a durable event stream can power the citizen/officer interface and agent visualisations.

The evidence does not justify committing to a fully ML-driven duplicate-merging or SLA-prediction system from the supplied CSVs. The first version should create reviewable duplicate candidates, retain unique grievance records, and explain deadline warnings using deterministic rules. More advanced predictive features require labelled, representative and time-aware data, plus calibrated evaluation.

The Stage 4 architecture baseline is approved, including FastAPI, PostgreSQL with pgvector/PostGIS where validated, LangGraph as sole orchestrator, the React/TypeScript frontend, Supabase Auth/Storage and the provider adapter boundary. Bhashini/IndicConformer, React Flow, PixiJS and Langfuse remain candidates pending version/licence/performance/data-handling POCs. Exact provider/model versions, hardware fit, event recovery and service complexity remain validation tasks; do not add infrastructure solely because it is available.

## 13. Source register

All links below were checked on **24 November 2026**. Documentation and repository contents can change; verify the exact version pinned by the project before implementation.

| ID | Source | Research use |
|---|---|---|
| T1 | [AI4Bharat — IndicConformerASR repository](https://github.com/AI4Bharat/IndicConformerASR) | Language coverage, Hindi/Marathi checkpoints, NeMo setup and repository licence statement. |
| T2 | [AI4Bharat — IndicConformer model page](https://ai4bharat.iitm.ac.in/areas/model/ASR/IndicConformer/) | Model setup and inference workflow. |
| T3 | [Bhashini — API documentation](https://tts.bhashini.ai/openapi/ui/) | Available ASR, normalisation, translation, transliteration and TTS APIs. |
| T4 | [pgvector — README and documentation](https://github.com/pgvector/pgvector) | Exact/approximate vector search, HNSW, IVFFlat and hybrid search with PostgreSQL full-text search. |
| T5 | [BAAI BGE-M3 — Hugging Face model card](https://huggingface.co/BAAI/bge-m3) | Multilingual dense, sparse and multi-vector retrieval capabilities. |
| T6 | [LangGraph — persistence](https://langchain-ai.github.io/langgraph/cloud/concepts/threads/) | Thread-scoped checkpoints, durable checkpointers and long-term stores. |
| T7 | [LangGraph — interrupts and human-in-the-loop](https://langchain-ai.github.io/langgraph/concepts/human_in_the_loop/) | Pausing, checkpointing and resuming execution after external input. |
| T8 | [Temporal — durable execution](https://docs.temporal.io/durable-execution) | Workflow progress recovery, event history, retries and timeout behaviour. |
| T9 | [FastAPI — Server-Sent Events](https://fastapi.tiangolo.com/tutorial/server-sent-events/) | SSE support, `Last-Event-ID` reconnection and event-stream behaviour. |
| T10 | [React Flow — Building a Flow](https://reactflow.dev/learn/concepts/building-a-flow) | React node/edge/viewport rendering model and `@xyflow/react` package. |
| T11 | [PixiJS v8 — Events](https://pixijs.com/8.x/guides/components/events) | Pointer/event model for interactive canvas visualisation. |
| T12 | [Langfuse — Evaluation overview](https://langfuse.com/docs/evaluation/overview) | Offline datasets/experiments and online evaluation workflow. |
| T13 | [Langfuse — LLM-as-a-Judge](https://langfuse.com/docs/evaluation/evaluation-methods/llm-as-a-judge) | Rubric-based semantic evaluation and calibration against human labels. |
| T14 | [Langfuse — Datasets](https://langfuse.com/docs/evaluation/experiments/datasets) | Reusable test inputs and expected outputs for repeatable experiments. |
| T15 | [Langfuse — Data masking](https://langfuse.com/self-hosting/security/data-masking) | Client-side pre-transmission masking and Enterprise-only server-side ingestion masking. |
| T16 | [Hypothesis — property-based testing](https://github.com/HypothesisWorks/hypothesis/) | Generated edge cases and counterexample-driven testing for Python. |
| T17 | [Context7 — repository](https://github.com/upstash/context7) | Version-specific documentation retrieval for coding agents and documented setup caveat. |
| T18 | [Vercel — Agent Skills repository](https://github.com/vercel-labs/agent-skills) | React performance and web UI guideline skills for coding agents. |
| T19 | [Vercel — Agent Skills documentation](https://vercel.com/docs/agent-resources/skills) | Skills installation and supported agent workflow. |

## 14. Review and approval record

| Review item | Status | Notes |
|---|---|---|
| Technical feasibility summary | Approved | Project owner approved Part 3 on 25 November 2026. |
| Candidate technology assessment | Approved as research only | No final stack or licence selection is frozen by this approval. |
| Data prerequisites and risks | Approved | Continue checking for authoritative organiser updates. |
| POC sequence | Approved for Stage 4 planning | Prioritise only the POCs that resolve material architectural uncertainty. |
| Candidate technical principles TFP-01–TFP-15 | Approved as planning principles | Translate them into architecture constraints and tests. |
| Open questions TQ-01–TQ-09 | Approved dispositions | TQ-01–TQ-07 have provisional answers; TQ-08–TQ-09 remain deferred. See Section 10 for dispositions. |
| Approval | Approved 25 November 2026 | Research baseline approved; candidate technologies and open decisions remain subject to later validation. |

---

**Document status:** Approved research baseline as of 25 November 2026. Approval accepts the feasibility findings, candidate comparisons, technical principles and POC sequence; it does not freeze a technology stack. Stage 6 was subsequently approved under DEC-033, authorising implementation to begin under the M0–M8 roadmap.
