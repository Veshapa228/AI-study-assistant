# Backup the Compose Postgres database with pg_dump (Phase 13 / ADR 0012).
# Run from the project root on the host that runs Docker Compose.
#
# Usage:
#   .\scripts\backup-postgres.ps1
#   .\scripts\backup-postgres.ps1 -OutputDir D:\backups\study-assistant
#
# Restore into a disposable database (example):
#   docker compose -f compose.yaml -f compose.prod.yaml cp `
#     .\backups\study-assistant-YYYYMMDD-HHMMSS.sql.gz db:/tmp/restore.sql.gz
#   docker compose -f compose.yaml -f compose.prod.yaml exec -T db `
#     sh -c 'gunzip -c /tmp/restore.sql.gz | psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
# Prefer restoring into a temporary database name first, then swap after verification.
# Also snapshot or copy the Docker volume named "uploads".

param(
    [string]$OutputDir = ".\backups",
    [string]$Service = "db"
)

$ErrorActionPreference = "Stop"

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$outFile = Join-Path (Resolve-Path $OutputDir) "study-assistant-$stamp.sql.gz"
$remotePath = "/tmp/study-assistant-backup-$stamp.sql.gz"

# Keep $POSTGRES_* expansion inside the container shell (not PowerShell).
$dumpCmd = 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" | gzip -c > ''' + $remotePath + ''''

Write-Host "Writing $outFile ..."
docker compose -f compose.yaml -f compose.prod.yaml exec -T $Service sh -c $dumpCmd
if ($LASTEXITCODE -ne 0) {
    throw "pg_dump inside the database container failed."
}

docker compose -f compose.yaml -f compose.prod.yaml cp "${Service}:${remotePath}" $outFile
if ($LASTEXITCODE -ne 0) {
    throw "docker compose cp failed for $remotePath"
}

docker compose -f compose.yaml -f compose.prod.yaml exec -T $Service rm -f $remotePath | Out-Null

if (-not (Test-Path $outFile) -or (Get-Item $outFile).Length -lt 1) {
    throw "Backup file was not created or is empty: $outFile"
}

Write-Host "Done ($((Get-Item $outFile).Length) bytes). Test a restore on a disposable database."
