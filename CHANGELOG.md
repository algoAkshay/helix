# Changelog

All notable changes to Helix are documented here. Format: [Keep a Changelog](https://keepachangelog.com);
this project aims for [Semantic Versioning](https://semver.org).

## [Unreleased] — 0.1.1 stabilization

Based on GitHub main `6b52592`. See [ADR-040](DECISIONS.md#adr-040--scope-boundaries-deletion-and-embedding-compatibility-011-stabilization).

### Correctness and compatibility

- Preserve the local `helix verify` fix and tamper test. An invalid result previously printed
  a message but returned success. Failed signature or database hash verification exits 1.
- The TypeScript SDK called an absent route and mocked fetch hid the 404. Implement
  `GET /api/context` using the engine. Accept `scope`, `q` or `query`, and optional
  `budget_tokens` (SDK `budgetTokens`, 1–32768). Context without a query now includes
  global defaults alongside project facts, matching focused recall.
- Consolidation reused retrieval's global-inclusive top-k. Filter before ranking on all SQLite
  paths. A 300-fact replay went from nine out-of-scope project memberships to zero. Four write
  decisions changed, shifting generated IDs, graph structure and ranks. Regenerated the exact
  ten-query snapshot and two graph digests, retained operation counts and score tolerances,
  and added a graph scope invariant. Cached and streaming replays agreed.
- Shorter or equal-length updates previously stored a candidate vector with the retained text.
  Preserve the original vector in that case. This does not repair previously mismatched text.
- ID misses in forget and erase used to select the nearest semantic hit. Search first, then
  pass an exact ID. MCP retains `id_or_query`. Unknown IDs do nothing.
- Relay error responses raced temporary-file cleanup. Return results after cleanup and keep
  the atomic swap after validation. Increased the connection backlog after a Windows burst
  test timed out. The focused rerun and final suite passed.
- Local FastEmbed initialization previously attempted downloads and silently fell back.
  Default to cached weights, warn on fallback and keep hashing strands pinned. Pin both
  metadata fields atomically, validate widths, and stage active imports before replacement.
  Import previously checked only the model name. See [recovery instructions](docs/INSTALL.md#embedding-selection-and-recovery).
  Evaluation and test fixtures now use real hashing vectors instead of one-element placeholders.

### Local validation on Windows, Python 3.12

| Check | Baseline | Stabilized |
| --- | --- | --- |
| pytest | 381 passed, 2 failed, 1 skipped (40.59 s) | 393 passed, 0 failed, 3 skipped (72.29 s) |
| Ruff 0.15.17 | passed | passed |
| Black 26.10.1 | 1 file needed formatting | 98 files clean |
| Mypy 2.1.0 | Python 3.11 target failed parsing installed NumPy 2.5.5 stubs | 54 source files passed with `--python-version 3.12` |
| TypeScript SDK | 5 tests and type check passed | 6 tests, type check, ESM/CJS and declarations passed |
| Dashboard | production build passed | production build passed, client unchanged |

The two baseline failures required an uncached FastEmbed model. These tests are now opt-in
with assertions intact. The third skip was pgvector without a test DSN. See [test instructions](tests/README.md).
Real model semantics and Postgres remain unverified. The SDK lint script could not run because
ESLint is undeclared and unavailable. The repository's default Mypy target remains 3.11.

Additional checks passed with synthetic data only. Two independent MCP servers shared one SQLite
strand and observed supersession and exact deletion. The built JS SDK called a live temporary
daemon for scoped context, budget validation and safe deletion. An empty FastEmbed cache with
downloads disabled and no provider keys produced a warning and successful hashing write/recall.
Token budgets are estimates. Ordered MCP handoffs do not prove concurrent write conflict resolution.

## [Unreleased] — v3 Wave A: "Memory that compounds"

From a July-2026 frontier sweep (agent-memory survey + preprints, long-horizon coding benchmarks,
context-engineering/compaction, on-device embeddings) → [`docs/V3_PLAN.md`](docs/V3_PLAN.md),
ADR-038. Additive, $0/offline, 380 Python tests passed (3 skipped with `numpy`; 379 passed, 4 skipped pure-stdlib) + 5 mocked-`fetch` TypeScript SDK tests; ruff + black + mypy clean.

### Added — compounding memory
- **Outcome-driven credit assignment for every fact** (`Engine.record_outcome` / SDK
  `record_outcome` / MCP `memory_outcome`): recalled facts earn a Laplace-smoothed reliability
  from real task outcomes (Memory-R2-lite, deterministic — not RL). Never auto-deletes; a
  persistently-unhelpful fact is flagged for review.
- **Experience-weighted ranking** — a bounded, neutral-at-baseline multiplier so proven facts rank
  higher; a fresh strand ranks unchanged (`HELIX_EXPERIENCE_RANKING`, default on).
- **The compounding meter** (`Engine.compounding`) — reuse rate, outcomes, win rate, avg
  reliability; the v3 analogue of the $0 meter.

### Added — temporal reasoning & the compaction bridge
- **`history_of(subject)`** — the belief timeline (current + superseded facts, with transitions),
  closing the temporal-reasoning gap over the existing bi-temporal columns.
- **`distill_session(messages)`** / MCP **`memory_distill`** — the durable sink for an agent's
  about-to-be-compacted context: distills facts, never logs the transcript.
- MCP surface grows **10 → 12** (still small, semver'd).

### Added — Wave B: temporal grammar, change summaries, skill distillation, and the proof (ADR-039)
- **Temporal-query recall** — a "what did we use before / when did X change" query auto-routes to
  the bitemporal path and admits **superseded** facts (`recall(..., temporal=True)`; status-aware
  store search). Normal recall is unchanged (active-only).
- **`change_summary(subject)`** — a deterministic one-line arc (A → B → C) from the supersession
  chain; a fuller natural-language summary when an LLM is configured.
- **`distill_skill(trigger, steps, succeeded=True)`** — auto-distill a *successful* trajectory into
  a pre-credited `procedure` (the automatic counterpart to `learn_procedure`).
- **The proof**: `helix capeval` now reports **`compounding_lift_rate`** (do outcomes raise a proven
  fact's rank?) and **`temporal_catch_rate`** (does the bitemporal path recover a prior belief?) —
  both 1.0 on the labeled $0 scenarios.
- **New `helix` commands**: `outcome`, `compounding`, `timeline`, `distill` (Wave A capabilities
  now on the CLI); SDK gains `change_summary` + `distill_skill` for full parity.
- **Evolution benchmark + CI regression gate** (`helix eval-evolution`,
  `run_evolution_eval`): a SWE-EVO-style 3-session scenario that proves memory *compounds* end to
  end — `knowledge_freshness`, `skill_reuse`, `temporal_accuracy` (all floored at 1.0) and
  `avg_reliability` (≥0.5). `EVOLUTION_FLOORS` is enforced by the test suite, so a regression fails
  the build (v3 plan §4.2/§4.3).

### Fixed
- Pin `mcp>=1.0,<2` in `helix-mcp` and CI to prevent `mcp` 2.x import breakage.
- Deterministically supersede prior facts on explicit replacement phrasing (`no longer`, `now use`, `switched to/from`, `moved to/from`, `migrated to/from`, `replaced by/with`, `instead of`, `used to`) when in the gray similarity band with a shared subject token.
- Catch corrupted or missing-member `.dna` archives in `codec.py` (`ValueError` preserving `__cause__`) and exit cleanly with a one-line error in `helix verify` and `helix import`.
- Harden secret/PII redaction in `redaction.py`: mask `Bearer` tokens, `Authorization:` headers (`Basic`, `Token`, `ApiKey`, `Digest`, and `%20`-delimited schemes), `X-API-Key:` and `X-Auth-Token:` headers (preserving header name), JSON/dict double- and single-quoted secret keys (`"api_key": "..."`, `{"password":"..."}`), single/double-quoted assignment values, trailing secret punctuation, Luhn-valid card boundaries (without swallowing trailing spaces), and stdlib-validated IPv6 addresses.
- Fix `S3Backend.list()` in `sync.py` prefix boundary (`Prefix=f"{prefix}/"` instead of bare prefix), non-nested `.dna` filtering, `ContinuationToken` pagination, and empty-bucket URI validation (verified via mocked `boto3` client tests; not live-tested).
- Mark `PgVectorStore` explicitly as `EXPERIMENTAL / NOT AT PARITY` and raise `NotImplementedError` naming missing capabilities and pointing to `SqliteStore` on unsupported `statuses=` or parity method calls.
- Add mocked-`fetch` Vitest suite + `typecheck` script to `sdks/typescript` (removing `--passWithNoTests`), validate `apps/dashboard` (`vite build`) and `editors/vscode` (`tsc -p ./`) builds, expand `.github/workflows/ci.yml` (`3.11`/`3.12` pure + `numpy`, Windows `3.12`, Node job, non-blocking `pip-audit`), and add `tools/eval_fts5_sanity.py` + `README.md` `Status and limitations`.
- Speed up `SqliteStore` and `retrieve.recall` (`math.sumprod` with Python 3.11 `sum(map(operator.mul, ...))` fallback + tuple cursor scan, bounded vector cache capped at 50k rows and `HELIX_VEC_CACHE_MAX_BYTES` (256 MiB default) with `PRAGMA data_version` external-write and rollback invalidation, `RLock` thread safety for `daemon.ThreadingHTTPServer`, batched `get_memories` / `neighbor_ids` graph expansion, `consolidate` `k=1` lookup with `auto_link` hit reuse, and optional `helix-dna-core[fast]` NumPy float32 screening + exact float64 re-scoring).
- Fix SQLite FTS5 `keyword_search` (`WHERE memories_fts MATCH ?` instead of broken alias `WHERE f MATCH ?`, plus Unicode word tokenization and quoted FTS5 query terms so reserved keywords and special syntax no longer trigger `OperationalError` fallbacks to `LIKE`).
- Harden optional HTTP `.dna` relay (`relay.py`): thread-safe `ThreadingHTTPServer`, per-strand locking + atomic `tempfile` + `os.fsync` writes (with Windows `PermissionError` replace retry), 64 MiB upload cap + strict `Content-Length`/zip/`.dna` validation, constant-time `hmac.compare_digest` bearer auth + rejection of query-param secrets + `ValueError` on non-loopback `host` without `token`, and clean error responses (`test_relay.py`).
- Fix packaging & docs consistency: move `fastembed`/`blake3` out of `helix-dna-core[all]` forced deps in `helix-cli` and `helix-sdk-python`, exclude repo clutter via root `[tool.hatch.build.targets.sdist]`, align `helix_cli`/`helix_mcp` `__version__` (`0.1.1`), pin `requirements-docs.txt` for Cloudflare Pages `mkdocs build` (`site/`), set `.github/workflows/docs.yml` to `workflow_dispatch`-only, and reconcile stale `sqlite-vec`/`fastembed`-default claims across docs.

## [0.1.1] — 2026-06-20

The v2 wave: **"Git for your AI's memory."** 162 tests; ruff + black + mypy clean; CI green. Still
$0/offline by default, core dependency-free. PyPI distribution names: the **`helix-dna-*`** family
(`pipx install helix-dna`).

### Added — memory intelligence
- **Procedural / skill memory** (`helix learn` / `how`) — verified how-to recipes keyed by triggers,
  with SM-2 reliability.
- **Sleep-time consolidation** (`helix sleep`), **staleness detection** + review queue,
  **conflict surfacing**, **change-as-event timeline**, opt-in **A-MEM auto-linking**.

### Added — trust, collaboration, retrieval
- **Erasure cascade + tombstones + DSAR**, **scoped redacted sharing + quarantine** (TOFU),
  **per-fact Ed25519 signing** wired into share/merge verification, a **tamper-evident audit log**,
  **CRDT merge** (`merge_replica`), governance (`propose`/`review`), multi-agent **handoff**.
- **Optional reranker**, **complexity-gated deep recall**, **proactive surfacing**, **themes**,
  retention **purge**, **bitemporal `as_of`**.

### Added — surfaces & the standard
- Redesigned **local dashboard** (copilot, canvas knowledge graph, review queue, $0-meter + heatmap,
  time-travel slider, audit, cmd-K, "graph assembles itself" onboarding); Host/Origin hardening.
- **GitHub/repo connector** (`helix repo`), **LangGraph + AutoGen** adapters, **VS Code** + **browser**
  extensions.
- **Portable Agent Memory** open standard (`helix export-portable` / `conform`) — the "USB for AI memory".

### Fixed
- Relay drains the request body before rejecting a PUT (removes an intermittently-flaky test).

## [0.1.0] — 2026-06-18

First working alpha. A local-first, portable, git-like memory layer for AI coding agents that
runs **$0 and offline by default** (stdlib-only core; `fastembed`, PyNaCl, an LLM, and MCP are
graceful opt-ins). 74 tests; ruff + black + mypy clean; CI configured.

### Added — core memory ($0 / offline)
- Write path: redact → heuristic gate → extract → embed → consolidate → store.
- Typed, **bi-temporal** knowledge graph in one SQLite file (vectors + graph + FTS + history).
- Consolidation: ADD / UPDATE / NOOP / **SUPERSEDE**, with **LLM-assisted gray-band
  adjudication** when a model is configured (deterministic otherwise).
- Hybrid retrieval: dense + keyword → RRF → graph (PPR-lite) expansion → multi-signal ranking
  → MMR; read-time decay + SM-2 reinforcement; `maintain` archival; **`reflect`** (LLM insight
  synthesis from clusters of facts, cited via `derived_from`).
- Embeddings: dependency-free hashing embedder default; **fastembed (bge-small)** when installed.
- `ingest` (seed memory from markdown/notes files or folders, batched) and Markdown export.

### Added — reach & portability
- **MCP server** (FastMCP/stdio) + `connect` for 8 clients (Claude Code/Desktop, Cursor,
  Windsurf, VS Code, Gemini, Zed, Codex) and a `--path` override for any other.
- **Optional LLM router** (Gemini free-tier → gpt-4o-mini → Ollama), cached + token-budgeted;
  **batched extraction** (one call for many slices).
- **Portable `.dna` strand** — signed (Ed25519), encrypted (XChaCha20-Poly1305, chunked,
  truncation-resistant), versioned; **BLAKE3** Merkle (BLAKE2b fallback) **verified on import**;
  export / verify / import / merge / diff / rollback; re-embed on import.
- **Encrypted team sync** — `push` / `pull` over a local folder, an **HTTP object store**, or
  **S3/R2**, plus a thin **`helix relay`** server; the backend only ever sees ciphertext.
- **Swappable store interface** (`Store`) with the default SQLite backend and an experimental
  **Postgres + pgvector** backend (`PgVectorStore`) for large/shared strands.

### Added — surfaces & quality
- Local **dashboard** (stdlib HTTP daemon + self-contained HTML): browse/search/add/edit/forget,
  provenance ("why"), history timeline, graph, stats.
- **SDKs**: Python (full parity) and TypeScript (daemon client).
- **`helix eval`** recall-quality benchmark (precision/recall@k, MRR, latency).
- Apache-2.0; zero-dependency core packaged with optional extras (`[embeddings]`, `[crypto]`,
  `[all]`); `py.typed`; GitHub Actions CI.

### Tooling
- GitHub Actions: CI (ruff + black + mypy + pytest), a release workflow (PyPI Trusted
  Publishing on tag), and a docs deploy (MkDocs Material).

### Known gaps (see ROADMAP)
PyPI publish (workflow ready, not yet published) and full Node-built frontends remain. The
React/Vite dashboard and TypeScript SDK are written against the daemon API but not built in CI;
the `PgVectorStore` is experimental (no Postgres in CI). The stdlib dashboard + SQLite are the
tested defaults.

[0.1.0]: https://github.com/algoAkshay/helix/releases/tag/v0.1.0
