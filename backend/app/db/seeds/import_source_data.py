"""Idempotent source CSV validator and importer for HackFusion.

Supports `--dry-run` (local CSV/manifest/FK/policy verification without DB writes)
and live transactional ingestion via SUPABASE_MIGRATION_DATABASE_URL.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import psycopg

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_MANIFEST_PATH = REPO_ROOT / "data" / "manifests" / "source-data-manifest.json"

EXPECTED_COLUMNS: dict[str, list[str]] = {
    "department_directory": [
        "department_id",
        "department_name",
        "service_scope",
        "jurisdiction_type",
        "jurisdiction_mapping",
        "contact_email_demo",
        "contact_channel",
        "mock_webhook_id",
        "is_real_contact",
        "notes",
    ],
    "category_master": [
        "category_id",
        "category",
        "subcategory",
        "responsible_department_id",
        "responsible_department",
        "default_assignee",
        "sla_days",
        "sensitive",
        "identity_hiding",
        "default_priority",
        "auto_resolution_allowed",
        "policy_note",
    ],
    "grievance_history": [
        "grievance_id",
        "complaint_text",
        "category_id",
        "category",
        "subcategory",
        "department_id",
        "broad_location_taluka",
        "broad_location_locality",
        "submission_date",
        "resolution_date",
        "status",
        "resolution_text",
        "citizen_feedback",
        "priority",
        "sla_days",
        "sensitive",
        "identity_hiding",
        "resolution_actor",
        "ai_auto_closed",
        "data_origin",
    ],
}

DATASET_FILENAMES: dict[str, str] = {
    "department_directory": "data/source/department_directory.csv",
    "category_master": "data/source/grievance_category_master.csv",
    "grievance_history": "data/source/mock_grievance_history.csv",
}

ALLOWED_PRIORITIES = {"CRITICAL", "HIGH", "MEDIUM", "LOW"}
ALLOWED_HIST_STATUSES = {"Submitted", "In Progress", "Resolved", "Closed"}
ALLOWED_ACTORS = {"AI_SYSTEM_DEMO", "HUMAN_OFFICER", "NOT_RESOLVED"}


@dataclass
class DatasetReport:
    """Validation and checksum summary for a single source CSV file."""

    dataset_name: str
    file_path: str
    file_name: str
    sha256: str
    expected_rows: int
    actual_rows: int
    expected_columns: int
    actual_columns: int
    errors: list[str] = field(default_factory=list)


@dataclass
class ValidationSummary:
    """Full validation report across manifest, schemas, checksums, and FKs."""

    manifest_path: str
    mode: str
    valid: bool
    datasets: dict[str, DatasetReport]
    jurisdictions_discovered: list[str]
    department_jurisdiction_links: int
    foreign_key_errors: list[str] = field(default_factory=list)
    batch_actions: dict[str, str] = field(default_factory=dict)

    def to_json(self) -> str:
        """Serialize report cleanly for CLI and test consumption."""
        return json.dumps(asdict(self), indent=2)


def _parse_bool(raw: str, field_name: str, row_num: int, errors: list[str]) -> bool | None:
    if raw == "True":
        return True
    if raw == "False":
        return False
    errors.append(f"Row {row_num}: invalid boolean '{raw}' in {field_name}")
    return None


def _parse_date(raw: str, field_name: str, row_num: int, errors: list[str]) -> date | None:
    stripped = raw.strip()
    if not stripped:
        return None
    try:
        return date.fromisoformat(stripped)
    except ValueError:
        errors.append(f"Row {row_num}: malformed ISO date '{raw}' in {field_name}")
        return None


def _slugify_taluka(name: str) -> str:
    slug = re.sub(r"[^A-Z0-9]+", "-", name.strip().upper()).strip("-")
    return f"TALUKA-{slug}"


def parse_jurisdiction_mapping(mapping: str) -> list[str]:
    """Extract normalized taluka names from department_directory.jurisdiction_mapping."""
    if ":" in mapping:
        _, right = mapping.split(":", 1)
    else:
        right = mapping
    return [part.strip() for part in right.split(";") if part.strip()]


def load_and_validate_sources(
    repo_root: Path = REPO_ROOT,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
) -> tuple[ValidationSummary, dict[str, list[dict[str, str]]]]:
    """Read, hash, and validate the 3 source CSVs against the manifest without mutating files."""
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_entries = {entry["path"]: entry for entry in manifest.get("files", [])}

    reports: dict[str, DatasetReport] = {}
    parsed_rows: dict[str, list[dict[str, str]]] = {}

    for dataset_name, rel_path in DATASET_FILENAMES.items():
        full_path = repo_root / rel_path
        manifest_entry = manifest_entries.get(rel_path)
        errors: list[str] = []

        if not full_path.exists():
            reports[dataset_name] = DatasetReport(
                dataset_name=dataset_name,
                file_path=rel_path,
                file_name=full_path.name,
                sha256="",
                expected_rows=manifest_entry.get("expected_records", 0) if manifest_entry else 0,
                actual_rows=0,
                expected_columns=len(EXPECTED_COLUMNS[dataset_name]),
                actual_columns=0,
                errors=[f"Missing source CSV file: {rel_path}"],
            )
            parsed_rows[dataset_name] = []
            continue

        raw_bytes = full_path.read_bytes()
        sha256 = hashlib.sha256(raw_bytes).hexdigest()

        if manifest_entry and manifest_entry.get("sha256"):
            if sha256 != manifest_entry["sha256"]:
                errors.append(
                    f"Manifest SHA-256 mismatch: expected {manifest_entry['sha256']}, got {sha256}"
                )

        with full_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            actual_cols = list(reader.fieldnames or [])
            rows = list(reader)

        expected_cols = EXPECTED_COLUMNS[dataset_name]
        if actual_cols != expected_cols:
            errors.append(f"Column mismatch: expected {expected_cols}, got {actual_cols}")

        expected_count = (
            int(manifest_entry["expected_records"])
            if manifest_entry and manifest_entry.get("expected_records") is not None
            else len(rows)
        )
        if len(rows) != expected_count:
            errors.append(f"Row count mismatch: expected {expected_count}, got {len(rows)}")

        parsed_rows[dataset_name] = rows
        reports[dataset_name] = DatasetReport(
            dataset_name=dataset_name,
            file_path=rel_path,
            file_name=full_path.name,
            sha256=sha256,
            expected_rows=expected_count,
            actual_rows=len(rows),
            expected_columns=len(expected_cols),
            actual_columns=len(actual_cols),
            errors=errors,
        )

    fk_errors: list[str] = []
    dept_ids: set[str] = set()
    talukas: set[str] = set()
    dept_juris_link_count = 0

    for idx, row in enumerate(parsed_rows["department_directory"], start=1):
        did = row["department_id"].strip()
        if not did:
            reports["department_directory"].errors.append(f"Row {idx}: empty department_id")
        if did in dept_ids:
            reports["department_directory"].errors.append(
                f"Row {idx}: duplicate department_id {did}"
            )
        dept_ids.add(did)
        _parse_bool(
            row["is_real_contact"], "is_real_contact", idx, reports["department_directory"].errors
        )
        mapped_talukas = parse_jurisdiction_mapping(row["jurisdiction_mapping"])
        talukas.update(mapped_talukas)
        dept_juris_link_count += len(mapped_talukas)

    cat_ids: set[str] = set()
    for idx, row in enumerate(parsed_rows["category_master"], start=1):
        cid = row["category_id"].strip()
        did = row["responsible_department_id"].strip()
        if cid in cat_ids:
            reports["category_master"].errors.append(f"Row {idx}: duplicate category_id {cid}")
        cat_ids.add(cid)
        if did not in dept_ids:
            fk_errors.append(
                f"category_master row {idx} ({cid}): unknown responsible_department_id '{did}'"
            )
        try:
            sla = int(row["sla_days"])
            if sla <= 0:
                reports["category_master"].errors.append(f"Row {idx}: sla_days must be > 0")
        except ValueError:
            reports["category_master"].errors.append(f"Row {idx}: invalid integer sla_days")
        sens = _parse_bool(row["sensitive"], "sensitive", idx, reports["category_master"].errors)
        _parse_bool(
            row["identity_hiding"], "identity_hiding", idx, reports["category_master"].errors
        )
        auto_res = _parse_bool(
            row["auto_resolution_allowed"],
            "auto_resolution_allowed",
            idx,
            reports["category_master"].errors,
        )
        if sens is True and auto_res is True:
            reports["category_master"].errors.append(
                f"Row {idx} ({cid}): sensitive category cannot permit auto_resolution_allowed"
            )
        if row["default_priority"] not in ALLOWED_PRIORITIES:
            reports["category_master"].errors.append(
                f"Row {idx}: invalid default_priority '{row['default_priority']}'"
            )

    hist_ids: set[str] = set()
    for idx, row in enumerate(parsed_rows["grievance_history"], start=1):
        gid = row["grievance_id"].strip()
        cid = row["category_id"].strip()
        did = row["department_id"].strip()
        if gid in hist_ids:
            reports["grievance_history"].errors.append(f"Row {idx}: duplicate grievance_id {gid}")
        hist_ids.add(gid)
        if cid not in cat_ids:
            fk_errors.append(f"grievance_history row {idx} ({gid}): unknown category_id '{cid}'")
        if did not in dept_ids:
            fk_errors.append(f"grievance_history row {idx} ({gid}): unknown department_id '{did}'")
        sub_date = _parse_date(
            row["submission_date"], "submission_date", idx, reports["grievance_history"].errors
        )
        res_date = _parse_date(
            row["resolution_date"], "resolution_date", idx, reports["grievance_history"].errors
        )
        if sub_date and res_date and res_date < sub_date:
            reports["grievance_history"].errors.append(
                f"Row {idx} ({gid}): resolution_date {res_date} precedes submission_date {sub_date}"
            )
        if row["status"] not in ALLOWED_HIST_STATUSES:
            reports["grievance_history"].errors.append(
                f"Row {idx}: invalid status '{row['status']}'"
            )
        if row["priority"] not in ALLOWED_PRIORITIES:
            reports["grievance_history"].errors.append(
                f"Row {idx}: invalid priority '{row['priority']}'"
            )
        if row["resolution_actor"] not in ALLOWED_ACTORS:
            reports["grievance_history"].errors.append(
                f"Row {idx}: invalid resolution_actor '{row['resolution_actor']}'"
            )
        if row["data_origin"] != "SYNTHETIC_DEMO":
            reports["grievance_history"].errors.append(
                f"Row {idx}: unexpected data_origin '{row['data_origin']}'"
            )
        sens = _parse_bool(row["sensitive"], "sensitive", idx, reports["grievance_history"].errors)
        _parse_bool(
            row["identity_hiding"], "identity_hiding", idx, reports["grievance_history"].errors
        )
        auto_closed = _parse_bool(
            row["ai_auto_closed"], "ai_auto_closed", idx, reports["grievance_history"].errors
        )
        if sens is True and auto_closed is True:
            reports["grievance_history"].errors.append(
                f"Row {idx} ({gid}): sensitive record cannot have ai_auto_closed=True"
            )
        taluka = row["broad_location_taluka"].strip()
        if taluka:
            talukas.add(taluka)

    all_errors = any(rep.errors for rep in reports.values()) or bool(fk_errors)
    summary = ValidationSummary(
        manifest_path=str(manifest_path.relative_to(repo_root)),
        mode="dry-run",
        valid=not all_errors,
        datasets=reports,
        jurisdictions_discovered=sorted(talukas),
        department_jurisdiction_links=dept_juris_link_count,
        foreign_key_errors=fk_errors,
        batch_actions={name: "PENDING_DRY_RUN" for name in DATASET_FILENAMES},
    )
    return summary, parsed_rows


def _record_import_batch(
    conn: psycopg.Connection[Any],
    dataset_name: str,
    report: DatasetReport,
    status: str,
    errors: list[str] | None = None,
) -> uuid.UUID:
    row = conn.execute(
        """
        INSERT INTO source_raw.import_batches (
            dataset_name, source_file_name, file_sha256,
            expected_record_count, actual_imported_count, import_status, validation_errors
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
        RETURNING id;
        """,
        (
            dataset_name,
            report.file_name,
            report.sha256,
            report.expected_rows,
            report.actual_rows if status == "COMPLETED" else 0,
            status,
            json.dumps(errors or []),
        ),
    ).fetchone()
    assert row is not None
    return row[0]


def import_into_postgres(
    database_url: str,
    summary: ValidationSummary,
    parsed_rows: dict[str, list[dict[str, str]]],
) -> ValidationSummary:
    """Execute idempotent raw + normalized import using SUPABASE_MIGRATION_DATABASE_URL."""
    if not summary.valid:
        raise ValueError("Refusing database import: CSV validation failed.")

    summary.mode = "apply"
    with psycopg.connect(database_url) as conn:
        with conn.transaction():
            prior_completed: dict[str, str] = {}
            for dataset_name in ("department_directory", "category_master", "grievance_history"):
                existing = conn.execute(
                    """
                    SELECT file_sha256
                    FROM source_raw.import_batches
                    WHERE dataset_name = %s AND import_status = 'COMPLETED'
                    ORDER BY imported_at DESC
                    LIMIT 1;
                    """,
                    (dataset_name,),
                ).fetchone()
                if existing:
                    prior_completed[dataset_name] = existing[0]

            # Protect normalized records if an upstream source CSV checksum changes
            for dataset_name, report in summary.datasets.items():
                prev_sha = prior_completed.get(dataset_name)
                if prev_sha and prev_sha != report.sha256:
                    _record_import_batch(
                        conn,
                        dataset_name,
                        report,
                        "CHECKSUM_CONFLICT",
                        [
                            f"Checksum changed from {prev_sha} to {report.sha256}; "
                            "manual review required."
                        ],
                    )
                    summary.batch_actions[dataset_name] = "CHECKSUM_CONFLICT"
                    raise RuntimeError(
                        f"Checksum conflict detected for {dataset_name}: "
                        f"previous={prev_sha}, current={report.sha256}"
                    )

            # 1. Departments + Jurisdictions
            dept_report = summary.datasets["department_directory"]
            if prior_completed.get("department_directory") == dept_report.sha256:
                _record_import_batch(conn, "department_directory", dept_report, "SKIPPED_UNCHANGED")
                summary.batch_actions["department_directory"] = "SKIPPED_UNCHANGED"
            else:
                batch_id = _record_import_batch(
                    conn, "department_directory", dept_report, "STARTED"
                )
                for idx, row in enumerate(parsed_rows["department_directory"], start=1):
                    conn.execute(
                        """
                        INSERT INTO source_raw.raw_department_directory (
                            batch_id, source_row_number, department_id, department_name,
                            service_scope, jurisdiction_type, jurisdiction_mapping,
                            contact_email_demo, contact_channel, mock_webhook_id,
                            is_real_contact, notes
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s);
                        """,
                        (
                            batch_id,
                            idx,
                            row["department_id"],
                            row["department_name"],
                            row["service_scope"],
                            row["jurisdiction_type"],
                            row["jurisdiction_mapping"],
                            row["contact_email_demo"],
                            row["contact_channel"],
                            row["mock_webhook_id"],
                            row["is_real_contact"],
                            row["notes"],
                        ),
                    )
                    dept_uuid_row = conn.execute(
                        """
                        INSERT INTO app.departments (
                            source_department_id, department_name, service_scope,
                            jurisdiction_type, contact_email_demo, contact_channel_demo,
                            mock_webhook_id, is_real_contact, notes,
                            source_batch_id, source_sha256
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (source_department_id) DO NOTHING
                        RETURNING id;
                        """,
                        (
                            row["department_id"],
                            row["department_name"],
                            row["service_scope"],
                            row["jurisdiction_type"],
                            row["contact_email_demo"],
                            row["contact_channel"],
                            row["mock_webhook_id"],
                            row["is_real_contact"] == "True",
                            row["notes"],
                            batch_id,
                            dept_report.sha256,
                        ),
                    ).fetchone()
                    if dept_uuid_row is None:
                        dept_uuid_row = conn.execute(
                            "SELECT id FROM app.departments WHERE source_department_id = %s;",
                            (row["department_id"],),
                        ).fetchone()
                    assert dept_uuid_row is not None
                    dept_uuid = dept_uuid_row[0]

                    for taluka in parse_jurisdiction_mapping(row["jurisdiction_mapping"]):
                        jcode = _slugify_taluka(taluka)
                        conn.execute(
                            """
                            INSERT INTO app.jurisdictions (
                                jurisdiction_code, name, jurisdiction_level
                            )
                            VALUES (%s, %s, 'TALUKA')
                            ON CONFLICT (jurisdiction_code) DO NOTHING;
                            """,
                            (jcode, taluka),
                        )
                        jrow = conn.execute(
                            "SELECT id FROM app.jurisdictions WHERE jurisdiction_code = %s;",
                            (jcode,),
                        ).fetchone()
                        assert jrow is not None
                        conn.execute(
                            """
                            INSERT INTO app.department_jurisdictions (
                                department_id, jurisdiction_id, source_batch_id
                            )
                            VALUES (%s, %s, %s)
                            ON CONFLICT (department_id, jurisdiction_id) DO NOTHING;
                            """,
                            (dept_uuid, jrow[0], batch_id),
                        )
                conn.execute(
                    """
                    UPDATE source_raw.import_batches
                    SET actual_imported_count = %s, import_status = 'COMPLETED'
                    WHERE id = %s;
                    """,
                    (len(parsed_rows["department_directory"]), batch_id),
                )
                summary.batch_actions["department_directory"] = "COMPLETED"

            # 2. Category Master
            cat_report = summary.datasets["category_master"]
            if prior_completed.get("category_master") == cat_report.sha256:
                _record_import_batch(conn, "category_master", cat_report, "SKIPPED_UNCHANGED")
                summary.batch_actions["category_master"] = "SKIPPED_UNCHANGED"
            else:
                batch_id = _record_import_batch(conn, "category_master", cat_report, "STARTED")
                for idx, row in enumerate(parsed_rows["category_master"], start=1):
                    conn.execute(
                        """
                        INSERT INTO source_raw.raw_category_master (
                            batch_id, source_row_number, category_id, category, subcategory,
                            responsible_department_id, responsible_department, default_assignee,
                            sla_days, sensitive, identity_hiding, default_priority,
                            auto_resolution_allowed, policy_note
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s);
                        """,
                        (
                            batch_id,
                            idx,
                            row["category_id"],
                            row["category"],
                            row["subcategory"],
                            row["responsible_department_id"],
                            row["responsible_department"],
                            row["default_assignee"],
                            row["sla_days"],
                            row["sensitive"],
                            row["identity_hiding"],
                            row["default_priority"],
                            row["auto_resolution_allowed"],
                            row["policy_note"],
                        ),
                    )
                    dept_uuid_row = conn.execute(
                        "SELECT id FROM app.departments WHERE source_department_id = %s;",
                        (row["responsible_department_id"],),
                    ).fetchone()
                    assert dept_uuid_row is not None
                    conn.execute(
                        """
                        INSERT INTO app.category_master (
                            category_id, category_name, subcategory, responsible_department_id,
                            source_department_id, default_assignee_label, sla_days, sensitive,
                            identity_hiding, default_priority, auto_resolution_allowed,
                            policy_note, source_batch_id, source_sha256
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (category_id) DO NOTHING;
                        """,
                        (
                            row["category_id"],
                            row["category"],
                            row["subcategory"],
                            dept_uuid_row[0],
                            row["responsible_department_id"],
                            row["default_assignee"],
                            int(row["sla_days"]),
                            row["sensitive"] == "True",
                            row["identity_hiding"] == "True",
                            row["default_priority"],
                            row["auto_resolution_allowed"] == "True",
                            row["policy_note"],
                            batch_id,
                            cat_report.sha256,
                        ),
                    )
                conn.execute(
                    """
                    UPDATE source_raw.import_batches
                    SET actual_imported_count = %s, import_status = 'COMPLETED'
                    WHERE id = %s;
                    """,
                    (len(parsed_rows["category_master"]), batch_id),
                )
                summary.batch_actions["category_master"] = "COMPLETED"

            # 3. Historical Grievances
            hist_report = summary.datasets["grievance_history"]
            if prior_completed.get("grievance_history") == hist_report.sha256:
                _record_import_batch(conn, "grievance_history", hist_report, "SKIPPED_UNCHANGED")
                summary.batch_actions["grievance_history"] = "SKIPPED_UNCHANGED"
            else:
                batch_id = _record_import_batch(conn, "grievance_history", hist_report, "STARTED")
                dept_map = dict(
                    conn.execute("SELECT source_department_id, id FROM app.departments;").fetchall()
                )
                juris_map = dict(
                    conn.execute("SELECT jurisdiction_code, id FROM app.jurisdictions;").fetchall()
                )
                for idx, row in enumerate(parsed_rows["grievance_history"], start=1):
                    conn.execute(
                        """
                        INSERT INTO source_raw.raw_grievance_history (
                            batch_id, source_row_number, grievance_id, complaint_text, category_id,
                            category, subcategory, department_id, broad_location_taluka,
                            broad_location_locality, submission_date, resolution_date, status,
                            resolution_text, citizen_feedback, priority, sla_days, sensitive,
                            identity_hiding, resolution_actor, ai_auto_closed, data_origin
                        ) VALUES (
                            %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                            %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                        );
                        """,
                        (
                            batch_id,
                            idx,
                            row["grievance_id"],
                            row["complaint_text"],
                            row["category_id"],
                            row["category"],
                            row["subcategory"],
                            row["department_id"],
                            row["broad_location_taluka"],
                            row["broad_location_locality"],
                            row["submission_date"],
                            row["resolution_date"],
                            row["status"],
                            row["resolution_text"],
                            row["citizen_feedback"],
                            row["priority"],
                            row["sla_days"],
                            row["sensitive"],
                            row["identity_hiding"],
                            row["resolution_actor"],
                            row["ai_auto_closed"],
                            row["data_origin"],
                        ),
                    )
                    jcode = _slugify_taluka(row["broad_location_taluka"])
                    conn.execute(
                        """
                        INSERT INTO app.historical_grievances (
                            grievance_id, category_id, department_id, source_department_id,
                            jurisdiction_id, complaint_text, broad_location_taluka,
                            broad_location_locality, submission_date, resolution_date, status,
                            resolution_text, citizen_feedback, priority, sla_days, sensitive,
                            identity_hiding, resolution_actor, ai_auto_closed, data_origin,
                            source_batch_id, source_row_number
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (grievance_id) DO NOTHING;
                        """,
                        (
                            row["grievance_id"],
                            row["category_id"],
                            dept_map[row["department_id"]],
                            row["department_id"],
                            juris_map.get(jcode),
                            row["complaint_text"],
                            row["broad_location_taluka"],
                            row["broad_location_locality"],
                            date.fromisoformat(row["submission_date"]),
                            date.fromisoformat(row["resolution_date"])
                            if row["resolution_date"].strip()
                            else None,
                            row["status"],
                            row["resolution_text"] or None,
                            row["citizen_feedback"] or None,
                            row["priority"],
                            int(row["sla_days"]),
                            row["sensitive"] == "True",
                            row["identity_hiding"] == "True",
                            row["resolution_actor"],
                            row["ai_auto_closed"] == "True",
                            row["data_origin"],
                            batch_id,
                            idx,
                        ),
                    )
                conn.execute(
                    """
                    UPDATE source_raw.import_batches
                    SET actual_imported_count = %s, import_status = 'COMPLETED'
                    WHERE id = %s;
                    """,
                    (len(parsed_rows["grievance_history"]), batch_id),
                )
                summary.batch_actions["grievance_history"] = "COMPLETED"
    return summary


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint supporting --dry-run (safe default) or --apply."""
    parser = argparse.ArgumentParser(description="Validate and import HackFusion source CSVs.")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate source CSVs and print report without writing to PostgreSQL (default).",
    )
    mode_group.add_argument(
        "--apply",
        action="store_true",
        help="Execute idempotent import into SUPABASE_MIGRATION_DATABASE_URL.",
    )
    args = parser.parse_args(argv)

    summary, parsed_rows = load_and_validate_sources()
    if not summary.valid:
        print(summary.to_json())
        return 1

    if args.apply:
        db_url = os.environ.get("SUPABASE_MIGRATION_DATABASE_URL")
        if not db_url:
            raise RuntimeError(
                "SUPABASE_MIGRATION_DATABASE_URL must be set to apply imports to hosted Supabase."
            )
        summary = import_into_postgres(db_url, summary, parsed_rows)

    print(summary.to_json())
    return 0


if __name__ == "__main__":
    sys.exit(main())
