# LokSuno — Merge Conflict Hotspot & Resolution Report

- **Target Branch:** `integration-loksuno-consolidation`
- **Merges Executed:** 14 `--no-ff` merges preserving full branch provenance across Developer B and Developer A feature chains.

---

## 1. Conflict Hotspot Matrix

| Shared File | Conflicting Waves / Branches | Resolution Strategy Applied |
| :--- | :--- | :--- |
| `backend/app/main.py` | Wave 1 (`P3`, `O1`, `O2`, `O3`, `O5`, `C10`), Wave 2 (`C8`), Wave 3 (`I7`), Wave 4 (`G10`), Wave 5 (`V7-V8`) | Union of all 18 router imports and `app.include_router(..., prefix="/api/v1")` registrations; deduplicated `field_capture_router`; omitted `temporal_geo_router` during `I7` until `G10` landed. |
| `backend/app/api/v1/citizen.py` | Wave 2 (`C8`, `C9`), Wave 4 (`I8`, `G10`) | Preserved all citizen endpoints: evidence (`C1`), messages (`C8`), resolution feedback/disputes (`C9`), map layers/heatmap/radius/area/geocoding (`I8`), and department service-area catalog (`G10`). |
| `backend/app/schemas/citizen.py` & `backend/app/services/citizen_service.py` | Wave 4 (`I8`) | Preserved both `attachments` (`C1`) and `location` (`I8`) on `GrievanceDetailResponse`, plus all map/heatmap/radius/area schemas and queries. |
| `backend/app/core/config.py` & `backend/pyproject.toml` | Wave 4 (`I8`) | Retained both C1 Storage settings + `python-multipart` and G6/G7/I2 heatmap/area/geocoding settings + `shapely`. |
| `backend/app/features/__init__.py` | Wave 1 (`O1`) | Kept clean module docstring. |
| `frontend/src/features/citizen-portal/GrievanceDetailScreen.tsx` | Wave 2 (`C1`, `C8`, `C9`), Wave 5 (`V7-V8`) | Rendered the full union on detail view: `EvidenceAttachmentSection` (`C1`), `CitizenActivityTimeline` (`C10`, replacing raw list), `GrievanceCommunicationThread` (`C8`), `ResolutionFeedbackDisputePanel` (`C9`), and `CitizenCorrectionSection` (`P9`). |
| `frontend/src/features/citizen-portal/NewGrievanceScreen.tsx` | Wave 3 (`I7`), Wave 4 (`I8`) | Preserved `useOfflineDraft` (`C7`), `stagedEvidence` + upload loop (`C1`), and `LocationPicker` + `useBrowserGeolocation` (`G1–I8`). |
| `frontend/src/features/citizen-portal/CitizenPortal.tsx` | Wave 2 (`C9`), Wave 3 (`I7`) | Preserved `callbackPending` auth race guard (`C10`), `showCommunication={true}` (`C8`), and `showResolutionFeedback={true}` (`C9`). |
| `frontend/src/components/LocationMapPicker.tsx` | Wave 4 (`G10`) | Preserved both `G7/G8` radius/area drawing props and `G9` `serviceAreaAdapter` props + reset handlers. |
| `frontend/src/services/loksunoApi.ts` & `frontend/src/types/citizen.ts` | Wave 2 (`C8`, `C9`), Wave 3 (`I7`), Wave 4 (`I8`, `G10`), Wave 5 (`V7-V8`) | Preserved every exported API client function and TypeScript interface with zero duplicate names. |
| `frontend/src/i18n/locales/{en,hi,mr}.json` | Wave 1 (`O1–C10`), Wave 2 (`C1`, `C9`), Wave 3 (`I7`), Wave 5 (`V7-V8`) | Deep-merged JSON key unions via deterministic script (`merge_json_union.py`) across all 3 locales with zero lost keys. |
| `frontend/src/i18n/hardcodedStrings.test.ts` | Wave 4 (`I8`, `G10`), Wave 5 (`V7-V8`) | Updated module-count check to `toBeGreaterThanOrEqual(20)` so all citizen UI modules remain scanned without false failures. |

---

## 2. Post-Merge Integration Bugs Caught & Fixed

1. **`backend/app/features/audit/service.py` (`record_audit_event`):**
   - *Symptom:* `test_g1_location_persistence.py` failed with `AssertionError` because its mock cursor returns `None` for `SELECT app.append_audit_event(...)` even when `allow_unprovisioned_fallback=True`.
   - *Fix:* Replaced bare `assert row is not None` with explicit `if row is None:` handling (returns `None` when `allow_unprovisioned_fallback=True`, raises `AuditPersistenceError` otherwise).
2. **`frontend/src/features/citizen-portal/CitizenCorrectionSection.tsx`:**
   - *Symptom:* Unhandled `TypeError` when other `GrievanceDetailScreen` tests mocked `fetch` with `{}` for non-targeted endpoints.
   - *Fix:* Guarded `history?.requests?.some(...)`, `(history.requests ?? [])`, and `history.original_submission && history.current_values`.
3. **`frontend/src/components/EvidenceAttachmentSection.tsx`:**
   - *Symptom:* `axe-core` WCAG 4.1.2 critical violation on hidden `<input type="file">` lacking an accessible label when mounted inside `grievanceCommunication.test.tsx`.
   - *Fix:* Added `aria-label={t('evidence.sectionTitle')}` to both file inputs.
4. **`frontend/src/features/communication/grievanceCommunication.test.tsx`:**
   - *Symptom:* Generic `fetch` spy consumed its first `503` error on sibling `CitizenActivityTimeline`/`CitizenCorrectionSection` mount calls instead of `/messages`.
   - *Fix:* Scoped the `attempt` counter to `url.includes('/messages')`.
