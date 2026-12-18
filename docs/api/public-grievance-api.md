# I6 — Public Grievance Data API Contract

Base path: `/api/v1/public/grievances`

## Endpoints
- `GET /metadata` — Returns P4/P6 availability, rate-limiter backend, pagination bounds, `allowed_fields`, `excluded_fields`, `allowed_filters`, and `allowed_sorts`.
- `GET /` — Paginated allowlisted public grievance list (`page <= 40`, `page_size <= 25`, max 2 simultaneous filters from `category_id`, `department_code`, `broad_taluka`, `canonical_status`, `q`, `sort` in `newest|oldest`).
- `GET /{public_reference}` — Single allowlisted public projection validated against `^LS-\d{4}-[A-Z0-9]{4,16}$`.

## Error Behaviour
- `503 Service Unavailable`: Shared rate limiter, P4 anonymisation, or P6 record disclosure policy is unavailable.
- `429 Too Many Requests`: Rate limit exceeded (includes `Retry-After` header).
- `400 Bad Request`: Invalid `public_reference`, excessive pagination, >2 simultaneous filters, or unsupported status filter.
- `404 Not Found`: Public reference not found or excluded by sensitivity/identity-hiding/draft rules.
