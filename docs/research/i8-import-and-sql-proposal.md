# LokSuno I8 — Geospatial Data Source Audit, Validation & DB Owner Import Proposal

**Author:** Developer A (Feature I8 / LS-211 — `feat/I8-verified-map-data`)  
**Target Owner:** Designated Supabase Database Migration Owner  
**Live DB Status:** `app.jurisdictions.boundary` remains **intentionally untouched (`NULL`)** pending explicit DB-owner review and approval.

---

## 1. Candidate Data Source Evaluation

| Candidate Source | Priority Tier | Direct Access / Retrieval Status | Format & CRS | Nanded Coverage | Licence & Attribution | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **MRSAC Geoportal** (`mrsac.maharashtra.gov.in`, `mrsac.gov.in`) | Primary (Govt Maharashtra) | `ConnectTimeout` (`[WinError 10060]` / HTTPS timeout from test environment) | Portal interactive viewer / restricted shapefiles | Unknown offline | Govt of Maharashtra | Blocked (host unreachable / no open direct file endpoint) |
| **BharatMaps** (`bharatmaps.gov.in`) | Primary (Govt India) | `CERTIFICATE_VERIFY_FAILED` (self-signed/internal certificate chain) | NIC web service | Not openly downloadable | NIC / Survey of India | Excluded (certificate trust failure; no bypass attempted) |
| **IITB PoCRA MahaCensus** (`cse.iitb.ac.in/~pocra/MahaCensus_shapefile_data1.2/`) | Secondary Academic | Redirects to `/dummy` HTML landing page | Archived (path removed) | Unavailable | Academic compilation | Unavailable at upstream path |
| **Local Government Directory** (`lgdirectory.gov.in`) | Primary Code Reference | HTTP `200` tabular directory (district `485`, sub-districts `4095`–`4110`) | Tabular / LGD codes only | 16/16 codes (`4095`–`4110`) | Govt of India Open Data | Used to cross-check official LGD sub-district codes |
| **geoBoundaries India ADM3** (`geoboundaries.org/api/current/gbOpen/IND/ADM3/`) | Secondary Open Reference | HTTP `200`; `106 MB` full / `38 MB` simplified GeoJSON timed out over slow link | GeoJSON (`EPSG:4326`) | National file (Nanded subset untested due to link timeout) | ODbL 1.0 (`Pathways Data Pvt. Ltd., lgdirectory.gov.in`) | Valid metadata reference; superseded by direct district extract below |
| **DataMeet Indian Village Boundaries** (`github.com/datameet/indian_village_boundaries/mh`) | Secondary Community | HTTP `200` (`mh.csv` + `mh1.geojson`/`mh2.geojson`) | CSV + Village GeoJSON (`EPSG:4326`) | Village-level (`district_code_2011=511`); requires dissolving villages | CC-BY-SA / Community | Not ideal — dissolving village polygons can miss statutory urban towns |
| **OpenStreetMap Overpass API (`admin_level=6`, Nanded District `1991143`)** | Secondary Open Reference | HTTP `200` (`797,249` bytes raw JSON) via `maps.mail.ru/osm/tools/overpass/api/interpreter` | Overpass JSON -> `MultiPolygon` GeoJSON (`EPSG:4326`) | **16/16 Nanded talukas complete**, tagged with `ref:LGD:subdistrict` `4095`–`4110` and `name:mr` | **ODbL 1.0** (OpenStreetMap Contributors) | **Selected as prepared Secondary Reference Dataset** (transparently labelled ODbL 1.0; upgradeable to official MRSAC/SoI files anytime) |

---

## 2. Preserved Raw Files, Checksums & Prepared Dataset

- **Raw unmodified source:** `data/geospatial/raw/osm_overpass_nanded_16_talukas_raw.json`  
  - **SHA-256:** `249ae191f4649f9280f3dc583dc80d988313b569af07cc6d7beb4b382b187f1a` (`797,249` bytes)
- **Normalized EPSG:4326 MultiPolygon bundle:** `data/geospatial/nanded_talukas_verified.geojson`  
  - **SHA-256:** `0023106db4086068866ae2ed7f660541a3978b9e8ea10d1c0f4df580880cd0ed`
  - **Classification:** `SECONDARY_REFERENCE_OSM_ODBL_1_0` (`official_government_claim = false`)
- **Integrity manifest & matching report:**  
  - `data/geospatial/geospatial-manifest.json`  
  - `data/geospatial/taluka_matching_report.json`

---

## 3. Jurisdiction Matching & Read-Only PostGIS Validation Summary

All 16 seeded `TALUKA` jurisdictions in `app.jurisdictions` matched cleanly (13 exact name matches + 3 documented spelling/alias matches, zero duplicates, zero unmatched features, zero invalid geometries, zero non-trivial pairwise boundary overlaps `> 1e-8 deg²`). Read-only PostGIS verification (`BEGIN READ ONLY` + `ROLLBACK` on hosted Supabase PostgreSQL) confirmed `ST_IsValid = true`, `ST_GeometryType = 'ST_MultiPolygon'`, and `ST_SRID = 4326` for all 16 features:

| `jurisdiction_code` | LokSuno DB Name | Source Name (`OSM`) | Match Type | LGD Code | OSM Relation | PostGIS Spheroidal Area (`km²`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `TALUKA-ARDHAPUR` | `Ardhapur` | `Ardhapur` | `EXACT` | `4099` | `10340196` | `296.37` |
| `TALUKA-BHOKAR` | `Bhokar` | `Bhokar` | `EXACT` | `4102` | `10340198` | `655.39` |
| `TALUKA-BILOLI` | `Biloli` | `Biloli` | `EXACT` | `4105` | `10340188` | `593.59` |
| `TALUKA-DEGLOOR` | `Degloor` | `Deglur` | `APPROVED_ALIAS` | `4110` | `10340190` | `690.54` |
| `TALUKA-DHARMABAD` | `Dharmabad` | `Dharmabad` | `EXACT` | `4104` | `10340189` | `362.00` |
| `TALUKA-HADGAON` | `Hadgaon` | `Hadgaon` | `EXACT` | `4098` | `10340199` | `1045.61` |
| `TALUKA-HIMAYATNAGAR` | `Himayatnagar` | `Himayatnagar` | `EXACT` | `4097` | `10340200` | `479.00` |
| `TALUKA-KANDHAR` | `Kandhar` | `Kandhar` | `EXACT` | `4108` | `10340192` | `807.58` |
| `TALUKA-KINWAT` | `Kinwat` | `Kinwat` | `EXACT` | `4096` | `10340201` | `1531.74` |
| `TALUKA-LOHA` | `Loha` | `Loha` | `EXACT` | `4107` | `10340193` | `890.37` |
| `TALUKA-MAHUR` | `Mahur` | `Mahoor` | `APPROVED_ALIAS` | `4095` | `10340202` | `517.49` |
| `TALUKA-MUDKHED` | `Mudkhed` | `Mudkhed` | `EXACT` | `4101` | `10340197` | `343.77` |
| `TALUKA-MUKHED` | `Mukhed` | `Mukhed` | `EXACT` | `4109` | `10340191` | `955.12` |
| `TALUKA-NAIGAON` | `Naigaon` | `Naigaon (Khairgaon)` | `APPROVED_ALIAS` | `4106` | `10340187` | `573.09` |
| `TALUKA-NANDED` | `Nanded` | `Nanded` | `EXACT` | `4100` | `10340194` | `379.62` |
| `TALUKA-UMRI` | `Umri` | `Umri` | `EXACT` | `4103` | `10340195` | `392.61` |

Total summed spheroidal area across the 16 talukas: **10,513.89 km²** (zero internal gaps or slivers against Nanded district relation `1991143`).

---

## 4. Proposed Database Index Migration (Owner Approval Required)

Inspection of `pg_indexes` on `app.jurisdictions` confirmed only `jurisdictions_pkey` and `jurisdictions_jurisdiction_code_key` currently exist. Once boundary geometries are approved for import, adding a GiST spatial index accelerates point-in-polygon (`ST_Contains` / `ST_Covers`) queries cleanly:

```sql
-- Proposed Migration: spatial GiST index on app.jurisdictions(boundary)
-- Target file when approved: supabase/migrations/<timestamp>_jurisdictions_boundary_gist_index.sql
CREATE INDEX IF NOT EXISTS idx_jurisdictions_boundary_gist
    ON app.jurisdictions
    USING GIST (boundary)
    WHERE boundary IS NOT NULL;
```

---

## 5. Owner-Approved Execution & Post-Import Verification Commands

### Step A — Safe Dry-Run (No DB Writes)
```powershell
cd D:\DEKSTOP_\PROJECT\Hackfusion_4\Project\hackfusion-grievance-platform\backend
.venv\Scripts\python.exe -m app.db.geospatial.taluka_boundary_importer --dry-run --verify-postgis-readonly
```

### Step B — Explicit Owner-Approved Boundary Population (`SUPABASE_MIGRATION_DATABASE_URL`)
```powershell
cd D:\DEKSTOP_\PROJECT\Hackfusion_4\Project\hackfusion-grievance-platform\backend
.venv\Scripts\python.exe -m app.db.geospatial.taluka_boundary_importer --apply --i-have-db-owner-approval
```
Re-running Step B a second time performs binary comparisons (`ST_AsBinary(j.boundary::geometry) IS DISTINCT FROM ...`) and skips unchanged rows (`SKIPPED_UNCHANGED`).

### Step C — Post-Import Verification SQL
```sql
SELECT
    jurisdiction_code,
    name,
    extensions.ST_IsValid(boundary::extensions.geometry) AS is_valid,
    extensions.ST_GeometryType(boundary::extensions.geometry) AS geom_type,
    extensions.ST_SRID(boundary::extensions.geometry) AS srid,
    ROUND((extensions.ST_Area(boundary) / 1000000.0)::numeric, 2) AS area_sq_km
FROM app.jurisdictions
WHERE jurisdiction_level = 'TALUKA'
ORDER BY jurisdiction_code;

-- Verify sample Nanded city point lookup (should match TALUKA-NANDED)
SELECT jurisdiction_code, name
FROM app.jurisdictions
WHERE jurisdiction_level = 'TALUKA'
  AND extensions.ST_Covers(
      boundary,
      extensions.ST_SetSRID(extensions.ST_MakePoint(77.3210, 19.1383), 4326)::extensions.geography
  );
```
