# G9 — Department Service-Area Visualisation Architecture

**Feature ID:** G9  
**Branch:** `feat/G9-department-service-area-visualization`  
**Base Branch:** `feat/G6-geo-heatmaps-clustering` (`d2b1b20a2c41d9411d246eb4d5ab0c6818246ba7`)

## 1. Purpose
Provide a privacy-safe, provenance-aware department service-area visualisation integrated into the existing LokSuno Leaflet map stack (`LocationMapPicker` + `MapLayerControl`), enabling users to select a department, optionally filter by jurisdiction, inspect coverage provenance and verification status, and view verified service-area polygons when authoritative data exists.

## 2. Critical Data Provenance Limitation
1. **Uniform Synthetic `app.department_jurisdictions` Mappings:**
   - The current imported `app.department_jurisdictions` table contains **320 uniform rows** (all 20 departments linked to the same 16 Nanded talukas).
   - These uniform mappings are synthetic and **must not** be presented as verified department-specific service coverage.
   - The backend `ServiceAreaProvider` inspects `app.department_jurisdictions` and detects uniform synthetic matrices (as well as missing verification metadata or NULL geometries), returning `coverage_available: false` with `availability_status: "UNAVAILABLE_SYNTHETIC_UNIFORM_MAPPING"` and `features: []`.
2. **OSM Jurisdiction Boundaries Are Reference Only:**
   - `app.jurisdictions.boundary` (`geography(MultiPolygon, 4326)`) may contain OSM-derived administrative polygons or remain `NULL` if boundary import is unavailable.
   - OSM boundaries are **visual reference boundaries only** and are **not** legally authoritative departmental service-area polygons.
3. **No Fabricated Coverage:**
   - G9 never generates synthetic polygons, fallback bounding boxes, or mock coverage records in production.

## 3. Backend Architecture
- **Typed Provider/Adapter:** `backend/app/services/service_area_service.py`
  - `ServiceAreaProvider` protocol (`list_departments`, `get_department_service_areas`)
  - `PostgresServiceAreaProvider` default implementation querying `app.departments`, `app.jurisdictions`, and `app.department_jurisdictions` under RLS (`open_rls_transaction`).
- **API Endpoints** (`backend/app/api/v1/citizen.py`, prefix `/api/v1/citizen`):
  - `GET /catalog/departments` -> `list[DepartmentCatalogItem]`
  - `GET /map/service-areas?department_id=<uuid>&jurisdiction_id=<uuid?>` -> `DepartmentServiceAreasResponse`
- **Privacy & Scoping:**
  - Authenticated citizen required (`401` if unauthenticated).
  - Invalid/unknown `department_id` or `jurisdiction_id` returns `404` (`422` for malformed UUIDs).
  - Queries touch only `app.departments`, `app.jurisdictions`, and `app.department_jurisdictions` — **never** `app.grievances` or `app.grievance_locations`, ensuring zero individual citizen locations can leak.

## 4. Proposed Unapplied Migration & Data Contract
The current `app.department_jurisdictions` table lacks provenance and polygon columns:
```sql
-- Proposed (UNAPPLIED) migration for authoritative department service areas
ALTER TABLE app.department_jurisdictions
    ADD COLUMN IF NOT EXISTS verification_status text NOT NULL DEFAULT 'UNVERIFIED_SYNTHETIC'
        CHECK (verification_status IN ('VERIFIED', 'UNVERIFIED_SYNTHETIC', 'PENDING_REVIEW')),
    ADD COLUMN IF NOT EXISTS coverage_source text NOT NULL DEFAULT 'SYNTHETIC_UNIFORM_SEED',
    ADD COLUMN IF NOT EXISTS is_authoritative boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS service_area_boundary extensions.geography(MultiPolygon, 4326) NULL,
    ADD COLUMN IF NOT EXISTS verified_at timestamptz NULL,
    ADD COLUMN IF NOT EXISTS verified_by uuid NULL;
```
Until authoritative records with `verification_status = 'VERIFIED'` and non-NULL geometry are imported, G9 reports coverage as unavailable.

## 5. Frontend Architecture
- **Adapter:** `frontend/src/features/location/service-area-adapter.ts`
- **Map Stack Reuse:** Integrated directly into `LocationMapPicker.tsx` and `MapLayerControl.tsx` using existing `react-leaflet` (`GeoJSON`, `Popup`) and `lucide-react`/Tailwind controls — no second map framework introduced.
