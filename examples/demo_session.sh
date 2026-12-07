#!/usr/bin/env bash
# Deterministic Helix demo session (macOS / Linux bash)
# Uses a throwaway HELIX_HOME and dependency-free hashing embeddings ($0, offline).
set -euo pipefail

DEMO_HOME="$(mktemp -d)"
DNA_FILE="${DEMO_HOME}/demo-brain.dna"
cleanup() { rm -rf "${DEMO_HOME}"; }
trap cleanup EXIT

export HELIX_HOME="${DEMO_HOME}"
export HELIX_EMBEDDINGS_PROVIDER="hashing"
export HELIX_PASSPHRASE="demo-passphrase-change-me"

echo "=== 1. helix init (HELIX_HOME=${DEMO_HOME}) ==="
helix init

echo ""
echo "=== 2. helix add (initial facts) ==="
helix add "We use Postgres for billing." --scope project:billing
helix add "All REST API errors use RFC-7807 JSON problem details." --scope project:billing

echo ""
echo "=== 3. helix search ==="
helix search "billing database" --scope project:billing

echo ""
echo "=== 4. helix add (explicit replacement -> SUPERSEDE) ==="
helix add "We now use MySQL for billing, no longer Postgres." --scope project:billing

echo ""
echo "=== 5. helix search (after supersede) ==="
helix search "billing database" --scope project:billing

echo ""
echo "=== 6. helix export + verify ==="
helix export "${DNA_FILE}" --passphrase "${HELIX_PASSPHRASE}"
helix verify "${DNA_FILE}"
