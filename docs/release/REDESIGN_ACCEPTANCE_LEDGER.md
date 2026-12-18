# LokSuno Redesign â€” Authoritative Acceptance Ledger (Phase 7)

Derived directly from `LOKSUNO_REDESIGN/FUNCTIONALITY_PRESERVATION.md` (Â§2 & Â§3). Contains **exact 1:1 mapping for all 62 features (`F-01`â€“`F-62`) and all 22 mandatory invariants (`P-01`â€“`P-22`)**.

**Status vocabulary:**
- **Locally Verified** â€” unit/contract/component/build/Playwright verified locally against mocks/isolated fixtures.
- **Integration Verified** â€” verified across live wired frontend+backend+DB boundary. *(Note: Live hosted DB writes & real Google OAuth are NOT authorized in Phase 7.)*
- **Gated** â€” intentionally disabled/fail-closed pending release prerequisites or missing runtime binary/policy.
- **Not Run** â€” requires isolated PostgreSQL/hosted Supabase/live third-party credentials not provisioned here.
- **Failed** â€” known active regression.

---

## 1. Feature Registry (`F-01`â€“`F-62`)

| ID | Feature (Exact Authority Name) | Status | Local / Hosted Evidence & Notes |
|---|---|---|---|
| `F-01` | Email + Password Authentication & Sign-Up | Locally Verified | `AuthPages.tsx`, `RegisterAndRecoveryPages.tsx`, `App.test.tsx`, `publicAndShell.test.tsx`; live Supabase Auth signup **Not Run**. |
| `F-02` | Google OAuth Sign-In | Locally Verified (Live **Not Run**) | `AuthPages.tsx`, `authService.ts` PKCE single-flight + `loksuno_pending_auth_return_to`; live Google OAuth round-trip **Not Run**. |
| `F-03` | Password Recovery & Staff Invite Activation | Locally Verified | `ForgotPassword?` link on `/login` & `/admin/login`, `type=invite` -> `Set New Password` (`authService.test.tsx`, `PhaseFSecurityAndRecovery.test.tsx`). |
| `F-04` | Passwordless Magic Link Auth | Gated | Orphaned `CitizenAuthPanel.tsx` kept unmounted; not advertised in UI; `authService.test.tsx` passing. |
| `F-05` | Multi-Portal Role Fencing | Locally Verified | `CitizenRouteGuard`, `OfficerRouteGuard`, `AdminLoginPage` `403` sign-out, `phase2RoutingAndGuards.test.tsx`, `adminPortal.test.tsx`. |
| `F-06` | Citizen Profile & Home Default Suggestion | Locally Verified | `user_profiles` columns verified present on live DB; `citizenInfoAndSubmission.test.tsx`. |
| `F-07` | Profile Avatar Upload & Canvas Crop | Locally Verified | Per-user partitioned `avatarStorage.ts`; client/metadata only (no backend storage table claimed). |
| `F-08` | DPDP Privacy Consent Management | Locally Verified | `ConsentPreferencesPanel.tsx` + backend consent APIs (`test_hosted_supabase_rls.py` hosted part **Not Run**). |
| `F-09` | Multilingual UI & 18-Language Machine Translation | Locally Verified | `LocaleProvider`, `publicNav` keys added in `en`/`hi`/`mr`; `i18n.test.ts`, `hardcodedStrings.test.ts`. |
| `F-10` | Accessibility Preferences | Locally Verified | `AccessibilityContext`, `accessibility.test.tsx`, `phase6_15_accessibility_desktop.png`. |
| `F-11` | Standard 4-Step Grievance Submission | Locally Verified | `NewGrievanceScreen.tsx`, `?category=` URL prefill, `Idempotency-Key` advisory lock (`citizenInfoAndSubmission.test.tsx`). |
| `F-12` | Location Picker, Browser GPS & Taluka Mismatch Check | Locally Verified (Hosted Migration Pending) | `location-service.ts` provenance fix (`20261211000100` confirmed **PENDING** on live DB). |
| `F-13` | Supporting Evidence Upload & Partial Failure Retry | Locally Verified | 5-file / 10 MB JPEG/PNG/WEBP/PDF, EXIF stripping, selective retry against same case (`citizenInfoAndSubmission.test.tsx`). |
| `F-14` | Citizen Offline Grievance Drafts | Locally Verified | IndexedDB `loksuno_offline_drafts` per-user partition, 7d TTL, honest non-file recovery notice. |
| `F-15` | Sahayak Multi-Turn Grievance Drafting & Form Bridge | Locally Verified | `grievanceDraftBridge.ts` IDB attachment transfer + quota/error reporting; no AI auto-submit. |
| `F-16` | Standalone AI Case Drafting Studio (B03) | Locally Verified | Legacy `/assistant` & `/assistant/voice` guarded behind `CitizenRouteGuard`; direct attachment/bridge repaired in Phase 4. |
| `F-17` | Sahayak Application Guidance & Spotlight Tours | Locally Verified | Dynamic `isAuthenticated` session context passed to `tourEngine` (hardcoded `true` removed in Phase 2). |
| `F-18` | Sahayak Speech-to-Text & TTS Voice Mode | Gated | Provider-gated ElevenLabs STT/TTS with cloud PII privacy block; text fallback always works. |
| `F-19` | Sahayak Attachment Analysis (Receipt Lookup & File Staging) | Locally Verified | Deterministic `pypdf` ref extraction + Pillow normalization; vision LLM disabled for citizens. |
| `F-20` | Human Support Escalation & Callback Tickets | Gated | Citizen request/cancel UI works; live rep queue honestly marked unavailable. |
| `F-21` | Public Transparency Aggregates & Public Grievance Search | Gated | `PublicTrackPage.tsx` handles fail-closed `503`/`404`/`429`; `p6_public_record_disclosure_enabled=False`, `public_rate_limiter_backend="unavailable"`. |
| `F-22` | Services Directory | Locally Verified | `ServicesDirectoryPage.tsx` explicit static guide notice, unknown slug recovery, `/login?returnTo=/portal/report?category=<slug>`. |
| `F-23` | Authenticated Grievance Tracking, Timeline & PDF Receipt | Locally Verified | Canonical `/portal/grievances/:trackingRef` refresh + Back/Forward (`phase2RoutingAndGuards.test.tsx`). |
| `F-24` | Spatial Radius & Polygon Map Search | Locally Verified | `/portal/grievances?view=map` & `/citizen/map` guarded, marker navigation preserves `trackingRef`. |
| `F-25` | Map Heatmaps, Geo Views & Service Area Overlays | Gated | Personal spatial intensity supported; unavailable cross-citizen heatmap / service areas remain honestly gated. |
| `F-26` | Citizenâ€“Department Communication Thread | Locally Verified | Immutable `REPLY`/`CLARIFICATION` thread separate from internal staff notes. |
| `F-27` | Resolution Verification Checklist (B08) | Locally Verified | Deterministic text comparison honestly labeled heuristic (no LLM/physical verification claim). |
| `F-28` | Citizen Resolution Feedback & Dispute / Reopening | Locally Verified (Hosted Migration Pending) | Triggers `trg_c9_dispute_immutable` & `trg_validate_c9_dispute_submission` confirmed live; `20261212000100` lifecycle evidence **PENDING** on live DB. |
| `F-29` | Citizen Record Corrections & Original Snapshot | Locally Verified | `grievance_original_snapshots` + `grievance_correction_requests` present live. |
| `F-30` | Automated Post-Intake AI Classification & Routing | Locally Verified | `PostgresWorkflowWorker` (`app.jobs.workflow_worker`) fenced `SKIP LOCKED` queue; runtime heartbeat telemetry honestly `Unknown`. |
| `F-31` | Officer Department & Priority Work Queues | Locally Verified | `OfficerWorkQueuePage.tsx`, `trackingRef` links repaired, department/jurisdiction/sensitive enforcement. |
| `F-32` | Single & Bulk Grievance Assignment / Reassignment | Locally Verified | Self-only officer restriction, supervisor rationale & bulk preview/execute. |
| `F-33` | Optimistic-Locked Status Transitions | Locally Verified | `expected_version` concurrency lock (`409` requires refresh + reconfirmation; no blind retry). |
| `F-34` | Internal Staff-Only Notes | Locally Verified | Separate internal-notes API & composer hidden from citizen views/exports. |
| `F-35` | Case Working-Day SLA Engine & Escalations | Locally Verified (Aggregates Gated) | Per-case working-day SLA & L1/L2 escalations verified; aggregate SLA metrics honestly unavailable. |
| `F-36` | Supervisor Closure Review & Dispute Decisions | Locally Verified (Hosted Migration Pending) | Supervisor queue/decision & case-switch race fix (`fb77eb5`); `20261212000100` **PENDING** on live DB. |
| `F-37` | Server-Side Attachment Vision Analysis (Officer / AI) | Locally Verified | Staff-only server-side visual inspection; provider errors never fabricated. |
| `F-38` | Evidence Derivatives & Visual Redaction | Locally Verified | `BL-04` fixed in Phase 3 (`1fbaea0ef`, `12d1506bc`): DB scope auth, strict `422` bounds, `/evidence/{id}/preview`, pointer canvas. |
| `F-39` | Identity Anonymisation & Privacy Projection | Locally Verified (`p4_anonymisation_enabled=False`) | Preview projections + disclosure audit retained; flag remains fail-closed `False`. |
| `F-40` | Operational Event Replay & Audit Field Diffs | Locally Verified | Read-only replay & immutable P1 `audit_events` diffs (`officerPortalIntegration.test.tsx`). |
| `F-41` | Officer Investigation Copilot (B06) | Locally Verified | `BL-01` fixed in Phase 3 (`1fbaea0ef`): `X-Actor-Scope` removed, DB-derived scope (`test_ai_b06_copilot.py`). |
| `F-42` | Officer Workload Dashboard & Workload Calendar | Locally Verified | Month/Week/Day calendar & workload metrics (`OfficerAnalyticsHubPage.tsx`). |
| `F-43` | Officer Analytics & Geo Hub | Locally Verified (SLA Aggregates Gated) | Numerators/denominators, `k=5` suppression (`pivotDrilldown.test.tsx`). |
| `F-44` | Authorised Report Exports (CSV / XLSX / PDF) | Gated | `p6_export_policy_enabled=False` fail-closed `503`; backend tests pass (`test_i5_report_exports.py`). |
| `F-45` | Related Incidents & Duplicate Clustering | Locally Verified | `auto_merged=False`, DB-authorized candidate checks (`test_ai_b05_related_incidents.py`). |
| `F-46` | CNN Image Similarity Evaluation | Gated | `enable_cnn_image_similarity=False` prototype only. |
| `F-47` | Department AI Employee Configuration, Templates, Publish & Rollback | Locally Verified | Dirty-state guard, immutable revisions, full diff view (`phase5Workspaces.test.tsx`). |
| `F-48` | Department AI Officer Chat Workspace | Locally Verified | Scoped published employee threads, durable checkpoints, tool trace (`OfficerAiCapabilitiesPage.tsx`). |
| `F-49` | Autonomous AI Work Items & Supervisor Action Approval Gates | Locally Verified | `compute_action_digest`, `expected_case_version`, hard blocks (`AUTO_REJECT_FORBIDDEN`, `SENSITIVE_AUTO_CLOSE_FORBIDDEN`, `EMAIL_SEND_DISABLED`). |
| `F-50` | Supervisor Multi-Department AI Orchestration | Locally Verified | Delegation trees, `MAX_SUPERVISOR_STEPS`, scope enforcement. |
| `F-51` | Gmail OAuth2 Integration & Automated Inbound Email Intake | Locally Verified (Live OAuth **Not Run**) | Encrypted secrets, RFC3834 spoof/loop guards, read-only AI email tools (`phase5EmailIntegration.test.tsx`). |
| `F-52` | Officer Outbound Email Drafts & Reconciled Sending | Locally Verified | Human-confirmed outbound only; AI `email_send` disabled. |
| `F-53` | Department Knowledge Base & Vector RAG | Locally Verified | Versioned editing, ACL-filtered retrieval, citations, revocation. |
| `F-54` | External Connector Bindings (`MCP`, `Webhook`, `Database`) | Gated | Metadata/secret-ref only; explicitly labeled unverified/non-operational. |
| `F-55` | Department Zero-Code Provisioning & Scheduled Department Splits | Locally Verified | Data-driven split planner without hardcoded department defaults (`DepartmentProvisioningAndSplitPanel.tsx`). |
| `F-56` | Platform AI Operations, DLQ & Workflow Worker Monitoring | Locally Verified | `BL-03` retry/DLQ fencing fixed (`1fbaea0ef`); honest `Unknown (no heartbeat telemetry)` badge in `AdminOperationsPage.tsx`. |
| `F-57` | User & Officer Directory + Appoint / Invite Workflow | Locally Verified (`20261208000100` Live) | Debounced `/admin/users` modal search, Member Detail separation; `admin_list_users_and_officers` `'admin'` label verified already applied on live DB. |
| `F-58` | Hierarchical RBAC Matrix & Access Evaluator | Locally Verified (Hosted Migration Pending) | `20261213000100` fixes `admin_provision_staff_role` (**confirmed outdated on live DB**). |
| `F-59` | Data Retention & Legal Holds | Locally Verified (Hosted Migration Pending) | Honest `EVIDENCE_ATTACHMENTS` DB soft-delete disclosure, overlapping hold isolation (`00c8017`); `20261213000100` pending on live DB. |
| `F-60` | SMTP Notification Outbox & Suppression | Locally Verified | Explicit `governance_auth.py` guards, suppression list+create UI, SMTP fail-closed. |
| `F-61` | Open311 GeoReport v2 Adapter | Locally Verified | Explicit write-mutation confirmation (no harmless dry-run misrepresentation). |
| `F-62` | Officer Local Workspace Preferences | Locally Verified | `loksuno_officer_workspace_prefs_v2:{userId}` consumed by queue/calendar. |

**Feature totals:** 62/62 accounted for (51 Locally Verified, 7 Gated, 0 Failed; live hosted DB/OAuth checks separated explicitly).

---

## 2. Mandatory Invariants (`P-01`â€“`P-22`)

| ID | Mandatory Invariant Summary | Status | Evidence |
|---|---|---|---|
| `P-01` | Supabase Auth PKCE, Email/Pass, Google OAuth, Recovery & Invite | Locally Verified (Live OAuth **Not Run**) | `authService.ts`, `authService.test.tsx`, `PhaseFSecurityAndRecovery.test.tsx` |
| `P-02` | Multi-Role Portal Separation & Session Fencing | Locally Verified | `CitizenPortal.tsx`, `AdminLoginPage.tsx`, `phase2RoutingAndGuards.test.tsx` |
| `P-03` | Citizen Profile & Home Location Default Separation | Locally Verified | `user_profiles` columns verified live; `citizenInfoAndSubmission.test.tsx` |
| `P-04` | Idempotent Grievance Intake & Transaction Safety | Locally Verified | `grievance_intake_idempotency` live; `Idempotency-Key` tests pass |
| `P-05` | Grievance Location & GPS Consent Boundaries | Locally Verified (`20261211000100` Pending) | `location-service.ts`, `chk_gps_requires_consent_and_confirmation` live |
| `P-06` | Supporting Evidence Upload & Partial Failure Recovery | Locally Verified | `grievance_attachments` + `c1_evidence_owner_*` live; selective retry tests pass |
| `P-07` | IndexedDB Per-User Offline Drafts | Locally Verified | `loksuno_offline_drafts` per-user partition |
| `P-08` | Sahayak Floating Companion & Draft Bridge | Locally Verified | `grievanceDraftBridge.ts`, `CitizenSupportCompanion.tsx` |
| `P-09` | Sahayak Privacy-Aware Speech & PDF Receipt Extraction | Locally Verified (Voice **Gated**) | Cloud PII TTS block + `pypdf` extraction |
| `P-10` | Citizen Grievance Detail, Timeline, PDF Receipt & Threading | Locally Verified | `/portal/grievances/:trackingRef`, immutable messages |
| `P-11` | Resolution Feedback, Formal Disputes & Reopening Boundaries | Locally Verified (`20261212000100` Pending) | `trg_c9_dispute_immutable` & `trg_validate_c9_dispute_submission` live |
| `P-12` | Citizen Record Corrections & Original Snapshot Integrity | Locally Verified | `grievance_original_snapshots` live |
| `P-13` | DPDP Privacy Consents & Machine Translation Guard | Locally Verified | `consent_records` live; `notranslate` guards intact |
| `P-14` | Department & Jurisdiction Scope Isolation + Sensitive Hiding | Locally Verified | Forced RLS on `grievances` (8 policies) live |
| `P-15` | Optimistic-Locked Case Lifecycle, Assignments & Reassignments | Locally Verified | `trg_grievances_bump_version` live; `409` refresh enforced |
| `P-16` | Case SLA Monitoring, Internal Notes & Escalations | Locally Verified | `grievance_internal_notes` & `sla_escalations` live |
| `P-17` | Server-Side Visual Evidence, Derivatives, Anonymisation & Redaction | Locally Verified (`video` **Gated**) | `BL-04` fixed; `resolution_video_evidence_enabled=False`, `ffmpeg` missing |
| `P-18` | Immutable Audit Diffs, Replay & Spatial Analytics | Locally Verified | `audit_events` live; `k=5` suppression (`pivotDrilldown.test.tsx`) |
| `P-19` | Phase 3 Triage, Autonomous Work Items & Approval Gates | Locally Verified | `action_digest`, `expected_case_version`, hard blocks verified |
| `P-20` | Gmail OAuth, Read-Only AI Email Tools & Human Outbound Send | Locally Verified (Live OAuth **Not Run**) | Encrypted secrets, AI `email_send` blocked |
| `P-21` | Department AI Config, Immutable Revisions, Rollback & Splits | Locally Verified | `department_agent_revisions` live; dirty guard & full diff view |
| `P-22` | Admin Directory, RBAC Evaluator, Retention, Outbox & Open311 | Locally Verified (`20261213000100` Pending) | `governance_auth.py`, `test_phase5a_security_and_governance.py`; live RPC pending |

**Invariant totals:** 22/22 accounted for (0 Failed; 4 live hosted SQL migration dependencies explicitly tracked in `SUPABASE_MIGRATION_PLAN.md`).
