# O10 — Automatic SLA Escalation Rules API Contract

## Purpose

Continuously evaluates open grievances against critical acknowledgment (`critical_ack_due_at`) and SLA resolution thresholds (`L1_WARNING` within 24h, `L2_OVERDUE` past due, `L2_CRITICAL_ACK` missed 4h ack) and emits idempotent supervisor alerts.

## Endpoints

### `GET /api/v1/officer/escalations`

Lists escalated and approaching-breach grievances visible within caller RLS scope, along with persisted `app.sla_escalations` acknowledgment metadata when deployed.

### `POST /api/v1/officer/escalations/evaluate`

Evaluates open cases and emits idempotent supervisor notifications (`idempotency_key = <grievance_id>:<trigger_kind>:<YYYY-MM-DD>`), preventing duplicate escalation storms.
