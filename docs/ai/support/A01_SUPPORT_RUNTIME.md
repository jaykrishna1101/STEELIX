# LokSuno AI — A01: Citizen Support Runtime Architecture

**Status:** Implemented (A01)  
**Module:** `backend/app/features/ai_support/`  
**Branch:** `feat/ai-a00-support-contract`  
**Contract Reference:** `docs/ai/support/A00_SUPPORT_DOMAIN_CONTRACT.md`

---

## 1. Purpose & Scope

A01 establishes the foundational server-side runtime for the LokSuno Citizen Support AI (`backend/app/features/ai_support/`). It implements:

- Server-side LLM provider abstraction (`SupportLLMProvider`) with strict separation from SDKs.
- Controlled orchestration pipeline (`CitizenSupportOrchestrator`) with intent classification, clarification handling, tool execution, and safe fallback envelopes.
- Authenticated and anonymous session lifecycle management (`SupportSessionManager`) with strict ownership isolation.
- Bounded short-term conversation memory (`BoundedMemoryManager`) with non-PII structured state tracking.
- Prompt-injection/secret-exfiltration defenses, emergency `112` immediate bypass, and allow-listed tool validation (`guardrails.py`, `tool_validation.py`, `tool_registry.py`).
- Privacy-safe telemetry emission under `domain="citizen_support"` (`telemetry.py`).
- FastAPI router (`router.py`) and dependency wiring (`dependencies.py`) ready to be mounted in integration without modifying `backend/app/main.py` during Developer A's isolated module work.

### Clear Boundary: Existing vs. A01 vs. Future (A02–A09)

| Capability | Status | Location / Notes |
|---|---|---|
| Supabase JWT verification (`AuthenticatedCitizen`, `get_current_citizen`) | **Existing Platform** | `backend/app/core/auth.py` |
| Core grievances, departments, notifications, audit tables | **Existing Platform** | `app.grievances`, `app.departments`, `app.notifications` |
| AI Support Runtime, Orchestrator, Safety, Memory, Session API | **Implemented in A01** | `backend/app/features/ai_support/` |
| `app.support_sessions` & `app.support_messages` DB persistence | **Proposed in A01** | `docs/db/proposals/A01_support_sessions_and_messages.sql` (A01 uses `InMemorySupportSessionRepository` behind `SupportSessionRepository` interface) |
| Knowledge retrieval (`knowledge_search`, `department_catalogue`) | **Future (A02)** | Tool specs registered as disabled (`TOOL_UNAVAILABLE`) |
| Personal grievance status & updates (`grievance_status_lookup`, `citizen_updates_summary`) | **Future (A03)** | Tool specs registered as disabled (`TOOL_UNAVAILABLE`, `requires_auth=True`) |
| Human support / callback handoff (`human_support_handoff`) | **Future (A06)** | Tool spec registered as disabled (`TOOL_UNAVAILABLE`) |
| Global router registration in `backend/app/main.py` | **Deferred to Integration** | `router` defines `/ai/support/*` and is tested via FastAPI `TestClient` |

---

## 2. Module Layout (`backend/app/features/ai_support/`)

| File | Responsibility |
|---|---|
| `config.py` | `AiSupportSettings` (`env_prefix="LOKSUNO_AI_SUPPORT_"`) for provider, timeouts, TTLs, memory limits, and rate limits. |
| `schemas.py` | Strict Pydantic v2 request/response/state models (`extra="forbid"`). |
| `errors.py` | `SupportErrorCode`, `SupportRuntimeError`, localized `en`/`hi`/`mr` fallback messages, `build_safe_error_envelope`. |
| `intent.py` | `INTENT_REGISTRY` covering all 14 A00 intents, dynamic intent resolution, and allowed-tool mapping. |
| `provider.py` | `SupportLLMProvider` ABC, `UnconfiguredSupportProvider`, `OpenAICompatibleSupportProvider`, `FakeSupportProvider`, and `create_support_provider`. |
| `session_manager.py` | `SupportSessionRepository` protocol, `InMemorySupportSessionRepository`, and `SupportSessionManager` (SHA-256 hashed anonymous tokens, TTLs). |
| `memory.py` | `BoundedMemoryManager` enforcing max 20 turns / 8,000 tokens and non-PII `ConversationState`. |
| `tool_validation.py` | Strict tool input schemas, `APPROVED_NAVIGATION_REGISTRY` (14 routes), `reject_model_auth_overrides`, and `ToolExecutionContext`. |
| `tool_registry.py` | `SupportToolRegistry` with allow-listed handlers, timeout enforcement, idempotent retries, and idempotency-key deduplication. |
| `guardrails.py` | Emergency `112` bypass, prompt-injection/SQL/secret probe detection, output sanitization, and system prompt construction. |
| `telemetry.py` | `SupportTelemetryEmitter`, `InMemoryTelemetryEmitter`, and `scrub_safe_dimensions` (`domain="citizen_support"`). |
| `orchestrator.py` | `CitizenSupportOrchestrator` (12-step pipeline) and `SupportRateLimiter`. |
| `dependencies.py` | FastAPI dependency providers (`get_optional_citizen`, `get_support_orchestrator`, etc.). |
| `router.py` | `APIRouter(prefix="/ai/support", tags=["ai-support"])` exposing session, message, and feedback endpoints. |

---

## 3. Orchestration Flow (12-Step Pipeline)

`CitizenSupportOrchestrator.handle_message(...)`:
1. **Session Verification:** Validates ownership (authenticated `user_id` or `X-Support-Session-Token` hash) and TTL expiration.
2. **Rate Limiting:** Enforces per-caller sliding-window rate limit (`SupportRateLimiter`, HTTP `429` / `RATE_LIMITED`).
3. **User Message Recording & Emergency Check:** Records user turn; if `is_emergency_utterance()` matches life-safety danger, immediately returns localized `112` guidance without invoking the LLM provider.
4. **Prompt-Injection / Secret-Probe Guard:** Detects instruction overrides, system-prompt/key exfiltration, or SQL injection attempts (`detect_prompt_injection_or_secret_probe`) and returns a safe refusal without calling the provider.
5. **Bounded Memory Assembly:** Builds `ConversationContextWindow` (max 20 turns, 8,000 tokens) + `ConversationState`.
6. **Provider Call:** Invokes `SupportLLMProvider.generate_turn(...)` with system prompt, bounded history, state, and tool metadata.
7. **Provider Error Handling:** Normalizes timeouts (`PROVIDER_TIMEOUT`), unavailable provider (`PROVIDER_UNAVAILABLE`), or malformed output (`PROVIDER_INVALID_RESPONSE`) into localized safe fallback envelopes (`suggested_actions` included, HTTP 200 graceful degradation).
8. **Intent Resolution:** Resolves intent via `resolve_intent()` and checks clarification need (`confidence_band == "low"` or `clarification_needed`).
9. **Controlled Tool Execution:** For each model-proposed tool call (capped at `max_tool_calls_per_turn = 3`), checks `is_tool_allowed_for_intent()`, validates arguments via `SupportToolRegistry`, injects server-verified `ToolExecutionContext`, and executes with timeout/retry.
10. **Output Sanitization:** Strips internal/secret patterns from `reply` (`sanitize_assistant_reply`) and filters `suggested_actions` against `APPROVED_NAVIGATION_REGISTRY` (`sanitize_suggested_actions`).
11. **Memory & State Persistence:** Appends assistant turn and updates `ConversationState` (`active_intent`, `active_language`, `pending_clarification`).
12. **Telemetry Emission:** Emits `support.response.generated` (or error/refusal events) under `domain="citizen_support"` with PII-scrubbed dimensions.

---

## 4. API Endpoints (`router.py`)

When mounted under `/api/v1` (during integration):
- `POST /api/v1/ai/support/sessions` — Create authenticated or anonymous support session.
- `GET /api/v1/ai/support/sessions/{session_id}` — Resume session with bounded history.
- `POST /api/v1/ai/support/sessions/{session_id}/messages` — Send citizen message and receive structured assistant response.
- `DELETE /api/v1/ai/support/sessions/{session_id}` — Close/deactivate support session.
- `POST /api/v1/ai/support/feedback` — Submit helpfulness feedback (`rating`: `helpful` | `not_helpful`).
