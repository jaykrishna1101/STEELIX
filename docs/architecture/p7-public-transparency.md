# P7 — Public Transparency Aggregate Data Service Architecture

## Overview
P7 provides unauthenticated, privacy-guarded aggregate grievance reporting under `/api/v1/public/transparency/*`. It reuses the established O15 metric definitions (`METRIC_DEFINITIONS`) and V6–V9 aggregation conventions while enforcing strict disclosure controls.

## Architecture & Privacy Controls
- **P4 Anonymisation Contract (`app/services/disclosure_contracts.py`):**
  - `PublicAnonymisationProvider` defines `is_available()`, `require_available()`, `apply_cell_suppression()`, and `validate_query_differencing()`.
  - By default (`p4_anonymisation_enabled=False`), `UnavailableP4AnonymisationProvider` **fails closed** with HTTP `503` (`P4_UNAVAILABLE_DETAIL`) until Developer B's P4 implementation is provisioned.
  - `SmallCellSuppressionEngine` enforces `k = 5` primary suppression plus **secondary suppression** whenever a single non-zero cell in a partition falls below `k`, preventing attackers from deducing hidden counts from visible totals.
- **Query Differencing Resistance:**
  - Maximum 2 simultaneous filter dimensions (`public_max_filter_dimensions=2`).
  - Reporting window bounded between 7 days and 366 days (`public_max_date_range_days=366`).
  - Public trend grains restricted to `week` and `month` (`day` is disallowed).
- **Sensitive & Identity-Hidden Exclusion:** All live queries enforce `g.status <> 'DRAFT'`, `COALESCE(g.is_sensitive, false) = false`, and `COALESCE(g.identity_hiding, false) = false`.
- **Source Separation:** Defaults to `LIVE_OPERATIONAL`. `SYNTHETIC_DEMO` is blocked (`403`) unless `allow_public_synthetic_demo=True`, and is never blended with operational counts.
- **O15 & O5 Alignment:** `sla_compliance_rate_pct` remains `unavailable` with `O5_UNAVAILABLE_REASON` until O5 working-day SLA calendars are active.
