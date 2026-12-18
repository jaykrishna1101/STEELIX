# B00 — Case Intelligence Domain Contract

**Owner:** Developer B  
**Domain:** Grievance Intelligence AI (`case_operations`)  
**Status:** Frozen Contract (v1.0)

---

## 1. Domain Purpose & Boundaries

Developer B owns the **grievance-processing and officer-assistance AI domain** end-to-end:
- Multimodal evidence understanding (**B02**)
- Conversational, voice, and multilingual grievance drafting (**B03**)
- AI classification, priority, and routing recommendations (**B04**)
- Duplicate and related-incident detection (**B05**)
- Officer investigation copilot & SOP retrieval (**B06**)
- Proactive SLA coordination & follow-up recommendations (**B07**)
- Resolution verification & dispute/reopen preparation (**B08**)
- Case-operation AI metrics & evaluation (**B09**)
- Supervisor case-operation dashboard & 21-day geographic problem map (**B10**)

### Core Non-Negotiable Rules
1. **Domain Isolation:** B modules must never import, call, or depend on Developer A's `ai_support` / `ai-support` runtime, memory, RAG index, or voice adapter.
2. **Explicit Citizen Submission Confirmation:** AI prepares editable drafts (`CaseGrievanceDraftDTO`). Final grievance submission requires a separate, explicit citizen UI confirmation (`ExplicitSubmissionConfirmation`) routed through the existing LokSuno submission lifecycle. Conversational phrases (e.g., *"that looks good"*) are never treated as submission consent.
3. **Human Authority Over Official Decisions:** AI suggests categories, priorities, departments, related incidents, follow-ups, and resolution summaries. Deterministic backend rules validate them, and authorised officers retain sole authority over assignments, merges, status transitions, closures, and reopens.
4. **No Silent Deduplication:** Potential duplicates/related incidents are surfaced for officer review; individual citizen grievance references and histories are never deleted or silently merged.
5. **Emergency 112 Separation:** Emergency 112 dialling bypasses AI, auth, and grievance intake completely.

---

## 2. File Ownership Plan

| Layer | Owned Path | Shared Integration Touchpoint |
|---|---|---|
| Backend feature | `backend/app/features/ai_case/` | Router registered in `backend/app/main.py` |
| Frontend feature | `frontend/src/features/ai-case/` | Route/shell integration via designated steward |
| Documentation | `docs/ai/case-intelligence/` | None |
| DB schema proposals | `docs/db/proposals/B*_*.sql` | Reconciled serially by migration steward |
| Backend tests | `backend/tests/test_ai_b*.py` | CI suite |
| Frontend tests | `frontend/src/features/ai-case/*.test.ts(x)` | Vitest suite |

---

## 3. Contract Specifications

### 3.1 Evidence Analysis Contract (B02)
- Consumes existing C1/C2 validated evidence references (`attachment_id`, `safe_derivative_url` or metadata).
- Returns `EvidenceAnalysisResult`:
  - `visible_observations`: cautious, strictly visual descriptions (never claims an issue is legally verified).
  - `issue_characteristics`: detected civic issue signals (e.g., `standing_water`, `road_crater`, `exposed_wiring`).
  - `relevance_hint`: alignment with citizen's stated description.
  - `quality_feedback`: blur/lighting/obstruction guidance if retake is helpful.
  - `confidence` (`0.0–1.0`) and `uncertainty_notes`.

### 3.2 Conversational & Voice Grievance Drafting Contract (B03)
- B03 owns its own multilingual & voice intake adapter (`VoiceIntakeTranscript`) independent of A04.
- Produces `CaseGrievanceDraftDTO` containing suggested `title`, `description`, `suggested_category_id`, `suggested_department_code`, `suggested_priority`, `confirmed_location`, `evidence_refs`, `missing_info_prompts`, and per-field `field_states` (`suggested` | `accepted` | `edited` | `rejected`).
- Submission requires `ExplicitSubmissionConfirmation(draft_id=..., explicit_user_confirmed=True)`.

### 3.3 Classification & Triage Contract (B04)
- Produces `TriageRecommendationResult` validated against official category, department, jurisdiction, and priority catalogues.
- `requires_human_review` is mandatory when `confidence < 0.70`, `is_sensitive=True`, or catalogue validation fails.

### 3.4 Related-Incident Suggestion Contract (B05)
- Returns `RelatedIncidentDetectionResult` with `RelatedIncidentSuggestion` items classified as:
  - `same_citizen_duplicate`
  - `multi_citizen_same_incident`
  - `similar_different_location`
  - `recurring_root_cause`
- Includes `similarity_score`, `explanation`, and `preserve_individual_references=True`.

### 3.5 Officer Copilot Tool Permissions (B06)
- Every copilot tool call is gated by verified officer identity + case assignment/jurisdiction scope.
- `OfficerCopilotToolPermission` enumerates read-only case context, SOP retrieval, and draft-only reply/checklist generation.
- Citizen-visible replies, officer-only internal notes, and AI summaries are strictly separated.

### 3.6 SLA Coordination & Resolution Verification Contracts (B07, B08)
- **B07** consumes persisted operational events (`SlaCoordinationTrigger`) and existing O5/O10 SLA calculations to emit `SlaFollowUpRecommendation` without creating a competing SLA engine.
- **B08** produces `ResolutionVerificationResult` and `DisputePreparationDraft` comparing officer resolution notes against original complaint & evidence, without autonomously closing or reopening cases.

### 3.7 Shared Case Metrics Event Contract (Section 8.3 / B09 / INT-AI-01)
All B-domain telemetry emits `CaseMetricsEvent`:
- `event_id`: UUID string
- `domain`: `"case_operations"` (literal)
- `event_type`: approved event name (e.g., `draft_created`, `triage_recommended`, `copilot_used`, `tool_failed`)
- `occurred_at`: ISO-8601 UTC timestamp
- `outcome`: `"success"` | `"needs_review"` | `"fallback"` | `"denied"` | `"error"`
- `trace_id`: correlation UUID across workflow
- `model_version`: string
- `latency_ms`: non-negative integer
- `safe_dimensions`: redacted aggregate key-value map (no raw citizen text, tokens, or PII).
