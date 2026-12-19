"""Tests for I8 Nanded 16-taluka boundary validation, normalization, and safety gates."""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import LineString, Point, Polygon

from app.db.geospatial.taluka_boundary_importer import (
    NANDED_TALUKA_CATALOG,
    apply_boundaries_to_postgres,
    match_taluka_record,
    promote_to_multipolygon,
    validate_geospatial_dataset,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
GEO_DIR = REPO_ROOT / "data" / "geospatial"
GEOJSON_PATH = GEO_DIR / "nanded_talukas_verified.geojson"
MANIFEST_PATH = GEO_DIR / "geospatial-manifest.json"


def _make_square_feature(
    name: str,
    lon: float,
    lat: float,
    *,
    jcode: str | None = None,
    size: float = 0.04,
) -> dict[str, Any]:
    return {
        "type": "Feature",
        "properties": {
            "source_name": name,
            "name": name,
            **({"jurisdiction_code": jcode} if jcode else {}),
        },
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                [
                    [lon, lat],
                    [lon + size, lat],
                    [lon + size, lat + size],
                    [lon, lat + size],
                    [lon, lat],
                ]
            ],
        },
    }


def test_verified_nanded_geojson_passes_full_validation_and_aliases() -> None:
    """Actual I8 GeoJSON matches all 16 Nanded talukas cleanly as valid EPSG:4326 MultiPolygons."""
    report, features = validate_geospatial_dataset(GEOJSON_PATH, MANIFEST_PATH)

    assert report.valid is True
    assert report.errors == []
    assert report.matched_count == 16
    assert report.expected_count == 16
    assert report.missing_jurisdictions == []
    assert report.duplicate_jurisdictions == []
    assert report.unmatched_source_names == []
    assert report.overlap_pairs == []
    assert report.crs == "EPSG:4326"
    assert len(features) == 16

    by_code = {feat.jurisdiction_code: feat for feat in features}
    assert by_code["TALUKA-DEGLOOR"].match_type == "APPROVED_ALIAS"
    assert by_code["TALUKA-DEGLOOR"].source_name == "Deglur"
    assert by_code["TALUKA-MAHUR"].match_type == "APPROVED_ALIAS"
    assert by_code["TALUKA-MAHUR"].source_name == "Mahoor"
    assert by_code["TALUKA-NAIGAON"].match_type == "APPROVED_ALIAS"
    assert by_code["TALUKA-NAIGAON"].source_name == "Naigaon (Khairgaon)"
    assert all(feat.geometry_type == "MultiPolygon" and feat.is_valid for feat in features)


def test_promote_to_multipolygon_and_reject_non_areal_shapes() -> None:
    """Polygon is strictly promoted to MultiPolygon; Point/LineString/empty fail loudly."""
    poly = Polygon([(77.2, 19.1), (77.3, 19.1), (77.3, 19.2), (77.2, 19.2), (77.2, 19.1)])
    mp, orig_type = promote_to_multipolygon(poly)
    assert orig_type == "Polygon"
    assert mp.geom_type == "MultiPolygon"
    assert len(mp.geoms) == 1

    with pytest.raises(ValueError, match="Polygon or MultiPolygon"):
        promote_to_multipolygon(Point(77.3, 19.1))
    with pytest.raises(ValueError, match="Polygon or MultiPolygon"):
        promote_to_multipolygon(LineString([(77.2, 19.1), (77.3, 19.2)]))
    with pytest.raises(ValueError, match="empty"):
        promote_to_multipolygon(Polygon())


def test_synthetic_16_taluka_polygon_promotion_works(tmp_path: Path) -> None:
    """Isolated synthetic 16-taluka Polygon FeatureCollection validates and promotes cleanly."""
    features = []
    for idx, entry in enumerate(NANDED_TALUKA_CATALOG):
        lon = 76.9 + (idx % 4) * 0.12
        lat = 18.4 + (idx // 4) * 0.12
        features.append(_make_square_feature(entry.canonical_name, lon, lat, size=0.05))

    dataset_path = tmp_path / "synthetic.geojson"
    dataset_path.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "crs": {"type": "name", "properties": {"name": "EPSG:4326"}},
                "features": features,
            }
        ),
        encoding="utf-8",
    )

    report, validated = validate_geospatial_dataset(dataset_path, manifest_path=None)
    assert report.valid is True
    assert len(validated) == 16
    assert all(f.original_geometry_type == "Polygon" for f in validated)
    assert all(f.geometry_type == "MultiPolygon" for f in validated)


def test_rejects_self_intersecting_out_of_district_and_tampered_manifest(tmp_path: Path) -> None:
    """Invalid bowtie ring, wrong CRS/district coords, missing/overlap & SHA mismatch all fail."""
    # 1. Self-intersecting bowtie + wrong CRS coords
    bad_fc = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "EPSG:3857"}},
        "features": [
            {
                "type": "Feature",
                "properties": {"source_name": "Nanded"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [77.2, 19.1],
                            [77.3, 19.2],
                            [77.3, 19.1],
                            [77.2, 19.2],
                            [77.2, 19.1],
                        ]
                    ],
                },
            },
            _make_square_feature("Loha", 8590000.0, 2170000.0, size=100.0),
            _make_square_feature("Pusad", 77.45, 19.88, size=0.04),
        ],
    }
    bad_path = tmp_path / "bad.geojson"
    bad_path.write_text(json.dumps(bad_fc), encoding="utf-8")

    bad_report, _ = validate_geospatial_dataset(bad_path, manifest_path=None)
    assert bad_report.valid is False
    assert any("EPSG:3857" in err for err in bad_report.errors)
    assert any("invalid geometry" in err.lower() for err in bad_report.errors)
    assert any("outside" in err.lower() for err in bad_report.errors)
    assert any("Pusad" in err for err in bad_report.errors)
    assert len(bad_report.missing_jurisdictions) > 0

    # 2. Manifest SHA-256 mismatch detection on copy
    shutil.copy2(GEOJSON_PATH, tmp_path / "nanded.geojson")
    tampered = json.loads((tmp_path / "nanded.geojson").read_text(encoding="utf-8"))
    tampered["metadata"]["note"] = "tampered"
    (tmp_path / "nanded.geojson").write_text(json.dumps(tampered), encoding="utf-8")
    manifest_copy = copy.deepcopy(json.loads(MANIFEST_PATH.read_text(encoding="utf-8")))
    (tmp_path / "manifest.json").write_text(json.dumps(manifest_copy), encoding="utf-8")

    tamper_report, _ = validate_geospatial_dataset(
        tmp_path / "nanded.geojson", tmp_path / "manifest.json"
    )
    assert tamper_report.valid is False
    assert any("SHA-256 mismatch" in err for err in tamper_report.errors)


def test_match_taluka_record_rejects_adjacent_district_names() -> None:
    """Neighboring talukas from Hingoli/Yavatmal/Latur/Parbhani never leak into Nanded mapping."""
    assert match_taluka_record("Pusad") == (None, "UNMATCHED")
    assert match_taluka_record("Umarkhed") == (None, "UNMATCHED")
    assert match_taluka_record("Basmath") == (None, "UNMATCHED")
    assert match_taluka_record("Udgir") == (None, "UNMATCHED")


def test_apply_boundaries_refuses_without_explicit_approval() -> None:
    """Safeguard raises PermissionError unless confirm_apply=True."""
    report, features = validate_geospatial_dataset(GEOJSON_PATH, MANIFEST_PATH)
    assert report.valid is True
    with pytest.raises(PermissionError, match="owner approval"):
        apply_boundaries_to_postgres(
            "postgresql://unused:unused@127.0.0.1:5432/unused",
            report,
            features,
            confirm_apply=False,
        )
