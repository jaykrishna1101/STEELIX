# LokSuno Phase 5 — P7, I6, and I5 Implementation & Integration Report

- **Integration Branch:** `integration-loksuno-consolidation`
- **Stable Baseline (`origin/master`):** `1605406c7d91c03140bbc466bda96f93a728570a` (untouched)
- **Hosted Supabase Status:** No migrations applied; live hosted-DB tests remain skipped.

---

## 1. Feature Status, Branches & Merge Provenance

| Feature | Branch | Feature Commit | Merge Commit on `integration-loksuno-consolidation` | Runtime Activation Status |
| :--- | :--- | :--- | :--- | :--- |
| **P7 — Public Transparency Aggregate Data API** | `feat/P7-public-transparency-api` | `f83323c` | `0f04658` | **Fail-closed (`503`)** until P4 anonymisation provider is provisioned (`P4_ANONYMISATION_ENABLED=false`). |
| **I6 — Public Grievance Data API** | `feat/I6-public-grievance-api` | `1d5ee3c` | `63820c0` | **Fail-closed (`503`)** until P4, P6 record-disclosure policy, and a shared multi-worker rate limiter are provisioned. |
| **I5 — Authorised PDF, XLSX & CSV Export Service** | `feat/I5-report-export-service` | `bde7e44` | `cf68afa` | **Fail-closed (`503`)** until P6 export policy (`P6_EXPORT_POLICY_ENABLED=true`) and P1 DB audit function (`P1_audit_immutability.sql`) are active. |

---

## 2. API Endpoints & Contracts

- **P7 (`/api/v1/public/transparency/*`):**
  - `GET /summary`, `GET /departments`, `GET /categories`, `GET /trends` (`grain` in `week|month`).
  - Reuses O15 `METRIC_DEFINITIONS` and `O5_UNAVAILABLE_REASON` (`sla_compliance.status = "unavailable"`).
- **I6 (`/api/v1/public/grievances/*`):**
  - `GET /metadata`, `GET /` (bounded `page <= 40`, `page_size <= 25`, max 2 filters), `GET /{public_reference}` (`^LS-\d{4}-[A-Z0-9]{4,16}$`).
- **I5 (`/api/v1/reports/exports/*`):**
  - `POST /` (creates, P1-audits, and stages CSV/XLSX/PDF), `GET /{export_id}`, `GET /{export_id}/download`.
  - Reuses O15 (`get_department_performance_comparison`), V6 (`get_pivot_report`), and V7/V8 (`get_historical_trends`, `get_department_scorecards`).

---

## 3. P4, P6, and P1 Governance Status

- **P4 (`PublicAnonymisationProvider` in `app/services/disclosure_contracts.py`):**
  - Developer B's `P4` branch is not yet present on `origin`.
  - Default `UnavailableP4AnonymisationProvider` fails closed (`503`).
  - `SmallCellSuppressionEngine` enforces `k=5` primary suppression + secondary suppression + differencing guards (max 2 filter dims, 7–366 day window, no `day` grain on public endpoints).
  - Live queries exclude `DRAFT`, `is_sensitive = true`, and `identity_hiding = true`, and keep `SYNTHETIC_DEMO` disabled by default (`403`).
- **P6 (`PublicRecordDisclosurePolicy` & `P6_EXPORT_POLICY_ENABLED`):**
  - Developer B's `P6` branch is not yet present on `origin`.
  - Both I6 record-level release and I5 exports fail closed (`503`) by default until P6 is provisioned.
  - When enabled, I5 additionally enforces O1/O2 `_load_active_staff_scope` and restricts cross-department exports to `supervisor`/`admin` (`403` for citizens and single-dept officers).
- **P1 (`record_audit_event(..., allow_unprovisioned_fallback=False)`):**
  - I5 mandates P1 immutable audit logging before releasing any export artifact; P1 failure aborts export creation (`503`). Audit metadata never contains exported rows.

---

## 4. Allowlists, Rate Limiting & Export Security

- **I6 Allowlist (`PublicGrievanceProjection`):** `public_reference`, `public_title`, `category_id`, `category_name`, `subcategory`, `department_code`, `department_name`, `broad_taluka`, `canonical_status`, `status_label`, `priority`, `filed_month`, `resolved_at`. Explicitly excludes `id`, citizen PII, exact GPS, private locality, full description, attachments, officer IDs, internal notes, and audit events.
- **I6 Rate Limiting (`app/services/public_rate_limiter.py`):** Defaults to `UnavailableSharedRateLimiter` (`503`) in production; `InMemorySlidingWindowRateLimiter` is restricted to `app_env == "test"`. Ignores untrusted `X-Forwarded-For` unless `TRUST_PROXY_HEADERS=true`. Logs structured `loksuno.public_security` events without PII.
- **I5 Export Security:** Per-report `REPORT_FIELD_ALLOWLISTS`, CSV/XLSX formula-injection neutralization (`'`), pure-Python stdlib OOXML `.xlsx`, `fpdf2` PDF with safe text escaping, sanitized filenames, `Cache-Control: no-store, private`, owner re-check on download (`403`), and 300s TTL (`410 Gone` on expiry).

---

## 5. Migrations Proposed (Not Applied)

- `supabase/migrations/20261130001000_p7_i6_i5_governance.sql` — Prepared schema for `app.public_rate_limits`, `app.public_security_events`, and `app.report_export_jobs` with RLS. **Not applied to hosted Supabase.**

---

## 6. Remaining Blockers Before Production Activation

1. Delivery & integration of Developer B's **P4** (Anonymisation) and **P6** (Roles/Permissions) branches.
2. Provisioning a shared multi-worker rate limiter (PostgreSQL/Redis) for `I6` (`PUBLIC_RATE_LIMITER_BACKEND`).
3. DB steward review and application of `20261130001000_p7_i6_i5_governance.sql` alongside earlier prepared migrations (`C1`, `C8`, `C9`, `P9`, `P1`, `P3`, `O2`, `O3`) and `anon` read views/grants for P7/I6.
