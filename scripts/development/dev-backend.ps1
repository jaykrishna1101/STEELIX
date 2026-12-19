$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Backend virtual environment not found at $VenvPython. Create it and install backend/requirements.lock first."
}

if (-not $env:PSYCOPG_IMPL) {
    foreach ($pgBin in @(
        "C:\Program Files\PostgreSQL\18\bin",
        "C:\Program Files\PostgreSQL\19\bin",
        "C:\Program Files\PostgreSQL\17\bin"
    )) {
        if (Test-Path (Join-Path $pgBin "libpq.dll")) {
            if ($env:PATH -notlike "*$pgBin*") {
                $env:PATH = "$pgBin;" + $env:PATH
            }
            $env:PSYCOPG_IMPL = "python"
            break
        }
    }
}

Push-Location $BackendDir
try {
    & $VenvPython -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
}
finally {
    Pop-Location
}
