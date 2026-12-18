# O13 Architecture — Priority Work Queue

**Feature ID:** O13 — Priority Work Queue and Deterministic Case Prioritisation  
**Branch:** `feat/O13-priority-work-queue` (stacked cleanly on verified O7 `feat/O7-department-work-queue` commit `69661c1`)  
**Owner:** Developer A  
**Status:** Priority summary counts, deterministic server-side priority ordering with secondary age/SLA sorts, and `/officer/priority` UI complete; live officer login shell (`O1`), assignment/priority mutations (`O2`), and O3 transitions awaiting Developer B's consolidated integration.

---

## 1. Existing Canonical Priority Model

Confirmed across `supabase/migrations/20261127000300_app_reference_tables.sql` and `20261127000500_app_grievances_and_privacy.sql`:
- Column `app.grievances.priority` accepts strictly `('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')` initialized by DB trigger `app.enforce_grievance_category_policy` from `app.category_master.default_priority`.
- Queue index `idx_grievances_queue_scope ON app.grievances (department_id, jurisdiction_id, status, priority)` and `idx_grievances_sla_due ON app.grievances (sla_due_at)` already exist — **zero new migrations are needed for O13**.
- Priority is deterministic and read-only in O13: zero AI scores, zero complaint-volume inference, and zero automatic DB priority modification. Missing/unexpected priority values sort deterministically last (`rank = 5`).

---

## 2. Deterministic Ordering & Separation from SLA

Priority rank order:
1. `CRITICAL` (rank 1)
2. `HIGH` (rank 2)
3. `MEDIUM` (rank 3)
4. `LOW` (rank 4)
5. Missing / unspecified (rank 5)

Supported secondary orderings via `GET /api/v1/officer/grievances?sort=...`:
- `priority_oldest` *(default for O13)*: `priority_rank ASC, g.created_at ASC, g.id ASC`
- `priority_newest`: `priority_rank ASC, g.created_at DESC, g.id DESC`
- `priority_recently_updated`: `priority_rank ASC, g.updated_at DESC, g.id DESC`
- `priority_sla_due`: `priority_rank ASC, g.sla_due_at ASC NULLS LAST, g.created_at ASC, g.id ASC`

All sort variants include deterministic tie-breaker `g.id` so paginated slices never skip or duplicate cases. Priority rank always precedes `sla_due_at`, keeping canonical priority distinct from SLA deadline urgency.

---

## 3. Extended O7 API Contract (`GET /api/v1/officer/grievances`)

Rather than duplicating queue logic, O13 extends O7's `OfficerWorkQueueResponse` and `OfficerQueueQuery`:
- New sort enum options added to `QueueSortOption`: `priority_oldest`, `priority_newest`, `priority_recently_updated`, `priority_sla_due` (alongside existing O7 options `newest`, `oldest`, `recently_updated`).
- New response object `priority_counts`:
  ```json
  {
    "critical": 2,
    "high": 5,
    "medium": 3,
    "low": 1,
    "unspecified": 0,
    "total": 11
  }
  ```
  Computed in PostgreSQL using `COUNT(*) FILTER (WHERE ...)` against the **identical** RLS-scoped and filter-scoped `WHERE` predicate so summary cards and queue results always match.

---

## 4. Security & Privacy Guarantees

O13 inherits every O7 authorization and RLS control unchanged:
- Supabase Bearer JWT validated (`401` if missing).
- Active `officer` / `supervisor` role in `app.staff_assignments` verified server-side (`403` for citizens or deactivated staff).
- Cross-department `department_id` query parameters rejected (`403`).
- `is_sensitive = true` restricted exclusively to explicitly assigned officers (`g.assigned_officer_id = actor_user_id`).
- No `app.grievance_private_details` or citizen PII exposed in queue responses.
