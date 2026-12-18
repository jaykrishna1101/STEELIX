# I6 — Reference & Reuse Matrix

| Component / Pattern | Source Reference | Reuse Classification | Application in I6 |
| :--- | :--- | :--- | :--- |
| P4/P7 `ANON_PUBLIC_SUB` & disclosure contracts | `backend/app/services/disclosure_contracts.py`, `public_transparency_service.py` | Direct Internal Reuse | Reused P4 provider, fail-closed `503` pattern, and `anon` RLS context. |
| Strict DTO projection & field security | `Citizen-Complaint-Resolution-System` (`EncryptionDecryptionService.java`) | Pattern Reuse (MIT) | Enforced server-side field allowlist (`extra="forbid"`) and excluded PII/internal IDs. |
| Telemetry/log sanitization | `agent-flow` (`scripts/telemetry/sanitize.ts`) | Pattern Reuse (Apache-2.0) | Structured `public_security_event` logging without raw PII or grievance text. |
