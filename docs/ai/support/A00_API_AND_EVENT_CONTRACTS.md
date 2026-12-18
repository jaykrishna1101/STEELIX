# LokSuno AI — A00: API, Human Handoff & Telemetry Event Contracts

**Module:** A00 (Developer A — Citizen Support AI Domain)  
**Branch:** `feat/ai-a00-support-contract`  
**Scope:** Proposed REST Endpoints (`/api/v1/ai/support/*`), Human Support State Machine (A06), and Support Telemetry Contract (A09)

---

## 1. Proposed API Endpoints (For A01–A09 Implementation)

> **Note:** None of the `/api/v1/ai/support/*` routes below exist in `backend/app/main.py` yet. They are proposed contracts for A01, A02, A03, A06, and A09.

| Method & Path | Module | Auth | Purpose |
|---|---|---|---|
| `POST /api/v1/ai/support/sessions` | A01 | Optional (`AuthenticatedCitizen` or anon token) | Create a bounded support session with safe `page_context` & `locale`. |
| `GET /api/v1/ai/support/sessions/{session_id}` | A01 | Session owner only | Resume an active/waiting session and load bounded message history. |
| `POST /api/v1/ai/support/sessions/{session_id}/messages` | A01 | Session owner only | Send citizen utterance; returns assistant reply, `citations[]`, `tool_trace_summary[]`, and `state`. |
| `DELETE /api/v1/ai/support/sessions/{session_id}` | A01 | Session owner only | Close/discard active support session. |
| `GET /api/v1/ai/support/knowledge/search` | A02 | Public / Citizen | Curated knowledge search endpoint (used internally by A01 or help UI). |
| `GET /api/v1/ai/support/my-grievances` | A03 | **Citizen JWT required** | Read-only structured personal grievance summary/lookup scoped by `citizen.user_id`. |
| `POST /api/v1/ai/support/handoffs` | A06 | Session owner + consent | Create human support handoff request. |
| `GET /api/v1/ai/support/handoffs/{handoff_id}` | A06 | Session owner | Poll handoff queue/waiting/completed/cancelled state. |
| `POST /api/v1/ai/support/handoffs/{handoff_id}/cancel` | A06 | Session owner | Cancel waiting handoff request. |
| `POST /api/v1/ai/support/callbacks` | A06 | Session owner + consent | Submit asynchronous support callback request. |
| `POST /api/v1/ai/support/feedback` | A09 | Session owner | Record helpfulness rating (`helpful: boolean`, optional `reason_code`) for support response. |

---

## 2. Core Request / Response DTOs

### 2.1 `CreateSupportSessionRequest` & `SupportSessionResponse`
```json
// POST /api/v1/ai/support/sessions (Request)
{
  "preferred_language": "en",
  "voice_mode": false,
  "page_context": {
    "route": "/track",
    "page_title": "Track a Grievance",
    "help_topic": "public_lookup"
  }
}

// Response (201 Created)
{
  "session_id": "8f14e45f-ea71-4c9a-9f11-2a3b4c5d6e7f",
  "owner_type": "citizen | anonymous",
  "status": "ACTIVE",
  "preferred_language": "en",
  "expires_at": "2026-12-02T18:30:00Z",
  "anonymous_session_token": "opaque_token_only_when_anonymous_else_null"
}
```

### 2.2 `SendSupportMessageRequest` & `SupportMessageResponse`
```json
// POST /api/v1/ai/support/sessions/{session_id}/messages (Request)
{
  "content": "Mera complaint LS-2026-0012 ka status kya hai?",
  "language_hint": "hi",
  "page_context": {
    "route": "/",
    "page_title": "Citizen Dashboard"
  }
}

// Response (200 OK)
{
  "message_id": "a1b2c3d4-0000-4000-8000-000000000001",
  "session_id": "8f14e45f-ea71-4c9a-9f11-2a3b4c5d6e7f",
  "intent": "support.personal_grievance_status",
  "confidence_band": "high | medium | low",
  "clarification_needed": false,
  "reply": "...",
  "language": "hi",
  "citations": [
    {
      "document_id": "doc_status_guide_v1",
      "title": "Grievance Status Guide",
      "citation_label": "LokSuno Status Guide",
      "source_origin": "loksuno_application",
      "source_url_or_route": "/help"
    }
  ],
  "suggested_actions": [
    { "topic_id": "my_grievances", "label": "View Grievance Details", "route": "/?view=my_grievances" }
  ],
  "emergency_bypass_triggered": false,
  "handoff_recommended": false,
  "trace_id": "tr_01J..."
}
```
> **Note:** Every `suggested_actions[*].route` MUST be server-resolved from `APPROVED_NAVIGATION_REGISTRY` using `topic_id`; arbitrary model-generated URLs or external redirects are rejected.
```

---

## 3. Human Support & Callback Contracts (A06)

### 3.1 Handoff Lifecycle State Machine
- **States:** `CONSENT_PENDING` → `QUEUED` | `NO_AGENT_AVAILABLE` → `CONNECTED` → `COMPLETED` | `FAILED` | `CANCELLED`.
- **Key Rules:**
  1. **Explicit Consent Gate:** Before creating a handoff or callback, the UI must obtain explicit citizen confirmation (`consent_to_share_summary = true`) showing the bounded summary to be shared.
  2. **Support Handoff ≠ Grievance Assignment:** A06 connects citizens to portal support/helpdesk personnel, **never** assigns or reassigns official municipal grievances (`app.grievance_assignments` / O2 / O11).
  3. **No False Online Claims:** If no support staff availability feed is connected or all agents are offline, A06 MUST return `NO_AGENT_AVAILABLE` and offer `callback_request` or Standard Form (`/?view=new_grievance`).
  4. **Phone Call Clarity:** An in-app chat handoff never transfers a live PSTN telephone call; phone assistance uses either `callback_request` (async) or `Call 112` (immediate emergency).

---

## 4. Support Telemetry & Outcomes Contract (A09)

### 4.1 Allowed Event Types
- `support.session.started`
- `support.question.answered`
- `support.question.unresolved`
- `support.knowledge.retrieved`
- `support.personal_tool.called`
- `support.tool.succeeded`
- `support.tool.failed`
- `support.human_handoff.requested`
- `support.human_handoff.completed`
- `support.callback.requested`
- `support.feedback.submitted`

### 4.2 Telemetry Event Envelope
```json
{
  "event_id": "UUID",
  "domain": "citizen_support",
  "event_type": "support.question.answered",
  "timestamp": "2026-12-01T18:30:00Z",
  "outcome": "success | unresolved | failed | cancelled",
  "trace_id": "tr_01J...",
  "safe_dimensions": {
    "intent": "support.app_navigation",
    "locale": "mr",
    "channel": "web_widget | assistant_page | voice_mode",
    "auth_state": "authenticated | anonymous",
    "tool_name": "application_help",
    "latency_ms": 420,
    "citation_count": 1
  }
}
```

### 4.3 Privacy & Metric Integrity Invariants
1. **Strict PII Exclusion:** Telemetry MUST NEVER contain raw citizen messages, grievance descriptions, tracking references, emails, phone numbers, GPS coordinates, access tokens, or passwords.
2. **Outcome Separation:** `support.question.answered` measures AI support resolution only and MUST NEVER be counted as a government grievance resolved (`app.grievances.status = 'RESOLVED'`).
