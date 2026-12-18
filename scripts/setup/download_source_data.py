#!/usr/bin/env python3
"""Download and verify the official synthetic HackFusion source data.

Uses only the Python standard library. Original files are saved unchanged.
Existing source files are not overwritten unless --overwrite is supplied.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SOURCE_DIR = ROOT / "data" / "source"
MANIFEST_PATH = ROOT / "data" / "manifests" / "source-data-manifest.json"
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024
TIMEOUT_SECONDS = 45
USER_AGENT = "HackFusion-Grievance-Platform-Data-Setup/1.0"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_to_temp(url: str, destination: Path) -> None:
    if not url.startswith("https://www.hackfusion.in/"):
        raise ValueError(f"Refusing URL outside the official HTTPS host: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    total = 0
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        with destination.open("wb") as output:
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise ValueError(f"Download exceeded {MAX_DOWNLOAD_BYTES} bytes: {url}")
                output.write(chunk)
    if total == 0:
        raise ValueError(f"Downloaded an empty file: {url}")


def validate_csv(path: Path, expected_records: int, expected_columns: int) -> None:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, None)
        if not header:
            raise ValueError(f"CSV has no header: {path.name}")
        if len(header) != expected_columns:
            raise ValueError(
                f"{path.name}: expected {expected_columns} columns, found {len(header)}"
            )
        row_count = 0
        for line_number, row in enumerate(reader, start=2):
            if len(row) != expected_columns:
                raise ValueError(
                    f"{path.name}: row {line_number} has {len(row)} columns; expected {expected_columns}"
                )
            row_count += 1
        if row_count != expected_records:
            raise ValueError(
                f"{path.name}: expected {expected_records} data rows, found {row_count}"
            )


def download_entry(entry: dict[str, Any], overwrite: bool) -> tuple[str, str, int]:
    relative_path = Path(entry["path"])
    destination = ROOT / relative_path
    destination.parent.mkdir(parents=True, exist_ok=True)

    if destination.exists() and not overwrite:
        raise FileExistsError(
            f"{destination.relative_to(ROOT)} already exists; use --overwrite only after backing it up"
        )

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent, delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)

        download_to_temp(entry["source_url"], temporary_path)
        suffix = destination.suffix.lower()
        if suffix == ".csv":
            validate_csv(
                temporary_path,
                int(entry["expected_records"]),
                int(entry["expected_columns"]),
            )
        elif suffix == ".pdf":
            with temporary_path.open("rb") as stream:
                if stream.read(5) != b"%PDF-":
                    raise ValueError("Downloaded guide does not have a valid PDF file signature")

        checksum = sha256_file(temporary_path)
        size = temporary_path.stat().st_size
        temporary_path.replace(destination)
        retrieved_at = datetime.now(timezone.utc).isoformat()
        return checksum, retrieved_at, size
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Download and validate the official synthetic HackFusion source datasets."
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace existing files after downloading and validating a new copy.",
    )
    args = parser.parse_args()

    if not MANIFEST_PATH.exists():
        print(f"Manifest not found: {MANIFEST_PATH}", file=sys.stderr)
        return 2

    manifest: dict[str, Any] = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []

    for entry in manifest.get("files", []):
        name = Path(entry["path"]).name
        print(f"Downloading {name} ...")
        try:
            checksum, retrieved_at, size = download_entry(entry, overwrite=args.overwrite)
            entry["sha256"] = checksum
            entry["retrieved_at_utc"] = retrieved_at
            entry["size_bytes"] = size
            print(f"  Saved {entry['path']} ({size} bytes)")
            print(f"  SHA-256: {checksum}")
        except (OSError, urllib.error.URLError, ValueError, KeyError, TypeError) as exc:
            failures.append(f"{name}: {exc}")
            print(f"  ERROR: {exc}", file=sys.stderr)

    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if failures:
        print("\nOne or more files could not be downloaded or validated:", file=sys.stderr)
        for failure in failures:
            print(f"- {failure}", file=sys.stderr)
        return 1

    print(f"\nAll source assets downloaded and validated. Updated {MANIFEST_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
