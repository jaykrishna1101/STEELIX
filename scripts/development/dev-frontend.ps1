$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$FrontendDir = Join-Path $RepoRoot "frontend"

Push-Location $FrontendDir
try {
    pnpm dev --host 127.0.0.1 --port 5173
}
finally {
    Pop-Location
}
