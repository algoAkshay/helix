# helix-core

The Helix engine — the only package with business logic. Everything else (CLI, MCP server,
SDK, dashboard) is a thin front-end over this.

Subsystems (see [`docs/TSD.md`](../../docs/TSD.md) §3):

- `ingestion`, `redaction`, `gate` — accept and pre-filter routed slices ($0 cost lever).
- `extract/` — deterministic ($0 floor) and LLM-backed extractors.
- `embed/` — local embeddings by default; cloud optional.
- `stores/` — SQLite backend (`SqliteStore`: vectors + FTS5 + graph + history) + experimental partial `PgVectorStore`.
- `consolidate`, `conflict`, `retrieve`, `rank` — the ADD/UPDATE/DELETE/NOOP/SUPERSEDE and recall logic.
- `strand/` — the `.dna` codec: sign/encrypt/verify, diff/merge/rollback.
- `llm/` — the optional, free-tier-first router.
- `relay.py` / `sync.py` — optional HTTP `.dna` relay (`helix relay`), local-dir, HTTP, and S3 sync backends.
- `engine.py` — the façade the rest of the repo calls.

**Status:** alpha (`0.1.1`). Zero required third-party dependencies (`dependencies = []`); optional extras `[crypto]`, `[fast]`, `[embeddings]`, `[postgres]`, `[sync]`, `[all]`. Any path that calls a model keeps its deterministic, local fallback working — `$0` mode is a first-class path (see [`CLAUDE.md`](../../CLAUDE.md)).
