# Backup the Compose Postgres volume with pg_dump (Phase 13 / ADR 0012).
# Run from the project root on the host that runs Docker Compose.
#
# Usage:
#   .\scripts\backup-postgres.ps1
#   .\scripts\backup-postgres.ps1 -OutputDir D:\backups\study-assistant

param(
    [string]$OutputDir = ".\backups",
    [string]$Service = "db"
)

$ErrorActionPreference = "Stop"

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$outFile = Join-Path $OutputDir "study-assistant-$stamp.sql.gz"

Write-Host "Writing $outFile ..."
docker compose -f compose.yaml -f compose.prod.yaml exec -T $Service `
    sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" | gzip -c' `
    | Set-Content -Path $outFile -AsByteStream

Write-Host "Done. Test a restore periodically on a disposable database."
