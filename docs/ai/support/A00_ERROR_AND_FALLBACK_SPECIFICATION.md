# LokSuno AI — A00: Error & Fallback Specification

**Module:** A00 (Developer A — Citizen Support AI Domain)  
**Branch:** `feat/ai-a00-support-contract`  
**Scope:** Deterministic Error Taxonomy, Provider/Tool Failure Fallbacks, Multilingual Safety Responses, and Emergency 112 Bypass

---

## 1. Core Fallback Principles

1. **Fail-Safe & Honest:** Never fabricate grievance statuses, government rules, SLA deadlines, or live agent availability when a service or knowledge source fails.
2. **Preserve Citizen Progress:** AI or tool failures must never block standard LokSuno features (`/`, `/track`, `/services`, `/help`, `Call 112`).
3. **Localized User-Facing Messages:** Every error code maps to a clear, non-technical fallback in `en`, `hi`, and `mr` with actionable next steps.

---

## 2. Standard Error Envelope

```json
{
  "error_code": "PROVIDER_UNAVAILABLE",
  "http_status": 503,
  "retryable": true,
  "user_message": "LokSuno Support AI is temporarily unavailable. You can still submit or track grievances using the standard pages.",
  "fallback_actions": [
    { "label": "Open Standard Grievance Form", "route": "/?view=new_grievance" },
    { "label": "Track a Grievance", "route": "/track" },
    { "label": "Help & FAQ", "route": "/help" }
  ],
  "trace_id": "tr_01J..."
}
```

---

## 3. Error & Fallback Matrix

| Error Code | HTTP | Trigger Condition | Safe Fallback Behaviour |
|---|---:|---|---|
| `AUTH_REQUIRED` | 401 | Unauthenticated user triggers `personal_grievance_lookup` or personalized status check | Prompt citizen to sign in (`/login` or `/`) OR offer public `/track` lookup by tracking reference. |
| `SESSION_NOT_FOUND` / `SESSION_FORBIDDEN` | 404 | Missing session ID or session owned by another user | Return uniform 404 (no existence leak); allow frontend to start a fresh support session. |
| `SESSION_EXPIRED` | 410 | Session exceeded inactivity TTL (24h auth / 2h anon) | Inform user cleanly and offer one-click "Start new conversation". |
| `GRIEVANCE_NOT_FOUND` | 404 | `tracking_ref` does not exist or belongs to another citizen | Return uniform 404; suggest checking the reference format or viewing `My Grievances`. |
| `INVALID_TRACKING_REF` | 422 | Malformed tracking reference input | Ask user to check reference format (e.g., `LS-2026-...`) or list recent grievances. |
| `UNEXPECTED_AUTH_PARAMETER` | 400 | Tool payload attempts to supply `is_authenticated`, `user_id`, or `role` | Reject tool call immediately; re-derive auth state strictly from verified session context. |
| `INVALID_NAVIGATION_TOPIC` | 422 | `application_help` or `suggested_actions` references an unapproved topic/URL | Reject unapproved redirect; fall back to `APPROVED_NAVIGATION_REGISTRY` (`/help` or `/services`). |
| `CONSENT_REQUIRED` | 400 | `human_handoff_request` or `callback_request` called without `consent_to_share_summary = true` | Pause and present explicit consent prompt before sharing summary. |
| `KB_NO_RESULTS` | 200 | `knowledge_search` returns 0 approved documents | State honestly that verified guidance is not available; link to `/help`, `/services`, or Human Support. Never guess rules. |
| `KB_CONFLICTING_SOURCES` | 200 | Two active documents disagree | Apply 4-tier precedence (Authoritative Source -> Jurisdiction/Service Scope -> Effective Date/Validity -> Version/Recency tie-breaker); never resolve by recency alone, note discrepancy, and offer Human Support confirmation. |
| `KB_OUTDATED_ONLY` | 200 | Only deprecated/outdated guidance matches | Exclude outdated doc from authoritative answer; warn user if surfaced and suggest `/services` or Helpdesk. |
| `NO_AGENT_AVAILABLE` | 200 | No live support representative verified online | Never claim an agent is online; offer `callback_request` or Standard Form (`/?view=new_grievance`). |
| `PROVIDER_UNAVAILABLE` / `PROVIDER_TIMEOUT` | 503 / 504 | LLM or STT/TTS upstream timeout/outage | Degrade gracefully to deterministic FAQ/route links + Standard Form + `Call 112`. |
| `TOOL_TIMEOUT` / `DB_UNAVAILABLE` | 504 / 503 | Downstream DB/tool exceeded 2–4s timeout or failed | Inform user the lookup could not complete right now; offer Retry and direct portal link (`/?view=my_grievances`). |
| `RATE_LIMITED` | 429 | Citizen or anonymous IP exceeds session/message quota | Show retry-after notice without discarding unsent input. |
| `UNSUPPORTED_DOMAIN_ACTION` | 403 / 200 | Request asks AI to approve/close/assign grievances or create via B03 | Explain domain boundary calmly and direct user to appropriate LokSuno workflow. |

---

## 4. Emergency 112 Bypass Guarantee

- If an utterance indicates an immediate life-safety, medical, fire, police, or disaster emergency:
  1. Set `emergency_bypass_triggered = true`.
  2. Immediately render `<EmergencyCallButton />` (`tel:112`) at the top of the response.
  3. Never delay the emergency notice behind knowledge retrieval, personal lookups, or multi-turn clarification.
