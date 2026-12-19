# CivicResolve (`GOV-01`)

> **Taking a public grievance from first report to verified resolution.**
>
> Built for **Agentic Arena — Round 2 (TECHNEX'26)**, *St. Vincent Pallotti College of Engineering & Technology, Nagpur*
> **Track:** Governance & Public Services &nbsp;|&nbsp; **Problem Statement:** `GOV-01` &nbsp;|&nbsp; **Platform Codebase:** LokSuno / STEELIX

---

## Table of Contents

- [Problem Statement](#problem-statement)
- [How CivicResolve Addresses It](#how-civicresolve-addresses-it)
- [Architecture Overview](#architecture-overview)
- [Tech Stack](#tech-stack)
- [Key Features & Portals](#key-features--portals)
- [Responsible AI & Policy Guardrails](#responsible-ai--policy-guardrails)
- [Repository Structure](#repository-structure)
- [Getting Started](#getting-started)
- [Testing & Quality Checks](#testing--quality-checks)
- [Security, Privacy & Source Data](#security-privacy--source-data)
- [Documentation Index](#documentation-index)
- [Team](#team)

---

## Problem Statement

Public grievances often pass through multiple departments before any team takes clear ownership:

- **Duplicate vs. distinct nearby reports:** Different residents describe the same incident in different words, while two nearby complaints (for example, standing water at opposite gates of the same road near a school) may look like duplicates even though only one side was addressed.
- **Context loss across transfers:** Hand-offs between departments frequently drop critical evidence, location context, and prior history.
- **Status-only transparency & disputed closures:** Citizens often see only a status label such as *"Resolved"* while the issue persists or remains only partially fixed. When a resident disputes a closure, the full case history, evidence, and scope of work are essential to decide who should act next.

### Expected Outcome (`GOV-01`)

Build an agentic system that:
1. Follows a grievance across departments and clarifies ownership.
2. Checks evidence of resolution rather than trusting a bare status label.
3. Lets citizens inspect outstanding work and dispute a proposed closure.
4. Keeps an **authorised human official** responsible for the final decision.

---

## How CivicResolve Addresses It

| CivicResolve Requirement | Implementation in This Repository |
| --- | --- |
| **Cross-department tracking & ownership** | Department AI employee workflows (`backend/app/features/department_ai`), assignments, bulk assignment, reassignment, supervisor delegation, and approval gates (`supabase/migrations/20261204000200_*`). |
| **Duplicate vs. distinct incident linking** | Incident grouping & related-incident retrieval (`backend/app/features/ai_case`, `backend/app/agents/duplicate_detection`, `incident-intelligence` UI) preserve an **individual grievance reference and audit history** for every report—reports are linked, never silently discarded. |
| **Spatial scope & location precision** | Nanded taluka boundaries (`data/geospatial/`), Leaflet map picker, heatmaps, radius/area search, service-area polygons, temporal geo analysis, and location provenance (`supabase/migrations/20261211000100_*`). |
| **Resolution & dispute evidence verification** | Private evidence storage, derivative processing, redaction, lifecycle resolution/dispute evidence galleries (`supabase/migrations/20261212000100_*`), and AI-assisted evidence assessment labelled as model-generated output. |
| **Citizen visibility & closure disputes** | Citizen portal with full activity timeline, two-way communication thread, PDF receipts, correction requests, feedback, and dispute workflows (`c8`, `c9`, `c10`, `offline-drafts`). |
| **Human-in-the-loop final authority** | Deterministic backend state transitions, policy-controlled automatic action eligibility, supervisor review, event replay, and audit trails. Sensitive grievances are never automatically closed, and AI never rejects grievances or determines legal liability. |

---

## Architecture Overview

```mermaid
flowchart LR
    subgraph Clients["React 19 + Vite SPA (TypeScript)"]
        PUB["Public & Transparency Portal"]
        CIT["Citizen Portal (Multilingual / Offline Drafts)"]
        OFF["Officer & Supervisor Portal"]
        ADM["Platform Admin Portal"]
    end

    subgraph API["FastAPI Backend (Python 3.14)"]
        AUTH["JWT Auth & Server-Side RBAC"]
        SVC["Domain Services & Deterministic Policy Engine"]
        AI["LangGraph Agent Workflows\n(ai_case · ai_support · department_ai)"]
        GEO["Geospatial Service\n(Shapely · Geocoding · Service Areas)"]
    end

    subgraph Data["Supabase / PostgreSQL"]
        PG["PostgreSQL + Row-Level Security (RLS)"]
        STG["Private Evidence Storage Bucket"]
        AUD["Audit Logs, Outbox & Execution Events"]
    end

    Clients -->|"REST + Auth JWT"| AUTH
    AUTH --> SVC
    SVC --> AI
    SVC --> GEO
    SVC --> PG
    SVC --> STG
    AI --> AUD
    SVC --> AUD
```

---

## Tech Stack

### Alignment with `GOV-01` Suggested Stack

| Category | Suggested by Problem Statement | Used in CivicResolve |
| --- | --- | --- |
| **Case coordination** | LangGraph or a workflow engine with an AI agent | **LangGraph** (`>=1.0.0`) with deterministic backend workflow guards |
| **Service interface** | FastAPI, Django, or Node.js | **FastAPI** (`>=0.115.0`) + Pydantic v2 + SQLAlchemy 2.0 + Uvicorn |
| **Case records & maps** | PostgreSQL, PostGIS, or Leaflet | **PostgreSQL (Supabase with RLS)** + `psycopg` v3 + **Shapely** + **Leaflet / react-leaflet / leaflet-geoman** |

### Full Stack Breakdown

- **Backend:** Python `>=3.14`, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2.0, `psycopg[binary]`, LangGraph, PyJWT (`crypto`), httpx, Pillow, `fpdf2`, `pypdf`, `uharfbuzz`, Shapely, Ruff, pytest.
- **Database & Storage:** Supabase / PostgreSQL with **41 versioned SQL migrations**, strict privilege separation (`SUPABASE_MIGRATION_DATABASE_URL` vs. restricted non-superuser `DATABASE_URL`), Row-Level Security (RLS) policies, and a private Supabase Storage bucket for evidence attachments.
- **Frontend:** React 19, TypeScript 6, Vite 8, Tailwind CSS 4, `@supabase/supabase-js`, Leaflet, `react-leaflet`, `@geoman-io/leaflet-geoman-free`, Three.js, `driver.js`, ESLint, Vitest, Testing Library, `axe-core`, Playwright.
- **AI & Observability:** Provider-configurable LLM runtime (Gemini OpenAI-compatible endpoint with optional local Ollama fallback), structured execution events, event replay, and optional Langfuse observability hooks.
- **Package Management:** `pnpm` (`10.33.0`) for frontend & root tooling; `pip` with `backend/requirements.lock` for backend.

---

## Key Features & Portals

### Citizen & Public Experience
- **Multilingual intake & accessibility:** Controlled i18n catalog, language selector, Google Translate integration, and dedicated accessibility settings dialog.
- **Guided grievance submission:** Evidence uploads with validation, interactive Leaflet location picker, offline drafts, and downloadable PDF receipts.
- **Transparency & tracking:** Citizen activity timeline, two-way communication thread, public transparency dashboards, Open311 adapter, and public grievance APIs.
- **Closure verification & disputes:** Lifecycle resolution evidence gallery, correction requests, resolution feedback, and closure dispute submission.

### Officer & Supervisor Operations
- **Queue, workload & SLA:** Officer dashboard, priority queue, workload balancing, workload calendar, SLA engine, and SLA escalation workflows.
- **Cross-department coordination:** Assignments, bulk assignment, reassignment, internal notes, supervisor review, department performance scorecards, and pivot drill-downs.
- **Geospatial intelligence:** Map layers, privacy-aware heatmaps, radius/area search, service-area management, and temporal geo analysis.

### Agentic AI & Governance
- **AI Case Intelligence (`ai_case`):** Contract-backed runtime for evidence analysis, drafting, triage, related-incident discovery, officer copilot, and resolution support.
- **Citizen AI Support (`ai_support`):** Multi-session assistant runtime with human handoff and concurrency fencing.
- **Department AI Employees (`department_ai`):** Classification & dispatch, supervisor delegation & approvals, department email integration, knowledge/RAG, incident coordination, and operational controls.
- **Privacy & Audit:** Consent records, identity anonymisation, evidence redaction, evidence derivatives, access hierarchy, retention policies, audit comparison, durable report exports, and event replay.

### Platform Administration
- Dedicated admin portal (`admin` API & UI) for staff, department, and governance management with initial bootstrap script (`backend/scripts/bootstrap_admin.py`).

---

## Responsible AI & Policy Guardrails

1. **Category master is authoritative:** Sensitivity, identity hiding, SLA, department mapping, and automatic-action eligibility are enforced in deterministic backend code.
2. **No automated closure of sensitive cases:** Model confidence scores never override policy restrictions. Sensitive grievances cannot be auto-closed.
3. **Human decision authority:** AI never automatically rejects a grievance or determines legal liability. Uncertain, low-confidence, or policy-restricted cases route to human review.
4. **Evidence vs. inference:** Retrieved historical cases, AI summaries, predictions, sentiment labels, and image assessments are labelled as model-generated outputs—never verified facts.
5. **Traceability & privacy:** Consequential actions emit structured execution and audit records. Chain-of-thought is not exposed; concise, evidence-based explanations are used instead.
6. **Real events only:** Workflow timelines, replays, and operations views reflect actual backend events rather than fabricated live telemetry.

---

## Repository Structure

```text
.
├── .github/                  # CI workflow (Ruff, pytest, ESLint, tsc, Vitest, Vite build) & templates
├── backend/
│   ├── app/
│   │   ├── agents/           # Classification, intake, duplicate detection, case memory, predictive modules
│   │   ├── api/v1/           # FastAPI v1 routers (citizen, officer, admin, public, geo, exports, health)
│   │   ├── core/             # Config, auth, and database wiring
│   │   ├── db/               # Models, migrations, seeds, and geospatial helpers
│   │   ├── domain/           # Core domain logic (grievances, departments, incidents, policies, SLA, audit)
│   │   ├── features/         # Modular vertical slices (ai_case, ai_support, department_ai, privacy, ops)
│   │   ├── integrations/     # LLM, speech, vector store, notifications, webhooks, observability
│   │   ├── jobs/             # Background workflow worker
│   │   ├── schemas/          # Pydantic request/response contracts
│   │   ├── services/         # Application & domain services
│   │   └── workflows/        # Grievance, dispute, human-review, and SLA escalation workflows
│   ├── scripts/              # Utility scripts (e.g., admin bootstrap)
│   └── tests/                # Backend unit, integration, RLS, security, and AI test suites
├── contracts/                # Shared API, event, schema, and type contracts
├── data/
│   ├── geospatial/           # Nanded taluka GeoJSON, manifest, and matching report
│   ├── manifests/            # Source data manifest
│   └── source/               # Unchanged synthetic demonstration datasets & guide
├── docs/                     # PRD, TRD, architecture, API, DB, AI, setup, security, and release docs
├── evaluation/               # Public evaluation structure (private fixtures live outside this repo)
├── frontend/
│   ├── src/
│   │   ├── accessibility/    # Accessibility context & controls
│   │   ├── components/       # Shared UI, map pickers, evidence gallery, auth shells
│   │   ├── features/         # Citizen, officer, admin, public, privacy, SLA, and AI UI modules
│   │   ├── i18n/             # Multilingual catalog, locale context, and tests
│   │   ├── layouts/          # Public & portal layouts
│   │   ├── routes/           # Route registry & role guards
│   │   └── services/         # API clients, auth, role resolution, and staff scope context
│   └── tests/                # Playwright E2E tests
├── infrastructure/           # Database PoC SQL and deployment/monitoring scaffolds
├── scripts/                  # Dev startup scripts (PowerShell) and source-data download helper
└── supabase/
    ├── config.jsonc          # Supabase local config
    ├── migrations/           # 41 ordered PostgreSQL + RLS migrations
    └── policies/             # Storage RLS policies
```

---

## Getting Started

### Prerequisites

- **Python** `3.14+`
- **Node.js** `24+` and **pnpm** `10.33.0`
- **PostgreSQL / Supabase** project (with a migration owner URI and a restricted non-superuser runtime URI)
- *(Optional)* Local **Ollama** instance for AI support fallback when no cloud LLM API key is configured

### 1. Environment Configuration

Copy `.env.example` to `.env` locally and fill in your values. **Never commit `.env` or real credentials.**

```powershell
Copy-Item .env.example .env
```

Key variable groups in `.env.example`:
- **API & CORS:** `API_HOST`, `API_PORT`, `CORS_ORIGINS`
- **Frontend public vars (`VITE_*` only):** `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`
- **Database (privilege separated):** `SUPABASE_MIGRATION_DATABASE_URL`, `DATABASE_URL`
- **Evidence storage:** `EVIDENCE_STORAGE_BUCKET`, size/MIME/TTL limits
- **AI runtime (server-side only):** `LOKSUNO_AI_SUPPORT_PROVIDER`, `LOKSUNO_AI_SUPPORT_MODEL`, `LOKSUNO_AI_SUPPORT_API_KEY`, Ollama fallback settings
- **Admin bootstrap (optional):** `LOKSUNO_BOOTSTRAP_ADMIN_EMAIL`, `LOKSUNO_BOOTSTRAP_ADMIN_PASSWORD`

### 2. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.lock
```

### 3. Frontend Setup

```powershell
pnpm --dir frontend install --frozen-lockfile
```

### 4. Run Locally

Start the backend (`http://127.0.0.1:8000`) and frontend (`http://127.0.0.1:5173`) in separate terminals using the provided scripts:

```powershell
# Terminal 1 — FastAPI backend
.\scripts\development\dev-backend.ps1

# Terminal 2 — Vite frontend
.\scripts\development\dev-frontend.ps1
```

---

## Testing & Quality Checks

These mirror the checks defined in [`.github/workflows/ci.yml`](.github/workflows/ci.yml):

```powershell
# Backend lint, format check, and tests
cd backend
ruff check app tests
ruff format --check app tests
pytest

# Frontend lint, typecheck, unit tests, and production build
cd ..
pnpm --dir frontend lint
pnpm --dir frontend typecheck
pnpm --dir frontend test
pnpm --dir frontend build

# Playwright E2E tests (when browser deps are installed)
pnpm --dir frontend test:e2e
```

CI also checks that no backend secret identifier names appear in `frontend/dist`.

---

## Security, Privacy & Source Data

- **Server-side authorization:** Authentication, role checks, record ownership, and jurisdictional access are enforced on the backend and via PostgreSQL RLS—never by frontend visibility alone.
- **Data minimisation:** Do not expose complainant identities, confidential text, precise personal locations, or secrets in public views, logs, or telemetry.
- **Synthetic source data:** Files in `data/source/` (category master, mock grievance history, department directory) are synthetic demonstration assets, not official government records. Placeholder contact details and webhook identifiers must never be contacted.
- See [`SECURITY.md`](SECURITY.md) and [`AGENTS.md`](AGENTS.md) for the full security and responsible-AI rules.

---

## Documentation Index

- [`docs/README.md`](docs/README.md) — Documentation hub
- [`docs/PRD.md`](docs/PRD.md) — Product requirements
- [`docs/TRD.md`](docs/TRD.md) — Technical requirements
- [`docs/architecture/route-command-effect-recovery-map.md`](docs/architecture/route-command-effect-recovery-map.md) — Active portals, routes, APIs, and recovery map
- [`docs/ai/DEPARTMENT_AI_EMPLOYEE_IMPLEMENTATION_PLAN.md`](docs/ai/DEPARTMENT_AI_EMPLOYEE_IMPLEMENTATION_PLAN.md) — Department AI employee plan
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — Contribution guidelines
- [`AGENTS.md`](AGENTS.md) — Repository engineering and responsible-AI rules

---

## Team

- **jaykrishna1101** — `jkkhond@gmail.com`
- **sohamnarvelkar** — `sohamnarvelkar@gmail.com`

---

*Built for **Agentic Arena | TECHNEX'26** — St. Vincent Pallotti College of Engineering & Technology, Nagpur.*
