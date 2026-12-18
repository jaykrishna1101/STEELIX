# I1 — Open311-Compatible Integration Adapter API Contract

## Purpose
Provides standard Open311 GeoReport v2 endpoints for automated civic reporting, cross-municipal data exchange, idempotency verification, and delivery auditing.

## Endpoints

### `GET /api/v1/open311/services.json`
Returns available service definitions compatible with the GeoReport v2 specification.

- **Response:** `200 OK` list of `Open311ServiceItem`

### `POST /api/v1/open311/requests.json`
Creates a new civic service request via the Open311 format, mapping it to LokSuno grievances with idempotency protection.

- **Request Body:** `Open311CreateRequest`
  - `service_code`: string (e.g. `ROAD_POTHOLE`, `WATER_LEAK`)
  - `description`: string
  - `lat`: float (optional)
  - `long`: float (optional)
  - `address_string`: string (optional)
  - `email`: string (optional)
  - `api_key`: string (optional)
  - `idempotency_token`: string (optional)
- **Response:** `200 OK` list with `Open311CreatedResponse`

### `GET /api/v1/open311/requests/{service_request_id}.json`
Fetches current status of a service request using its Open311 identifier.
