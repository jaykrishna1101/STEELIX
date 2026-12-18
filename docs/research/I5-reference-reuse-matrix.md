# I5 — Reference & Reuse Matrix

| Component / Pattern | Source Reference | Reuse Classification | Application in I5 |
| :--- | :--- | :--- | :--- |
| O15 & V6–V9 Analytics Services | `officer_performance_service.py`, `officer_pivot_service.py`, `officer_trends_scorecards_service.py` | Direct Internal Reuse | Exported rows reconcile directly with dashboard services. |
| P1 Immutable Audit Writer | `backend/app/features/audit/service.py` (`record_audit_event`) | Direct Internal Reuse | Mandatory fail-closed audit logging (`allow_unprovisioned_fallback=False`). |
| `fpdf2` PDF rendering | `backend/pyproject.toml`, `receipt_service.py` | Direct Internal Reuse | Reused installed `fpdf2` library without adding new frameworks. |
| Multi-format export & CSV safety | `sahana/eden` (`modules/core/formats/{pdf,xlsx}.py`), `fixmystreet` (`Reporting.pm`) | Pattern Reuse (MIT/AGPL-clean) | Informed multi-format export contract and CSV formula escaping. |
