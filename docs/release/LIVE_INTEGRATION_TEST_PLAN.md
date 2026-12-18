# LokSuno â€” Post-Migration Live Integration Test Plan

**Status:** **NOT RUN** â€” Execute ONLY after the 3 pending hosted migrations are explicitly authorized and applied. Use **isolated synthetic test accounts and synthetic records**; never expose or modify real citizen records.

---

## 1. Test Identities Required (Synthetic)
- `citizen_a` (standard verified citizen, completed profile)
- `citizen_b` (second citizen for cross-owner denial checks)
- `officer_d1` (active officer, Water Supply Department, Nanded taluka)
- `officer_d2` (active officer, Roads Department â€” cross-department denial)
- `supervisor_d1` (active supervisor, Water Supply Department)
- `platform_admin` (active `app.platform_admins` member with **no** staff assignment)

## 2. Automated Hosted RLS Suite
- Run the **15 skipped hosted pytest integration tests** against the migrated database to confirm live RLS isolation, forced policies, and storage owner rules.

## 3. End-to-End Synthetic Grievance Lifecycle
1. **Manual Reporting + Map Pin:** `citizen_a` submits a grievance with manually placed map pin -> confirm `location_source = 'MANUAL_MAP_PIN_CONFIRMED'` persists in `app.grievance_locations`.
2. **Geocoded Search + Evidence:** `citizen_a` attaches valid JPEG/PDF -> confirm `Greviance_uploads` signed URL works for `citizen_a` and fails (`403`) for `citizen_b`.
3. **Sahayak-Assisted Draft:** `citizen_a` drafts via Sahayak -> confirms draft transfers into `NewGrievanceScreen` -> submits once (`Idempotency-Key` replay returns same record).
4. **Worker Classification & Routing:** Start `python -m app.jobs.workflow_worker` -> verify job lease, classification completion, and case appears in `officer_d1` Inbox.
5. **Officer Investigation & Internal Note:** `officer_d1` assigns/updates status (`expected_version` checked; stale `409` rejected) and adds an internal note -> confirm `citizen_a` cannot see internal note.
6. **Citizen Communication:** Exchange bidirectional `REPLY`/`CLARIFICATION` messages; verify `citizen_b` gets `403`.
7. **Resolution With Photo Evidence:** `officer_d1` uploads resolution photo (`STAGED` -> `FINALIZED` inside transition) -> verify `grievance_resolution_attempts` row created (`attempt_number = 1`) and `grievance_lifecycle_evidence` finalized.
8. **Supervisor Closure Review:** `supervisor_d1` inspects attempt + photo -> approves closure -> confirms `is_citizen_visible = true`.
9. **Citizen Resolution Review & Formal Dispute:** `citizen_a` views resolution photo -> submits formal dispute with counter-evidence photo -> verify `grievance_disputes.resolution_attempt_id` links to attempt `1`.
10. **Supervisor Dispute Decision & Reopen:** `supervisor_d1` reopens case -> verify attempt `1` and its evidence remain immutable and visible in history when attempt `2` is later created.

## 4. Security, Provisioning & Governance Checks
- **Cross-department / sensitive:** `officer_d2` gets `403` on `officer_d1` case; sensitive case hidden from non-assigned officer.
- **Admin without staff assignment:** `platform_admin` accesses `/admin/*`, manages users, cannot open unauthorized officer grievance detail workspace.
- **Staff provisioning (`20261213000100`):** Test `PROMOTE` (`officer` -> `supervisor`) deactivates obsolete lower-tier row in same department while preserving multi-dept assignments; test self-modification denied (`42501`); test `REVOKE` returns `P0002`/`404` when no active row exists.
- **Legal Hold Protection:** Place overlapping holds on a grievance with lifecycle evidence -> release one hold -> verify `legal_hold_protected` stays `true` until **both** holds are released; confirm staged cleanup skips protected rows.
- **Public Tracking Fail-Closed:** Confirm `GET /api/v1/public/grievances/{ref}` returns `503` with `p6_public_record_disclosure_enabled=False`.
- **Auth Round-Trips:** Confirm live email/password, password recovery, invite activation (`type=invite`), and Google OAuth PKCE returning to `/portal/report?category=water-supply`.
- **Cleanup:** Delete/archive all synthetic test records and test storage objects after verification completes.
