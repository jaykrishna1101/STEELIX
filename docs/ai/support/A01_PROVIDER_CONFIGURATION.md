# LokSuno AI — A01: Provider Configuration & Activation

**Status:** Implemented (A01)  
**Modules:** `config.py`, `provider.py`

---

## 1. Environment Variables (`LOKSUNO_AI_SUPPORT_*`)

A01 reads configuration through `AiSupportSettings` (`backend/app/features/ai_support/config.py`) using `env_prefix="LOKSUNO_AI_SUPPORT_"` so `backend/app/core/config.py` remains untouched during isolated module development.

| Variable | Default | Description |
|---|---|---|
| `LOKSUNO_AI_SUPPORT_PROVIDER` | `"unconfigured"` | Provider backend: `"unconfigured"`, `"openai_compatible"`, or `"fake"` (tests only). |
| `LOKSUNO_AI_SUPPORT_MODEL` | `"gpt-4o-mini"` | Model identifier sent to the OpenAI-compatible endpoint. |
| `LOKSUNO_AI_SUPPORT_API_KEY` | `None` | Server-side API key (`repr=False`, never logged or returned to clients). |
| `LOKSUNO_AI_SUPPORT_BASE_URL` | `None` | Base URL for OpenAI-compatible chat completions API (defaults to `https://api.openai.com/v1` when omitted). |
| `LOKSUNO_AI_SUPPORT_TIMEOUT_SECONDS` | `12.0` | HTTP request timeout in seconds (`1.0`–`60.0`). |
| `LOKSUNO_AI_SUPPORT_MAX_OUTPUT_TOKENS` | `700` | Maximum completion tokens (`64`–`4096`). |
| `LOKSUNO_AI_SUPPORT_TEMPERATURE` | `0.2` | Sampling temperature (`0.0`–`1.0`). |
| `LOKSUNO_AI_SUPPORT_AUTH_SESSION_TTL_HOURS` | `24` | Authenticated session TTL. |
| `LOKSUNO_AI_SUPPORT_ANON_SESSION_TTL_HOURS` | `2` | Anonymous session TTL. |
| `LOKSUNO_AI_SUPPORT_MAX_MEMORY_TURNS` | `20` | Bounded turn window size. |
| `LOKSUNO_AI_SUPPORT_MAX_MEMORY_TOKENS` | `8000` | Bounded token budget for context window. |
| `LOKSUNO_AI_SUPPORT_MAX_MESSAGE_CHARS` | `4000` | Maximum citizen message length. |
| `LOKSUNO_AI_SUPPORT_RATE_LIMIT_MESSAGES_PER_MINUTE` | `20` | Sliding-window rate limit per caller/session. |

---

## 2. Provider Implementations

### `UnconfiguredSupportProvider` (Default)
- Used when `provider == "unconfigured"` or when `provider == "openai_compatible"` without an API key.
- Raises `SupportRuntimeError(SupportErrorCode.PROVIDER_UNAVAILABLE)` cleanly without fabricating AI responses.
- The orchestrator catches this and returns a localized, citizen-friendly fallback envelope with standard LokSuno navigation actions.

### `OpenAICompatibleSupportProvider`
- Uses `httpx.AsyncClient` against `<base_url>/chat/completions` with `response_format={"type": "json_object"}`.
- Parses structured JSON into `SupportLLMResponse` (`intent`, `confidence_band`, `clarification_needed`, `clarifying_question`, `reply`, `language`, `proposed_tools`).
- Normalizes:
  - `httpx.TimeoutException` → `PROVIDER_TIMEOUT`
  - HTTP `4xx`/`5xx` or network errors → `PROVIDER_UNAVAILABLE`
  - Malformed JSON or schema mismatch → `PROVIDER_INVALID_RESPONSE`

### `FakeSupportProvider` (Test Only)
- Deterministic in-process provider fake for unit, safety, and evaluation tests (`provider="fake"`).
