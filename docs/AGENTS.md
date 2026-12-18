# Instructions for AI coding agents

## Source of truth and planning discipline

Before modifying code, read this file, the root `README.md`, and the approved planning documents relevant to the requested task. Treat approved requirements, architecture decisions, API contracts, event schemas and business rules as authoritative. Draft architecture documents are proposals until the project owner explicitly approves them; do not implement from a draft or silently promote a proposed technology choice to an approved dependency. Do not silently invent product behaviour, fields, endpoints, roles, policy rules or integrations. When a task conflicts with an approved document, stop and describe the conflict rather than choosing an interpretation without approval.

Implement only the module and scope requested in the task. Do not perform opportunistic rewrites, introduce unrelated dependencies, change public contracts or restructure directories unless the task explicitly authorises that work. Preserve existing behaviour unless an approved requirement changes it. Record significant architectural or dependency decisions in the relevant decision log before relying on them.

## Current documentation and dependency practices

Before using a third-party framework, SDK or library API, inspect the exact installed or proposed version in the dependency manifest and retrieve the corresponding current official documentation through Context7 or the vendor's official documentation. Verify function signatures, lifecycle behaviour, supported configuration, deprecation status and version compatibility. Do not copy APIs from old examples merely because they appear in model knowledge or an unrelated repository. Prefer stable, supported APIs and pin dependency versions according to the approved dependency policy.

Use installed Agent Skills only when they apply to the task. Apply React-specific guidance to the React application, but do not apply Next.js-only instructions to a Vite application. Verify that any suggested optimisation or pattern is compatible with the actual framework and version in this repository.

## Correctness and anti-test-overfitting rules

Implement general behaviour from the approved requirements and domain rules. Do not hardcode answers for sample complaints, known test phrases, fixed IDs, expected judge scenarios or anticipated hidden-test inputs. Do not inspect, copy, infer or attempt to bypass private acceptance fixtures. Do not add special cases solely to make a known test pass unless the special case is an explicit business rule in an approved specification.

Tests are evidence of correctness, not the definition of the whole product. Implementations must behave correctly for valid unseen inputs, malformed inputs, boundary conditions, alternate wording, supported languages and unexpected but recoverable dependency failures. Add tests for the rule or behaviour being implemented, including negative and boundary cases. Never weaken, delete or skip a failing test merely to obtain a green test run. Explain any intentionally skipped test and obtain approval where required.

## Security and privacy

Validate every external request against explicit schemas, reject unexpected or malformed values, enforce request-size and field-length limits, and use context-appropriate output encoding. Use parameterised database operations. Enforce authentication, role permissions, record ownership and jurisdictional access on the server for every protected operation; never rely on frontend visibility as an authorization control. Apply rate limits, request timeouts, bounded concurrency and safe upload validation. Use Supabase Auth for citizen/staff identity and enforce trusted server-managed roles plus RLS. The user-facing sign-in method is intentionally undecided; do not assume OTP, password or social sign-in. Support only approved photo/PDF evidence uploads through private Supabase Storage with file-signature/MIME/size validation, malware-safety checks and grievance-scoped access; never publish evidence through a public bucket. Keep credentials in environment variables or an approved secret manager; never commit `.env`, API keys, tokens, private certificates or production secrets.

Do not expose complainant identities, confidential complaint text, precise personal locations or secrets in public dashboards, logs, traces, test reports or screenshots. Redact sensitive fields before sending telemetry to observability providers. Do not contact placeholder email addresses, phone numbers or mock webhooks from the supplied dataset.

## Responsible AI and mandatory policy invariants

The category master is the source of truth for category policy, including sensitivity, identity hiding, SLA, department mapping and automatic-action eligibility. Enforce mandatory policy restrictions in deterministic backend code. A model confidence score must never override a sensitive-case restriction. Sensitive grievances must follow human review and must never be automatically resolved or closed. A non-sensitive grievance may transition to `RESOLVED` automatically only when its category has `auto_resolution_allowed=true`, deterministic eligibility/completion checks pass, all required prototype actions are durably verified, and the result is audited. `CLOSED` is a separate explicit citizen confirmation or authorised human approval step; no agent/background process may silently close a case. The AI must not automatically reject a grievance or determine legal liability. Uncertain, low-confidence or policy-restricted cases must be routed to the approved human-review process.

Retrieved cases are supporting evidence, not authoritative decisions. AI summaries, predictions, sentiment labels and image assessments must be identified as model-generated outputs and must not be represented as verified facts. Priority must reflect severity, urgency and affected population rather than raw complaint volume alone.

## Agent execution and observability

Use LangGraph as the single workflow orchestration runtime. `langchain-core` or provider-specific LangChain integrations may be added selectively when justified, but do not layer a separate LangChain `create_agent` loop over the same workflows. Agents must use approved backend tools and contracts. A user-facing statement that an action succeeded must be based on a confirmed backend result. Emit structured execution events for agent starts, completions, failures, handoffs, tool calls, policy outcomes and human approvals. Persist audit events for consequential operations, including actor, action, target record, timestamp, model or service identity where applicable, confidence when meaningful, policy reference and concise decision summary. Do not expose private model chain-of-thought; provide concise, evidence-based decision explanations instead.

The Pixel Workspace, workflow graph, execution timeline and replay interface must render actual backend events. Never fabricate agent activity, tool results, confidence values, SLA predictions or workflow completion states for a live run. Clearly label any demonstration or fixture mode.

## Testing and verification

Run the relevant formatter, linter, type checker, unit tests, integration tests and contract tests before reporting completion. Add property-based tests for invariants and boundary behaviour where appropriate. Agentic behaviour must be assessed using a combination of deterministic checks against persisted state and policy constraints, trajectory checks against actual tool events, and calibrated LLM-as-judge metrics for semantic qualities. An LLM judge must not decide mandatory security or policy pass/fail conditions.

Private acceptance tests and expected answers are maintained outside this repository. Do not place private test fixtures or evaluator credentials in application code, public CI logs, frontend assets, container images or developer-facing prompts. Do not claim a feature is complete based only on a successful UI response or a passing test that checks hardcoded examples.

## Planning approval state

Stages 0–6 (research, charter, requirements, workflows, architecture, security/testing/evaluation and implementation roadmap) are approved. Stage 6 was approved on 25 November 2026 (DEC-033); implementation is authorised in the M0–M8 sequence and must begin with the architecture POCs/local foundation. Do not jump ahead of milestone dependencies or treat roadmap approval as proof that any feature is already complete. The user-facing sign-in method remains undecided under DEC-032; do not invent one. Production deployment is not authorised.

## Change reporting

For each task, report the files changed, implementation decisions, documentation consulted, commands and tests executed, results, known limitations and any follow-up decisions required. Do not claim that tests, security checks, deployments or external actions succeeded unless they were actually executed and verified.
