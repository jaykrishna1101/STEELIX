# P6 — Access Hierarchy & Role Permissions API Contract

## Purpose
Provides a configurable, strictly evaluated Role-Based Access Control (RBAC) hierarchy and admin staff provisioning engine spanning Citizen, Officer, Supervisor, and Admin tiers with explicit allow/deny enforcement.

## Endpoints

### `GET /api/v1/access/matrix`
Returns the global matrix of roles, privilege levels, and allowed permission tokens.

- **Auth:** Bearer JWT required.
- **Response:** `200 OK` `RolePermissionMatrixResponse`

### `POST /api/v1/access/check`
Evaluates whether the caller possesses a specific permission code.

- **Auth:** Bearer JWT required.
- **Request Body:** `{ "permission_code": string }`
- **Response:** `200 OK` `AccessCheckResponse` (`is_allowed: bool`, `effective_role: string`)

### `POST /api/v1/access/provision-staff`
Admin-only endpoint to assign or modify staff roles and department affiliations.

- **Auth:** Bearer JWT required (must have `admin` staff assignment).
- **Request Body:** `StaffProvisioningRequest`
  - `target_user_id`: UUID
  - `assigned_role`: `"officer"` | `"supervisor"` | `"admin"`
  - `department_id`: UUID or null
  - `action`: `"ASSIGN"` | `"REVOKE"` | `"PROMOTE"` | `"DEMOTE"`
  - `reason`: string
- **Response:** `200 OK` `StaffProvisioningResponse`
