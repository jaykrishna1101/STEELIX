# I3 — Email Notification Outbox & Retry API Contract

## Purpose
Provides reliable, non-blocking asynchronous email notification dispatch using the transactional outbox pattern, with exponential backoff retries, idempotency protection, and suppression list filtering.

## Endpoints

### `POST /api/v1/notifications/enqueue`
Enqueues a transactional email into the outbox. Checks suppression list and rejects duplicates via idempotency key.

- **Auth:** Bearer JWT required.
- **Request Body:** `EnqueueNotificationRequest`
  - `recipient_email`: string
  - `subject`: string
  - `body_text`: string
  - `body_html`: string (optional)
  - `idempotency_key`: string

### `POST /api/v1/notifications/dispatch-outbox`
Triggers an asynchronous dispatch cycle over pending outbox records.

- **Auth:** Bearer JWT required.
- **Response:** `200 OK` `OutboxDispatchResponse` (`dispatched_count`, `failed_count`, `suppressed_count`)

### `GET /api/v1/notifications/outbox`
Retrieves recent outbox entries with delivery status and retry counters.

### `POST /api/v1/notifications/suppress`
Adds an address to the permanent suppression list (e.g. bounce, spam complaint, unsubscribe).
