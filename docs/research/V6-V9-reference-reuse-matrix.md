# V6 + V9 — Reference Repository Reuse Matrix

| Reference Repo | Source Path Inspected | Pattern Inspected | Adaptation in LokSuno V6+V9 | Not Reused & Licence |
|---|---|---|---|---|
| **Sahana Eden** | `HackFusion-Reference-Audit/eden/modules/core/methods/report.py` (`S3Report`, `S3PivotTable`) | Declarative `rows` x `cols` x `fact(method)` pivot matrix with drill-down cell coordinates | Adapted to strict allowlisted `PivotDimension`, `PivotMeasure`, `PivotAggregation` in `officer_pivot_service.py` with PostgreSQL `GROUP BY` + `FILTER` + `PERCENTILE_CONT` | Web2py DAL / JS pivot widget not reused; MIT attribution |
| **FixMyStreet** | `HackFusion-Reference-Audit/fixmystreet/bin/generate-front-stats` | Deterministic report envelope with `generated_at` timestamp | Reused `generated_at` & structured summary metadata in `PivotReportResponse` | Static JSON file generation not reused; AGPL-3.0 pattern attribution |
| **agent-flow** | `HackFusion-Reference-Audit/agent-flow/web/hooks/use-selection-state.ts` | Clean selection state management & clearing when parent filters change | Adapted in `OfficerPivotReportPage.tsx` to close/reset active `PivotDrilldownPanel` when pivot configuration or parent filters change | Canvas visualizer code not reused; MIT attribution |
| **Claude-Office** | `HackFusion-Reference-Audit/Claude-Office/src/components/StatusStrip.tsx` (`formatSpan`) | Compact human-readable elapsed duration formatting | Reused `formatDurationHours` pattern for `resolution_hours` cells | Electron/IPC code not reused; MIT attribution |
