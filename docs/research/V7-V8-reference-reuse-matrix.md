# V7 + V8 — Reference Repository Reuse Matrix

| Reference Repo | Source Path Inspected | Pattern Inspected | Adaptation in LokSuno V7+V8 | Not Reused & Licence |
|---|---|---|---|---|
| **Sahana Eden** | `HackFusion-Reference-Audit/eden/controllers/stats.py` & `eden/modules/core/methods/report.py` | Time-bucketed summary statistics with explicit reporting period | Adapted to PostgreSQL `DATE_TRUNC('day' \| 'week' \| 'month', ...)` without gap-filling missing periods | Web2py DAL not reused; MIT attribution |
| **FixMyStreet** | `HackFusion-Reference-Audit/fixmystreet/bin/generate-front-stats` | Department/body scorecard envelope with `generated_at` & metric breakdown | Adapted to `DepartmentScorecardsResponse` reusing O15 `METRIC_DEFINITIONS` | Static JSON generation not reused; AGPL-3.0 pattern attribution |
| **Claude-Office** | `HackFusion-Reference-Audit/Claude-Office/src/components/StatusStrip.tsx` (`formatSpan`) | Compact elapsed duration formatting | Reused `formatDurationHours` for scorecard median/average resolution duration | Electron/IPC not reused; MIT attribution |
| **agent-flow** | `HackFusion-Reference-Audit/agent-flow/web/hooks/use-selection-state.ts` | Clean filter state management | Applied in `OfficerTrendsPage.tsx` and `DepartmentScorecardsPage.tsx` | Canvas code not reused; MIT attribution |
