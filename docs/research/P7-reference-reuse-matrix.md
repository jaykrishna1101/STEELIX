# P7 — Reference & Reuse Matrix

| Component / Pattern | Source Reference | Reuse Classification | Application in P7 |
| :--- | :--- | :--- | :--- |
| O15 Metric Dictionary & `O5_UNAVAILABLE_REASON` | `backend/app/services/officer_performance_service.py` | Direct Internal Reuse | Reused `METRIC_DEFINITIONS` and denominator conventions verbatim. |
| Closed-catalog allowlisted analytics | `Citizen-Complaint-Resolution-System` (`AnalyticsCatalog.java`, `ANALYTICS-QUERY-API.md`) | Pattern Reuse (MIT) | No arbitrary SQL or `GROUP BY`; fixed allowlisted query shapes. |
| Anonymisation & consent governance | `sahana/eden` (`modules/core/methods/anonymize.py`, `consent.py`) | Pattern Reuse (MIT) | Informed P4 `PublicAnonymisationProvider` contract and secondary suppression. |
| `LIVE_OPERATIONAL` vs `SYNTHETIC_DEMO` separation | `backend/app/services/officer_trends_scorecards_service.py` | Direct Internal Reuse | Enforced strict separation and explicit provenance flags. |
