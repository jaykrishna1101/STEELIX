# P7 — Public Transparency API Contract

Base path: `/api/v1/public/transparency`

## Endpoints
- `GET /summary` — Overall eligible intake, active backlog, resolved/closed count, resolution rate, median resolution hours, O5 SLA slot (`unavailable`), status & priority distributions.
- `GET /departments` — Department-wise aggregate counts and resolution metrics (no staff PII).
- `GET /categories` — Category-wise aggregate counts and resolution rates.
- `GET /trends` — Coarse `week` or `month` trend series (`day` disallowed).

## Query Parameters (Allowlisted)
- `data_source`: `LIVE_OPERATIONAL` (default) | `SYNTHETIC_DEMO` (blocked `403` unless `ALLOW_PUBLIC_SYNTHETIC_DEMO=true`)
- `department_id`: optional UUID (except `/departments`)
- `jurisdiction_id`: optional UUID
- `category_id`: optional string (`max_length=32`)
- `date_from`, `date_to`: optional ISO dates (span must be `7..366` days)
- `grain` (`/trends` only): `week` | `month`

## Error Behaviour
- `503 Service Unavailable`: P4 anonymisation provider is not active (`UnavailableP4AnonymisationProvider`).
- `403 Forbidden`: `SYNTHETIC_DEMO` requested when disabled.
- `400 Bad Request`: >2 filter dimensions, `date_from > date_to`, span < 7 days, or span > 366 days.
