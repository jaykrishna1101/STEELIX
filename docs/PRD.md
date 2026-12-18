# Project Requirements Document (PRD) — HackFusion Grievance Redressal Platform

**Status:** Consolidated from Approved Planning Baseline (Stages 0–6, DEC-033, 25 November 2026)  
**Authoritative Sources:**
- [Project Charter & Scope (Stage 1)](planning/stage-1-project-scope/project-charter-and-scope.md)
- [Requirements & Workflows (Stages 2–3)](planning/stage-2-and-3-requirements-workflows/stage-2-requirements-and-stage-3-workflows.md)
- [Decision Log](planning/decision-log.md)

---

## 1. Product Overview & Problem Statement

Traditional public grievance portals leave citizens with a **submit-and-wait** experience and leave department officers with fragmented descriptions, repeated/duplicate complaints, manual routing, and limited early warning of SLA breaches.

This project delivers a **working, locally operated prototype** of an **agentic, multilingual grievance-redressal platform** (using synthetic challenge data). It moves grievances from natural-language intake to structured, policy-checked, and auditable backend actions while preserving human accountability and every citizen's individual grievance record.

---

## 2. Target Users & Roles

| Role | Primary Need | Core Capabilities |
|---|---|---|
| **Citizen / Complainant** | Submit complaints in accessible language, confirm what is filed, track progress, and dispute outcomes. | Multilingual text/voice-assisted intake, draft review/confirmation, unique tracking ID, status history, photo/PDF evidence upload, feedback, and dispute/reopen. |
| **Department Officer** | Understand assigned cases, assess evidence/recommendations, and take accountable action. | Work queue, AI case summary, category/policy context, retrieved historical cases, duplicate/incident suggestions, SLA indicators, action controls, and audit history. |
| **Supervisor / Coordinator** | Monitor workload, delays, escalations, and recurring incidents. | Jurisdiction-scoped overview dashboard, SLA-risk queue, incident groups, assignment/escalation oversight, and trend summaries. |
| **Prototype Administrator / Operator** | Configure and operate the local prototype safely. | Manage synthetic seed data, provider configuration, category/department reference data, and operational settings. |
| **Judge / Evaluator** | Verify that workflows execute and safety/traceability are real. | Controlled access to synthetic demo scenarios and a minimized, redacted observability trace. |

> **Note (DEC-032):** Supabase Auth is the approved identity provider, while the user-facing sign-in method (e.g., OTP, password, social) remains deliberately undecided.

---

## 3. Scope & Priority Bands

### 3.1 In Scope (P0 — Core Prototype)
1. **Multilingual Citizen Intake & Confirmation (`FR-001`–`FR-010`):**
   - Typed text in **Marathi, Hindi, and English** (including informal/colloquial language).
   - Optional voice-to-text transcription into an editable transcript (raw audio is **not** retained by default).
   - AI-extracted structured draft (category, description, incident location, urgency, missing details) requiring **explicit citizen confirmation** before submission.
   - Consent-based device GPS/live-location capture (citizen must confirm device location = incident location) with a manual locality/address/landmark fallback.
   - Unique, independently trackable grievance ID, status history view, and citizen dispute/reopen action.
2. **Deterministic Policy & Safety Enforcement (`FR-011`–`FR-018`):**
   - `grievance_category_master.csv` loaded and schema-validated as the authoritative source for category, department, SLA, `Sensitive`, `Identity-Hiding`, and `auto_resolution_allowed`.
   - **Hard invariants:** Never auto-close sensitive grievances; never auto-reject any grievance; never determine legal liability.
   - Low-confidence, ambiguous, or sensitive cases route to mandatory human review with restricted visibility.
   - Eligible non-sensitive cases may transition to `RESOLVED` only after deterministic policy, action-completion, and audit checks pass; `CLOSED` always requires explicit citizen confirmation or authorized human approval.
3. **Historical Case Memory / RAG (`FR-019`–`FR-022`):**
   - Ingest synthetic `mock_grievance_history.csv` without modifying source files.
   - Retrieve top-*k* semantically similar cases with source grievance IDs and relevance explanations, clearly labeled as **supporting evidence** (not verified facts or policy authority).
4. **Related-Case & Incident Grouping (`FR-023`–`FR-027`):**
   - Generate duplicate/related candidates using semantic, temporal, and available geographic signals.
   - Require authorized officer confirmation to link/unlink; **never** merge away, silence, or delete individual citizen grievance IDs or histories.
5. **SLA Monitoring & Recurrence Intelligence (`FR-028`–`FR-030`):**
   - Deterministic SLA deadline calculation using department-specific working-day calendars in `Asia/Kolkata` (Mon–Fri excluding weekends and Maharashtra public holidays by default; 24×7 elapsed-time clocks for critical/public-safety cases; DEC-027).
   - Strict separation between deterministic `overdue` status and AI-estimated breach-risk/recurrence signals.
6. **Backend Actions, Auth & Observability (`FR-032`–`FR-036`, `FR-039`–`FR-042`, `FR-046`):**
   - Real persisted operations: create grievance, assign/reassign, status transition, create work order, escalate, and dispatch internal simulated notifications/webhooks.
   - Idempotent execution, durable audit logs, Supabase Auth verification with server-managed roles, and a synthetic, redacted judge-facing observability trace.

### 3.2 In Scope (P1 — Enhanced Operational & Visual Capabilities)
- **Supervisor Dashboard (`FR-031`, `FR-043`):** Queue, overdue, approaching-deadline, and recurrence aggregations.
- **Evidence Attachments (`FR-045`):** Photo and PDF uploads via private Supabase Storage with server-side validation and short-lived authorized access.
- **Live Execution Visualisation (`FR-037`, `FR-038`):** Execution timeline, workflow graph, and Pixel Workspace driven strictly by real backend events (never fabricated activity).

### 3.3 Deferred / P2 & Out of Scope
- **Explicitly Out of Scope:** Production deployment, live government portal (CPGRAMS) integration, real SMS/WhatsApp/email dispatch to real people, calling placeholder challenge webhooks, default raw audio storage, and the prior-year pharmacy/healthcare challenge.
- **Deferred / P2 (`FR-044`):** User-facing sign-in UX (`DEC-032`), default LLM/embedding/ASR model freeze, detailed retention schedule (`TQ-09`), speech accent evaluation set (`TQ-08`), and advanced ML predictive training.

---

## 4. Canonical Grievance Lifecycle

1. **Canonical Statuses:** `DRAFT` → `SUBMITTED` → `TRIAGE_PENDING` → `NEEDS_CLARIFICATION` / `ASSIGNED` / `IN_PROGRESS` → `RESOLUTION_PENDING_REVIEW` → `RESOLVED` → `CLOSED` (with `REOPENED` from `RESOLVED` or `CLOSED`).
2. **Prohibited States:** No automated `REJECTED` status exists.
3. **Key Transition Gates:**
   - `RESOLVED` via auto-resolution is permitted **only** for non-sensitive categories with `auto_resolution_allowed=true` after deterministic eligibility, backend action verification, and audit persistence.
   - `CLOSED` is **never** an automatic AI transition.

---

## 5. Success Criteria

1. Citizens can submit and confirm structured grievances in Marathi, Hindi, and English (text and voice-assisted) and receive unique tracking IDs.
2. Zero policy violations in automated tests (no sensitive auto-closure, no auto-rejection, no legal-liability determination).
3. All backend actions persist durably to Supabase before UI success is reported, and survive browser refresh, worker restart, and transient network failures.
4. Related-case grouping preserves every individual grievance record and requires officer confirmation.
5. Judge/evaluator traces demonstrate end-to-end execution (routine, sensitive, and duplicate scenarios) using synthetic, redacted data with zero leaked secrets or PII.
