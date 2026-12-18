# P2 — Reference Repository Reuse Matrix

Inspection of the four cloned reference repositories in `HackFusion-Reference-Audit/` for P2 Before/After Audit Comparison.

| Reference Repo | Source Path Inspected | Reusable Pattern / Code | Destination Path in LokSuno | Adaptation / Notes |
|---|---|---|---|---|
| **FixMyStreet** | `HackFusion-Reference-Audit/fixmystreet/perllib/FixMyStreet/DB/Result/ModerationOriginalData.pm` & `AdminLog.pm` | Immutable moderation original-data snapshot + admin action log with `reason` and `whenedited` timestamp | `Project/hackfusion-grievance-platform/backend/app/schemas/officer_audit.py` | Adapted into an allowlisted `AuditFieldDiff` before/after contract rather than storing/exposing raw unredacted moderation snapshots. |
| **agent-flow** | `HackFusion-Reference-Audit/agent-flow/web/components/agent-visualizer/timeline-panel.tsx` | Chronological expandable event timeline with actor/source metadata | `Project/hackfusion-grievance-platform/frontend/src/features/officer-portal/AuditEventList.tsx` | Adapted to LokSuno's accessible `<button aria-expanded>` disclosure pattern with non-color-only before/after badges. |
| **Claude-Office** | `HackFusion-Reference-Audit/Claude-Office/src/events.ts` | Typed immutable event union with correlation/source metadata | `Project/hackfusion-grievance-platform/backend/app/services/officer_audit_service.py` | Applied strict typed event normalization (`P1AuditEventRecord`) that rejects/skips malformed events safely. |
| **Sahana Eden** | `HackFusion-Reference-Audit/eden/modules/core/filters/date.py` | Bounded date-range filtering (`ge`, `le`) | `Project/hackfusion-grievance-platform/backend/app/services/officer_audit_service.py` | Applied `date_from` / `date_to` validation (`date_from <= date_to`) on `occurred_at`. |
