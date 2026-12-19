"""Executable tests for source CSV manifest, checksums, FKs, policy integrity & importer."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from app.db.seeds.import_source_data import (
    import_into_postgres,
    load_and_validate_sources,
    parse_jurisdiction_mapping,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION_DB_URL = os.environ.get("SUPABASE_MIGRATION_DATABASE_URL")


def test_source_csv_dry_run_validation_passes() -> None:
    """Validate actual source CSV counts, headers, SHA-256s, FKs, and policy invariants."""
    summary, parsed_rows = load_and_validate_sources(repo_root=REPO_ROOT)

    assert summary.valid is True
    assert summary.foreign_key_errors == []

    dept = summary.datasets["department_directory"]
    cat = summary.datasets["category_master"]
    hist = summary.datasets["grievance_history"]

    assert dept.actual_rows == 20
    assert dept.actual_columns == 10
    assert dept.sha256 == "b4d2be047f36ad622db6fdedd98284b4c3b20996321df671a4a9e21b162938b1"

    assert cat.actual_rows == 30
    assert cat.actual_columns == 12
    assert cat.sha256 == "ac74d7cf079cba9f1d4d668151be216285b42eac82a6e021c1fd0c6404e74c94"

    assert hist.actual_rows == 800
    assert hist.actual_columns == 20
    assert hist.sha256 == "75c0dc27811ea86db86975f81e061a1940b7dbb8a1eeadf1c02e0b1754d3418e"

    assert len(summary.jurisdictions_discovered) == 16
    assert summary.department_jurisdiction_links == 320
    assert len(parsed_rows["grievance_history"]) == 800


def test_parse_jurisdiction_mapping_extracts_all_talukas() -> None:
    """Verify semicolon taluka list extraction from department_directory."""
    sample = "All 16 sample talukas: Nanded; Ardhapur; Mudkhed"
    assert parse_jurisdiction_mapping(sample) == ["Nanded", "Ardhapur", "Mudkhed"]


def test_importer_rejects_malformed_dates_and_missing_foreign_keys(tmp_path: Path) -> None:
    """Ensure validator flags broken FK references and malformed dates without mutating files."""
    src_copy = tmp_path / "data" / "source"
    manifest_dir = tmp_path / "data" / "manifests"
    src_copy.mkdir(parents=True)
    manifest_dir.mkdir(parents=True)

    shutil.copytree(REPO_ROOT / "data" / "source", src_copy, dirs_exist_ok=True)
    shutil.copy2(
        REPO_ROOT / "data" / "manifests" / "source-data-manifest.json",
        manifest_dir / "source-data-manifest.json",
    )

    hist_path = src_copy / "mock_grievance_history.csv"
    text = hist_path.read_text(encoding="utf-8-sig")
    # Inject bad category_id & bad date into first data row in tmp_path only
    lines = text.splitlines()
    lines[1] = lines[1].replace("C021", "C999").replace("2025-07-17", "2025-99-99")
    hist_path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")

    summary, _ = load_and_validate_sources(
        repo_root=tmp_path,
        manifest_path=manifest_dir / "source-data-manifest.json",
    )

    assert summary.valid is False
    assert any("C999" in err for err in summary.foreign_key_errors)
    assert any("malformed ISO date" in err for err in summary.datasets["grievance_history"].errors)


@pytest.mark.skipif(
    not MIGRATION_DB_URL,
    reason="SUPABASE_MIGRATION_DATABASE_URL not set; hosted DB import awaits owner approval.",
)
def test_live_idempotent_import_on_hosted_supabase() -> None:
    """Verify live import idempotency against hosted Supabase when explicitly configured."""
    assert MIGRATION_DB_URL is not None
    summary, parsed_rows = load_and_validate_sources(repo_root=REPO_ROOT)
    first = import_into_postgres(MIGRATION_DB_URL, summary, parsed_rows)
    assert first.valid is True
    second = import_into_postgres(MIGRATION_DB_URL, summary, parsed_rows)
    assert all(action == "SKIPPED_UNCHANGED" for action in second.batch_actions.values())
