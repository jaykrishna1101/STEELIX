# Stage 4 — System Architecture and Technical Design

**Project:** HackFusion 4 — Agentic Grievance Redressal Platform  
**Document type:** System architecture baseline, component design, data design, API/event design and security architecture  
**Status:** Fully approved 25 November 2026 (DEC-026 through DEC-029)  
**Prepared:** 25 November 2026  
**Inputs:** Stage 0 research Parts 1–3 (approved); Stage 1 charter (fully approved 25 November 2026); Stage 2 requirements and Stage 3 workflows (approved); project-owner architecture answers and follow-up approvals recorded in Section 14  
**Implementation status:** Architecture planning only. This document does not authorise feature implementation.

---

## 1. Purpose and decision boundaries

This document converts the approved product requirements and workflows into a buildable technical design. The project owner approved the overall architecture baseline, including modular-monolith topology, Supabase Auth as the identity provider, private photo/PDF evidence storage, model-provider data-egress safeguards, deterministic non-sensitive auto-resolution to `RESOLVED`, a separate `CLOSED` step, and the other component/API/event/security recommendations. The user-facing sign-in method remains intentionally undecided. The project owner approved the department-specific working-day SLA default and the LangGraph-first dependency boundary on 25 November 2026. Proof-of-concept validation remains a required implementation-readiness gate.

The architecture is intentionally a **modular monolith with a durable workflow worker**, not a collection of independently deployed microservices. The team is building a local-first working prototype with Supabase providing the persistent database and storage services. Supabase Auth and private photo/PDF evidence uploads are approved. Exact model versions, embedding model, speech provider and detailed retention periods remain subject to proof-of-concept and Stage 5 validation.

### 1.1 Evidence labels

- **Approved input:** a requirement or direction explicitly approved by the project owner.
- **Recommended baseline:** the architecture recommendation in this document; approval is still required.
- **Candidate:** a technology or provider to benchmark before selection.
- **Open decision:** a choice that requires the project owner's answer or organiser clarification.
- **Deferred:** explicitly held for a later stage and not to be silently treated as decided.

### 1.2 Architecture invariants

1. Supabase Postgres is the persistent source of truth for grievance, workflow, assignment, incident, audit and execution state.
2. The browser never receives a Supabase secret/service-role key, model API key, database password or other privileged credential.
3. The FastAPI backend is the only application gateway for business operations and agent tools. The frontend does not directly perform privileged business writes.
4. Deterministic domain services enforce category policy, identity hiding, role permissions, status transitions, sensitive-case controls, SLA calculations and tool allow-lists. An LLM can propose; it cannot authorise.
5. A grievance retains its own stable ID and history even when linked to a shared incident.
6. Every consequential action is committed with a durable audit/event record or an explicit failure record. An API/UI success message requires confirmed durable persistence.
7. Sensitive records and precise location data are kept separate from public projections, routine agent events and exported traces.
8. Model/provider choice is replaceable behind one interface. Exact models are selected only after equivalent tests on the team's hardware and current provider accounts.
9. Workflow and event state must be recoverable after local process restart and temporary Supabase network interruption. No in-memory-only queue is authoritative.
10. No real government service or placeholder endpoint from the challenge data is contacted.

## 2. Recommended system shape

### 2.1 Architecture style

Use a **single repository, single frontend application, single FastAPI application, and a separate worker process from the same backend codebase**. Keep domain modules separate inside the backend so that a later deployment split is possible without starting with distributed-system complexity.

The frontend calls the FastAPI API. FastAPI validates the caller and input, invokes application/domain services, and accesses Supabase using a controlled server-side data-access layer. Agent workflows call explicitly registered tools that invoke domain services; agents do not receive arbitrary SQL, arbitrary network access, or direct provider credentials.

### 2.2 System context diagram

```mermaid
flowchart LR
    Citizen[Citizen Browser]
    Officer[Officer / Supervisor Browser]
    Judge[Judge Demo View]
    UI[React + TypeScript + Vite UI]
    API[FastAPI Application]
    Worker[Durable Workflow Worker]
    Auth[Supabase Auth: sign-in method undecided]
    PG[(Supabase PostgreSQL\nsource of truth)]
    Storage[(Supabase Storage\nprivate bucket - purpose TBD)]
    Ollama[Ollama Local Runtime]
    Gemini[Gemini Flash API]
    Grok[Grok API]
    Trace[Observability / Trace Export]

    Citizen --> UI
    Officer --> UI
    Judge --> UI
    UI <--> API
    API <--> Auth
    API <--> PG
    API <--> Storage
    Worker <--> PG
    Worker --> API
    API --> Ollama
    API --> Gemini
    API --> Grok
    API --> Trace
```

The diagram shows candidate paths, not a decision to enable every provider or use every integration. The judge view receives only synthetic, allow-listed information. In the approved local setup, the frontend, FastAPI application and worker run on the development machine; Supabase services are remote unless the team deliberately uses the Supabase local stack for development/tests.

### 2.3 Runtime components

| Component | Responsibility | Recommended implementation | Decision status |
|---|---|---|---|
| Citizen/officer web client | Intake, draft correction, GPS permission, case tracking, officer queue, incident review, dashboards and agent visualisations. | React + TypeScript + Vite; Tailwind already appears in project planning. | Recommended baseline; versions to pin during Stage 5/implementation setup. |
| API gateway | Authentication/identity validation, request validation, authorisation, rate limits, API contracts and error mapping. | FastAPI + Pydantic. | Recommended baseline. |
| Application/domain layer | Grievance lifecycle, category policy, assignments, incident links, SLA, work orders, audit and repository access. | Python modules with explicit interfaces and service boundaries. | Recommended baseline. |
| Workflow orchestrator | Coordinate extraction, retrieval, duplicate candidate generation, human handoffs and safe action sequences. | LangGraph is the approved primary orchestration runtime; deterministic domain services remain outside the graph as authoritative policy/action services. | Approved architecture; prove persistence/recovery in POC. |
| Durable worker | Claim pending workflow jobs, continue interrupted runs, execute scheduled SLA scans and process outbox events. | A separate Python process using Supabase Postgres job/lease tables. No Redis or external queue for the first version. | Recommended baseline. |
| Primary database | Persist all canonical application and workflow state. | Supabase PostgreSQL. | Project-owner selected. |
| Vector and geographic search | Store embeddings and calculate geographic proximity where location exists and use is allowed. | Supabase pgvector and PostGIS extensions. | Approved direction; verify extension availability and query design in POC. |
| Object storage | Store approved photo/PDF evidence files, not raw voice recordings by default. | Supabase Storage with a private bucket and grievance-scoped policies. | Approved; exact limits/scanning implementation validated in POC/Stage 5. |
| Local model runtime | Run model inference locally where feasible. | Ollama. | Candidate provider selected for evaluation, not model/version. |
| Hosted model adapters | Optional inference fallback/comparison. | Gemini Flash free tier and Grok API. | Candidate providers; data-sharing guardrails apply. |
| Live execution UI | Present real execution events and workflow progression. | Persisted event log + FastAPI Server-Sent Events (SSE); React Flow and PixiJS as UI candidates. | Approved SSE/event direction; visual libraries remain candidates for versioned POC. |
| Observability | Record run metadata, durations, tool results and safe trace links. | Structured app logs and a trace adapter; Langfuse remains a candidate. | Candidate; public export must be synthetic and redacted. |

## 3. Frontend architecture

### 3.1 Feature boundaries

Organise the React application by product capability rather than by UI widget:

- `citizen-portal`: language selection, text/voice transcript input, complaint draft, GPS consent/confirmation, submission receipt, status tracking and dispute.
- `grievance-management`: officer work queue, case detail, assignment, transition approvals, work-order actions, evidence and audit history.
- `supervisor-dashboard`: jurisdiction-scoped queue, SLA watchlist, recurrence and incident overview.
- `incident-intelligence`: related-case candidates, signal explanation and human-approved incident membership.
- `agent-operations`: Pixel Workspace, workflow graph, execution timeline and replay.
- `shared`: authenticated API client, typed DTOs, error states, accessibility primitives, locale resources and safe formatting.

Keep model prompts, category policy and authorisation logic out of the browser. The frontend may display policy outcomes supplied by the backend but must not make final policy decisions.

### 3.2 GPS interaction

Use the browser Geolocation API only after the user explicitly chooses the location action and sees a purpose explanation. The captured device location is only a candidate incident location until the citizen confirms it. Record location source, accuracy, capture time and confirmation state. On denial, unavailable GPS or unsupported device, offer locality/address/landmark entry; do not ask citizens to discover or type coordinates.

Use `localhost` during local development. Browser geolocation is restricted to secure contexts in modern browsers, with localhost treated as a trustworthy development origin. A future hosted site must use HTTPS. A map renderer such as MapLibre GL JS is a candidate for preview/confirmation; the actual tile and geocoding provider is not selected. Do not assume that browser geolocation provides reverse-geocoded locality names.

### 3.3 Client-side persistence and degraded states

The server database remains authoritative. The browser may retain an explicitly unsent draft in IndexedDB so a refresh does not destroy work. Label such content `LOCAL_DRAFT / NOT_SUBMITTED`; never display a grievance ID or confirmed state until the server write is confirmed. Do not queue a series of non-idempotent officer commands in the browser while offline. On reconnect, reconcile using a stable client-generated submission/idempotency key and fetch server state before retrying.

## 4. Backend architecture

### 4.1 Module structure

The planned backend module boundaries are:

```text
backend/app/
  api/             # versioned FastAPI routers and request/response DTOs
  core/            # settings, logging, auth context, errors, limits
  domain/          # entities, state machine, domain events and policy contracts
  services/        # intake, classification, routing, RAG, incidents, SLA, audit
  agents/          # narrow LLM-facing nodes and provider-independent prompts
  workflows/       # graph definitions, durable job handlers and recovery
  repositories/    # typed persistence interfaces and Supabase/Postgres adapters
  integrations/    # Ollama, Gemini, Grok, ASR and observability adapters
  events/          # event schemas, outbox, SSE publication and replay
  jobs/            # worker loop, leases, retries and periodic monitors
```

Do not create separate microservices for each agent. All domain writes pass through application services and repository transactions. Agent nodes receive narrow input DTOs and return typed recommendations; they do not hold database credentials.

### 4.2 Agent and deterministic-service responsibilities

| Workflow capability | AI/agent responsibility | Deterministic service responsibility | Human control |
|---|---|---|---|
| Intake extraction | Convert the citizen's text or corrected transcript into a structured draft; identify missing fields. | Validate schema, field lengths, allowed category IDs and required data; persist only after citizen confirmation. | Citizen edits and confirms. |
| Classification | Recommend category/subcategory and provide short evidence-based explanation. | Resolve authoritative category master row, sensitivity, department, SLA and auto-action eligibility. | Officer review if uncertain or required by policy. |
| Policy enforcement | No autonomous policy authority. | Apply hard safety invariants, permissions and state-transition rules. | Human review for restricted/ambiguous cases. |
| Historical retrieval | Form search query and summarise retrieved supporting cases. | Filter authorised corpus, return source IDs, similarity metadata and provenance; do not treat retrieval as policy. | Officer interprets evidence. |
| Related cases | Suggest candidate matches and explain semantic similarity. | Apply time/geo bounds, candidate thresholds, negative constraints and relation integrity. | Authorised officer confirms/unlinks incident relation. |
| SLA and recurrence | Optionally summarise risk signals. | Calculate actual due/overdue state; generate configured threshold alerts and reproducible baseline risk indicators. | Officer/supervisor decides escalation/action. |
| Action execution | Request a typed approved tool action. | Re-check identity, role, target, transition, category policy, idempotency and approval before committing. | Human approval where required. |
| Citizen communication | Draft a multilingual status explanation. | Select allowed template, ensure field visibility and persist notification/outbox item. | Officer approves sensitive or non-routine messaging as configured. |

The policy service is not an LLM agent. It is ordinary backend code with tests. No agent may call a generic `execute_sql`, arbitrary URL fetch, arbitrary webhook, shell, or unrestricted storage operation. For an eligible non-sensitive auto-resolution path, the graph may request a registered action, but only the deterministic policy/state-transition service can set `RESOLVED` after verifying category eligibility, all required action results and audit persistence. No graph node can set `CLOSED` autonomously.

### 4.3 LangGraph and LangChain boundary

**Recommended project pattern: LangGraph is the only workflow orchestration runtime. Use selected LangChain components where they provide useful model/message/prompt/tool integration abstractions, but do not run a second LangChain agent loop alongside LangGraph for the same workflows.**

The two projects solve related but different layers. Current LangChain documentation describes LangGraph as the low-level runtime for explicit state/control flow, durable execution, streaming and human-in-the-loop; it also states that LangGraph does not require LangChain. LangChain provides higher-level agent abstractions, the standard `create_agent` loop, middleware and model/tool integrations. LangChain's current `create_agent` is built on LangGraph, so using both packages is technically compatible, but adopting both orchestration abstractions would add unnecessary overlap for this platform. See the official [LangGraph overview](https://docs.langchain.com/oss/python/langgraph/overview) and [LangChain OSS stack overview](https://www.langchain.com/oss-overview).

Use LangGraph `StateGraph`/workflow primitives for the explicit grievance lifecycle: intake extraction, validation, retrieval, candidate generation, policy checks, approval interrupts, action execution, event emission and recovery. Deterministic policy checks and domain services remain ordinary tested Python services invoked by graph nodes. They are not delegated to a free-running agent.

Use `langchain-core` types or selected provider integration packages only when they reduce adapter code or provide a well-supported integration for the chosen provider. For Ollama, Gemini or Grok, use either a verified LangChain integration or the provider's official SDK behind the same internal `ModelProvider` interface. Do not let a LangChain-specific message/response type leak into domain entities, database schemas or public API contracts. Avoid adding the full `langchain` high-level agent framework and `create_agent` to the first dependency set unless a later isolated use case clearly needs its middleware/agent-loop abstraction.

This is not a requirement to install both full framework stacks. The implementation should start with LangGraph plus the smallest integration dependencies that the Stage 5/6 version check and POC demonstrate are necessary. Pin versions and test provider feature parity before choosing integration packages.

### 4.4 Workflow execution and state durability

Use one persisted `workflow_run` per logical workflow execution. A run records its subject grievance, workflow type/version, current step, state, attempt count, timestamps, correlation ID and failure classification. Store LangGraph checkpoints in persistent PostgreSQL using a supported Postgres checkpointer; never use an in-memory saver for restart-recovery acceptance. Keep checkpoint state minimised and separate from the immutable audit log. Keep checkpoints and audit history distinct: a checkpoint is resumable execution state; an audit event is an immutable record of a consequential domain action.

A durable `workflow_jobs` table acts as the first-version job queue. The worker claims jobs transactionally, sets a lease/heartbeat, runs a bounded step, records the result and releases or completes the lease. On restart, it can reclaim expired leases and resume from the last safe checkpoint. Retries use bounded exponential backoff and an idempotency key. Exhausted retries move to a visible failed/review queue; they do not disappear.

Do not use FastAPI in-memory background tasks as the only persistence mechanism for P0 workflows. In-memory tasks may be used only for short, non-critical work whose loss is acceptable.

## 5. Model and provider gateway

### 5.1 Adapter contract

All language-model calls go through one provider interface, such as:

```python
class ModelProvider(Protocol):
    async def generate_structured(
        self,
        *,
        task: str,
        messages: list[Message],
        response_schema: dict[str, object],
        model_config: ModelConfig,
        timeout_seconds: float,
    ) -> StructuredModelResult: ...
```

The adapter returns parsed output plus provider/model identifier, latency, usage metadata when available, finish status and a validation result. The application validates the response again with Pydantic; provider-side JSON/schema mode is not a security boundary.

Implement adapters for Ollama, Gemini and Grok behind the interface, but enable only the provider(s) selected after POC. Avoid hardcoding exact model names in application business logic. Pin exact model identifiers in configuration and record them in every run.

### 5.2 Data-routing and privacy rule

**Required safe default:** Ollama is the default destination for any future non-synthetic personal or sensitive complaint content, provided the chosen model runs locally and no remote Ollama/cloud relay is configured. Gemini Flash free tier and Grok are restricted to synthetic, public or deliberately redacted test content unless the project owner separately approves a reviewed data-handling arrangement.

This is important because Google's Gemini API pricing documentation states that Free-tier content may be used to improve Google products, while Paid-tier content is not used for that purpose. xAI's API security documentation states that API inputs and outputs are stored by default for 30 days, although they are not used for training without explicit permission. Provider terms and settings can change; re-check before enabling live data. Do not send real complainant identity, contact details, precise location, raw complaint narrative from a sensitive category, attachments, credentials or secrets to those hosted candidates by default.

Apply a pre-provider data minimisation/redaction layer, not only post-response redaction. A failed redaction check must block the external request and fall back to local processing or human handling. Provider adapters must have timeouts, bounded retries, quotas, circuit-breaker/degraded states and explicit opt-in configuration.

### 5.3 Model usage policy

| Task | Model usage | Required validation |
|---|---|---|
| Complaint draft extraction | Candidate local or hosted provider, depending on content classification. | Strict schema, language/source-text preservation, missing-field handling and citizen correction. |
| Category suggestion | Candidate provider may recommend only. | Category ID must exist in current master; deterministic policy service controls downstream behaviour. |
| RAG answer/recommendation | Candidate provider may summarise retrieved evidence. | Cite source grievance IDs and distinguish historical examples from facts. |
| Duplicate similarity | Embedding model plus deterministic temporal/geospatial/category filters. | Calibrate same-incident vs hard-negative test set; no auto-link. |
| SLA risk | Deterministic baseline first; optional model only after evidence. | Actual overdue status is calculated from due date, not model output. |
| Consequential tool action | Model can request a registered typed tool. | Server performs independent authorization, policy and state checks before execution. |

## 6. Data architecture

### 6.1 Storage principles

- Supabase PostgreSQL is the canonical store for application state, reference data, events and workflow checkpoints.
- Supabase Storage is the chosen object-storage service for approved citizen/officer photo and PDF evidence attachments. Use private buckets only, grievance-scoped authorisation, short-lived signed access and deletion/audit support. Raw audio is not stored by default.
- Preserve the original synthetic challenge CSV files unchanged under `data/source/`; import them into separate normalized reference/history tables.
- Use explicit `created_at`, `updated_at`, `created_by`, `source`, `data_origin` and version fields where relevant.
- Use UUIDs for internal primary/foreign keys and a distinct human-readable grievance reference. Do not expose sequential database keys.
- Store time in UTC (`timestamptz`) and convert to the configured local timezone only for display and SLA calculations.
- Treat location as sensitive data: separate exact point and identifying details from ordinary grievance projections.
- Persist approved text transcript, not original voice file, by default.

### 6.2 Logical entity catalogue

This is a logical model; final SQL columns, constraints and indexes will be written as migrations during Stage 6 implementation preparation and validated through Stage 5 POCs.

| Entity / table group | Main purpose | Important relationships and constraints |
|---|---|---|
| `category_master` | Normalised copy of official category master. | Stable `category_id`; validate all flags and department references; seed/import version recorded. |
| `department_directory` | Normalised synthetic department directory. | Stable `department_id`; all contacts/webhooks remain marked demo/non-operational. |
| `historical_grievances` | Immutable imported synthetic history for RAG/evaluation. | Preserve original `grievance_id`, `data_origin`, source row and provenance; never merge into live grievances. |
| `profiles` | Link authenticated identity to application role and profile attributes. | Role is server-controlled, not user-editable metadata; jurisdiction and assignment scope explicit. |
| `grievances` | Canonical current grievance record and citizen-safe operational fields. | One stable UUID and public reference per submission; category/dept foreign keys; status controlled by transition service. |
| `grievance_private_details` | Restricted identity/contact fields and exact incident location. | One-to-one with grievance; separate permissions and audit access; exact point in PostGIS `geography(Point,4326)` where enabled. |
| `grievance_events` | Append-only status and domain history. | Many per grievance; actor, from/to state, reason code and timestamp; no destructive history edits. |
| `assignments` | Department/officer assignment history. | Many per grievance; effective timestamps and acting user. |
| `incidents` and `incident_grievance_links` | Root issue and human-approved related grievance membership. | Many-to-many; link source, confidence/signal summary, reviewer, accepted/rejected/unlinked state; every grievance remains independent. |
| `work_orders` | Persisted prototype work requests. | Link to grievance, department, creator and status; simulated only; no external dispatch. |
| `sla_calendars` / `department_sla_calendar_assignments` | Department-specific working-day schedules, weekly workdays, timezone and holiday sets. | Version calendars; ordinary Maharashtra administrative offices default to Mon–Fri, but exempt/essential services must map to a distinct approved calendar. |
| `sla_deadlines` / `sla_evaluations` | Configured due date, current state and risk snapshots. | Store category SLA value, calendar ID/version, start timestamp, calculation timestamp and explicit overdue vs predicted risk. |
| `workflow_jobs` | Durable work queue and leases. | Idempotency key, attempt count, lease, next retry and terminal state. |
| `workflow_runs` / `workflow_checkpoints` | Durable agent/workflow execution progress. | Workflow version and grievance reference; checkpoint data protected and minimised; no private chain-of-thought. |
| `execution_events` | Sanitised events for timeline, graph, Pixel Workspace and replay. | Versioned, append-only, correlated; safe payload allow-list only. |
| `audit_events` | Audit trail for consequential domain action and access to sensitive details. | Actor, action, target, policy version, result and timestamp; append-only application interface. |
| `outbox_events` | Reliable publication after DB commit. | Written in same transaction as domain change; publisher retries and marks delivery. |
| `historical_case_embeddings` | Vector representation of synthetic history for RAG. | Store model ID/version and dimensions; keep text source linkage and re-embed versioned. |
| `evidence_attachments` | Optional metadata for private Storage objects. | Keep storage object key, owner, MIME, size, scan state, visibility and retention metadata. Do not store raw audio. |

### 6.3 Data relationships

```mermaid
erDiagram
    CATEGORY_MASTER ||--o{ GRIEVANCES : classifies
    DEPARTMENT_DIRECTORY ||--o{ GRIEVANCES : routes_to
    DEPARTMENT_DIRECTORY ||--o{ DEPARTMENT_SLA_CALENDAR_ASSIGNMENTS : uses
    SLA_CALENDARS ||--o{ DEPARTMENT_SLA_CALENDAR_ASSIGNMENTS : configures
    PROFILES ||--o{ GRIEVANCES : submits
    GRIEVANCES ||--|| GRIEVANCE_PRIVATE_DETAILS : protects
    GRIEVANCES ||--o{ GRIEVANCE_EVENTS : records
    GRIEVANCES ||--o{ ASSIGNMENTS : assigned
    GRIEVANCES ||--o{ WORK_ORDERS : produces
    GRIEVANCES ||--o{ EVIDENCE_ATTACHMENTS : may_have
    INCIDENTS ||--o{ INCIDENT_GRIEVANCE_LINKS : groups
    GRIEVANCES ||--o{ INCIDENT_GRIEVANCE_LINKS : linked_to
    GRIEVANCES ||--o{ SLA_EVALUATIONS : monitored_by
    GRIEVANCES ||--o{ WORKFLOW_RUNS : processed_by
    WORKFLOW_RUNS ||--o{ EXECUTION_EVENTS : emits
    GRIEVANCES ||--o{ AUDIT_EVENTS : audited
    HISTORICAL_GRIEVANCES ||--o{ HISTORICAL_CASE_EMBEDDINGS : embedded
```

### 6.4 Geographic and vector search

Enable PostGIS in a dedicated Supabase extension schema if the POC confirms it is available. Keep exact coordinates only in the restricted location table; store derived coarse locality fields separately for ordinary dashboards. Use PostGIS distance/bounds for candidate generation, not as proof that two complaints describe the same event. A missing location is `unknown`, not zero or an inferred coordinate.

Enable pgvector for synthetic historical-case embeddings. Start with exact similarity search for the 800-row seed corpus. Combine lexical/full-text search with semantic similarity and metadata filters. Only add HNSW/IVFFlat indexes after performance testing demonstrates a need. Persist embedding model/version and dimensions so an embedding model change cannot silently mix incompatible vectors.

### 6.5 SLA calendar and deadline convention

**Recommended default for this Maharashtra-oriented prototype: working days, not calendar days.** Two Government of Maharashtra department pages describe a grievance resolution target of 21 working days, including the Rural Development & Panchayat Raj Department and the Divisional Commissioner Office, Chhatrapati Sambhajinagar. Another department page describes 21 days without specifying “working,” so published departmental wording is not perfectly uniform. The Maharashtra Right to Public Services Act is a separate framework for notified public services with service-specific stipulated limits; it must not be confused with a universal grievance SLA. References are in Section 17.

The Government of Maharashtra General Administration Department GR dated 24 February 2020 establishes a five-day week for the covered state government offices, with Saturdays and Sundays as holidays. The same GR expressly excludes specified essential-service offices and examples including police, fire brigade, government hospitals and sanitation workers. Therefore a single statewide Monday–Friday calendar must not be applied blindly to every department or service.

For the prototype, implement the following policy:

1. Read the category's `sla_days` from the authoritative category master; do not replace category-specific values with a universal 21-day value.
2. Interpret `sla_days` as a count of working days using the calendar mapped to the responsible department/category. The default calendar for ordinary administrative departments is Monday–Friday, excluding Saturday, Sunday and the configured Maharashtra public holidays.
3. Departments/services falling under a different operational schedule must receive a separate calendar profile. The calendar assignment is configuration, not an inference made by an LLM.
4. Calculate and persist the due timestamp from the server-accepted grievance submission time, in `Asia/Kolkata`, with the calendar ID/version and calculation inputs recorded for reproducibility. Store timestamps in UTC and render local time to users.
5. Do not pause, reset or restart the formal SLA clock for reassignment, duplicate linking or routine status changes. A pause may be implemented only when a documented category/organiser policy explicitly authorises it.
6. Critical/public-safety categories also receive a separate elapsed-time operational acknowledgement/escalation timer that runs 24×7. A working-day resolution calendar must never suppress an urgent safety alert while an office is closed.
7. Load holidays from a versioned, reviewed state holiday calendar rather than hardcoding a permanent list. Keep calendar rules editable and test leap years, weekends, year boundaries, declared holidays, department exceptions and daylight/timezone boundaries.

This is a prototype convention based on publicly documented Maharashtra practice, not a claim that every category or public authority is governed by the same statutory deadline. The project owner must confirm this default; organiser/category-specific instructions override the prototype assumption.


## 7. API architecture and contract conventions

### 7.1 API principles

- Prefix application APIs with `/api/v1`.
- Use Pydantic request/response models and strict enums for statuses, actions, category references and event types.
- Return a stable machine-readable error envelope with `code`, `message`, `correlation_id` and safe field-level validation details.
- Require authorization for every protected resource lookup and mutation; check both object ownership and field visibility.
- Use an `Idempotency-Key` for grievance submissions and side-effecting officer commands. Store the key with operation type, actor, resource and final result; reject a key reused for a different payload.
- Use pagination, bounded result counts, maximum text/file sizes and request timeouts.
- Do not accept arbitrary callback URLs, SQL, storage bucket paths or model tool names from the caller.
- Generate an OpenAPI description from FastAPI and test it as a contract.

### 7.2 Proposed endpoint catalogue

| Method and path | Purpose | Key gate |
|---|---|---|
| `POST /api/v1/intake/drafts` | Extract/validate a structured draft from citizen text. | Rate limit; provider data classification; return editable draft only, not a submitted grievance. |
| `POST /api/v1/intake/transcriptions` | Optional transient transcription adapter. | Audio size/MIME/duration limit; no raw audio persistence by default; consent and deletion after processing. |
| `POST /api/v1/grievances` | Confirm and persist a grievance. | Citizen confirmation, idempotency, category validation and durable commit. |
| `GET /api/v1/grievances/{grievance_id}` | Read a grievance. | Ownership/jurisdiction check and field-level projection. |
| `GET /api/v1/grievances/{grievance_id}/events` | Read permitted grievance history. | Ownership/jurisdiction and sensitive field visibility. |
| `POST /api/v1/grievances/{grievance_id}/attachments` | Request an authorised upload slot for photo/PDF evidence and create pending metadata. | Authenticated owner/officer, grievance scope, file type/size allow-list, rate limit and upload idempotency. |
| `POST /api/v1/attachments/{attachment_id}/complete` | Verify upload completion and attach the object to the grievance. | Server checks object key, signature/MIME, scan state and access metadata before marking it available. |
| `GET /api/v1/attachments/{attachment_id}/download` | Obtain short-lived access to an approved evidence object. | Grievance ownership/jurisdiction, field-level permission and private bucket only. |
| `POST /api/v1/grievances/{grievance_id}/disputes` | Dispute a resolution/reopen. | Ownership, transition rule and idempotency. |
| `GET /api/v1/officer/queue` | Fetch assigned/permitted work queue. | Officer identity and jurisdiction/assignment scope. |
| `POST /api/v1/grievances/{grievance_id}/assignments` | Assign/reassign a case. | Role, scope, policy and audit checks. |
| `POST /api/v1/grievances/{grievance_id}/transitions` | Request an allowed state transition. | State-machine and approval check; no arbitrary status patch. |
| `POST /api/v1/grievances/{grievance_id}/work-orders` | Create a simulated work order. | Typed allow-listed command and idempotency. |
| `GET /api/v1/grievances/{grievance_id}/related-candidates` | Return explainable related-case candidates. | Visibility-filtered candidate list; no automatic incident link. |
| `POST /api/v1/incidents/{incident_id}/links` | Confirm/unlink related grievances. | Authorised human reviewer and audit reason. |
| `GET /api/v1/sla/summary` | Return role-scoped SLA workload/risk view. | Role/jurisdiction scope; distinguish due/overdue from predicted risk. |
| `GET /api/v1/agent-runs/{run_id}` | Read safe run state and execution summary. | Operator/judge scope and safe projection. |
| `GET /api/v1/events/stream` | Stream permitted execution/status events over SSE. | Authenticated, scope-filtered stream; replay from event cursor. |
| `GET /health/live` and `/health/ready` | Process and dependency health. | Do not expose secrets, SQL, host detail or sensitive configuration. |

The endpoint names are proposed contracts, not implemented routes. Final request/response schemas belong in `contracts/api/` after approval.

## 8. Event, audit and real-time architecture

### 8.1 Transactional event pattern

When a domain action changes a grievance, write the state change, domain history, audit record and outbox item within the same database transaction. An outbox publisher reads committed outbox rows and emits minimised `execution_events` or notification records. If publication fails, the outbox remains retryable. Consumers must tolerate duplicate delivery and use event IDs for deduplication.

Do not treat an SSE delivery as a database commit. The database record is authoritative; the browser can reconnect and request events after its last seen event ID.

### 8.2 Event envelope

Each event follows a versioned envelope:

```json
{
  "event_id": "uuid",
  "event_type": "grievance.status_changed",
  "schema_version": 1,
  "aggregate_type": "grievance",
  "aggregate_id": "uuid",
  "correlation_id": "uuid",
  "causation_id": "uuid-or-null",
  "occurred_at": "2026-11-25T12:00:00Z",
  "actor": { "kind": "officer|citizen|agent|system", "id": "opaque-id" },
  "payload": { "from_status": "ASSIGNED", "to_status": "IN_PROGRESS" }
}
```

This is a shape example, not a final JSON Schema. The production schema must use explicit actor and status enums. `payload` must contain only allow-listed, non-sensitive operational fields. Never include raw prompts, chain-of-thought, full complaint text, contact details, exact coordinates, credentials or provider keys.

### 8.3 SSE and UI visualisations

Use FastAPI SSE as the first implementation candidate. Persist execution events before publishing them. The frontend reconnects using the last received event ID, then requests/replays any gap. Events are filtered for the authenticated user's permissions before streaming. If a gap is too large, the client fetches the latest aggregate/run snapshot and resumes.

The workflow graph, execution timeline and Pixel Workspace render the same event stream with different projections. Pixel states should be discrete states derived from real job events (idle, queued, working, waiting-for-human, succeeded, failed); they must never generate fictional activities.

## 9. Security and privacy architecture

### 9.1 Identity and authorisation

**Approved option:** Supabase Auth for citizen and staff identity, with trusted server-managed roles and Row Level Security (RLS) on all exposed tables. The API validates the caller's Supabase-issued access token; trusted role claims/assignments come from server-managed metadata or a protected roles table, not user-editable profile metadata. Supabase Auth is the provider choice only: the user-facing sign-in method (OTP, password or another supported flow) remains intentionally undecided and must not be assumed during implementation. The approved role groups are citizen, officer, supervisor/coordinator and prototype operator; judge access is limited to synthetic demo projections. The detailed role-to-action, role-to-field and jurisdiction matrix must be tested in Stage 5.

Every request must pass both function-level authorisation and resource/field-level authorisation. A citizen can access only their own records; an officer only assigned or jurisdiction-permitted records; a supervisor only their operational scope; judge access only synthetic demo views. Role labels alone do not grant unrestricted access to sensitive identity fields.

Enable RLS and grants for each exposed table; create per-operation policies and automated allow/deny tests. Never assume that creating a policy removes existing grants. Supabase secret/service-role keys bypass RLS and must never be present in browser assets. Prefer request-scoped user JWTs for user operations. If a privileged server key is required for a trusted maintenance or worker action, isolate it server-side, make the code path narrow, log its use and independently enforce the domain authorization policy.

### 9.2 Sensitive fields and location

Separate private identity/contact/exact-location data from ordinary grievance fields. Apply row-level and field-level checks at the API layer and database layer. Any access to restricted details by an officer/supervisor must be justified by category policy and recorded in the audit trail. Public or judge views expose only synthetic scenario data and safe operational summaries.

Coordinates are captured only with explicit browser permission and citizen confirmation that the device location is the incident location. Record accuracy and timestamp. Do not retain continuous live tracking. For sensitive categories, default to restricted exact-location visibility and expose only the minimum coarse locality needed for permitted routing. Do not display exact points in public dashboards or trace exports.

### 9.3 Supabase Storage

Photo and PDF evidence uploads are approved for the prototype. Use a private bucket, strict extension/MIME/signature/size allow-lists, object-key generation on the server, malware scanning before an attachment becomes officer-readable, and access checks tied to grievance ownership/jurisdiction. Issue short-lived signed URLs only after server authorisation. Public buckets are not acceptable for grievance evidence. Do not allow arbitrary archives/executables or raw audio; audio is not persisted by default. Define exact file-size limits and scanner implementation in Stage 5 after POC.

### 9.4 Provider data egress

Before a request leaves the local machine, classify the data and enforce the model-routing rule in Section 5.2. Do not depend on a provider's generic promise alone. The free Gemini tier and default Grok API retention create different data-handling characteristics, so they must not receive real identity, sensitive narratives or exact location under the prototype's default configuration. Log the provider/model and redaction policy version, not the unredacted prompt.

### 9.5 Application and API protections

- Validate types, lengths, enums, MIME, file signatures, request size and nested object depth.
- Parameterise SQL and prohibit model-generated SQL execution.
- Rate-limit public intake, draft extraction, file handling, login and model calls.
- Set timeouts, bounded retries and concurrency limits for DB and model providers.
- Restrict outbound network destinations; prevent arbitrary URL fetch and SSRF through tool arguments.
- Escape/encode user content in UI and exports; treat complaint text and retrieved history as untrusted input.
- Keep keys in environment variables or secret management; use separate local/test credentials and rotate exposed credentials.
- Test IDOR/BOLA, mass assignment, privilege escalation, prompt injection, sensitive-data leakage and unsafe external tool calls.

## 10. Reliability, recovery and operational model

| Failure | Required system behaviour |
|---|---|
| Ollama not running or model unavailable | Show model degraded state; keep typed intake/draft correction usable; retry only within bounds or switch to an explicitly configured safe provider. |
| Gemini/Grok quota or provider failure | Do not loop; mark task pending/degraded; use local provider if configured and data policy permits, otherwise human/manual path. |
| Supabase unavailable before write | Keep the form as an explicitly local unsent draft; no confirmed ID or success message. |
| Supabase timeout after possible commit | Query using idempotency key/correlation ID before retry; never blindly create a duplicate. |
| Worker process restarts | Reclaim expired job leases and resume from last persisted safe checkpoint. |
| SSE connection drops | Reconnect from last event ID and reconcile against persisted events/current state. |
| Storage object uploaded but metadata transaction fails | Mark object as orphan candidate and clean it up through a scheduled, auditable cleanup job; do not expose it. |
| Invalid model output | Reject schema, preserve source text, request correction or human review; never execute malformed fields. |
| Trace export failure | Preserve local execution/audit state; show trace export as pending/failed separately from workflow success. |

### 10.1 Local run topology

The first developer topology is:

1. React dev server on localhost.
2. FastAPI API process on localhost.
3. Durable worker process on localhost, using the same backend package and configuration.
4. Ollama local runtime, when a local model is selected.
5. Supabase-hosted Postgres and Storage endpoints, accessed over authenticated TLS; Supabase local CLI may be used for reproducible local integration tests.
6. Optional hosted Gemini/Grok endpoints only for synthetic/redacted test/demo content.

No public production deployment, Kubernetes, Redis, external message broker or live government integration is required for this phase.

## 11. Observability architecture

Maintain three distinct records:

- **Domain audit:** who changed what domain object, why, policy version and result.
- **Execution event:** what workflow/tool step ran, when, with what outcome and correlation ID.
- **Model trace:** provider/model, prompt-template version, redaction status, latency, usage and validated output metadata.

The judge-facing share view is a controlled projection generated from a synthetic demonstration run. It must not be a direct share of an unrestricted production trace. Use a trace allow-list and canary scans before export. Langfuse is a candidate for trace collection, but the current requirement can be satisfied initially by structured local traces plus a controlled export adapter if the public-link workflow is not yet selected.

## 12. Architecture decisions and candidates

| ID | Decision / proposal | Rationale | Status |
|---|---|---|---|
| ARC-001 | Use a modular monolith rather than microservices. | Reduces local setup and integration overhead while keeping module boundaries explicit. | Approved by project owner 25 November 2026. |
| ARC-002 | React + TypeScript + Vite frontend; FastAPI + Python backend. | Aligns with existing project scaffold and candidate stack; typed frontend and Python AI ecosystem. | Approved by project owner 25 November 2026. |
| ARC-003 | Supabase PostgreSQL as canonical database and Supabase Storage for approved objects. | Directly matches the project-owner's data-service direction. | Approved: Supabase Postgres database and private Storage for photo/PDF evidence. |
| ARC-004 | PostGIS for private geographic points; pgvector for multilingual retrieval. | Both support geo and vector search in PostgreSQL; start with exact/filtered search and benchmark. | Approved direction; extension POC required. |
| ARC-005 | FastAPI is the only business-action gateway; browser never has privileged keys. | Centralises validation, deterministic policy and audit. | Approved security baseline. |
| ARC-006 | LangGraph is the sole workflow orchestration runtime; selectively use `langchain-core`/provider integration components only where useful. Do not add a second LangChain `create_agent` loop for the same workflows. | Gives explicit state/control flow, persistence and approval interrupts without duplicating agent-loop orchestration. LangGraph does not require LangChain; selected LangChain components may still reduce provider/message integration work. | **Approved by project owner 25 November 2026 (DEC-028).** |
| ARC-007 | Durable Postgres job table plus worker leases; no Redis in the first version. | Meets restart/recovery needs with fewer moving parts. | Approved direction; POC required. |
| ARC-008 | Persist event/outbox records and expose authorised SSE/replay. | Supports real-time UI, reconnect and event audit without another broker. | Approved by project owner 25 November 2026. |
| ARC-009 | Provider adapters for Ollama, Gemini and Grok; no model hardcoded into business services. | Enables benchmark/fallback while preserving model replaceability. | Approved design pattern; exact model/provider default remains open. |
| ARC-010 | Use Supabase Auth for citizen/staff identity, with trusted server-managed roles and RLS. | Gives user identity tokens and database policy enforcement; client metadata cannot grant privileged roles. | Approved by project owner 25 November 2026. |
| ARC-011 | Support photo/PDF evidence uploads in private Supabase Storage with validation, scanning, grievance-scoped access and short-lived signed downloads. | Matches approved evidence attachment scope while avoiding public data exposure. | Approved by project owner 25 November 2026. |
| ARC-012 | Keep raw audio transient; persist approved transcript text only. | Matches the project owner's privacy/retention preference. | Approved working assumption; detailed retention remains deferred. |
| ARC-013 | Use synthetic judge-visible traces; hosted Gemini/Grok calls receive only synthetic/public/appropriately redacted content by default. | Reduces exposure from provider data-use/retention characteristics. | Approved with mandatory safeguards. |

## 13. Proof-of-concept and architecture validation plan

Complete these short spikes before freezing implementation contracts. Each spike should produce a small reproducible result in `docs/architecture/poc/` and a decision update if it changes the recommended design.

| POC | Question to validate | Minimum evidence / pass condition |
|---|---|---|
| POC-01 Supabase data/security | Can the selected Supabase project support the required tables, PostGIS, pgvector, RLS and private Storage policy? | Migrations apply cleanly; RLS allow/deny tests pass; privileged keys are absent from frontend bundle; geo/vector test queries return expected records. |
| POC-02 Identity | Can Supabase Auth issue a session that FastAPI verifies and RLS scopes to the correct citizen/officer? | Positive and negative cross-user/jurisdiction tests; role cannot be self-assigned via user-editable metadata. |
| POC-03 Local model | Can selected Ollama model run on the team's actual machine and return valid structured output/tool requests? | Record hardware, model tag, latency, memory, schema validity and Marathi/Hindi/English quality. |
| POC-04 Hosted model privacy | Can the provider gateway prevent sensitive fields leaving the machine and expose quota/retention errors clearly? | Canary values never leave local boundary; Gemini/Grok only receive synthetic/redacted content; failure fallback works. |
| POC-05 Durable workflow | Can a running workflow resume after killing/restarting the worker and after a Supabase timeout? | No lost job, duplicate side effect or false success; lease and idempotency tests pass. |
| POC-06 SSE replay | Can the frontend reconnect and render the same real event sequence after disconnect/restart? | Event IDs reconcile; duplicates ignored; missed events are replayed; unauthorized events are not streamed. |
| POC-07 Geo duplicate candidates | Does PostGIS proximity plus time/category and multilingual text create useful candidates without auto-linking hard negatives? | Labelled same-incident and hard-negative test set with precision/recall breakdown; human confirmation remains required. |
| POC-08 Storage workflow | Can approved photo/PDF evidence be uploaded, scanned, authorised, downloaded and deleted without exposing public URLs? | Negative access tests, MIME/signature/size validation, malware-safety result, lifecycle audit and orphan cleanup. |

## 14. Project-owner decisions and two follow-up recommendations

The project owner approved the following architecture decisions on 25 November 2026. They are recorded here to keep the architecture self-contained; the corresponding decision-log entries are in `docs/planning/decision-log.md`.

| ID | Decision | Recorded disposition | Implementation effect |
|---|---|---|---|
| S4-Q01 | Supabase Auth for citizens and staff | **Provider approved; sign-in method deferred.** | Use Supabase Auth, trusted server-managed roles, API JWT validation and RLS. Do not select or implement the user-facing sign-in method until a separate project-owner decision. |
| S4-Q02 | Photo/PDF evidence uploads | **Approved.** | Private Supabase Storage bucket, validation, malware scanning, scoped access and short-lived signed URLs. No raw audio persistence. |
| S4-Q03 | Hosted-model data routing | **Approved.** | Gemini/Grok receive synthetic/public/appropriately redacted inputs only by default; sensitive/unredacted personal data stays local or goes to human review. |
| S4-Q04 | Automatic resolution semantics | **Approved.** | Eligible non-sensitive cases may transition to `RESOLVED` after deterministic eligibility/completion/audit checks; `CLOSED` remains a separate explicit confirmation/authorised approval. Sensitive cases require human review and are never automatically resolved or closed. |
| S4-Q06 | Full Stage 1 charter approval | **Approved.** | Stage 1 is closed as the project scope baseline. |

### 14.1 Approved decision A — Maharashtra SLA clock

**Recommendation:** Use working days with department-specific calendars, not one universal calendar-day clock. For ordinary Maharashtra state administrative offices, default to Monday–Friday, excluding Saturdays, Sundays and the configured Maharashtra public holidays. Add separate service calendars for essential-service and other exempt departments. Use a separate 24×7 elapsed-time acknowledgement/escalation timer for critical/public-safety cases.

This recommendation is supported by Maharashtra government grievance pages that specify 21 working days for grievance handling and by the General Administration Department GR dated 24 February 2020, which sets a five-day week for covered state government offices but expressly excludes specified essential services. Other departmental pages use the wording “21 days,” and the Maharashtra Right to Public Services Act concerns notified public services with service-specific limits; neither should be misrepresented as a universal grievance rule. Sources are listed in Section 17.

**Status:** Approved prototype convention on 25 November 2026 (DEC-027). This remains a configurable project policy, not a universal statutory deadline or an assertion that organisers prescribed working days.

### 14.2 Approved decision B — LangGraph and LangChain dependency boundary

**Recommendation:** Use LangGraph as the single workflow orchestration runtime. Use `langchain-core` types or selected provider integrations only when they simplify model/message/tool adapters. Do not add the full LangChain high-level agent loop (`create_agent`) alongside LangGraph for the same workflows. Provider SDKs may be called directly behind the project's `ModelProvider` interface where that is simpler or more reliable.

LangGraph provides explicit workflow state/control flow, durable execution, streaming and human-in-the-loop primitives. LangChain provides higher-level agent abstractions, middleware and integrations; the official LangGraph overview confirms it does not require LangChain. For this project, a single explicit graph runtime avoids duplicated orchestration while retaining useful integration components where justified. Sources are listed in Section 17.

**Status:** Approved on 25 November 2026 (DEC-028). Exact package versions and provider-specific integration packages will be selected only after current-documentation checks and proof-of-concept validation.


## 15. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Hosted free-tier model receives private complaint text | Data exposure and governance risk. | Route unredacted/sensitive text locally; block provider egress on failed redaction; synthetic/redacted cloud tests only. |
| Broad Supabase service-role key bypasses RLS | Full database exposure if leaked/misused. | Never place in frontend; prefer request-scoped JWT/RLS; isolate privileged server-only code and add negative tests. |
| Worker holds only in-memory state | Work lost on local restart. | Persist job, checkpoint and event state; use leases and recovery scan. |
| Agent action reported before commit | False information to citizens/officers. | Transactional write + idempotency + commit-confirmed response. |
| Exact location exposed in officer/judge views | Personal safety and privacy risk. | Separate restricted location table, coarse projections, role checks and audit. |
| Too many autonomous agent roles | Complex, hard-to-debug flows. | Use narrow workflow nodes with deterministic gates and explicit human handoffs. |
| Small synthetic dataset mistaken for model training truth | Invalid performance claims. | Rule-based baseline and labelled generated validation set; report dataset limitations. |
| External API quota/rate limits | Unavailable or inconsistent demo. | Local provider fallback, bounded retries, pre-run health check and deterministic demo fixtures. |
| Incorrect role/field matrix or weak upload controls | Object-level data exposure or malicious evidence upload. | Implement Supabase Auth/RLS, server-side role mapping, private Storage and security tests; validate in Stage 5. |

## 16. Stage 4 exit criteria

Stage 4 is complete when the project owner approves:

- Overall system boundary and modular-monolith topology.
- Frontend, backend, worker and persistence responsibilities.
- Data entities, relationships, sensitive/private-data separation and migration approach.
- Agent versus deterministic-service responsibilities.
- Model-provider adapter and data-egress policy.
- API conventions, key endpoint groups and versioning approach.
- Event envelope, outbox, SSE and recovery approach.
- Approved Supabase Auth/RLS identity path, role/field matrix and private evidence-storage policy.
- Security, privacy, observability and failure-handling architecture.
- POC plan and remaining architecture decisions.

Approval of this architecture was initially a design baseline only. Stage 5 security/testing/evaluation and Stage 6 implementation roadmap were subsequently approved on 25 November 2026 (DEC-031 and DEC-033). Implementation may now begin module-by-module under M0–M8, with architecture POCs sequenced first and Stage 5 security gates applied throughout.

## 17. Reference register (reviewed 25 November 2026)

1. [Supabase — Row Level Security](https://supabase.com/docs/guides/database/postgres/row-level-security): RLS, grants, per-operation policies and database policy tests.
2. [Supabase — Storage access control](https://supabase.com/docs/guides/storage/security/access-control): private storage access policies and signed URL behaviour.
3. [Supabase — pgvector](https://supabase.com/docs/guides/database/extensions/pgvector): vector storage and similarity search.
4. [Supabase — PostGIS](https://supabase.com/docs/guides/database/extensions/postgis): geography data types, indexed geo queries and extension setup.
5. [Supabase — Auth](https://supabase.com/docs/guides/auth): user identity, JWT and RLS integration.
6. [Supabase — Custom claims and RBAC](https://supabase.com/docs/guides/api/custom-claims-and-role-based-access-control-rbac): server-controlled role claims and RLS policy patterns.
7. [Supabase — Local development and migrations](https://supabase.com/docs/guides/local-development): CLI, local stack, migrations and version-controlled schema changes.
8. [LangGraph — Persistence](https://docs.langchain.com/oss/python/langgraph/persistence): graph checkpointing, resumption and human-in-the-loop execution.
9. [Ollama — API](https://docs.ollama.com/api): local generation, structured outputs and tool calling.
10. [Google Gemini API — Pricing and data use](https://ai.google.dev/gemini-api/docs/pricing): free-tier availability and product-improvement data-use caveat.
11. [xAI API — Security](https://docs.x.ai/developers/faq/security): default request/response retention and training statement.
12. [xAI API — Function calling](https://docs.x.ai/developers/tools/function-calling): model-requested tools executed by the application.
13. [MapLibre GL JS — GeolocateControl](https://maplibre.org/maplibre-gl-js/docs/API/classes/GeolocateControl/): browser geolocation control and secure-context/browser support caveat.
14. [OWASP API Security Top 10](https://owasp.org/API-Security/): object-level authorization, authentication, property-level authorization, resource limits and SSRF risks.
15. [FastAPI — OAuth2/JWT security tutorial](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/): token validation and protected dependency pattern.
16. [Government of Maharashtra, Social Justice & Special Assistance Department — Grievance Redressal](https://sjsa.maharashtra.gov.in/en/grievance-redressal-2/): departmental page states an attempt to resolve a grievance within 21 days, without specifying working days.
17. [Government of Maharashtra, Rural Development & Panchayat Raj Department — Grievance Redressal Portal](https://rdd.maharashtra.gov.in/en/grievance-redressal/): department page states grievance resolution within 21 working days, token tracking, feedback and escalation.
18. [Government of Maharashtra, Divisional Commissioner Office, Chhatrapati Sambhajinagar — Grievance Redressal](https://divcomcsn.maharashtra.gov.in/en/grievance-redressal/): state grievance portal description states 21 working days and escalation when dissatisfied.
19. [Government of Maharashtra, General Administration Department — GR dated 24 February 2020, five-day week](https://gr.maharashtra.gov.in/Site/Upload/Government%20Resolutions/English/202002241134591407.pdf): Saturday/Sunday holidays for covered state government offices; GR expressly identifies categories of offices/services excluded from the five-day-week order.
20. [India Code — Maharashtra Right to Public Services Act, 2015](https://www.indiacode.nic.in/bitstream/123456789/19708/1/201531.pdf): notified public-service stipulated limits and appeal framework; distinct from a universal grievance SLA.
21. [LangGraph — Overview](https://docs.langchain.com/oss/python/langgraph/overview): describes LangGraph as a low-level orchestration runtime and explicitly states it does not require LangChain.
22. [LangChain — Open Source Stack Overview](https://www.langchain.com/oss-overview): describes LangChain's agent loop/integration abstractions and LangGraph's durable workflow runtime.

**Document status:** The project owner approved the full Stage 4 architecture, including the department-specific working-day SLA convention (DEC-027) and LangGraph as the sole orchestration runtime with selective LangChain components (DEC-028), on 25 November 2026. Stage 5 and Stage 6 were subsequently approved (DEC-031 and DEC-033), authorising implementation to begin under the M0–M8 roadmap. POC execution, exact provider/model versions and numerical thresholds remain implementation-readiness tasks; complete the POCs before relying on the affected integrations.
