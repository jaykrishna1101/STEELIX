# Official HackFusion source data

These files are supplied by the current HackFusion grievance-redressal problem statement for local development, schema alignment and prototyping. The official guide describes the data as synthetic demonstration data, not official government records. The records do not establish real contacts, jurisdictions, service levels or incidents.

Download the files with:

```bash
python scripts/setup/download_source_data.py
```

The downloader records retrieval time, source URL, file size and SHA-256 checksum in `data/manifests/source-data-manifest.json`. It also checks expected record and column counts where the CSV format supports validation.

Expected files:

- `grievance_category_master.csv` — 30 records, 12 columns.
- `mock_grievance_history.csv` — 800 records, 20 columns.
- `department_directory.csv` — 20 records, 10 columns.
- `dataset_usage_guide.pdf` — official participant data usage guide.

Keep these files unchanged. Transformations must be reproducible and written to `data/processed/` with scripts and provenance. Never contact any placeholder email, phone channel or mock webhook from these files. Do not represent the sample records as official public-service data.
