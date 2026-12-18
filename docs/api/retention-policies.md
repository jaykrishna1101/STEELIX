# P8 — Data Retention & Archival Policies API Contract

## Purpose
Enforces statutory data retention periods (DPDP Act, e-Governance standards) across citizen grievances, evidence attachments, PII details, and audit records, with support for legal hold overrides and simulation dry-runs.

## Endpoints

### `GET /api/v1/retention/policies`
Returns the active retention schedule and rules across all data categories.

- **Auth:** Bearer JWT required.
- **Response:** `200 OK` `RetentionPoliciesListResponse`

### `POST /api/v1/retention/simulate`
Dry-run preview that computes how many records/attachments are eligible for archival/purging vs protected under active legal hold.

- **Auth:** Bearer JWT required (`supervisor` or `admin`).
- **Response:** `200 OK` `RetentionSimulationResponse`

### `POST /api/v1/retention/execute`
Executes archival/purging for an expired data category, strictly respecting active legal holds.

- **Auth:** Bearer JWT required (`admin` only).
- **Request Body:** `{ "data_category": string }`
- **Response:** `200 OK` `RetentionExecutionResponse`

### `POST /api/v1/retention/legal-hold`
Places or releases a legal hold on a grievance or attachment.

- **Auth:** Bearer JWT required (`supervisor` or `admin`).
- **Request Body:** `LegalHoldRequest`
