# Technical Requirements Document (TRD) — HackFusion Grievance Redressal Platform

**Status:** Consolidated from Approved Technical Baseline (Stages 4–6, 25 November 2026)  
**Authoritative Sources:**
- [System Architecture (Stage 4)](planning/stage-4-architecture/stage-4-system-architecture.md)
- [Security, Testing & Evaluation Plan (Stage 5)](planning/stage-5-validation/stage-5-security-testing-and-evaluation-plan.md)
- [Implementation Roadmap (Stage 6)](planning/stage-6-implementation-roadmap/implementation-roadmap.md)

---

## 1. System Architecture & Topology

### 1.1 Architectural Style
- **Modular Monolith + Separate Durable Worker:** Single repository, single React frontend, single FastAPI API gateway, and a separate Python worker process sharing the same backend codebase.
- **No Microservices / External Broker:** Do not introduce microservices, Redis, Kubernetes, or external message brokers without a measured requirement and explicit decision.
- **Local-First Runtime + Supabase Persistence:** Frontend, FastAPI API, and worker run locally; **Supabase** provides PostgreSQL, Auth, and private Object Storage.

### 1.2 Core Technology Stack
| Layer | Approved / Baseline Technology | Notes / Verification Status |
|---|---|---|
| **Frontend** | React + TypeScript + Vite (Tailwind CSS) | Versions pinned during M0 setup; `React Flow`, `PixiJS`, `MapLibre GL JS` are candidates for graph/Pixel Workspace/map preview. |
| **Backend API** | Python + FastAPI + Pydantic | Sole application gateway for business logic and agent tools. |
| **Orchestration** | **LangGraph** (sole workflow runtime) | `langchain-core` and selected integrations allowed; **do not** layer a second LangChain agent loop (`DEC-028`). |
| **Durable Worker** | Python worker + Postgres job/lease tables | Claims pending jobs, handles retries/leases, runs SLA scans and outbox events. |
| **Database & Search** | **Supabase PostgreSQL** (`pgvector`, `PostGIS`) | Primary source of truth; extension availability verified in `POC-01`. |
| **Auth & Storage** | **Supabase Auth** & **Private Supabase Storage** | Sign-in UX deferred (`DEC-032`); private bucket for photos/PDFs only (`POC-02`, `POC-08`). |
| **LLM / ASR / Embeddings** | Provider-neutral adapter interface | Candidates: **Ollama** (local), **Gemini Flash** (free tier), **Grok API**. Exact models/versions selected only after `POC-03` & `POC-04` benchmarks. |
| **Live Events** | Persisted Event Log + **FastAPI SSE** | Supports reconnect/replay by event ID (`POC-06`). |

---

## 2. Module Boundaries & Responsibilities

### 2.1 Backend (`backend/app/`)
- `api/`: Versioned FastAPI routers (`/v1`) and Pydantic request/response DTOs.
- `core/`: Settings, structured logging, auth/JWT context, error mapping, rate limits.
- `domain/`: Authoritative entities, canonical state machine, domain events, and deterministic policy/SLA contracts.
- `services/`: Application services (intake, classification, routing, RAG, incidents, SLA, audit).
- `agents/`: Narrow LLM-facing nodes returning typed recommendations (no DB credentials, no direct SQL/network/shell tools).
- `workflows/`: LangGraph definitions, durable job handlers, and crash-recovery logic.
- `repositories/`: Typed persistence interfaces and Supabase/PostgreSQL adapters.
- `integrations/`: Provider-agnostic adapters for Ollama, Gemini, Grok, ASR, and observability.
- `events/`: Event schemas, transactional outbox, SSE publication, and replay.
- `jobs/`: Worker loop, lease management, bounded retries, and periodic SLA monitors.

### 2.2 Frontend (`frontend/src/features/`)
- `citizen-portal`: Language selector (MR/HI/EN), text/voice intake, draft editor, GPS consent/fallback, tracking, dispute/reopen.
- `grievance-management`: Officer queue, case detail, assignment, status transitions, work orders, evidence, audit history.
- `officer-dashboard` / `supervisor`: Jurisdiction-scoped queue, SLA watchlist, recurrence/incident overview.
- `incident-intelligence`: Related-case candidates, signal breakdown, human-confirmed linking/unlinking.
- `agent-operations`: Live SSE-backed execution timeline, workflow graph, and Pixel Workspace.

---

## 3. Deterministic Policy vs. AI Boundaries

| Capability | AI / Agent Role | Deterministic Backend Role |
|---|---|---|
| **Intake** | Extract structured draft & missing fields from MR/HI/EN text or transcript. | Validate schemas, lengths, category IDs; persist only after citizen confirmation. |
| **Classification** | Propose category/subcategory + concise explanation. | Load `grievance_category_master.csv`, enforce `Sensitive`, `Identity-Hiding`, department, SLA, and `auto_resolution_allowed`. |
| **Policy & Transitions** | **Zero autonomous authority.** | Enforce hard invariants (no sensitive auto-close, no auto-reject, no legal liability) and state-transition matrix. |
| **RAG / Case Memory** | Form queries & summarize retrieved cases with ID citations. | Filter authorized corpus, return source IDs & similarity metadata; label as supporting evidence. |
| **Duplicate Grouping** | Suggest candidates & explain semantic similarity. | Apply time/geo bounds (`PostGIS`), negative constraints, and preserve independent grievance IDs; require officer confirmation. |
| **SLA & Recurrence** | Optional summary of risk factors. | Calculate deterministic deadlines (`Asia/Kolkata` working-day calendars + 24×7 critical clocks) and threshold alerts. |
| **Action Execution** | Request typed, allow-listed tool actions. | Re-verify identity, role, target, transition, policy, and idempotency key before DB commit. |

---

## 4. Security, Privacy & Trust Boundaries

1. **Zero Trust at API Boundary:** Browser inputs are untrusted. FastAPI validates Supabase JWTs, derives roles/jurisdictions strictly from server-managed records (never client metadata), and enforces ownership/RLS in PostgreSQL.
2. **Credential Isolation:** Supabase service-role keys, DB passwords, and LLM API keys never enter the frontend bundle, logs, or git.
3. **LLM Data-Egress Gateway (`POC-04`):** Complaint text is untrusted (prompt-injection risk). Hosted models (Gemini/Grok) receive **only synthetic, public, or pre-redacted allow-listed payloads**; unknown classification or redaction failure fails closed.
4. **Evidence Upload Security (`POC-08`):** Private Supabase Storage bucket only; validate file size, extension, magic-byte MIME/signature, generated object names, quarantine/malware scan (fail closed if unavailable), and short-lived signed URLs. No public buckets/URLs.
5. **Location Privacy:** Browser Geolocation API requires explicit purpose explanation and citizen confirmation; exact coordinates for sensitive cases are stored separately and omitted from public/judge views.
6. **Observability & Judge Trace (`NFR-004`, `NFR-008`):** Record correlation ID, actor, tool, policy outcome, and timestamp. **Never** expose raw prompts, private chain-of-thought, PII, or secrets in SSE streams or judge traces.

---

## 5. Reliability, Recovery & Non-Functional Requirements

- **Action Truthfulness (`NFR-005`):** UI displays success **only** after durable DB commit or confirmed outbox acceptance.
- **Idempotency & Concurrency (`NFR-006`, `TH-12`, `TH-13`):** Side-effecting requests use client/workflow idempotency keys, unique operation constraints, transactional outbox, and optimistic concurrency/version checks.
- **Crash & Refresh Recovery (`WF-10`):**
  - Frontend retains unsent drafts in IndexedDB labeled `LOCAL_DRAFT / NOT_SUBMITTED` (never shows a fake grievance ID).
  - Worker uses Postgres lease tables (`POC-05`) to recover interrupted LangGraph runs after process restarts or transient Supabase outages.
- **Performance Targets (`NFR-011`):** Exact latency/throughput thresholds are **TBD** pending local hardware and provider benchmarks in `M0`/`POC-03`.

---

## 6. Mandatory Architecture POCs & Implementation Sequence

Implementation follows **M0–M8** in [implementation-roadmap.md](planning/stage-6-implementation-roadmap/implementation-roadmap.md), gated by 8 mandatory Proof-of-Concept spikes under `docs/architecture/poc/`:
1. **POC-01:** Supabase schema, `pgvector`/`PostGIS` extensions, RLS grants/policies.
2. **POC-02:** Supabase Auth JWT validation, server-side role mapping, cross-user denial (using test identities).
3. **POC-08:** Private evidence upload, validation, quarantine, short-lived signed URLs.
4. **POC-05:** Durable worker lease recovery, idempotent side effects, and Supabase outage resilience.
5. **POC-03:** Local Ollama model benchmark on MR/HI/EN synthetic cases.
6. **POC-04:** Hosted-model privacy/redaction egress gateway (fail-closed canary tests).
7. **POC-06:** SSE event stream reconnect and replay by event ID.
8. **POC-07:** Geo + semantic + temporal duplicate candidate precision/recall evaluation.

---

## 7. Verification & Release Gates (Stage 5)

- **Test Layers:** Unit tests (state machine, SLA calendars, policy invariants), integration tests (API + Postgres/RLS + worker), contract tests (provider-neutral adapters), adversarial/security tests (IDOR, prompt injection, upload spoofing, egress canaries), and E2E scenario tests (routine, sensitive human review, duplicate grouping, dispute/reopen).
- **LLM-as-Judge Rule:** Calibrated LLM-as-judge metrics may evaluate semantic quality, **never** mandatory security or policy pass/fail gates.
- **Private Fixtures Rule:** Hidden acceptance tests and evaluator credentials must remain outside this public repository.
