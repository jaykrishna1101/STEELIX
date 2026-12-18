# P4 — Identity Anonymisation & Safe Projections API Contract

## Purpose
Guarantees that public outputs, transparency reports, and cross-department disclosures never expose citizen PII, confidential phone hints, precise home GPS coordinates, or details of sensitive grievances.

## Endpoints

### `GET /api/v1/privacy/anonymised-grievance/{ref_or_id}`
Returns a privacy-safe projection of a grievance for public or non-privileged consumption.

- **Query Params:** `audience` (`PUBLIC`, `OFFICER_EXTERNAL`, `OPEN_DATA`, `TRANSPARENCY_REPORT`)
- **Response:** `200 OK` `AnonymisedGrievanceProjection`
  - `tracking_ref`: string
  - `title`: string (anonymised if sensitive)
  - `status`: string
  - `category_name`: string
  - `broad_locality`: string
  - `broad_taluka`: string
  - `pseudonym_reporter`: string (`Citizen #****-abcd` or `Confidential Complainant`)
  - `masked_contact`: string or null
  - `exact_coordinates_withheld`: bool
  - `is_sensitive`: bool
  - `redacted_fields`: list of string

### `POST /api/v1/privacy/project-safe-export`
Accepts a batch of grievance IDs and exports them with deterministic pseudonymisation and disclosure audit logging.
