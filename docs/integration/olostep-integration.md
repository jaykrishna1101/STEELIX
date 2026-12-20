# Olostep Web Data Infrastructure Integration

CivicResolve (`GOV-01`) integrates **Olostep REST API v1** (`https://api.olostep.com/v1`) as a server-side web-grounding layer so department administrators and officers can ingest live municipal circulars and query real-time Nagpur / Maharashtra civic advisories with citations—without compromising Row-Level Security (RLS), citizen privacy, or Category Master authority.

---

## Architecture Fit

```mermaid
flowchart LR
    ADM["Admin Portal\n(Knowledge Tab)"] -->|"POST /api/v1/admin/ai/knowledge/import-url"| KI["Department Knowledge\nService & RAG Index"]
    OFF["Officer Workspace\n(Knowledge & Citations)"] -->|"POST /api/v1/ai/case/civic-web-lookup"| AIC["AI Case Intelligence\n(civic-web-lookup)"]
    KI -->|"POST /v1/scrapes\n(Markdown extraction)"| OLO["Olostep REST API v1\n(api.olostep.com)"]
    AIC -->|"POST /v1/answers\n(Structured JSON + citations)"| OLO
```

### 1. Shared Server-Side Client
- **File:** [`backend/app/integrations/olostep_client.py`](../../backend/app/integrations/olostep_client.py)
- **Capabilities:**
  - `scrape_url(url_to_scrape, formats=["markdown"])` → `POST /v1/scrapes`
  - `answer_query(task, json_format=...)` → `POST /v1/answers`
  - `search_web(query, limit=5)` → `POST /v1/searches`
- **SSRF & Validation Guardrails:** `validate_public_http_url` permits only public `http://` and `https://` URLs and blocks `localhost`, `.local`, private, loopback, link-local, and reserved IP ranges.

### 2. Admin Department Knowledge URL Import
- **Backend Route:** `POST /api/v1/admin/ai/knowledge/import-url` in [`backend/app/features/department_ai/knowledge_incident_routes.py`](../../backend/app/features/department_ai/knowledge_incident_routes.py)
- **Frontend UI:** [`AdminKnowledgePanel.tsx`](../../frontend/src/features/department-ai/components/AdminKnowledgePanel.tsx) (*Import Official Municipal URL (Olostep Web Scrape)*)
- **Flow:** An admin pastes an official municipal/department URL (e.g., NMC road repair circular or MSEDCL consumer charter). The backend scrapes clean Markdown via Olostep, generates a slug `source_key`, and indexes it into the department's RAG knowledge base via `DepartmentKnowledgeService.create_and_index_source`.

### 3. Officer Live Municipal Web Lookup
- **Backend Route:** `POST /api/v1/ai/case/civic-web-lookup` in [`backend/app/features/ai_case/router.py`](../../backend/app/features/ai_case/router.py)
- **Frontend UI:** [`OfficerKnowledgeCitationsPanel.tsx`](../../frontend/src/features/department-ai/components/OfficerKnowledgeCitationsPanel.tsx) (*Live Municipal Web Lookup (Olostep)*)
- **Flow:** An officer queries live Nagpur District / Maharashtra civic guidelines or advisories. Olostep `/v1/answers` returns structured `summary`, `key_rules`, `statutory_sla_hint`, `official_portal_hint`, and clickable `sources` URLs.

---

## Configuration

Add your Olostep API key to `.env` (never commit `.env` or expose keys to `frontend/`):

```env
OLOSTEP_API_KEY=your_olostep_api_key_here
OLOSTEP_BASE_URL=https://api.olostep.com/v1
OLOSTEP_TIMEOUT_SECONDS=20.0
```

If `OLOSTEP_API_KEY` is unset, Olostep endpoints fail honestly with HTTP `503` without affecting any other portal or AI workflow.

---

## Responsible AI & Privacy Invariants

1. **No PII sent externally:** Only public URLs, department names, broad Nagpur localities, and policy/advisory queries are sent to Olostep—never complainant names, phone numbers, or confidential grievance text.
2. **Supporting evidence only:** Web results include an explicit disclaimer that external references are supporting information and **LokSuno Category Master + deterministic backend policy remain authoritative**.
3. **Server-side secret isolation:** `OLOSTEP_API_KEY` is read solely by `backend/app/core/config.py` and never bundled into `frontend/dist`.

---

## Verification

- Backend unit & endpoint tests: `pytest backend/tests/test_olostep_integration.py -v`
- Backend lint: `ruff check backend/app/integrations/olostep_client.py backend/tests/test_olostep_integration.py`
- Frontend typecheck & Department AI tests: `pnpm --dir frontend typecheck` and `pnpm --dir frontend test -- src/features/department-ai`
