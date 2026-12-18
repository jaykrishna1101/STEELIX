# LokSuno â€” Remaining Features & Readiness Classification

Grounded directly in `REDESIGN_ACCEPTANCE_LEDGER.md` and live read-only hosted Supabase inspection (`2026-12-13`).

| Feature / Capability | Classification | Priority for Launch | Notes / Prerequisites |
|---|---|---|---|
| **Core Citizen, Officer, Supervisor & Admin UI + APIs** | **Implemented, Live Verification Pending** | **Essential** | `300/300` Vitest, `429` pytest pass locally; apply 3 pending SQL migrations & run `LIVE_INTEGRATION_TEST_PLAN.md`. |
| **Resolution & Dispute Image Evidence (Phase 4R)** | **Implemented, Live Verification Pending** | **Essential** | Requires `20261212000100_resolution_and_dispute_evidence.sql` on live DB. |
| **Hardened Staff Provisioning & Legal Holds (Phase 5A)** | **Implemented, Live Verification Pending** | **Essential** | Requires `20261213000100_phase5_access_hierarchy_and_governance_fixes.sql` on live DB. |
| **Map Pin / Geocoded Coordinate Provenance (`BL-06`)** | **Implemented, Live Verification Pending** | **Essential** | Requires `20261211000100_grievance_location_provenance.sql` on live DB. |
| **Department AI Employee Execution & Supervisor Orchestration** | **Implemented, Live Verification Pending** | **Essential** | Local tests pass; verify live LLM provider key & worker execution post-migration. |
| **Gmail OAuth2 Integration & Read-Only AI Email Tools** | **Implemented, Live Verification Pending** | **Optional / Pilot** | `GMAIL_OAUTH_*` `SET` in `.env`; verify live connect/sync/revoke and mailbox encryption key before enabling. |
| **Knowledge Base & Vector RAG (`pgvector 0.8.2`)** | **Implemented, Live Verification Pending** | **Essential** | `vector 0.8.2` verified live; verify live embedding & ACL retrieval. |
| **Worker Heartbeat Telemetry** | **Not Implemented (Honest `Unknown`)** | **Optional Enhancement** | `workflow_worker` works via `SKIP LOCKED`; `/admin/operations` honestly shows `Unknown (no heartbeat telemetry)`. |
| **SMTP Notification Outbox Delivery** | **Intentionally Gated (Fail-Closed)** | **Optional / Pilot** | `SMTP_*` env vars absent from root `.env`; fails closed without fake delivery. |
| **Video Resolution Proof (`resolution_video_evidence_enabled`)** | **Partially Implemented / Intentionally Gated** | **Deferrable** | `ffmpeg` & `ffprobe` **NOT_FOUND** on host; dedicated private video bucket/policies missing. Image proof works once `20261212000100` is applied. |
| **Public Grievance Tracking & Transparency (`F-21`)** | **Intentionally Gated (Fail-Closed `503`)** | **Deferrable** | `p6_public_record_disclosure_enabled=False`, `public_rate_limiter_backend="unavailable"`. |
| **Authorised Report Exports (`F-44`)** | **Intentionally Gated (Fail-Closed `503`)** | **Deferrable** | `p6_export_policy_enabled=False`. |
| **Identity Anonymisation Publication (`F-39`)** | **Intentionally Gated (`p4_anonymisation_enabled=False`)** | **Deferrable** | Preview projections work; publication gated. |
| **CNN Duplicate Image Detection (`F-46`)** | **Not Implemented / Prototype Only** | **Deferrable** | `enable_cnn_image_similarity=False`. |
| **External MCP / Webhook / DB Connectors (`F-54`)** | **Partially Implemented (Metadata Only)** | **Deferrable** | Stored as `unverified` metadata & secret references; zero runtime execution. |
| **Human Support Rep Queue (`F-20`)** | **Partially Implemented (Backend-Only Rep Queue)** | **Deferrable** | Citizen request/cancel UI works; live rep console honestly marked unavailable. |
| **Permanent Evidence Binary Deletion (Retention)** | **Not Implemented (DB Soft-Delete Only)** | **Deferrable** | `EVIDENCE_ATTACHMENTS` retention soft-deletes DB rows (`deleted_at`) without purging Storage binaries; UI discloses this honestly. |
