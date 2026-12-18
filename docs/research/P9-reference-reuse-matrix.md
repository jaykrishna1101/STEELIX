# P9 — Reference Repository Reuse Matrix

| Reference Repo | Source Path Inspected | Pattern Inspected | Adaptation in LokSuno P9 | Not Reused & Licence |
|---|---|---|---|---|
| **FixMyStreet** | `HackFusion-Reference-Audit/fixmystreet/perllib/FixMyStreet/DB/Result/ModerationOriginalData.pm` | Separate immutable original-submission table (`moderation_original_data`) alongside mutable current record | Adapted to `app.grievance_original_snapshots` + `app.grievance_correction_requests` with RLS and optimistic locking (`version`) | Perl DBIx::Class ORM code not reused; AGPL-3.0 pattern attribution only |
| **Sahana Eden** | `HackFusion-Reference-Audit/eden/modules/core/methods/crud.py` | Request-review workflow with explicit reason and state transitions | Adapted to `PENDING` -> `APPROVED` / `REJECTED` / `CANCELLED` with P1 atomic audit guard | Web2py DAL not reused; MIT attribution |
| **agent-flow** | `HackFusion-Reference-Audit/agent-flow/web/components/agent-visualizer/timeline-panel.tsx` | Chronological request/decision timeline presentation | Adapted to `CitizenCorrectionSection.tsx` chronological correction history list | Canvas/visualizer code not reused; MIT attribution |
| **Claude-Office** | `HackFusion-Reference-Audit/Claude-Office/src/events.ts` | Typed immutable event contract for state mutations | Reused `P1AuditEventRecord` & `P1AuditEventWriter` contract | Electron/IPC code not reused; MIT attribution |
