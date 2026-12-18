# I6 — Public Grievance Data API Setup

## Configuration (`backend/app/core/config.py`)
| Setting | Default | Purpose |
| :--- | :--- | :--- |
| `P6_PUBLIC_RECORD_DISCLOSURE_ENABLED` | `false` | Keeps record-level public endpoints fail-closed (`503`) until P6 disclosure policy is active. |
| `PUBLIC_RATE_LIMITER_BACKEND` | `unavailable` | Fails closed (`503`) until a shared multi-worker rate limiter (e.g., Redis/PostgreSQL) is configured. `memory` is accepted only when `APP_ENV=test`. |
| `PUBLIC_RATE_LIMIT_REQUESTS_PER_MINUTE` | `30` | Per-client, per-endpoint request cap. |
| `PUBLIC_GRIEVANCE_MAX_PAGE_SIZE` | `25` | Maximum records per page. |
| `PUBLIC_GRIEVANCE_MAX_PAGE` | `40` | Maximum page depth. |
| `TRUST_PROXY_HEADERS` | `false` | When `false`, ignores untrusted `X-Forwarded-For` headers. |

## Verification
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/test_i6_public_grievances.py -q
```
