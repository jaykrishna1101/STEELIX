# Stage 0 — Part 1: Official Problem Statement and Data Asset Analysis

**Project:** HackFusion 4 — Agentic Grievance Redressal Ecosystem  
**Document type:** Planning baseline / source analysis  
**Status:** Approved 25 November 2026  
**Prepared:** 22 November 2026  
**Scope:** Current official problem statement, participant guide, three published CSV assets, cross-file consistency, data limitations and planning decisions carried into later approved stages.

---

## 1. Purpose

This document establishes the evidence-based understanding of the HackFusion grievance-redressal problem before solution design begins. It separates information explicitly stated by the organisers from observations made during data inspection and from recommendations that the project team may adopt.

This is not yet the Software Requirements Specification (SRS), system architecture, or implementation plan. Those will be developed in later planning stages using the findings recorded here.

## 2. Source hierarchy and provenance

The following source order should be used when requirements conflict:

1. The current HackFusion problem-statement page: <https://www.hackfusion.in/problem-statement>
2. The current participant dataset guide linked from that page: <https://www.hackfusion.in/assets/dataset_Guide-iAK6N8XS.pdf>
3. The three current CSV files linked from the same page.
4. The participant-provided text capture dated 19 November 2026, used as a corroborating snapshot rather than as a replacement for the live source.
5. Older or separately indexed event documents, unless the organisers explicitly confirm that they remain applicable.

### 2.1 Current official source

The live problem-statement page describes the challenge as transforming a traditional submit-and-wait grievance portal into an autonomous, proactive, multi-agent grievance-redressal ecosystem. Its stated capabilities include multilingual voice/text intake, policy enforcement, case-memory retrieval, duplicate grouping, SLA-risk prediction, and backend tool execution.

Official page: <https://www.hackfusion.in/problem-statement>

### 2.2 Important source discrepancy

An older document still publicly indexed at <https://www.hackfusion.in/Hackfusionps.pdf> describes a different pharmacy-automation problem. The project owner clarified that it belongs to the previous year. It is therefore out of scope; the current `/problem-statement` page and current grievance dataset guide control this project.

**Disposition:** Resolved for project scope on 25 November 2026 from the project owner’s clarification that the pharmacy PDF belongs to the previous year. Revisit only if HackFusion publishes a newer authoritative correction.

### 2.3 Guide extraction limitation

The current participant guide PDF was text-extracted and reviewed. The web PDF screenshot endpoint could not render the direct PDF URL, so the guide's visual layout, diagrams, and table formatting have not been independently verified from page images. The findings below rely on the extracted PDF text and the actual CSV content. Re-check the visual guide if diagram placement or visual table structure becomes material to later design.

## 3. Challenge definition and intended outcome

The organisers expect an Agentic AI system that behaves like an expert grievance officer. It should understand complaints expressed naturally in Marathi, Hindi, or English; create a structured complaint draft; consult previous cases; identify related complaints; apply category-specific safety and policy constraints; anticipate likely delays or recurring issues; and execute permitted backend operations. Human review is required where the risk or uncertainty is high.

The challenge is not satisfied by a conversational interface that only recommends actions. The system must interact with a backend that the team builds and demonstrate actual state changes, routing, work-order or escalation dispatch, notifications, and auditability.

The live brief identifies six core capabilities.

## 4. Official functional capabilities

### 4.1 Conversational intake — mandatory

The system must accept voice and text complaints in Marathi, Hindi, and English, including informal and colloquial language. It must convert a complaint into a structured draft containing at least:

- Category
- Description
- Location
- Urgency
- Missing details

The citizen must be able to confirm the structured draft before final ticket submission. The guide additionally recommends preserving the original complaint while producing the structured representation; this is a sound implementation interpretation, but the exact retention requirements should be specified later.

### 4.2 Safety and policy enforcement — mandatory

The Grievance Category Master is the stated source of truth for category, subcategory, responsible department, default assignee, SLA, and policy flags. The brief explicitly requires the system to evaluate `Sensitive`, `Identity-Hiding`, and confidence-threshold conditions.

Non-negotiable rules:

- Sensitive grievances must never be automatically closed.
- The system must not automatically reject a grievance.
- The system must not determine legal liability.
- Sensitive, uncertain, or low-confidence cases must remain under human review, as described in the participant guide.
- The system must use the supplied category-master flags rather than maintain a separate hard-coded list of sensitive categories.

The CSV also supplies `auto_resolution_allowed`. Its operational meaning must be interpreted together with the policy notes and clarified with organisers; it must not be assumed to mean that the system can close every eligible case without further conditions.

### 4.3 Case memory / RAG — mandatory

The system must embed grievance descriptions and retrieve top-k semantically similar records from the mock grievance history. Retrieved cases and their resolutions are supporting evidence, not authoritative instructions and not a replacement for current category-master policy.

The system must provide reviewers with an explainable account of which historical cases were retrieved and why they are relevant.

### 4.4 Duplicate detection and grouping — mandatory

Duplicate or related grievances must be assessed using a combination of:

- Semantic similarity
- Geographic proximity or location similarity
- Time-window similarity

Related reports may be grouped under a root incident, but every citizen's grievance must retain its own reference number and status history. No complaint may be silently discarded or merged away. The participant guide recommends presenting possible incident groups for human confirmation; this should be the conservative baseline until a safe automatic-linking policy is agreed.

### 4.5 Predictive intelligence — mandatory

The system must use historical resolution durations and configured SLAs to identify cases likely to breach deadlines or recur. It must raise escalation alerts before a predicted delay occurs and present bottleneck information to supervisors.

A deterministic SLA deadline calculation and a predictive breach-risk estimate are distinct capabilities and must be represented separately. An already-overdue grievance must not be described as a predicted future breach.

### 4.6 Real-world action / tool use — mandatory

The system must execute backend operations rather than only describe them. The official examples include:

- Reading category and department data
- Searching historical grievances
- Creating a new grievance
- Updating status and assignment
- Creating a department work order or escalation
- Triggering a mock webhook or workflow automation
- Sending simulated status notifications through channels such as email or WhatsApp

The participant guide gives example REST endpoints, but explicitly states that the endpoint names are suggestions rather than mandatory API paths.

## 5. Other mandatory platform requirements

### 5.1 Mock backend

No CMS/backend is supplied. The team must build a mock API/backend that hosts the provided reference data and supports the agents' reads and writes.

### 5.2 Audit actor

Every AI action must be auditable under a reserved `AI_SYSTEM` actor. The problem statement's example includes model, confidence, timestamp, and reasoning. The guide expands the useful audit information to include actor, model/agent, confidence, timestamp, tool/action, affected record, policy rule, and a concise decision summary.

Historical data uses the label `AI_SYSTEM_DEMO`; this is a sample historical actor value, not a substitute for the required live audit actor `AI_SYSTEM`.

### 5.3 Observability

An observability platform such as Langfuse or LangSmith is mandatory, and the submission must include a publicly accessible trace-log link. The trace should make agent handoffs, tool calls, retrieved case IDs, structured outputs, confidence values, policy-gate outcomes, timestamps, and action results inspectable.

The live brief uses the term "Chain of Thought", but the participant guide explicitly instructs teams to provide concise decision explanations and policy reasons and **not to expose private model reasoning or personal data**. The project should therefore expose structured execution traces, tool calls, evidence references, policy-rule identifiers, and concise rationales—not raw private model chain-of-thought.

### 5.4 User interfaces

The minimum UI includes:

- A citizen chat portal for complaint submission and tracking, with voice and Marathi/Hindi support treated as high-value priorities.
- An officer/admin view showing grievance summaries, sentiment, confidence, policy-gate reason, duplicate groups, and SLA-breach/escalation alerts.

The problem statement says a simple, functional UI is sufficient; enhancements are welcomed when they demonstrate agentic features.

### 5.5 Workflow automation and dispute loop

When a grievance is routed, resolved, or escalated, the system must trigger a mock work order or API/webhook action. Citizens must be able to confirm or dispute a resolution; a dispute must reopen the same grievance automatically.

### 5.6 Responsible AI requirements

The system must not:

- Automatically reject grievances.
- Determine legal liability.
- Automatically close sensitive cases.
- Treat raw submission volume as the only priority signal.
- Present generated summaries, risk scores, retrieved cases, or image assessments as verified facts.

Priority should account for severity, urgency, and affected population. The supplied datasets do not contain a dedicated affected-population field, so this will require a separately designed intake or officer-assessment mechanism if implemented.

## 6. Official evaluation and delivery requirements

### 6.1 Evaluation weights

| Criterion | Weight |
|---|---:|
| Real-world problem understanding | 20% |
| Technical quality and working agentic implementation | 20% |
| Innovation and appropriate AI use | 15% |
| Feasibility and integration potential | 15% |
| Security, privacy and responsible AI | 10% |
| Accessibility and inclusion (language, voice) | 10% |
| Observability, traceability and demo quality | 10% |
| **Total** | **100%** |

### 6.2 Required submission items

- A clean GitHub repository with a comprehensive README and mock API/architecture documentation.
- A publicly accessible observability trace link.
- A 2–5 minute demo video.

The demo must show all three mandatory scenarios:

1. A routine case following the permitted automated workflow.
2. A sensitive case retained for human review and not automatically closed.
3. A duplicate-grouping or SLA-escalation scenario.

## 7. Official participant guide: data files and relationships

The current guide identifies three supplied CSV files. It describes them as synthetic demonstration data, not official government records. They are intended for prototyping, schema alignment, and development—not for production decision-making or final hackathon evaluation. The website separately states that the final judging rounds will use fresh, unseen scenarios.

### 7.1 Dataset inventory

| Asset | Actual rows inspected | Columns | Main purpose |
|---|---:|---:|---|
| `grievance_category_master.csv` | 30 | 12 | Category/policy source of truth, department mapping, assignee, SLA and safety flags |
| `mock_grievance_history.csv` | 800 | 20 | Historical grievance corpus for retrieval, precedent support and prototype SLA analysis |
| `department_directory.csv` | 20 | 10 | Department scope, jurisdiction and mock routing channels |

The 800 history records span 16 sample talukas and 51 distinct taluka/locality combinations. All 800 rows carry `data_origin = SYNTHETIC_DEMO`.

### 7.2 Join keys specified by the guide

The participant guide specifies these relationships:

- `mock_grievance_history.category_id` → `grievance_category_master.category_id`
- `mock_grievance_history.department_id` → `department_directory.department_id`
- `grievance_category_master.responsible_department_id` → `department_directory.department_id`

The guide directs participants to preserve the supplied IDs when loading the files into their own database.

### 7.3 Category master schema

The actual CSV columns are:

`category_id`, `category`, `subcategory`, `responsible_department_id`, `responsible_department`, `default_assignee`, `sla_days`, `sensitive`, `identity_hiding`, `default_priority`, `auto_resolution_allowed`, `policy_note`.

Inspection findings:

- All 30 category IDs are unique and all 30 are referenced by the history file.
- 25 rows have `sensitive = False`; 5 rows have `sensitive = True`.
- The same 5 rows have `identity_hiding = True` and `auto_resolution_allowed = False`.
- The other 25 rows have `auto_resolution_allowed = True`.
- Default priorities: 5 CRITICAL, 8 HIGH, 14 MEDIUM, and 3 LOW.
- The 5 sensitive entries are:

| Category ID | Subcategory | Department ID | SLA days | Default priority | Sensitive | Identity hiding | Auto-resolution allowed |
|---|---|---|---:|---|---|---|---|
| C010 | Exposed wire / electrical hazard | D005 | 1 | CRITICAL | True | True | False |
| C017 | Women safety / harassment concern | D017 | 1 | CRITICAL | True | True | False |
| C018 | Child safety / protection concern | D018 | 1 | CRITICAL | True | True | False |
| C026 | Threat / immediate public safety concern | D016 | 1 | CRITICAL | True | True | False |
| C030 | Confidential medical-service access concern | D004 | 3 | HIGH | True | True | False |

The `policy_note` for the sample categories generally says that AI may recommend routing and that closure must follow configured policy and human/customer confirmation. This wording matters when interpreting `auto_resolution_allowed` and is listed as an organiser clarification item below.

### 7.4 Mock grievance history schema

The actual CSV columns are:

`grievance_id`, `complaint_text`, `category_id`, `category`, `subcategory`, `department_id`, `broad_location_taluka`, `broad_location_locality`, `submission_date`, `resolution_date`, `status`, `resolution_text`, `citizen_feedback`, `priority`, `sla_days`, `sensitive`, `identity_hiding`, `resolution_actor`, `ai_auto_closed`, `data_origin`.

Inspection findings:

- 800 unique grievance IDs; no duplicate IDs were found.
- Submission dates range from 2024-01-06 to 2026-10-30.
- Status counts: 84 Submitted, 220 In Progress, 202 Resolved, and 294 Closed.
- 496 records have a resolution date and resolution text; 304 unresolved records have neither, consistent with their `NOT_RESOLVED` actor label.
- Resolution actor counts: 403 `HUMAN_OFFICER`, 93 `AI_SYSTEM_DEMO`, and 304 `NOT_RESOLVED`.
- Exactly 93 rows have `ai_auto_closed = True`; all 93 are tagged `AI_SYSTEM_DEMO`.
- 127 records are sensitive and 127 have identity hiding enabled. None of the 127 sensitive records is flagged as AI-auto-closed.
- Historical priority counts: 132 CRITICAL, 199 HIGH, 379 MEDIUM, and 90 LOW.
- Citizen feedback counts: 101 Satisfied, 146 Partially satisfied, 124 Not satisfied, 125 No feedback received, and 304 Not yet provided.
- All history rows are tagged `SYNTHETIC_DEMO`.

For the 496 records with resolution dates, simple calendar-date subtraction gives a resolution duration of 1–18 days, with a mean of approximately 6.93 days and median of 7 days. Under a provisional calendar-day comparison against each row's `sla_days`, 324 of 496 resolved records (65.3%) took longer than the configured SLA. This is only an exploratory calculation: the official guide does not define calendar-day versus working-day rules, holidays, start-time handling, or pause conditions. Do not report this figure as an authoritative SLA-breach rate. The project later approved a department-specific working-day convention for the prototype; the original exploratory calculation remains a calendar-day statistic and must not be reused as a validated breach label.

All 800 history rows' `priority` values match the corresponding category master's `default_priority`. This means the sample does not provide an independent priority label reflecting complaint-specific severity or affected population; it largely reproduces the category default.

### 7.5 Department directory schema

The actual CSV columns are:

`department_id`, `department_name`, `service_scope`, `jurisdiction_type`, `jurisdiction_mapping`, `contact_email_demo`, `contact_channel`, `mock_webhook_id`, `is_real_contact`, `notes`.

Inspection findings:

- 20 unique department IDs are present.
- All 20 rows have `jurisdiction_type = District-wide`.
- All 20 rows use the same jurisdiction mapping listing the same 16 sample talukas.
- Every row has `is_real_contact = False` and uses mock email/webhook channels.
- Department D009 (Women and Child Development Department) is not referenced by any category-master row. The remaining 19 departments are referenced.
- All category-master department references and history department references resolve to a department ID in the directory.

The directory contains no latitude/longitude coordinates or precise geographic boundaries.

## 8. Cross-file consistency and data-quality results

The following checks were run across the three published CSVs:

| Check | Result |
|---|---|
| Duplicate category IDs | 0 |
| Duplicate grievance IDs | 0 |
| Duplicate department IDs | 0 |
| History rows referencing an unknown category | 0 |
| History rows referencing an unknown department | 0 |
| History department differs from category master's responsible department | 0 |
| History sensitive/identity flags differ from category master | 0 |
| History SLA differs from category master's SLA | 0 |
| Resolution date earlier than submission date | 0 |
| Resolved/Closed rows without resolution date | 0 |
| Submitted/In Progress rows with a resolution date | 0 |
| Sensitive historical rows flagged AI-auto-closed | 0 |
| Identity-hiding historical rows flagged AI-auto-closed | 0 |

The 304 missing `resolution_date` and `resolution_text` values occur on unresolved records and are expected given the status/actor pattern. No other missing values were found in the inspected CSV fields.

**Overall assessment:** the three files are internally joinable and consistent for a prototype. That does not make them representative of real grievance operations or sufficient to validate a production predictive model.

## 9. What the supplied data supports—and what it does not

### 9.1 Supported directly by the files

- Category and subcategory lookup.
- Responsible-department mapping and sample default assignee lookup.
- Category-level SLA and safety-flag lookup.
- Semantic retrieval over 800 sample complaint descriptions and resolution texts.
- Prototype resolution-duration analysis.
- Prototype classification and routing flows.
- Broad taluka/locality matching for duplicate-candidate generation.
- Audit display examples using historical `AI_SYSTEM_DEMO` and `HUMAN_OFFICER` labels.

### 9.2 Not represented or not adequately labelled

The files do not contain:

- Latitude/longitude coordinates or precise GIS geometries.
- A persistent `incident_id` or ground-truth duplicate-group label.
- Affected-population counts or an affected-area estimate.
- A dedicated urgency field distinct from priority.
- A dedicated complaint-sentiment field.
- Audio files, original speech transcripts, or language labels.
- Attachment/image evidence or before/after verification labels.
- Assignment history, officer workload snapshots, queue length history, or action timestamps.
- An event-by-event status history or escalation history.
- A labelled dataset indicating which unresolved cases later breached SLA or recurred.

The history file contains final/current status fields, not a complete event timeline. The directory provides broad textual geography only. The `citizen_feedback` field indicates satisfaction/feedback status and should not be treated as a ground-truth sentiment label for the original complaint.

### 9.3 Consequences for design and evaluation

1. **Duplicate detection:** the provided data can support candidate matching, but cannot independently measure duplicate precision/recall because no true duplicate groups are labelled. A separate labelled evaluation corpus will be required.
2. **Geospatial matching:** use taluka/locality matching for the supplied sample. Do not claim coordinate-level distance or GIS accuracy from these CSVs. If fresh judging scenarios provide coordinates, validate that path separately.
3. **SLA prediction:** 496 resolved examples are a small, synthetic corpus, and 304 open records are a single historical snapshot. Use simple baselines and transparent confidence first; do not claim production-grade predictive accuracy from this data alone.
4. **Priority scoring:** because priority exactly matches category defaults in this dataset, it cannot train or validate holistic severity/urgency/affected-population scoring. Those inputs need to be gathered or assessed independently.
5. **Sentiment:** feedback satisfaction is not complaint sentiment. Any complaint-sentiment analysis must be clearly marked as an AI estimate and separately evaluated.
6. **Voice and multilingual behaviour:** the CSVs do not contain audio or language-labelled utterances. We will need a separate test corpus for Marathi, Hindi, English, code-switching, dialect variation, speech noise and transcription errors.
7. **Real-world action:** all contacts and webhooks are placeholders. Integrations must be mock/simulated unless the organisers provide authorised operational endpoints.
8. **Fresh unseen evaluation:** the application must be tested against generated and independently held-out scenarios. The supplied data should not be memorised as a fixed answer set.

## 10. Clarifications required from the organisers

These points are not fully settled by the current problem statement and guide. They must be tracked as open questions rather than silently assumed.

| ID | Question | Why it matters | Proposed safe interim interpretation |
|---|---|---|---|
| OQ-01 | Does `auto_resolution_allowed = True` permit automatic case closure, or only automated routing/work-order creation pending human/customer confirmation? | The live brief refers to auto-resolution, while category policy notes say closure must follow configured policy and human/customer confirmation. | **Resolved for this prototype by DEC-024:** the flag permits only a deterministic transition to `RESOLVED` for eligible non-sensitive cases after verified policy/completion/audit gates; `CLOSED` remains separate. Sensitive cases are never auto-resolved or auto-closed. Exact organiser interpretation may still be clarified if official guidance changes. |
| OQ-02 | What exactly is meant by "auto-resolved" in mandatory demo scenario 1? | The organiser wording may not fully define a terminal status transition. | **Prototype interpretation follows DEC-024:** demonstrate the permitted deterministic `RESOLVED` transition for an eligible non-sensitive case, and keep `CLOSED` separate. Do not claim organiser confirmation beyond the published brief. |
| OQ-03 | Are SLAs measured in calendar days or working days, and what is the deadline start/pause rule? | Breach calculation and prediction labels depend on this. | **Resolved for the prototype by DEC-027:** department-specific working-day calendars; ordinary Maharashtra administrative default Monday–Friday excluding weekends and configured state public holidays; exceptions by department/service; separate 24×7 critical-response timer; no implicit pause/reset. This is not a universal statutory rule and category/organiser-specific authoritative policy overrides it. |
| OQ-04 | What confidence threshold or per-category threshold should be used? | The brief requires confidence gating but supplies no numeric threshold. | Make thresholds configurable, route uncertainty to human review, and calibrate against a labelled validation set rather than inventing a universal value. |
| OQ-05 | What identity-hiding behaviour is expected for each role and channel? | A flag is provided but precise visibility/redaction rules are not defined by the source data. | Stage 4 selects Supabase Auth/server-managed roles/RLS; Stage 5 defines the verification matrix for identity, field, assignment and location access. Exact implementation results are tested rather than assumed. |
| OQ-06 | Will live judging scenarios provide coordinates, incident groups, affected population, or only broad text locations? | These fields are absent from the sample files but are relevant to geographic duplicate detection and holistic priority. | Support graceful operation with locality-level matching; do not fabricate coordinates or population estimates. |
| OQ-07 | Is the current grievance page and dataset guide the controlling problem statement, with the older pharmacy PDF belonging to the previous year? | An older indexed PDF still describes a different problem. | **Resolved by project-owner clarification on 25 November 2026:** the pharmacy PDF belongs to the previous year; use the current grievance page and linked dataset guide. |
| OQ-08 | Is the officer expected to approve all routine closures, or may some non-sensitive cases be closed automatically? | Defines the state machine and human-in-the-loop boundary. | **Resolved for the prototype by DEC-024:** eligible non-sensitive cases may become `RESOLVED` only after deterministic checks and confirmed actions; `CLOSED` remains a separate citizen-confirmation or authorised human step. Sensitive cases always require human review. |

## 11. Preliminary design constraints derived from this analysis

These are planning implications, not final architecture decisions.

- Load the category master, history, and department directory as separate data entities and preserve their original IDs.
- Enforce category-master policy through a deterministic backend policy service; an LLM may extract or recommend a category but must not override a policy flag.
- Preserve the original complaint and its structured representation as separate data values.
- Keep every grievance as an independently identifiable record even when linked to a root incident.
- Treat retrieved historical cases as evidence with provenance, not as policy authority.
- Keep SLA deadline calculation separate from predictive risk estimation.
- Use mock-only notification and webhook adapters for the supplied dataset.
- Record structured AI action events under `AI_SYSTEM`, with concise explanations and policy references.
- Expose auditable execution traces without publishing private model reasoning or personal identifiers.
- Use field-level privacy controls for sensitive identity information and avoid exposing precise complainant locations on public views.
- Make the system degrade safely when location, category confidence, model output, vector retrieval, external notification, or the observability service is unavailable.

## 12. Part 1 completion assessment

**Completed:**

- Verified the live grievance problem-statement page.
- Compared the live page with the participant-provided text capture.
- Retrieved and text-extracted the current participant dataset guide.
- Inspected the full contents of all three current CSVs.
- Counted rows and columns and checked key uniqueness, joins, flag consistency, status/date consistency, and selected statistical properties.
- Identified an older conflicting pharmacy PDF and recorded the organiser confirmation needed.
- Recorded data limitations and open policy questions that must inform the SRS.

**Not completed in this part:**

- External research catalogue and technology comparison.
- Full stakeholder/user requirements.
- Functional and non-functional requirements.
- Detailed workflow/state-machine design.
- Database, API, agent, UI, and event architecture.
- Security threat model and evaluation-system design.

**Exit condition:** Approved as the factual source baseline on 25 November 2026. Subsequent project-owner decisions DEC-024 and DEC-027 resolved the prototype interpretations for auto-resolution and SLA calendars. These are project decisions, not claims of additional organiser/legal confirmation.

## 13. Sources and direct asset links

1. **Current HackFusion problem statement:** <https://www.hackfusion.in/problem-statement>
2. **Current participant dataset guide:** <https://www.hackfusion.in/assets/dataset_Guide-iAK6N8XS.pdf>
3. **Grievance Category Master CSV:** <https://www.hackfusion.in/assets/grievance_category_master-BBrN-qEO.csv>
4. **Mock Grievance History CSV:** <https://www.hackfusion.in/assets/mock_grievance_history-DQoWAPK0.csv>
5. **Department Directory CSV:** <https://www.hackfusion.in/assets/department_directory-CyhHxWN9.csv>
6. **Older, conflicting pharmacy problem PDF (do not treat as current without organiser confirmation):** <https://www.hackfusion.in/Hackfusionps.pdf>
7. **Participant-provided problem-statement text capture:** `Pasted text(20261119-173056).txt`, supplied in this conversation.

---

**Document status:** Approved 25 November 2026 as the Stage 0 factual research baseline. Subsequent project-owner decisions are recorded in the decision log; this document remains a source analysis, not an implementation specification.
