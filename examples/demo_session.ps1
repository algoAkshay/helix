# Deterministic Helix demo session (Windows PowerShell)
# Uses a throwaway HELIX_HOME and dependency-free hashing embeddings ($0, offline).

$ErrorActionPreference = "Stop"

$demoHome = Join-Path ([System.IO.Path]::GetTempPath()) ("helix_demo_" + [System.Guid]::NewGuid().ToString("N").Substring(0, 8))
$dnaFile = Join-Path $demoHome "demo-brain.dna"

$env:HELIX_HOME = $demoHome
$env:HELIX_EMBEDDINGS_PROVIDER = "hashing"
$env:HELIX_PASSPHRASE = "demo-passphrase-change-me"

try {
    Write-Host "=== 1. helix init (HELIX_HOME=$demoHome) ==="
    helix init

    Write-Host "`n=== 2. helix add (initial facts) ==="
    helix add "We use Postgres for billing." --scope project:billing
    helix add "All REST API errors use RFC-7807 JSON problem details." --scope project:billing

    Write-Host "`n=== 3. helix search ==="
    helix search "billing database" --scope project:billing

    Write-Host "`n=== 4. helix add (explicit replacement -> SUPERSEDE) ==="
    helix add "We now use MySQL for billing, no longer Postgres." --scope project:billing

    Write-Host "`n=== 5. helix search (after supersede) ==="
    helix search "billing database" --scope project:billing

    Write-Host "`n=== 6. helix export + verify ==="
    helix export $dnaFile --passphrase $env:HELIX_PASSPHRASE
    helix verify $dnaFile
}
finally {
    if (Test-Path $demoHome) {
        Remove-Item -Recurse -Force $demoHome
    }
}
