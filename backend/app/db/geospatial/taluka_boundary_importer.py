"""Reproducible geospatial boundary normalizer, validator, and PostGIS importer (I8).

Adapts geospatial import and validation patterns from Sahana Eden
(`eden/modules/core/gis/base.py`, `eden/modules/s3db/gis.py`,
`eden/modules/core/formats/shp.py`) and FixMyStreet administrative area checking
(`fixmystreet/perllib/FixMyStreet/App/Controller/Council.pm`).

Live PostgreSQL writes are gated behind BOTH clean validation AND an explicit
`confirm_apply=True` / `--apply --i-have-db-owner-approval` flag so no hosted
database rows are mutated without database-owner approval.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from shapely.geometry import LineString, MultiPolygon, mapping, shape
from shapely.ops import linemerge, polygonize, unary_union
from shapely.validation import explain_validity

REPO_ROOT = Path(__file__).resolve().parents[4]
GEOSPATIAL_DIR = REPO_ROOT / "data" / "geospatial"
RAW_OSM_PATH = GEOSPATIAL_DIR / "raw" / "osm_overpass_nanded_16_talukas_raw.json"
NORMALIZED_GEOJSON_PATH = GEOSPATIAL_DIR / "nanded_talukas_verified.geojson"
MANIFEST_PATH = GEOSPATIAL_DIR / "geospatial-manifest.json"
MATCHING_REPORT_PATH = GEOSPATIAL_DIR / "taluka_matching_report.json"

# Nanded district geographic sanity envelope (Maharashtra, India, EPSG:4326)
NANDED_LON_MIN = 76.7
NANDED_LON_MAX = 78.6
NANDED_LAT_MIN = 18.1
NANDED_LAT_MAX = 20.1
MAX_ALLOWED_OVERLAP_DEG2 = 1e-8


@dataclass(frozen=True)
class TalukaCatalogEntry:
    """Authoritative LokSuno jurisdiction metadata linked to LGD and OSM tags."""

    jurisdiction_code: str
    canonical_name: str
    lgd_subdistrict_code: str
    osm_relation_id: int
    name_mr: str
    accepted_aliases: tuple[str, ...]


# Exact 16 Nanded talukas seeded in app.jurisdictions from department_directory.csv.
NANDED_TALUKA_CATALOG: tuple[TalukaCatalogEntry, ...] = (
    TalukaCatalogEntry("TALUKA-ARDHAPUR", "Ardhapur", "4099", 10340196, "अर्धापूर", ("ardhapur",)),
    TalukaCatalogEntry("TALUKA-BHOKAR", "Bhokar", "4102", 10340198, "भोकर", ("bhokar",)),
    TalukaCatalogEntry("TALUKA-BILOLI", "Biloli", "4105", 10340188, "बिलोली", ("biloli",)),
    TalukaCatalogEntry(
        "TALUKA-DEGLOOR", "Degloor", "4110", 10340190, "देगलूर", ("degloor", "deglur")
    ),
    TalukaCatalogEntry(
        "TALUKA-DHARMABAD", "Dharmabad", "4104", 10340189, "धर्माबाद", ("dharmabad",)
    ),
    TalukaCatalogEntry("TALUKA-HADGAON", "Hadgaon", "4098", 10340199, "हदगाव", ("hadgaon",)),
    TalukaCatalogEntry(
        "TALUKA-HIMAYATNAGAR",
        "Himayatnagar",
        "4097",
        10340200,
        "हिमायतनगर",
        ("himayatnagar",),
    ),
    TalukaCatalogEntry("TALUKA-KANDHAR", "Kandhar", "4108", 10340192, "कंधार", ("kandhar",)),
    TalukaCatalogEntry("TALUKA-KINWAT", "Kinwat", "4096", 10340201, "किनवट", ("kinwat",)),
    TalukaCatalogEntry("TALUKA-LOHA", "Loha", "4107", 10340193, "लोहा", ("loha",)),
    TalukaCatalogEntry("TALUKA-MAHUR", "Mahur", "4095", 10340202, "माहूर", ("mahur", "mahoor")),
    TalukaCatalogEntry("TALUKA-MUDKHED", "Mudkhed", "4101", 10340197, "मुदखेड", ("mudkhed",)),
    TalukaCatalogEntry("TALUKA-MUKHED", "Mukhed", "4109", 10340191, "मुखेड", ("mukhed",)),
    TalukaCatalogEntry(
        "TALUKA-NAIGAON",
        "Naigaon",
        "4106",
        10340187,
        "नायगाव (खैरगाव)",
        ("naigaon", "naigaon (khairgaon)", "naigaon khairgaon"),
    ),
    TalukaCatalogEntry("TALUKA-NANDED", "Nanded", "4100", 10340194, "नांदेड", ("nanded",)),
    TalukaCatalogEntry("TALUKA-UMRI", "Umri", "4103", 10340195, "उमरी", ("umri",)),
)

_BY_CODE: dict[str, TalukaCatalogEntry] = {
    entry.jurisdiction_code: entry for entry in NANDED_TALUKA_CATALOG
}
_BY_LGD: dict[str, TalukaCatalogEntry] = {
    entry.lgd_subdistrict_code: entry for entry in NANDED_TALUKA_CATALOG
}
_ALIAS_LOOKUP: dict[str, TalukaCatalogEntry] = {
    alias: entry for entry in NANDED_TALUKA_CATALOG for alias in entry.accepted_aliases
}


@dataclass
class ValidatedTalukaFeature:
    """Normalized, topology-checked EPSG:4326 MultiPolygon for one Nanded taluka."""

    jurisdiction_code: str
    canonical_name: str
    source_name: str
    match_type: str
    lgd_subdistrict_code: str | None
    osm_relation_id: int | None
    geometry_type: str
    original_geometry_type: str
    polygon_parts: int
    vertex_count: int
    is_valid: bool
    validity_reason: str
    bounds: list[float]
    area_deg2: float
    geojson_geometry: dict[str, Any]


@dataclass
class BoundaryValidationReport:
    """Full offline & manifest audit report for taluka boundary GeoJSON inputs."""

    dataset_path: str
    dataset_sha256: str
    expected_sha256: str | None
    source_classification: str
    license: str
    crs: str
    valid: bool
    matched_count: int
    expected_count: int
    missing_jurisdictions: list[str] = field(default_factory=list)
    duplicate_jurisdictions: list[str] = field(default_factory=list)
    unmatched_source_names: list[str] = field(default_factory=list)
    overlap_pairs: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    features: list[dict[str, Any]] = field(default_factory=list)

    def to_json(self) -> str:
        """Serialize report cleanly for CLI verification and artifact inspection."""
        return json.dumps(asdict(self), indent=2, ensure_ascii=False)


def _normalize_name_key(raw: str) -> str:
    collapsed = re.sub(r"\s+", " ", raw.strip().lower())
    return collapsed


def match_taluka_record(
    raw_name: str,
    *,
    jurisdiction_code: str | None = None,
    lgd_code: str | None = None,
) -> tuple[TalukaCatalogEntry | None, str]:
    """Resolve an input feature to one of the 16 approved LokSuno Nanded talukas."""
    if jurisdiction_code and jurisdiction_code in _BY_CODE:
        entry = _BY_CODE[jurisdiction_code]
        normalized = _normalize_name_key(raw_name)
        match_kind = (
            "EXACT" if normalized == _normalize_name_key(entry.canonical_name) else "APPROVED_ALIAS"
        )
        return entry, match_kind

    key = _normalize_name_key(raw_name)
    if key in _ALIAS_LOOKUP:
        entry = _ALIAS_LOOKUP[key]
        match_kind = (
            "EXACT" if key == _normalize_name_key(entry.canonical_name) else "APPROVED_ALIAS"
        )
        return entry, match_kind

    if lgd_code and str(lgd_code).strip() in _BY_LGD:
        return _BY_LGD[str(lgd_code).strip()], "LGD_CODE_MATCH"

    return None, "UNMATCHED"


def promote_to_multipolygon(geom: Any) -> tuple[MultiPolygon, str]:
    """Strictly promote valid Polygon geometries to MultiPolygon without modifying vertices.

    Mirrors `app.jurisdictions.boundary` schema (`extensions.geography(MultiPolygon, 4326)`).
    Invalid or non-areal geometries raise `ValueError` rather than being silently repaired.
    """
    if geom.is_empty:
        raise ValueError("Geometry is empty.")
    original_type = str(geom.geom_type)
    if original_type == "Polygon":
        return MultiPolygon([geom]), original_type
    if original_type == "MultiPolygon":
        return geom, original_type
    raise ValueError(f"Expected Polygon or MultiPolygon, got {original_type}.")


def _count_vertices(mp: MultiPolygon) -> int:
    total = 0
    for poly in mp.geoms:
        total += len(poly.exterior.coords)
        for interior in poly.interiors:
            total += len(interior.coords)
    return total


def _within_wgs84_and_nanded_bounds(mp: MultiPolygon) -> tuple[bool, str | None]:
    minx, miny, maxx, maxy = mp.bounds
    if not (-180.0 <= minx <= 180.0 and -180.0 <= maxx <= 180.0):
        return False, f"Longitude outside WGS84 [-180, 180]: [{minx}, {maxx}]"
    if not (-90.0 <= miny <= 90.0 and -90.0 <= maxy <= 90.0):
        return False, f"Latitude outside WGS84 [-90, 90]: [{miny}, {maxy}]"
    if not (
        NANDED_LON_MIN <= minx <= maxx <= NANDED_LON_MAX
        and NANDED_LAT_MIN <= miny <= maxy <= NANDED_LAT_MAX
    ):
        return (
            False,
            f"Bounding box [{minx:.4f}, {miny:.4f}, {maxx:.4f}, {maxy:.4f}] lies outside "
            "Nanded Maharashtra EPSG:4326 envelope",
        )
    return True, None


def _assemble_osm_relation(rel: dict[str, Any]) -> MultiPolygon:
    """Assemble closed OSM boundary relation way members via exact ring polygonization."""
    outer_lines: list[LineString] = []
    inner_lines: list[LineString] = []

    for member in rel.get("members", []):
        if member.get("type") != "way":
            continue
        raw_pts = member.get("geometry") or []
        if len(raw_pts) < 2:
            continue
        coords = [(round(float(pt["lon"]), 7), round(float(pt["lat"]), 7)) for pt in raw_pts]
        line = LineString(coords)
        if member.get("role") == "inner":
            inner_lines.append(line)
        else:
            outer_lines.append(line)

    outer_polys = list(polygonize(linemerge(outer_lines)))
    if not outer_polys:
        raise ValueError(f"OSM relation {rel.get('id')} produced zero closed outer rings.")

    merged_outer = unary_union(outer_polys)
    if inner_lines:
        inner_polys = list(polygonize(linemerge(inner_lines)))
        combined = merged_outer.difference(unary_union(inner_polys))
    else:
        combined = merged_outer

    mp, _ = promote_to_multipolygon(combined)
    if not mp.is_valid:
        raise ValueError(
            f"OSM relation {rel.get('id')} produced invalid geometry: {explain_validity(mp)}"
        )
    return mp


def build_verified_geospatial_bundle(
    raw_osm_path: Path = RAW_OSM_PATH,
    output_geojson_path: Path = NORMALIZED_GEOJSON_PATH,
    manifest_path: Path = MANIFEST_PATH,
    matching_report_path: Path = MATCHING_REPORT_PATH,
) -> tuple[BoundaryValidationReport, list[ValidatedTalukaFeature]]:
    """Transform the unmodified Overpass extract into the normalized GeoJSON & manifests."""
    raw_bytes = raw_osm_path.read_bytes()
    raw_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    raw_payload = json.loads(raw_bytes.decode("utf-8"))

    geojson_features: list[dict[str, Any]] = []
    matching_rows: list[dict[str, Any]] = []

    for element in raw_payload.get("elements", []):
        if element.get("type") != "relation":
            continue
        tags = element.get("tags") or {}
        if tags.get("admin_level") != "6":
            continue

        source_name = str(tags.get("name", "")).strip()
        lgd_code = str(tags.get("ref:LGD:subdistrict", "")).strip() or None
        entry, match_type = match_taluka_record(source_name, lgd_code=lgd_code)
        if entry is None:
            raise ValueError(f"Unexpected non-Nanded subdistrict in raw extract: {source_name!r}")

        mp = _assemble_osm_relation(element)
        geom_dict = mapping(mp)

        geojson_features.append(
            {
                "type": "Feature",
                "properties": {
                    "jurisdiction_code": entry.jurisdiction_code,
                    "name": entry.canonical_name,
                    "jurisdiction_level": "TALUKA",
                    "source_name": source_name,
                    "name_mr": tags.get("name:mr") or entry.name_mr,
                    "match_type": match_type,
                    "lgd_subdistrict_code": entry.lgd_subdistrict_code,
                    "osm_relation_id": element["id"],
                    "wikidata": tags.get("wikidata"),
                    "source_classification": "SECONDARY_OSM_ODBL",
                },
                "geometry": geom_dict,
            }
        )
        matching_rows.append(
            {
                "jurisdiction_code": entry.jurisdiction_code,
                "canonical_db_name": entry.canonical_name,
                "source_name": source_name,
                "name_mr": tags.get("name:mr") or entry.name_mr,
                "match_type": match_type,
                "lgd_subdistrict_code": entry.lgd_subdistrict_code,
                "osm_relation_id": element["id"],
            }
        )

    geojson_features.sort(key=lambda f: f["properties"]["jurisdiction_code"])
    matching_rows.sort(key=lambda r: r["jurisdiction_code"])

    feature_collection = {
        "type": "FeatureCollection",
        "name": "nanded_16_talukas_verified_secondary_osm",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
        "metadata": {
            "source_classification": "SECONDARY_REFERENCE_OSM_ODBL_1_0",
            "disclaimer": (
                "Community-maintained OpenStreetMap admin_level=6 sub-district boundaries "
                "tagged with LGD codes 4095-4110 (ODbL 1.0). Not an official Maharashtra "
                "revenue or Survey of India boundary release."
            ),
            "raw_source_file": "data/geospatial/raw/osm_overpass_nanded_16_talukas_raw.json",
            "raw_source_sha256": raw_sha256,
            "generated_at": datetime.now(UTC).isoformat(),
        },
        "features": geojson_features,
    }

    output_geojson_path.parent.mkdir(parents=True, exist_ok=True)
    rendered_geojson = json.dumps(feature_collection, indent=2, ensure_ascii=False) + "\n"
    output_geojson_path.write_text(rendered_geojson, encoding="utf-8")
    normalized_sha256 = hashlib.sha256(output_geojson_path.read_bytes()).hexdigest()

    manifest_doc = {
        "feature": "I8-LS-211",
        "dataset_id": "nanded-talukas-secondary-osm-odbl",
        "source_classification": "SECONDARY_REFERENCE_OSM_ODBL_1_0",
        "official_government_claim": False,
        "attribution": "OpenStreetMap Contributors (relations 10340187-10340202, LGD 4095-4110)",
        "license": "ODbL 1.0 (https://opendatacommons.org/licenses/odbl/1-0/)",
        "crs": "EPSG:4326",
        "target_postgis_type": "extensions.geography(MultiPolygon, 4326)",
        "raw_files": [
            {
                "path": "data/geospatial/raw/osm_overpass_nanded_16_talukas_raw.json",
                "sha256": raw_sha256,
                "source_endpoint": "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
                "osm_district_relation_id": 1991143,
                "lgd_district_code": "485",
            }
        ],
        "processed_geojson": {
            "path": "data/geospatial/nanded_talukas_verified.geojson",
            "sha256": normalized_sha256,
            "expected_features": 16,
        },
    }
    manifest_path.write_text(
        json.dumps(manifest_doc, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    matching_doc = {
        "expected_talukas": len(NANDED_TALUKA_CATALOG),
        "matched_talukas": len(matching_rows),
        "exact_matches": sum(1 for r in matching_rows if r["match_type"] == "EXACT"),
        "alias_matches": sum(1 for r in matching_rows if r["match_type"] == "APPROVED_ALIAS"),
        "rows": matching_rows,
    }
    matching_report_path.write_text(
        json.dumps(matching_doc, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    return validate_geospatial_dataset(
        geojson_path=output_geojson_path,
        manifest_path=manifest_path,
    )


def validate_geospatial_dataset(
    geojson_path: Path = NORMALIZED_GEOJSON_PATH,
    manifest_path: Path | None = MANIFEST_PATH,
) -> tuple[BoundaryValidationReport, list[ValidatedTalukaFeature]]:
    """Validate GeoJSON geometries, CRS bounds, 16-taluka coverage, overlaps & SHA-256."""
    errors: list[str] = []
    expected_sha256: str | None = None
    source_classification = "SECONDARY_REFERENCE_OSM_ODBL_1_0"
    license_name = "ODbL 1.0"

    if not geojson_path.exists():
        raise FileNotFoundError(f"GeoJSON dataset not found: {geojson_path}")

    raw_bytes = geojson_path.read_bytes()
    actual_sha256 = hashlib.sha256(raw_bytes).hexdigest()

    if manifest_path is not None and manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        source_classification = manifest.get("source_classification", source_classification)
        license_name = manifest.get("license", license_name)
        expected_sha256 = (manifest.get("processed_geojson") or {}).get("sha256")
        if expected_sha256 and actual_sha256 != expected_sha256:
            errors.append(
                f"Manifest SHA-256 mismatch: expected {expected_sha256}, got {actual_sha256}"
            )

    payload = json.loads(raw_bytes.decode("utf-8"))
    if payload.get("type") != "FeatureCollection":
        errors.append(f"Expected GeoJSON FeatureCollection, got {payload.get('type')!r}")
        raw_features: list[dict[str, Any]] = []
    else:
        raw_features = payload.get("features") or []

    crs_urn = ((payload.get("crs") or {}).get("properties") or {}).get("name", "CRS84")
    if "4326" not in str(crs_urn) and "CRS84" not in str(crs_urn):
        errors.append(f"Unsupported non-WGS84 CRS declared: {crs_urn!r}")

    validated_features: list[ValidatedTalukaFeature] = []
    geometries_by_code: dict[str, MultiPolygon] = {}
    seen_codes: list[str] = []
    duplicate_codes: list[str] = []
    unmatched_names: list[str] = []

    for idx, feat in enumerate(raw_features, start=1):
        props = feat.get("properties") or {}
        raw_name = str(props.get("source_name") or props.get("name") or "").strip()
        jcode_prop = props.get("jurisdiction_code")
        lgd_prop = props.get("lgd_subdistrict_code")

        entry, match_type = match_taluka_record(
            raw_name,
            jurisdiction_code=str(jcode_prop) if jcode_prop else None,
            lgd_code=str(lgd_prop) if lgd_prop else None,
        )
        if entry is None:
            unmatched_names.append(raw_name or f"<feature #{idx}>")
            errors.append(f"Feature #{idx} ({raw_name!r}) does not match any of the 16 talukas.")
            continue

        if entry.jurisdiction_code in geometries_by_code:
            duplicate_codes.append(entry.jurisdiction_code)
            errors.append(f"Duplicate geometry for jurisdiction {entry.jurisdiction_code}.")
            continue
        seen_codes.append(entry.jurisdiction_code)

        raw_geom = feat.get("geometry")
        if not isinstance(raw_geom, dict):
            errors.append(f"{entry.jurisdiction_code}: missing GeoJSON geometry object.")
            continue

        shapely_geom = shape(raw_geom)
        if not shapely_geom.is_valid:
            reason = explain_validity(shapely_geom)
            errors.append(f"{entry.jurisdiction_code}: invalid geometry ({reason}).")
            continue

        try:
            mp, original_type = promote_to_multipolygon(shapely_geom)
        except ValueError as exc:
            errors.append(f"{entry.jurisdiction_code}: {exc}")
            continue

        if not mp.is_valid:
            reason = explain_validity(mp)
            errors.append(f"{entry.jurisdiction_code}: invalid MultiPolygon ({reason}).")
            continue

        bounds_ok, bounds_err = _within_wgs84_and_nanded_bounds(mp)
        if not bounds_ok and bounds_err:
            errors.append(f"{entry.jurisdiction_code}: {bounds_err}")
            continue

        geometries_by_code[entry.jurisdiction_code] = mp
        validated_features.append(
            ValidatedTalukaFeature(
                jurisdiction_code=entry.jurisdiction_code,
                canonical_name=entry.canonical_name,
                source_name=raw_name or entry.canonical_name,
                match_type=match_type,
                lgd_subdistrict_code=str(lgd_prop or entry.lgd_subdistrict_code),
                osm_relation_id=props.get("osm_relation_id"),
                geometry_type=mp.geom_type,
                original_geometry_type=original_type,
                polygon_parts=len(mp.geoms),
                vertex_count=_count_vertices(mp),
                is_valid=True,
                validity_reason="Valid Geometry",
                bounds=[round(coord, 6) for coord in mp.bounds],
                area_deg2=round(float(mp.area), 6),
                geojson_geometry=mapping(mp),
            )
        )

    expected_codes = {entry.jurisdiction_code for entry in NANDED_TALUKA_CATALOG}
    missing_codes = sorted(expected_codes - set(seen_codes))
    if missing_codes:
        errors.append(f"Missing boundary geometries for: {', '.join(missing_codes)}")

    overlap_pairs: list[dict[str, Any]] = []
    sorted_codes = sorted(geometries_by_code)
    for i, code_a in enumerate(sorted_codes):
        for code_b in sorted_codes[i + 1 :]:
            overlap = geometries_by_code[code_a].intersection(geometries_by_code[code_b])
            if overlap.area > MAX_ALLOWED_OVERLAP_DEG2:
                overlap_pairs.append(
                    {"a": code_a, "b": code_b, "overlap_area_deg2": round(overlap.area, 8)}
                )
                errors.append(
                    f"Overlapping boundary slivers detected between {code_a} and {code_b} "
                    f"(area={overlap.area:.8f} deg^2)."
                )

    report = BoundaryValidationReport(
        dataset_path=str(geojson_path),
        dataset_sha256=actual_sha256,
        expected_sha256=expected_sha256,
        source_classification=source_classification,
        license=license_name,
        crs="EPSG:4326",
        valid=len(errors) == 0 and len(validated_features) == len(NANDED_TALUKA_CATALOG),
        matched_count=len(validated_features),
        expected_count=len(NANDED_TALUKA_CATALOG),
        missing_jurisdictions=missing_codes,
        duplicate_jurisdictions=sorted(set(duplicate_codes)),
        unmatched_source_names=unmatched_names,
        overlap_pairs=overlap_pairs,
        errors=errors,
        features=[
            {k: v for k, v in asdict(feat).items() if k != "geojson_geometry"}
            for feat in validated_features
        ],
    )
    return report, validated_features


@dataclass
class BoundaryImportResult:
    """Result returned by idempotent PostGIS boundary importer."""

    valid: bool
    updated_count: int
    skipped_unchanged_count: int
    actions: dict[str, str]
    errors: list[str] = field(default_factory=list)


def apply_boundaries_to_postgres(
    database_url: str,
    report: BoundaryValidationReport,
    features: list[ValidatedTalukaFeature],
    *,
    confirm_apply: bool = False,
) -> BoundaryImportResult:
    """Idempotently populate `app.jurisdictions.boundary` after explicit owner approval.

    Safety guarantees:
    - Refuses execution unless `report.valid` AND `confirm_apply=True`.
    - Validates PostGIS `ST_IsValid`, `ST_GeometryType`, and `ST_SRID` inside the
      transaction prior to updating each row.
    - Leaves rows untouched (`SKIPPED_UNCHANGED`) when normalized EWKB bytes match.
    """
    if not report.valid:
        return BoundaryImportResult(
            valid=False,
            updated_count=0,
            skipped_unchanged_count=0,
            actions={},
            errors=["Validation failed; refusing database boundary update."] + report.errors,
        )
    if not confirm_apply:
        raise PermissionError(
            "Database boundary writes require explicit database-owner approval "
            "(confirm_apply=True / --apply --i-have-db-owner-approval)."
        )

    actions: dict[str, str] = {}
    updated = 0
    skipped = 0

    with psycopg.connect(database_url) as conn:
        with conn.transaction():
            existing_rows = conn.execute(
                """
                SELECT jurisdiction_code, id
                FROM app.jurisdictions
                WHERE jurisdiction_level = 'TALUKA';
                """
            ).fetchall()
            existing_codes = {row[0] for row in existing_rows}
            expected_codes = {f.jurisdiction_code for f in features}
            missing_db = sorted(expected_codes - existing_codes)
            if missing_db:
                raise RuntimeError(
                    f"Target DB missing seeded TALUKA jurisdictions: {', '.join(missing_db)}"
                )

            for feat in features:
                geom_json = json.dumps(feat.geojson_geometry, separators=(",", ":"))
                check = conn.execute(
                    """
                    WITH candidate AS (
                        SELECT extensions.ST_Multi(
                            extensions.ST_SetSRID(
                                extensions.ST_GeomFromGeoJSON(%s),
                                4326
                            )
                        ) AS geom
                    )
                    SELECT
                        extensions.ST_IsValid(geom),
                        extensions.ST_GeometryType(geom),
                        extensions.ST_SRID(geom)
                    FROM candidate;
                    """,
                    (geom_json,),
                ).fetchone()
                if not check or not check[0] or check[1] != "ST_MultiPolygon" or check[2] != 4326:
                    raise ValueError(
                        f"PostGIS check failed for {feat.jurisdiction_code}: {check!r}"
                    )

                res = conn.execute(
                    """
                    WITH candidate AS (
                        SELECT extensions.ST_Multi(
                            extensions.ST_SetSRID(
                                extensions.ST_GeomFromGeoJSON(%s),
                                4326
                            )
                        )::extensions.geography(MultiPolygon, 4326) AS target_geog
                    )
                    UPDATE app.jurisdictions j
                    SET boundary = candidate.target_geog
                    FROM candidate
                    WHERE j.jurisdiction_code = %s
                      AND j.jurisdiction_level = 'TALUKA'
                      AND (
                          j.boundary IS NULL
                          OR extensions.ST_AsBinary(j.boundary::extensions.geometry)
                             IS DISTINCT FROM extensions.ST_AsBinary(
                                 candidate.target_geog::extensions.geometry
                             )
                      )
                    RETURNING j.jurisdiction_code;
                    """,
                    (geom_json, feat.jurisdiction_code),
                ).fetchone()

                if res is not None:
                    updated += 1
                    actions[feat.jurisdiction_code] = "UPDATED"
                else:
                    skipped += 1
                    actions[feat.jurisdiction_code] = "SKIPPED_UNCHANGED"

    return BoundaryImportResult(
        valid=True,
        updated_count=updated,
        skipped_unchanged_count=skipped,
        actions=actions,
    )


def verify_postgis_read_only(
    database_url: str, features: list[ValidatedTalukaFeature]
) -> list[dict[str, Any]]:
    """Run non-mutating PostGIS validation (`BEGIN READ ONLY`) against the target DB."""
    results: list[dict[str, Any]] = []
    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("BEGIN READ ONLY")
            try:
                for feat in features:
                    geom_json = json.dumps(feat.geojson_geometry, separators=(",", ":"))
                    row = cur.execute(
                        """
                        WITH candidate AS (
                            SELECT extensions.ST_Multi(
                                extensions.ST_SetSRID(
                                    extensions.ST_GeomFromGeoJSON(%s),
                                    4326
                                )
                            ) AS geom
                        )
                        SELECT
                            extensions.ST_IsValid(geom),
                            extensions.ST_GeometryType(geom),
                            extensions.ST_SRID(geom),
                            ROUND(
                                (extensions.ST_Area(geom::extensions.geography) / 1000000.0)
                                ::numeric,
                                2,
                            )
                        FROM candidate;
                        """,
                        (geom_json,),
                    ).fetchone()
                    assert row is not None
                    results.append(
                        {
                            "jurisdiction_code": feat.jurisdiction_code,
                            "postgis_valid": bool(row[0]),
                            "postgis_type": row[1],
                            "postgis_srid": int(row[2]),
                            "area_sq_km": float(row[3]),
                        }
                    )
            finally:
                cur.execute("ROLLBACK")
    return results


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="LokSuno I8 verified taluka boundary validator and PostGIS importer"
    )
    parser.add_argument(
        "--rebuild-from-raw",
        action="store_true",
        help="Rebuild normalized GeoJSON, manifest & matching report from raw OSM Overpass JSON.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate GeoJSON, manifest SHA-256, and taluka coverage without database writes.",
    )
    parser.add_argument(
        "--verify-postgis-readonly",
        action="store_true",
        help="Also run read-only PostGIS ST_IsValid/ST_Area verification against DB URL.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply validated boundaries (requires --i-have-db-owner-approval).",
    )
    parser.add_argument(
        "--i-have-db-owner-approval",
        action="store_true",
        help="Explicit safeguard confirming DB-owner approval before modifying live boundaries.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint supporting safe dry-run validation and gated PostGIS import."""
    args = _build_parser().parse_args(argv)

    if args.rebuild_from_raw:
        report, features = build_verified_geospatial_bundle()
    else:
        report, features = validate_geospatial_dataset()

    print(report.to_json())
    if not report.valid:
        return 1

    if args.verify_postgis_readonly:
        db_url = os.environ.get("SUPABASE_MIGRATION_DATABASE_URL") or os.environ.get("DATABASE_URL")
        if not db_url:
            print(
                "ERROR: No DATABASE_URL/SUPABASE_MIGRATION_DATABASE_URL configured.",
                file=sys.stderr,
            )
            return 2
        pg_checks = verify_postgis_read_only(db_url, features)
        print("READ-ONLY POSTGIS CHECKS:")
        print(json.dumps(pg_checks, indent=2))
        if not all(
            c["postgis_valid"]
            and c["postgis_type"] == "ST_MultiPolygon"
            and c["postgis_srid"] == 4326
            for c in pg_checks
        ):
            return 1

    if args.apply:
        if not args.i_have_db_owner_approval:
            print(
                "REFUSED: --apply requires explicit --i-have-db-owner-approval flag.",
                file=sys.stderr,
            )
            return 2
        db_url = os.environ.get("SUPABASE_MIGRATION_DATABASE_URL")
        if not db_url:
            print("ERROR: SUPABASE_MIGRATION_DATABASE_URL required for --apply.", file=sys.stderr)
            return 2
        result = apply_boundaries_to_postgres(db_url, report, features, confirm_apply=True)
        print("APPLY RESULT:")
        print(json.dumps(asdict(result), indent=2))
        return 0 if result.valid else 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
