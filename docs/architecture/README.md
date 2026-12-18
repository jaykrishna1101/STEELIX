# Architecture documentation

| Document | Purpose | Status |
|---|---|---|
| [Stage 4 — System Architecture](../planning/stage-4-architecture/stage-4-system-architecture.md) | End-to-end system boundaries, components, data model, API/event architecture, security, reliability, POCs and recorded decisions. | **Approved 25 Nov 2026**, including DEC-027 (working-day SLA) and DEC-028 (LangGraph-first orchestration). |

The architecture baseline is approved. Supabase Auth is selected as the identity provider; the user-facing sign-in method is intentionally undecided. The eight architecture POCs are the first implementation-readiness tasks under the approved Stage 6 roadmap (DEC-033). Exact dependency/model versions and numerical performance thresholds must be validated before use.

The current sign-in UX is deliberately not selected. Implement the approved Supabase Auth provider/token boundary using test identities; defer login/registration UX until DEC-032 is resolved.
