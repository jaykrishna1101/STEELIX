# I5 — Authorised Report Export Service Setup

## Configuration (`backend/app/core/config.py`)
| Setting | Default | Purpose |
| :--- | :--- | :--- |
| `P6_EXPORT_POLICY_ENABLED` | `false` | Fails closed (`503`) until P6 export policy is provisioned. |
| `REPORT_EXPORT_MAX_ROWS` | `5000` | Maximum exported rows per request. |
| `REPORT_EXPORT_MAX_BYTES` | `5242880` | 5 MiB maximum artifact size. |
| `REPORT_EXPORT_TTL_SECONDS` | `300` | Short-lived download window (5 minutes). |
| `REPORT_EXPORT_MAX_DATE_RANGE_DAYS` | `366` | Maximum date window per export. |

## Verification
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/test_i5_report_exports.py -q
```
