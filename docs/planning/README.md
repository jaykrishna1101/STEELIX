# Planning index — HackFusion Grievance Redressal Platform

This index tracks the latest document of record and its approval state. The latest approved repository content is authoritative. Stage 6 (DEC-033) closes the planning phase and authorises implementation under the roadmap; it does not authorise production deployment.

| Stage | Document | Status | Notes |
|---|---|---|---|
| Stage 0 — Research | [Part 1 — Official problem statement and dataset analysis](stage-0-research/part-1-official-problem-statement-and-data-analysis.md) | Approved 25 Nov 2026 | Restored into the repository from the previously approved standalone report; OQ-07 clarified as previous-year pharmacy PS. |
| Stage 0 — Research | [Part 2 — Landscape and policy research](stage-0-research/part-2-landscape-and-policy-research.md) | Approved 25 Nov 2026 | Civic-tech, governance and accessibility research. |
| Stage 0 — Research | [Part 3 — Technical feasibility and implementation patterns](stage-0-research/part-3-technical-feasibility-and-patterns.md) | Approved 25 Nov 2026 | TQ-01–TQ-07 answered provisionally; TQ-08–TQ-09 deferred by project-owner choice. |
| Stage 1 — Project scope | [Project charter and scope](stage-1-project-scope/project-charter-and-scope.md) | Approved 25 Nov 2026 | Full charter, roles, scope, exclusions and P0/P1/P2 bands approved; DEC-021. |
| Stage 2 — Requirements | [Stage 2 + Stage 3 specification](stage-2-and-3-requirements-workflows/stage-2-requirements-and-stage-3-workflows.md) | Approved 25 Nov 2026 | Requirements baseline approved; decision dispositions updated. |
| Stage 3 — Workflows | [Stage 2 + Stage 3 specification](stage-2-and-3-requirements-workflows/stage-2-requirements-and-stage-3-workflows.md) | Approved 25 Nov 2026 | Workflow baseline approved; working-day SLA and LangGraph boundaries resolved. |
| Stage 4 — Architecture | [System architecture](stage-4-architecture/stage-4-system-architecture.md) | **Approved 25 Nov 2026** | DEC-026 architecture baseline, DEC-027 SLA calendar and DEC-028 orchestration boundary. POCs remain implementation-readiness tasks. |
| Stage 5 — Security, testing and evaluation | [Stage 5 plan](stage-5-validation/stage-5-security-testing-and-evaluation-plan.md) | **Approved 25 Nov 2026** | Threat model, security invariants, test layers, evaluation datasets, LLM-as-judge controls and release gates; DEC-031. Sign-in method remains deferred under DEC-032. |
| Stage 6 — Implementation roadmap | [Implementation roadmap](stage-6-implementation-roadmap/implementation-roadmap.md) | **Approved 25 Nov 2026** | DEC-033 closes planning and authorises implementation to begin at M0, with architecture POCs first. |

## Planning and approval rules

1. The project owner approves each stage or checkpoint explicitly in chat; the approval is reflected in the relevant document and decision log.
2. Approval of a document does not resolve an item explicitly deferred to a later stage. Deferred items remain visible and are not treated as implementation decisions.
3. Short decisions needed from the project owner are asked in chat. The documents contain the technical rationale and the approved disposition.
4. Stages 0–6 are approved. Implementation is authorised in the M0–M8 sequence; complete the architecture POCs as the first implementation spikes before relying on the affected integrations. Stage 5 security/evaluation gates apply throughout.
5. Official challenge data is synthetic and remains unchanged under `data/source/`.
