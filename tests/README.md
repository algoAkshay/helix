# Tests

Cross-package integration, performance, and security tests live here; unit tests live next
to their package (e.g. `packages/helix-core/tests/`).

Strategy (TSD §11):

- **Unit** — extractors, consolidation, ranking, codec round-trips, crypto.
- **Golden** — fixed slices → expected fact sets (both extractor engines).
- **Property** — strand encode→decode→verify is lossless; merge never corrupts.
- **Integration** — MCP server vs. a mock agent; `connect` writes valid configs.
- **Performance** — recall p95 on synthetic 10⁵–10⁶-node strands.
- **Security** — redaction never leaks a secret into a strand; tampered manifests rejected.

The **no-key / offline ($0) path is a first-class CI configuration** so the free experience
can never silently regress (CLAUDE.md rule 3).

## Reproducing stabilization checks

Run `python -m pytest -q -rs` from the repository root with the CI dependencies installed.
Tests select hashing and disable the LLM by default. No keys or downloaded models are needed.
`packages/helix-mcp/tests/test_stdio_shared.py` launches two real stdio servers against one
temporary database and checks the saved history after both exit.

For real semantic tests, install the embeddings extra and set `HELIX_TEST_FASTEMBED=1` in the
test shell (PowerShell: `$env:HELIX_TEST_FASTEMBED="1"`). Run
`python -m pytest packages/helix-core/tests/test_polish.py -k fastembed`.
This allows a model download. Set `HF_HUB_OFFLINE=1` to require a populated cache instead.
Unset the opt-in variable afterward. The separate pgvector test requires `HELIX_TEST_PG_DSN`
pointing at a disposable test database.
