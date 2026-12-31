# Run with the Helix virtual environment active.
python (Join-Path $PSScriptRoot "demo_session.py")
if ($LASTEXITCODE -ne 0) { throw "Helix demo failed ($LASTEXITCODE)" }
