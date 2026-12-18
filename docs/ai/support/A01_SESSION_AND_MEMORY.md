# LokSuno AI — A01: Session Lifecycle & Bounded Memory

**Status:** Implemented (A01)  
**Modules:** `session_manager.py`, `memory.py`, `schemas.py`  
**DB Proposal:** `docs/db/proposals/A01_support_sessions_and_messages.sql`

---

## 1. Session Ownership & Isolation

`SupportSessionManager` enforces strict separation between authenticated and anonymous callers:

### Authenticated Sessions
- Derived exclusively from server-verified `AuthenticatedCitizen` (`backend/app/core/auth.py` JWT verification).
- `owner_user_id` is stored on `SupportSessionRecord`.
- Access requires `citizen.user_id == session.owner_user_id`; mismatched authenticated users receive `SESSION_FORBIDDEN` (HTTP `403`).
- Default TTL: **24 hours** (`auth_session_ttl_hours = 24`).

### Anonymous Sessions
- Created when no valid Bearer token is provided (`owner_user_id = None`).
- Generates a cryptographically random URL-safe token (`secrets.token_urlsafe(32)`).
- Only the **SHA-256 hex digest** (`anon_token_hash`) is stored in the repository; the raw token is returned once on session creation (`anonymous_session_token`).
- Subsequent requests must supply `X-Support-Session-Token`, verified via constant-time comparison (`hmac.compare_digest`).
- Missing or mismatched tokens return `SESSION_FORBIDDEN` (HTTP `403`).
- Default TTL: **2 hours** (`anon_session_ttl_hours = 2`).

### Expiration & Closure
- Expired sessions (`now >= expires_at`) return `SESSION_EXPIRED` (HTTP `410`).
- Closed sessions (`is_active == False`) return `SESSION_NOT_FOUND` (HTTP `404`).

---

## 2. Bounded Short-Term Memory (`BoundedMemoryManager`)

`BoundedMemoryManager` prevents unbounded context growth and enforces privacy:

- **Turn Cap:** `max_memory_turns = 20` (most recent 20 turns retained in context window).
- **Token Budget:** `max_memory_tokens = 8000` (estimated conservatively at `max(1, len(content) // 4)` per message; older turns are dropped first while keeping the newest turn).
- **Message Length Cap:** `max_message_chars = 4000` enforced at API request validation (`SendSupportMessageRequest`).
- **Session-Scoped Non-PII `ConversationState`:**
  - `active_intent`: Current resolved intent ID (e.g., `support.app_navigation`).
  - `active_language`: `en` | `hi` | `mr`.
  - `pending_clarification`: Boolean indicating whether the assistant asked a clarifying question.
  - `recent_topics`: Bounded list (last 5) of approved navigation topic IDs.
  - `state_version`: Monotonic counter incremented per turn.
  - **Prohibited in State:** Raw PII (emails, phone numbers, Aadhaar, full addresses, GPS coordinates) and secrets are never persisted in `ConversationState`.

---

## 3. Repository Abstraction & Database Proposal

A01 defines a clean `SupportSessionRepository` protocol and ships `InMemorySupportSessionRepository` for runtime and test execution.

For PostgreSQL/Supabase persistence (to be reviewed and applied via the project's canonical migration workflow), see:
`docs/db/proposals/A01_support_sessions_and_messages.sql`

The proposal defines:
- `app.support_sessions` (RLS enabled + forced, owner/service isolation, TTL index).
- `app.support_messages` (RLS enabled + forced via parent `session_id`, `1..4000` char constraint).
