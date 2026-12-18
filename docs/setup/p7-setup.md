# P7 — Public Transparency Setup

## Configuration (`backend/app/core/config.py`)
| Setting | Default | Purpose |
| :--- | :--- | :--- |
| `P4_ANONYMISATION_ENABLED` | `false` | Must remain `false` (fail-closed `503`) until P4 anonymisation is provisioned and approved. |
| `ALLOW_PUBLIC_SYNTHETIC_DEMO` | `false` | Keeps `SYNTHETIC_DEMO` disabled on public endpoints (`403`). |
| `PUBLIC_MIN_CELL_THRESHOLD` | `5` | `k=5` primary + secondary cell suppression threshold. |
| `PUBLIC_MAX_DATE_RANGE_DAYS` | `366` | Maximum reporting window span. |
| `PUBLIC_MAX_FILTER_DIMENSIONS` | `2` | Maximum simultaneous filter dimensions. |

## Verification
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/test_p7_public_transparency.py -q
```
