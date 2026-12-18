# LokSuno AI — A01: Evaluation & Test Framework

**Status:** Implemented (A01)  
**Test Directory:** `backend/tests/ai_support/`

---

## 1. Test Suites

| File | Coverage |
|---|---|
| `test_ai_support_sessions_and_memory.py` | Authenticated session ownership & cross-user `403`, anonymous SHA-256 token hashing & constant-time verification, 24h/2h TTL expiration (`410`), and `BoundedMemoryManager` 20-turn / 8,000-token eviction. |
| `test_ai_support_tools_and_provider.py` | Unregistered tool rejection, `UNEXPECTED_AUTH_PARAMETER` blocking of model-injected `is_authenticated`, `INVALID_NAVIGATION_TOPIC` blocking of arbitrary redirect URLs, honest `TOOL_UNAVAILABLE` for A02/A03/A06 tools, `AUTH_REQUIRED` enforcement, tool timeout & idempotency-key deduplication, `UnconfiguredSupportProvider`, and `OpenAICompatibleSupportProvider` timeout / malformed-JSON / success normalization. |
| `test_ai_support_orchestrator_and_eval.py` | Dynamic multilingual (`en`, `hi`, `mr`, Hinglish) intent evaluation, genuine corruption complaint non-blocking, ambiguous intent clarification, prompt-injection & SQL/RLS attack blocking, emergency `112` immediate bypass, provider timeout graceful fallback, sliding-window rate limiting (`429`), session resume/close (`DELETE`), feedback endpoint, and PII scrubbing in `citizen_support` telemetry. |

---

## 2. Running the Suite & Quality Checks

From `hackfusion-grievance-platform/backend`:

```bash
.\.venv\Scripts\python.exe -m ruff check app/features/ai_support tests/ai_support
.\.venv\Scripts\python.exe -m ruff format --check app/features/ai_support tests/ai_support
.\.venv\Scripts\python.exe -m pytest tests/ai_support -v
```
