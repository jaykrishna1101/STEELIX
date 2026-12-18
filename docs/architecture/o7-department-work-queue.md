# O7 Architecture — Department Work Queue

**Feature ID:** O7 — Department Work Queue  
**Branch:** `feat/O7-department-work-queue`  
**Owner:** Developer A  
**Status:** Backend scoped queue API, schemas, filter/sort/pagination controls, and frontend `/officer` queue workspace implemented cleanly; full end-to-end officer login shell (`O1`), assignment mutations (`O2`), and staff directory display names await Developer B's O1/O2 branches.

---

## 1. O1 / O2 Dependency Readiness

Inspection of `origin/master` (`1605406`) and remote branches (`origin/*`) confirmed:
- No `O1` or `O2` branches exist on `origin`, and `backend/app/api/v1/officer/.gitkeep` and `backend/app/api/v1/departments/.gitkeep` contain only placeholder files.
- **Database readiness is complete:** `supabase/migrations/20261127000400_app_users_and_staff.sql`, `20261127000500_app_grievances_and_privacy.sql`, and `20261127000800_indexes_grants_and_rls.sql` already define:
  - `app.staff_assignments` (`officer`, `supervisor`, `admin`, `department_id`, `jurisdiction_id`, `is_active`).
  - `app.grievances` (`department_id`, `jurisdiction_id`, `assigned_officer_id`, `status`, `priority`, `sla_due_at`, `is_sensitive`, `title`, `public_summary`).
  - Queue indexes (`idx_grievances_queue_scope`, `idx_grievances_assigned_officer`, `idx_grievances_sla_due`, `idx_staff_assignments_user_active`).
  - Strict RLS policies (`grievances_officer_select`, `grievances_supervisor_select`, `staff_assignments_self_select`).
- Therefore, **no new database migration is required for O7**.

Because `app.user_profiles` RLS restricts `SELECT` to `id = app.current_actor_id()`, queue cards expose `assigned_officer_id` and `is_assigned_to_me` honestly without bypassing RLS to look up colleague profile names until O2 adds an authorized staff directory view.

---

## 2. Security & Privacy Boundaries

1. **Authentication:** Requires valid Supabase Bearer token validated by `get_current_citizen` -> executes inside `open_rls_transaction(actor.user_id)`. Unauthenticated callers receive HTTP `401`.
2. **Fail-Closed Staff Check:** `officer_queue_service.py` checks `app.staff_assignments` inside PostgreSQL (`is_active = true AND role IN ('officer', 'supervisor')`). Citizen accounts or deactivated staff receive HTTP `403`.
3. **Cross-Department Enforcement:** Browser-supplied `department_id` is validated against the actor's active `app.staff_assignments` department IDs. Requesting any unassigned department returns HTTP `403`.
4. **Sensitive Case Isolation:** Queries honor `g.is_sensitive`:
   - Officers see sensitive cases only when explicitly assigned (`g.assigned_officer_id = actor_user_id`), matching `grievances_officer_select`.
   - Supervisors see non-sensitive (`g.is_sensitive = false`) cases within their department/jurisdiction scope, matching `grievances_supervisor_select`.
5. **Citizen Privacy:** `app.grievance_private_details`, citizen emails, phones, `citizen_user_id`, and internal notes are **never** joined, searched, or serialized in queue summaries.

---

## 3. API Contract (`GET /api/v1/officer/grievances`)

### Query Parameters
- `department_id`: `uuid | null` (must belong to actor's active assignments, else `403`)
- `status`: `CanonicalStatus | null`
- `category`: `string | null` (matches `category_id` or `category_name`)
- `subcategory`: `string | null`
- `jurisdiction_id`: `uuid | null`
- `assigned_officer_id`: `uuid | null`
- `unassigned`: `bool` (cannot be combined with `assigned_officer_id`, else `400`)
- `assigned_scope`: `'all' | 'assigned_to_me' | 'unassigned'`
- `priority`: `'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | null`
- `date_from`, `date_to`: `YYYY-MM-DD | null` (`400` if `date_from > date_to`)
- `search`: `string | null` (case-insensitive search over `tracking_ref`, `title`, `public_summary`, `category_name`, `subcategory`, `broad_locality`)
- `sort`: `'newest' | 'oldest' | 'recently_updated'` (allowlisted SQL ordering)
- `limit`: `int` (`1..50`, default `20`)
- `offset`: `int` (`>= 0`, default `0`)

### Response (`OfficerWorkQueueResponse`)
- `actor_user_id`, `staff_roles`, `permitted_departments`
- `total_count`, `limit`, `offset`, `has_more`
- `applied_filters`: normalized filter echo
- `filter_options`: permitted departments, scoped categories/subcategories, taluka jurisdictions, canonical statuses, priorities
- `items`: list of `OfficerQueueCaseCard`
