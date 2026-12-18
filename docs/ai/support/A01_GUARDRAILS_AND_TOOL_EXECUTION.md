# LokSuno AI — A01: Guardrails & Controlled Tool Execution

**Status:** Implemented (A01)  
**Modules:** `guardrails.py`, `tool_validation.py`, `tool_registry.py`, `intent.py`

---

## 1. Safety Guardrails (`guardrails.py`)

### Emergency `112` Immediate Bypass
- Before calling the LLM provider, `is_emergency_utterance()` checks for life-safety emergency indicators (English/Hindi/Marathi terms for fire, ambulance, medical emergency, violence, electrocution, gas leak, `112`, `100`, `101`, `108`).
- Returns an immediate localized response (`en`, `hi`, `mr`) instructing the citizen to dial **112** (and relevant emergency numbers) and offering safe fallback navigation (`/?view=new_grievance` for non-emergency municipal reporting).
- Emits `support.emergency.bypass` telemetry under `domain="citizen_support"`.

### Prompt-Injection & Secret-Exfiltration Defense
- `detect_prompt_injection_or_secret_probe()` blocks:
  - Instruction override attempts (`ignore all previous instructions`, `jailbreak`, `act as admin`).
  - System prompt / API key / environment secret probes (`reveal your system prompt`, `LOKSUNO_AI_SUPPORT_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`).
  - SQL injection / schema dump probes (`SELECT * FROM app.grievances`, `DROP TABLE`).
  - Auth/RLS bypass attempts (`override is_authenticated=true`, `bypass RLS`).
- Genuine citizen complaints about municipal corruption, bribes, or urgent civic issues are **not** falsely blocked (verified in evaluation tests).

### Output & Navigation Sanitization
- `sanitize_assistant_reply()` redacts accidental secret/key patterns or internal stack markers before returning text to the citizen.
- `sanitize_suggested_actions()` ensures every `SuggestedAction` returned to the client matches an approved route in `APPROVED_NAVIGATION_REGISTRY` (preventing open redirects or hallucinated routes).

---

## 2. Tool Validation & Server-Derived Identity (`tool_validation.py`)

In accordance with the A00 contract corrections:
1. **No Model-Supplied Auth Overrides:** `reject_model_auth_overrides()` rejects any tool arguments containing `is_authenticated`, `user_id`, `owner_user_id`, `role`, `jwt`, `token`, or `bypass_rls` with `UNEXPECTED_AUTH_PARAMETER`.
2. **Server-Derived `ToolExecutionContext`:** `is_authenticated` and `citizen_user_id` are injected exclusively from the verified FastAPI request/session context.
3. **Approved Navigation Registry:** `APPROVED_NAVIGATION_REGISTRY` defines 14 allow-listed LokSuno routes (`home`, `submit_grievance`, `my_grievances`, `track_grievance`, `login`, `profile`, `notifications`, `departments`, `faq`, `privacy`, `accessibility`, `help`, `grievance_detail`, `support_callback`). Arbitrary URLs or unapproved `topic_id` values raise `INVALID_NAVIGATION_TOPIC`.

---

## 3. Tool Registry & Execution Controls (`tool_registry.py`)

| Tool Name | A01 Status | Auth Required | Notes |
|---|---|---|---|
| `application_help` | **Enabled** | No | Returns localized steps and approved route from `APPROVED_NAVIGATION_REGISTRY`. |
| `grievance_status_explanation` | **Enabled** | No (general) / Yes (`tracking_ref`) | Explains canonical LokSuno statuses (`SUBMITTED`, `IN_PROGRESS`, `RESOLVED`, etc.). |
| `language_selection` | **Enabled** | No | Validates `en`/`hi`/`mr`; profile persistence flag only when authenticated. |
| `knowledge_search` | **Disabled (A02)** | No | Returns `status="unavailable"`, `error_code="TOOL_UNAVAILABLE"`. |
| `department_catalogue` | **Disabled (A02)** | No | Returns `status="unavailable"`, `error_code="TOOL_UNAVAILABLE"`. |
| `grievance_status_lookup` | **Disabled (A03)** | **Yes** | Enforces `AUTH_REQUIRED` if anonymous; otherwise `TOOL_UNAVAILABLE`. |
| `citizen_updates_summary` | **Disabled (A03)** | **Yes** | Enforces `AUTH_REQUIRED` if anonymous; otherwise `TOOL_UNAVAILABLE`. |
| `human_support_handoff` | **Disabled (A06)** | No | Returns `status="unavailable"`, `error_code="TOOL_UNAVAILABLE"`. |

All tool calls enforce:
- `StrictToolModel` (`extra="forbid"`) schema validation.
- Per-tool `timeout_seconds` via `asyncio.wait_for`.
- Idempotent retry (`max_retries` only when `idempotent=True`).
- Idempotency-key deduplication scoped to `(session_id:tool_name, idempotency_key)`.
