# Stage 0 — Part 2: Civic-Tech Landscape and Governance Research

**Project:** HackFusion 4 — Agentic Grievance Redressal Ecosystem  
**Document type:** Research baseline / landscape and policy review  
**Status:** Approved 25 November 2026  
**Prepared:** 22 November 2026  
**Research cut-off:** 22 November 2026  
**Depends on:** Stage 0 Part 1 — Official Problem Statement and Data Asset Analysis (Approved)

---

## 1. Purpose and boundaries

This document studies the operating patterns of established public-grievance systems, open-source civic-reporting platforms, relevant Indian governance guidance, accessibility expectations, and technical building blocks that may be useful to the HackFusion grievance-redressal prototype.

The objective is not to copy an existing platform or to choose the final technology stack. It is to identify reusable product and engineering patterns, understand where those patterns do not fit, and create evidence-based design constraints for the later requirements and architecture stages.

This is a student hackathon prototype using synthetic demonstration records and mock integrations. Nothing in this document should be read as authorisation to connect to a government system, contact a real department, process real citizen complaints, or claim government approval or statutory compliance. Legal and policy material is included as a design reference. A production deployment would require current legal review, the relevant public authority's approval, operational agreements, and a security assessment.

## 2. Evidence classification

The document distinguishes three kinds of statements:

- **Source finding:** What an official source, published standard, platform documentation or repository states.
- **Project implication:** What that finding means for this prototype, considering the official HackFusion brief and the supplied synthetic data.
- **Recommendation:** A candidate design constraint to consider in later stages. It is not an approved functional requirement until accepted in Stage 1 or Stage 2.

The current HackFusion problem statement and participant guide remain the controlling sources for hackathon scope. External references cannot override those requirements.

## 3. Indian public-grievance operating model

### 3.1 CPGRAMS as the primary Indian reference

The Department of Administrative Reforms and Public Grievances (DARPG) describes the Centralized Public Grievance Redress and Monitoring System (CPGRAMS) as a central platform through which citizens can register grievances against public authorities in the Central Government and States/UTs. The CPGRAMS Annual Report 2024 describes role-based departmental access and recognises that many Ministries, Departments and States also operate their own grievance portals. It identifies API-based integration as the preferred route for bringing those portals into a more unified experience.

**Project implication:** The platform should be designed as a coordination and workflow layer around accountable department ownership. It must not behave as though a central AI agent has the legal or operational authority to resolve every category itself. The HackFusion department directory is explicitly a mock directory with non-operational contact details and webhook identifiers; it does not establish any real integration.

### 3.2 Department ownership, categorisation and routing

The CPGRAMS Annual Report 2024 assigns responsibility to nodal public-grievance officers. It highlights accurate categorisation and mapping to the correct authorities, regular review of category relevance, current officer mappings, monitoring of pending cases, and respectful citizen communication. It also describes dedicated grievance cells and the use of dashboards and root-cause analysis to identify recurring service problems.

**Project implication:** Department and category mapping should be treated as controlled configuration, not free-form authority invented by an LLM. An AI model may suggest a category, department or assignee, but the backend should validate the suggestion against the approved category master, department directory, jurisdiction and policy rules. Assignment ownership should be visible and auditable.

### 3.3 Timelines, interim responses and escalation

DARPG's CPGRAMS Annual Report 2024 states a maximum grievance-redressal timeline of 21 days for the central CPGRAMS process. Where a case requires longer, the report says an interim reply should state the reason and the expected timeline. It also recognises that ministries may identify categories requiring longer timelines because of procedural complexity. The same report describes an appeal structure in which appeals are independently reviewed and disposed of within a maximum of 30 days.

These are CPGRAMS operating rules described in that report; they are **not a universal SLA that should replace the category-specific `sla_days` in the HackFusion dataset**. The HackFusion data guide and current problem statement govern the prototype's category policy. The actual calendar-day/working-day, start-time and pause semantics for the prototype remain open questions from Part 1.

**Project implication:** The system should distinguish at least the following events: approaching a deadline, a predicted breach, an actual breach, an interim update, an escalation, an appeal or dispute, and a final disposition. A risk alert is not a change to the official SLA. Where a deadline cannot be met, the workflow should support an explanation and expected next update rather than silently leaving a grievance idle.

### 3.4 Transfer rather than reject or close a misrouted grievance

The CPGRAMS Annual Report 2024 promotes a whole-of-government approach. It says grievances should not be closed merely because they do not pertain to the initially selected Ministry, Department or Office; efforts should be made to transfer them to the concerned authority. It also says missing documents or information should trigger a request for additional details rather than closure. The report calls for a detailed Action Taken Report, relevant supporting letters or orders, and clear valid reasons when a grievance is closed, particularly when the citizen's request is not accepted.

**Project implication:** The prototype should distinguish `needs_information`, `misrouted_transfer`, `under_review`, `action_taken`, `resolved_pending_citizen_confirmation`, `disputed/reopened`, and `closed` as separate workflow concepts during later modelling. These are candidate concepts, not yet a frozen status enum. A model-generated summary must never be treated as proof that an authority has acted.

### 3.5 Citizen appeal, feedback and language continuity

The CPGRAMS Annual Report 2024 describes SMS/email notification after disposal, citizen feedback and appeal routes, and a feedback call centre that collects satisfaction levels. It also states that CPGRAMS has multilingual auto-translation and that replies should be given in the language in which the grievance was filed. The report describes feedback collection in 12 languages, including Marathi and Hindi.

**Project implication:** The citizen should receive understandable status updates in the language used for submission, with an accessible way to say that the reported resolution is incomplete or incorrect. The HackFusion brief specifically requires the citizen dispute to reopen the same grievance; this is the prototype's controlling behaviour. It should not be confused with the CPGRAMS appellate authority process, which is an independent review route with its own governance.

### 3.6 Systemic learning and performance measures

DARPG describes grievance analysis as a way to assess public programmes and identify systemic improvements. Its Grievance Redressal Assessment Index (GRAI) considers dimensions including efficiency, feedback, domain and organisational commitment. The report also refers to AI-powered analytics tools used for grievance analysis.

**Project implication:** The officer dashboard should support more than case counts. Candidate measures include unresolved age, SLA risk and breach, category/department distribution, repeat issue clusters, citizen satisfaction, reopening/dispute rate, routing correction rate and resolution quality. These metrics must be labelled as indicators, not conclusive assessments of officer performance. Synthetic data must be clearly labelled and must not be presented as real departmental performance.

**Primary reference:** DARPG, *CPGRAMS Annual Report 2024*, particularly its operating guidance on nodal officers, timelines, appeals, closure and feedback (pages 17–20 in the report). See Sources S1.

## 4. Civic-tech platform and interoperability landscape

### 4.1 FixMyStreet — citizen-friendly reporting and authority routing

The mySociety FixMyStreet repository describes a map-based reporting platform for common street problems such as potholes and broken street lights. A user identifies a location and issue; the platform works out the likely authority using location and problem type, then sends a report by email or a web service such as Open311. Reports can be publicly visible, allowing people to see whether an issue has already been reported, add updates, and subscribe to local alerts.

**Patterns worth studying:**

- Do not force citizens to know the internal authority structure before reporting an issue.
- Use problem type and location to propose a responsible authority.
- Show whether a similar public issue already exists and allow updates to be associated with it.
- Provide a citizen-facing status and notification loop rather than treating submission as the end of the interaction.

**Limitations for this project:** FixMyStreet is principally a public, location-centred service for street and neighbourhood issues. Its public-reporting model must not be applied to sensitive HackFusion categories such as women-safety, child-protection, confidential medical-service or immediate public-safety concerns. The supplied HackFusion data has broad locality labels but no coordinates, so it does not currently support accurate map-based incident matching. The project should not invent coordinates or precise locations.

**Licence note:** The FixMyStreet repository's top-level licence states AGPL-3.0-or-later by default, subject to stated exceptions and per-file/per-directory notices. Study the product and architecture, but do not copy code or assets without a component-level licence review. See Sources S2 and S3.

### 4.2 Open311 GeoReport v2 — a service-request integration pattern

Open311 GeoReport v2 is a published API specification for viewing and submitting location-based service requests to a participating government jurisdiction. Its documentation describes service discovery, service definitions, request submission, list queries and retrieval of an individual request. It is focused on non-emergency public-space issues such as graffiti, potholes and street cleaning. The specification describes how third-party applications can integrate with official contact centres where a jurisdiction supports the standard.

**Patterns worth studying:**

- Discover supported service categories from the authority rather than hardcoding an assumed catalogue.
- Keep a stable service-request identifier and a queryable status resource.
- Treat the jurisdiction as an explicit routing boundary.
- Use an adapter boundary so an external service can be integrated without coupling the core workflow to its API shape.

**Limitations for this project:** Open311 is not a complete agentic grievance-redressal or sensitive-case management standard. It does not by itself define the HackFusion policy flags, confidential identity handling, RAG, duplicate grouping, dispute reopening or predictive SLA logic. No Indian jurisdiction endpoint or HackFusion-authorised government connection has been established by this research. Any future adapter must be a mock integration unless real authority and endpoint details are explicitly provided.

The Open311 documentation describes GeoReport v2 as stable, frozen and finalised. See Sources S4.

### 4.3 Ushahidi — multi-channel information intake and geographic analysis

Ushahidi describes its platform as an open-source application for collecting, processing, categorising, geo-locating and visualising reports from channels such as SMS, email, RSS and social sources. Its repository contains a backend REST API, while the browser client is maintained separately. This separation is a useful example of keeping an API service and user-facing client as separately deployable application layers.

**Patterns worth studying:** Multi-channel intake, normalisation of incoming reports, category tagging, geographic analysis, and an API boundary between backend and interface.

**Limitations and licence:** Ushahidi's core platform is not a direct drop-in for the HackFusion workflow and would require substantial adaptation. The platform repository identifies AGPL-3.0 licensing. The client and dependency licences must also be reviewed separately. The recommendation is to study patterns only, not embed its code. See Sources S5 and S6.

### 4.4 Sahana Eden — humanitarian and emergency-management workflows

Sahana Eden describes itself as a rapid application development kit for humanitarian and emergency management. The repository includes application modules and documentation, and currently identifies an MIT licence. Its domain is broader emergency/humanitarian coordination rather than the specific government grievance process required by HackFusion.

**Patterns worth studying:** Structured case records, emergency-oriented workflows, modular application capabilities, and the importance of a platform being configurable for the operating organisation.

**Limitations:** It is not the proposed base application. The project should not import a large framework merely to obtain workflow patterns that can be implemented more narrowly in the HackFusion prototype. See Sources S7 and S8.

### 4.5 Comparative summary

| Reference | Main strength | Pattern to learn | Important limitation for HackFusion | Licence / status observation |
|---|---|---|---|---|
| CPGRAMS | Indian public-grievance governance and accountability | Department ownership, nodal officers, appeals, interim updates, feedback, transfer and action-taken records | Central government operating model is not automatically the state/local policy for every category | Official government operating reference |
| FixMyStreet | Map-first civic issue reporting | Location/type-based authority routing, public issue discovery, updates and alerts | Public visibility and map-centric approach are unsafe/inadequate for sensitive cases; supplied HackFusion data lacks coordinates | AGPL-3.0-or-later default with exceptions |
| Open311 GeoReport v2 | Standard service-request API | Service discovery, identifiers, request submission and status retrieval | Limited to participating jurisdictions and mainly non-emergency location-based requests | Stable/finalised specification |
| Ushahidi | Multi-channel reporting and geographic visualisation | Intake normalisation, categorisation and API/client separation | Does not provide the HackFusion policy and dispute model out of the box | AGPL-3.0 |
| Sahana Eden | Humanitarian/emergency-management application framework | Configurable case and response workflows | Much broader framework than required; not a grievance platform replacement | MIT |

## 5. Indian governance, privacy and accessibility references

### 5.1 India AI Governance Guidelines (MeitY, 2025)

The Ministry of Electronics and Information Technology's *India AI Governance Guidelines* set out seven principles: trust, people first, innovation over restraint, fairness and equity, accountability, understandable-by-design, and safety/resilience/sustainability. The guidelines emphasise human oversight and human empowerment, fairness and non-discrimination, clear accountability, and understandable explanations. The Government's public description characterises the framework as principle-based and risk-based, working through existing legal and sectoral mechanisms rather than introducing a new horizontal AI statute by itself.

**Project implications:**

- A human officer remains the accountable decision-maker for sensitive, disputed, ambiguous or high-impact cases.
- The UI should expose a concise explanation of a proposed action, the evidence used, the policy rule applied and the responsible actor. It must not expose private model chain-of-thought.
- The system should record which component proposed an action, which rule allowed or blocked it, who approved it, and what external tool action actually succeeded.
- Evaluation should test false routing, unequal treatment across languages/localities, unsupported allegations, hallucinated actions and unsafe automation.
- The agent should be designed to fail safely when evidence or policy is missing, stale or contradictory.

This guideline is not a substitute for the HackFusion problem statement's explicit prohibitions on automated rejection, legal-liability determinations and automatic closure of sensitive grievances. Those challenge rules remain the stricter project-level controls. See Sources S9 and S10.

### 5.2 Digital Personal Data Protection Act and Rules — phased commencement

The Digital Personal Data Protection Rules, 2025 were published in the Gazette in November 2025. The Rules contain a phased commencement provision: Rules 1, 2 and 17–21 commence on publication; Rule 4 commences one year after publication; and Rules 3, 5–16, 22 and 23 commence eighteen months after publication. The separate Act commencement notification also phases the commencement of the Act's sections.

As of the research cut-off, **22 November 2026**, the one-year milestone for Rule 4 (13 November 2026, calculated from the Gazette date) has passed. The eighteen-month milestone for Rules 3 and 5–16 and the corresponding Act provisions listed in the commencement notification falls on 13 May 2027. The exact commencement of an individual provision must be checked against the Gazette notifications and the Act; do not state that the entire DPDP Act and all Rules are already fully in force as of this document's date.

The Rules' security-safeguard text describes measures including encryption/obfuscation/masking/tokenisation, access controls, logs and monitoring, backups/continuity measures, retention of specified logs and personal data for one year for the stated security purposes, and appropriate technical/organisational controls. The document is a legal source, not a substitute for legal advice about the obligations applicable to a particular controller, processor, public authority or deployment.

**Project implications:** Privacy-by-design should be adopted immediately even for a hackathon prototype. The later design should classify data, minimise collection, separate identity data from case narrative, apply role/attribute-based access, mask sensitive values in logs and traces, encrypt stored data and transport, record access and changes, define retention/deletion policies, and use synthetic data for public demos. Any real user testing must use an explicitly approved process and privacy notice; no real complaint content should be placed in a public repository, public trace, evaluation fixture or demo video.

**Date warning:** Before a public release or any real-data pilot, re-check the then-current commencement notifications, Rules, government directions and applicable sectoral requirements. This section is a planning summary, not a legal conclusion. See Sources S11 and S12.

### 5.3 Government website guidance and accessibility

The Guidelines for Indian Government Websites and Apps (GIGW) 3.0 apply to government websites and applications across central, state, district and local levels. The official guidance describes usability, user-centricity and universal accessibility as core aims and refers to WCAG 2.1 Level AA. GIGW 3.0 also includes a cybersecurity chapter formulated with CERT-In and lifecycle/security guidance.

W3C's WCAG 2.2 is a later W3C Recommendation dated 12 December 2024. WCAG 2.2 extends WCAG 2.1 and is the current W3C recommendation surfaced by the W3C source at the research cut-off. For this hackathon prototype, GIGW is a useful Indian public-service design benchmark; it does not by itself establish that a student project is an official government website or that the prototype has obtained certification.

**Project implications:** Adopt at least WCAG 2.1 AA-aligned design practices and evaluate WCAG 2.2 AA as the stronger engineering target. Requirements should cover semantic controls and labels, keyboard operation, visible focus, sufficient contrast, readable typography, screen-reader announcements, error identification, clear language, mobile usability, captions/transcripts for audio, and a complete non-voice alternative. Marathi/Hindi support must be tested with native-script content, mixed-language phrases, assistive technologies and real users where feasible.

See Sources S13–S15.

## 6. Technical building blocks worth evaluating later

This section records candidates for later proof-of-concept work. It does not approve or freeze a stack.

### 6.1 Indic speech recognition and multilingual processing

AI4Bharat's IndicConformer ASR repository lists language models for Hindi and Marathi, among other Indian languages, and states an MIT licence. AI4Bharat's model page describes IndicConformer as an ASR model suite covering 22 scheduled Indian languages. Bhashini's API documentation exposes speech-to-text, normalisation, translation, transliteration, OCR and text-to-speech operations.

**Candidate pattern:** Retain the original citizen input, generate a transcript/normalised representation, optionally translate for internal retrieval or officer convenience, and show the resulting structured complaint back to the citizen in the original language for confirmation before submission. Preserve the original script and record which transformation was applied. Never silently replace the citizen's original statement with an AI paraphrase.

**Risks and proof-of-concept questions:** Measure word error rate and critical-entity preservation for Marathi/Hindi/English code-switching, names, locality references, dates, numbers and safety-related terms. Compare noisy mobile recordings and multiple accents. Verify the current model checkpoints, runtime dependencies, supported decoding modes, hardware requirements and licence for every checkpoint and dependency. For Bhashini, verify access eligibility, supported service IDs/languages, quotas, data handling and commercial/use terms before selecting it; the presence of an API endpoint is not proof that it is suitable for this deployment. See Sources S16–S18.

### 6.2 Agent workflow and human approval

LangGraph's documentation describes dynamic interrupts that pause graph execution for external input, persist state through a checkpointer and resume using a stable thread identifier. This is a useful orchestration pattern for cases where an officer must approve, edit or reject a proposed action and the workflow must resume later.

**Candidate pattern:** Use workflow orchestration to manage state transitions, retries, approvals and tool execution. Keep policy evaluation in a deterministic service. An LLM can draft, classify, summarise or recommend, but it should not independently grant itself permission to close a grievance, change an SLA or access restricted records.

**Risks:** A persisted workflow can still be insecure or inconsistent if tool calls are not idempotent, events are not versioned, or external side effects are repeated after retries. Later architecture work must define approval state, timeouts, replay behaviour, duplicate tool-call protection, human identity and audit trail.

See Source S19.

### 6.3 Observability and evaluation

Langfuse documents tracing and evaluation capabilities, including observation-level or experiment-based LLM-as-a-judge evaluators and programmatic/code evaluators. Its open-source documentation states that core tracing, evaluations, prompt management, experiments and annotation capabilities are MIT-licensed, while certain enterprise modules require a commercial licence when self-hosted.

**Candidate pattern:** Use trace spans to record the workflow stage, model/provider, prompt/version identifier, retrieval references, structured output, confidence values, policy decision, human approval, mock tool request/response and final persisted state. Provide a safe public demo trace that contains only synthetic or sanitised data. Use deterministic assertions for rules and external side effects; use an LLM judge for semantic properties such as summary fidelity, language quality and evidence-groundedness; calibrate judge scores against human-labelled examples.

**Non-negotiable limit:** Neither a trace viewer nor an LLM judge should display private model chain-of-thought or override deterministic safety constraints. Sensitive personal data, exact private locations, credentials, access tokens, raw audio and unrestricted complaint narratives must not be sent to a public trace by default.

See Sources S20–S22.

## 7. Design principles to carry into later planning stages

The following are recommendations from this research. They should be converted into traceable requirements only after review and approval.

| ID | Candidate design principle | Rationale | Validation direction |
|---|---|---|---|
| RP-01 | Treat the category master and department directory as authoritative configuration for routing and policy checks. | CPGRAMS depends on correct category/authority mapping; HackFusion supplies explicit join keys and policy fields. | Test that the system cannot invent a department or bypass a category policy. |
| RP-02 | Keep AI recommendations separate from deterministic policy decisions and executed actions. | Responsible-AI guidance emphasises human control and accountability; the HackFusion brief prohibits certain automated decisions. | Verify each action has a policy outcome and actor record. |
| RP-03 | Route a misclassified grievance for correction/transfer instead of rejecting it merely because the first department is incorrect. | CPGRAMS whole-of-government guidance. | Submit a misrouted case and confirm the original case identity and history survive transfer. |
| RP-04 | Request missing information rather than closing a grievance solely for incompleteness. | CPGRAMS closure guidance. | Test incomplete submissions, follow-up and resumption. |
| RP-05 | Keep citizen-facing status updates, explanations and replies in the citizen's selected language. | CPGRAMS multilingual reply guidance; HackFusion language requirement. | Test English, Hindi, Marathi and mixed-language flows end to end. |
| RP-06 | Treat sensitive categories as a separate privacy and review path with restricted visibility. | HackFusion policy flags and India's human-centric governance principles. | Verify masking, officer-only visibility, and no public leakage through UI, logs, exports or traces. |
| RP-07 | Keep each grievance's unique ID even when similar cases are clustered. | Supports independent citizen updates and avoids erasing separate reports. | Test duplicate linking without merging records or losing event history. |
| RP-08 | Keep a citizen dispute/appeal path and do not equate administrative closure with citizen satisfaction. | CPGRAMS appeal/feedback loop and HackFusion dispute requirement. | Test dispute after a proposed resolution and confirm same case is reopened per challenge rules. |
| RP-09 | Show deadline risk, interim updates and escalation as distinct states/events. | CPGRAMS timelines and interim-reply pattern; Part 1 SLA-data caveats. | Simulate upcoming deadline, predicted breach, actual breach and extension. |
| RP-10 | Use location information proportionately; make exact coordinates optional and confidential where appropriate. | FixMyStreet's public map pattern does not fit all sensitive cases; source dataset only has broad locations. | Test sensitive-case access controls and duplicate matching without coordinates. |
| RP-11 | Keep an auditable event timeline and structured agent execution traces, not private reasoning transcripts. | AI governance accountability and HackFusion observability requirement. | Inspect trace completeness and confirm no chain-of-thought or restricted data is exposed. |
| RP-12 | Design citizen and officer interfaces to an accessible baseline, with voice as an additional channel rather than the only channel. | GIGW and WCAG accessibility guidance. | Keyboard, screen-reader, contrast, captions/transcripts and mobile usability checks. |
| RP-13 | Keep integration behind explicit adapters and use mocks until an authority endpoint is genuinely authorised. | Open311 and CPGRAMS integration patterns; supplied endpoints are explicitly mock. | Verify failed/duplicate webhook responses, retries, idempotency and sandbox/live separation. |
| RP-14 | Evaluate semantic model quality separately from deterministic policy compliance. | Langfuse's evaluator model and responsible-AI safeguards. | Human-calibrated semantic scoring plus deterministic policy and state assertions. |

## 8. Licensing and reuse guardrails

The research reviewed repository-level licences, not every transitive dependency, model checkpoint, media asset, font, dataset or external service term. A repository's top-level licence is not blanket permission to copy every asset used by that project.

| Reference | Observed repository licence / terms | Project handling |
|---|---|---|
| FixMyStreet | AGPL-3.0-or-later default with exceptions and possible directory/file-specific notices | Study design patterns. Do not copy code until a component-level licence review is completed. |
| Ushahidi Platform | AGPL-3.0 | Study architecture and workflows; do not copy code into this project without explicit legal/licence review. |
| Sahana Eden | MIT | Code reuse is more permissive, but review the exact files and all dependencies before copying. |
| AI4Bharat IndicConformerASR | MIT stated by project repository | Verify individual checkpoint/model card, runtime and dependency terms separately. |
| Langfuse | Core capabilities stated as MIT; selected enterprise modules are commercially licensed | Decide between hosted/self-hosted options only after data residency, privacy, operating cost and licence review. |
| Open311 GeoReport v2 | API specification/documentation; not a code dependency | Review specification version and any target jurisdiction's endpoint terms before integrating. |

The root project's licence remains deferred under DEC-004. Do not copy third-party source, logos, illustrations, datasets or UI assets merely because a repository is publicly accessible.

## 9. Risks and research limitations

1. **No real government integration evidence:** This research does not establish a live endpoint, credentials, memorandum of understanding, operational owner or permission for the HackFusion project to connect to CPGRAMS, a State portal or any department system.
2. **No live geography in sample files:** Part 1 found no latitude/longitude or incident-group identifiers. Any map-first feature or spatial duplicate matching requires a deliberate future data model and must not invent coordinates.
3. **Public visibility is not safe for all cases:** A public map/list can help residents discover repeated infrastructure defects, but it can expose complainant identity, exact location, allegations or vulnerable people in sensitive categories.
4. **Policy cannot be inferred from an external example:** CPGRAMS timelines, appeals and administrative roles do not automatically apply to the synthetic district-level category master in this challenge.
5. **Privacy law is phased:** This summary reflects notifications located at the research cut-off. Legal obligations depend on the applicable provisions, parties, purposes and later notifications.
6. **Model capability claims require local testing:** An Indic ASR model listing Marathi and Hindi does not prove accuracy for a given accent, recording environment, speech style or safety-critical entity.
7. **Open-source project maturity is not a guarantee of fit:** A repository's stars, commits or licence do not prove security, maintainability, accessibility, deployment suitability or interoperability.
8. **Observability creates data exposure risk:** Full traces can accidentally reproduce personal data and prompts; trace payloads need a schema, redaction layer, access control and synthetic public demo fixtures.

## 10. Open questions carried forward

| ID | Question | Why it matters | Planned resolution stage |
|---|---|---|---|
| OQ-09 | Should the prototype expose any citizen-visible map/list of public incidents, or only private case tracking plus aggregated maps? | Public duplicate discovery can improve utility but risks sensitive disclosure. | Stage 1 scope / Stage 2 requirements |
| OQ-10 | Which geography fields may be collected beyond the supplied broad locality, and under what precision/consent rules? | Accurate spatial grouping is impossible with the current source data alone. | Stage 2 requirements / Stage 4 data model |
| OQ-11 | Is the preferred multilingual route an open local model, a hosted Bhashini API, or a hybrid? | Runtime cost, accuracy, privacy, latency and availability differ. | Stage 4 architecture proof-of-concept |
| OQ-12 | Which observability deployment is acceptable for the demo, and what trace fields may be public? | The brief requires a public trace link, but sensitive payloads must not leak. | Stage 4 architecture / Stage 5 validation |
| OQ-13 | What must be shown as a citizen appeal/dispute, and what is the exact reopen state transition? | The HackFusion dispute loop differs from an external formal appellate-authority process. | Stage 3 workflows |
| OQ-14 | What data retention and deletion schedule should the demo implement for transcripts, attachments, traces and synthetic test records? | Privacy-by-design requires explicit lifecycle controls even where demo data is synthetic. | Stage 2 requirements / Stage 4 architecture |

The earlier Part 1 open questions OQ-01 through OQ-08 remain open unless separately resolved in a later decision record.

## 11. Research conclusion

The landscape research supports a focused position for HackFusion: build an AI-assisted grievance coordination workflow that makes it easier to report in the citizen's language, suggests evidence-supported category/department routing, detects related cases, monitors deadlines, prepares structured action records and keeps citizens informed. Keep official authority, safety-policy enforcement and sensitive-case decisions under explicit deterministic controls and accountable human review.

The most valuable references are complementary rather than interchangeable: CPGRAMS informs Indian grievance governance and citizen redressal; FixMyStreet and Open311 inform location-based reporting and integration patterns for ordinary public-infrastructure issues; Ushahidi informs multi-channel intake; Sahana Eden informs emergency-response workflow design; GIGW/WCAG inform accessibility; MeitY's AI governance guidelines inform oversight and accountability; DPDP notifications inform privacy-by-design; and IndicConformer, Bhashini, LangGraph and Langfuse provide candidates for later technical validation.

No final stack, deployment model, licence, or external integration is approved by this document. Those decisions remain for Stage 4 after Stage 1–3 scope, requirements and workflows are approved.

## 12. Source register

All web sources below were reviewed on **22 November 2026**. Prefer the official government, standards-body or project-maintainer source linked here over third-party summaries.

| ID | Source | What it supports |
|---|---|---|
| S1 | [DARPG — CPGRAMS Annual Report 2024](https://www.darpg.gov.in/static/uploads/2025/10/3ee7b2dd922624371c82df2c1d91e2a5.pdf) | Indian public grievance operating model, nodal officers, 21-day timeline, 30-day appeals, transfer/closure guidance, multilingual reply and citizen feedback. |
| S2 | [mySociety — FixMyStreet repository](https://github.com/mysociety/fixmystreet) | Map-based issue reporting, location/type authority routing, public issue visibility and citizen updates. |
| S3 | [mySociety — FixMyStreet licence](https://github.com/mysociety/fixmystreet/blob/master/LICENSE.txt) | AGPL default and licence exceptions. |
| S4 | [Open311 — GeoReport v2 specification](https://wiki.open311.org/GeoReport_v2/) | Service discovery, service-request API pattern, jurisdiction and non-emergency location-based scope. |
| S5 | [Ushahidi — Platform repository](https://github.com/ushahidi/platform) | Multi-channel collection, categorisation, geo-location and backend API/client separation. |
| S6 | [Ushahidi — Platform licence](https://github.com/ushahidi/platform/blob/develop/LICENSE.md) | AGPL-3.0 terms and notes on separately licensed dependencies. |
| S7 | [Sahana Eden — repository](https://github.com/sahana/eden) | Humanitarian and emergency-management application framework. |
| S8 | [Sahana Eden — MIT licence](https://github.com/sahana/eden/blob/master/LICENSE) | Repository-level MIT licence. |
| S9 | [MeitY / IndiaAI — India AI Governance Guidelines (PDF)](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc2025115685601.pdf) | Seven national AI governance principles, human oversight, fairness and accountability. |
| S10 | [PIB — India AI Governance Guidelines description](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2206769&lang=1&reg=3) | Public description of framework status and relationship to existing laws/regulators. |
| S11 | [MeitY — DPDP Act commencement notification, G.S.R. 843(E)](https://www.meity.gov.in/static/uploads/2025/11/c56ceae6c383460ca69577428d36828b.pdf) | Phased commencement dates for provisions of the DPDP Act. |
| S12 | [Gazette of India — DPDP Rules, 2025, G.S.R. 846(E)](https://upload.indiacode.nic.in/showfile?actid=AC_CEN_45_0_00003_2023-22_1763464807080&filename=dpdprules2025.pdf&type=rule) | Rules' phased commencement and the text of security safeguards. |
| S13 | [Guidelines for Indian Government Websites and Apps — GIGW 3.0 scope](https://guidelines.india.gov.in/scope-and-objective/) | Government website/app scope and usability, user-centricity, accessibility, security objectives. |
| S14 | [GIGW 3.0 — accessibility and cybersecurity features](https://guidelines.india.gov.in/new-features-of-gigw-3-0/) | WCAG 2.1 AA alignment and CERT-In-informed cybersecurity chapter. |
| S15 | [W3C — WCAG 2.2 Recommendation](https://www.w3.org/TR/WCAG22/) | Current WCAG 2.2 standard and accessible web-content principles. |
| S16 | [AI4Bharat — IndicConformer ASR repository](https://github.com/AI4Bharat/IndicConformerASR) | Listed ASR language coverage including Hindi and Marathi. |
| S17 | [AI4Bharat — IndicConformer repository licence](https://github.com/AI4Bharat/IndicConformerASR/blob/master/LICENSE) | MIT licence for the repository. |
| S18 | [Bhashini — API documentation](https://tts.bhashini.ai/openapi/ui/) | ASR, normalisation, translation, transliteration, OCR and TTS API surface. |
| S19 | [LangGraph — Human-in-the-loop interrupts](https://langchain-ai.github.io/langgraph/how-tos/human_in_the_loop/breakpoints/) | Pausing, checkpointing and resuming workflow execution for human input. |
| S20 | [Langfuse — Open-source licensing overview](https://github.com/langfuse/langfuse-docs/blob/main/content/handbook/chapters/open-source.mdx) | MIT-licensed core capabilities and commercial enterprise modules. |
| S21 | [Langfuse — LLM-as-a-judge documentation](https://langfuse.com/docs/evaluation/evaluation-methods/llm-as-a-judge) | Evaluator design, rubric-based scoring and calibration against human labels. |
| S22 | [Langfuse — Scores overview](https://langfuse.com/docs/evaluation/scores/overview) | Programmatic, human, model-based and user-feedback score recording. |

---

## Review and approval record

| Review item | Status | Notes |
|---|---|---|
| Source verification | Completed | Primary official and project-maintainer sources reviewed; dates and scope caveats recorded. |
| Landscape comparison | Draft complete | Review whether the comparison covers the relevant systems and whether any additional regional/state platform should be studied. |
| Governance and policy | Draft complete | Re-check legal commencement status before any real-data use or deployment. |
| Candidate design principles RP-01–RP-14 | Awaiting review | These are recommendations, not frozen requirements. |
| Open questions OQ-09–OQ-14 | Awaiting review | Carry forward to later planning stages. |
| Approval | Pending | Do not treat this document as an approved specification until the project owner approves it. |
