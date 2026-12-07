<div align="center">

<img src="assets/banner.svg" alt="Helix — take your AI's memory anywhere" width="760">

### 🧬 Take your AI's memory anywhere.

**A local-first, git-like portable memory layer for every AI coding agent.**

Helix gives your AI a long-term memory that *belongs to you* — your preferences, your
projects, your decisions, your coding style — and lets you carry it across Claude Code,
Cursor, Copilot, Windsurf, ChatGPT, Gemini, and any MCP-compatible agent.

One memory. Every agent. Owned by you.

[Product Requirements](docs/PRD.md) ·
[Technical Spec](docs/TSD.md) ·
[Architecture](docs/SYSTEM_ARCHITECTURE.md) ·
[Decisions](DECISIONS.md) ·
[Roadmap](ROADMAP.md)

![status](https://img.shields.io/badge/status-alpha-green)
![license](https://img.shields.io/badge/license-Apache--2.0-blue)
![local-first](https://img.shields.io/badge/local--first-yes-brightgreen)
![cost](https://img.shields.io/badge/default%20cost-%240%2Fmo-brightgreen)
![tests](https://img.shields.io/badge/tests-380%20passing-brightgreen)
![version](https://img.shields.io/badge/version-0.1.1--alpha-blue)

</div>

---

## The problem

Every AI agent you use is slowly learning who you are — your stack, your conventions,
the architecture of the project you've explained five times, the fact that you prefer
`pytest` over `unittest` and tabs in Go but spaces everywhere else.

Then you switch tools. Or the session ends. Or the context window fills up. And it's
**gone**. You start from zero, re-explaining yourself to a machine that should already know.

Today that memory is:

- **Trapped** — locked inside one vendor's cloud (ChatGPT memory ≠ Claude memory ≠ Cursor memory).
- **Opaque** — you can't see it, edit it, audit it, or delete a single wrong fact.
- **Not yours** — it lives on someone else's servers, under someone else's terms.
- **Not portable** — there is no "export my brain and import it elsewhere."

## The idea

**Helix is a memory layer that lives with _you_, not with a vendor.**

It watches the conversations and code you *choose* to share, extracts durable facts,
stores them locally as a structured **knowledge graph**, and serves them back to *any*
agent through the open **Model Context Protocol (MCP)** — so every tool you use wakes up
already knowing you.

The whole thing is packaged as a portable, signed, encrypted file: a **`.dna` strand**.
Move it between laptops. Sync it to a teammate. Version it like code. Roll it back when
an agent learns something wrong.

```
  ┌──────────────┐     ┌──────────────┐     ┌──────────────┐
  │  Claude Code │     │    Cursor    │     │   ChatGPT    │
  └──────┬───────┘     └──────┬───────┘     └──────┬───────┘
         │  MCP               │  MCP               │  MCP
         └────────────────────┼────────────────────┘
                              ▼
                   ┌─────────────────────┐
                   │     Helix Engine    │   extract · store · recall · consolidate
                   │  (runs on YOUR box) │
                   └──────────┬──────────┘
                              ▼
                     🧬  your-brain.dna
                  (signed · encrypted · versioned)
```

## Why this is different

| | ChatGPT/Claude memory | Mem0 / OpenMemory | **Helix** |
|---|---|---|---|
| Works across vendors | ❌ | ✅ (MCP) | ✅ (MCP) |
| Local-first / offline | ❌ | partial | ✅ default |
| You can read & edit every fact | ❌ | partial | ✅ full graph UI |
| Coding-aware (repos, stacks, decisions) | ❌ | ❌ generic | ✅ first-class |
| Portable single-file export | ❌ | ❌ | ✅ `.dna` |
| Git-like (diff / merge / rollback / branch) | ❌ | ❌ | ✅ |
| Default running cost | $$ | $/cloud | **$0** (local embeddings) |
| Team / org shared memory | ❌ | enterprise | ✅ shareable strands |

> Walrus Memory proved people want portable, verifiable agent memory. Mem0 proved the
> extraction/consolidation engine works. **Helix is what happens when you make that
> coding-native, local-first, free to run, and as easy to move around as a git repo.**

## What Helix remembers

Helix doesn't store raw chat logs. It distills them into a typed **memory graph**:

- **Identity** — who you are, role, expertise, tooling.
- **Preferences** — style, formatting, libraries you like/avoid, how you want to be talked to.
- **Projects** — architecture, services, conventions, gotchas, "why we did it this way."
- **Decisions** — durable choices and their rationale (your personal ADR log).
- **People & teams** — collaborators, ownership, who knows what.
- **Snippets & patterns** — reusable code idioms you keep reaching for.

Every node is timestamped, sourced, confidence-scored, and editable.

## Quick start

These commands work today from a local clone or unpacked ZIP archive (Python 3.11 or 3.12). **Helix is not yet published on PyPI** — see [Install Guide](docs/INSTALL.md) and [Privacy & Network Inventory](docs/PRIVACY.md) for OS-specific setup and troubleshooting.

```powershell
# Verified from-source install (zero third-party runtime deps in helix-dna-core;
# no fastembed, torch, numpy, or Postgres required):
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # macOS/Linux: source .venv/bin/activate
pip install ./packages/helix-core ./packages/helix-mcp ./packages/helix-cli ./packages/helix-sdk-python

# Optional fast NumPy cosine screening (recommended for >1k memories or Python 3.11):
pip install "./packages/helix-core[fast]"

# Optional local semantic embeddings (downloads fastembed + ONNX model on first use):
pip install "./packages/helix-core[embeddings]"

# Planned after the first PyPI release (not live yet):
# pip install helix-dna
```

```bash
helix init                    # create your local strand
helix add "We use Postgres for billing." --scope project:billing
helix add "All API errors use RFC-7807." --scope project:billing
helix search "which database for billing" --scope project:billing

helix connect cursor          # wire Helix into an agent over MCP (also: claude-code, vscode, …)
helix dashboard               # browse / edit / curate in your browser (localhost)

# take it anywhere — signed + encrypted + chunked .dna
helix export my-brain.dna     # verify offline with: helix verify my-brain.dna
helix import my-brain.dna --as work          # on another machine
helix merge teammate.dna                      # combine memories (conflict-aware dedup)
helix push  ~/Dropbox/team    # encrypted team sync (push/pull a shared .dna)
helix log                     # git-style history
helix eval                    # the built-in recall-quality benchmark
```

By default Helix runs **100% locally and free**: local embeddings (bge-small via fastembed
when installed, else a dependency-free hashing embedder), an embedded vector + graph store in
one SQLite file, and an LLM router that only calls a model when it needs one — preferring a
free tier. See [Cost Optimization](docs/COST_OPTIMIZATION.md).

Full CLI: `init · add · ingest · search · context · list · forget · relate · maintain ·
reflect · dashboard · relay · connect · export · verify · import · merge · diff · rollback ·
push · pull · export-md · log · eval · doctor`. (`ingest` seeds memory from a markdown/notes
file or folder; `reflect` distills clusters of facts into higher-level insights; `export-md`
dumps memory as human-readable Markdown; `relay` runs a thin sync server.)

## Documentation

**Product & strategy**
| Doc | What's inside |
|---|---|
| [PRD](docs/PRD.md) | Vision, personas, problem, scope, requirements, metrics, GTM |
| [Competitive Analysis](docs/COMPETITIVE_ANALYSIS.md) | 11-product teardown + the 6-axis positioning table |
| [Business Model & GTM](docs/BUSINESS.md) | Open-core, pricing principles, growth loops |
| [Roadmap](ROADMAP.md) | Phased plan from MVP to platform |
| [Research Survey](docs/RESEARCH.md) | The cited literature/landscape behind every decision |

**Engineering**
| Doc | What's inside |
|---|---|
| [Technical Spec (TSD)](docs/TSD.md) | Components, data model, APIs, algorithms, tech choices |
| [System Architecture](docs/SYSTEM_ARCHITECTURE.md) | Diagrams, data flow, deployment, scaling, trust boundaries |
| [Memory Model](docs/MEMORY_MODEL.md) | Typed graph schema: episodic/semantic/procedural + bi-temporal |
| [Consolidation, Decay & Reflection](docs/CONSOLIDATION.md) | CLS two-stage, decay/reinforcement, reflection, sleep-time |
| [Retrieval Pipeline](docs/RETRIEVAL.md) | Hybrid + RRF + graph PPR + MMR; no LLM on the hot path |
| [`.dna` Format](docs/DNA_FORMAT.md) | The portable, signed, encrypted bundle spec |
| [Sync & Merge](docs/SYNC.md) | Optional E2E sync; CRDT + 3-way semantic merge |
| [Cost Optimization](docs/COST_OPTIMIZATION.md) | How Helix stays at ~$0 |
| [API Reference](docs/API_REFERENCE.md) | MCP tools, local daemon REST, SDKs |
| [MCP Integration](docs/MCP_INTEGRATION.md) | Tools/resources exposed to agents |
| [Plugins & Extensions](docs/PLUGINS.md) | Pluggable embeddings/stores/LLM/connectors |
| [Observability](docs/OBSERVABILITY.md) | Local metrics + the "$0" cost dashboard |

**Trust, quality & process**
| Doc | What's inside |
|---|---|
| [Security Model](docs/SECURITY_MODEL.md) | Encryption, signing, threat model, anti-poisoning |
| [Privacy & Compliance](docs/PRIVACY_COMPLIANCE.md) | Redaction, GDPR erasure cascade, never-fine-tune |
| [Evaluation & Benchmarks](docs/EVALUATION.md) | LongMemEval, the coding-memory benchmark gap, harness |
| [Governance & RFCs](docs/GOVERNANCE.md) | Roles, RFC process, versioning, commercial layer |
| [Install Guide](docs/INSTALL.md) | Verified install commands, OS data paths, uninstall, troubleshooting |
| [Privacy & Network Inventory](docs/PRIVACY.md) | Complete network inventory (`file:line`), offline guarantees, deletion |
| [Release Facts](docs/RELEASE_FACTS.md) | Verified CLI/agent facts and captured demo outputs |
| [Releasing Checklist](RELEASING.md) | Manual TestPyPI, PyPI Trusted Publishing, and npm steps |
| [Decisions (ADR)](DECISIONS.md) | Every meaningful choice + why, and what changed (30 ADRs) |
| [Glossary](docs/GLOSSARY.md) | Shared vocabulary |
| [CLAUDE.md](CLAUDE.md) | Guidance for AI agents working *in this repo* |

**Docs site (Cloudflare Pages / MkDocs Material)**

- **Dependencies:** [`requirements-docs.txt`](requirements-docs.txt) (`mkdocs`, `mkdocs-material`, `pymdown-extensions`)
- **Build command:** `pip install -r requirements-docs.txt && mkdocs build`
- **Build output directory:** `site`
- **GitHub Actions:** [`.github/workflows/docs.yml`](.github/workflows/docs.yml) is `workflow_dispatch`-only so Cloudflare Pages Git deployments do not race automatic `gh-pages` pushes.

## Project status

**Alpha — working.** The core product is built and tested (380 Python tests passed, 3 skipped with `[fast]` `numpy`; 379 passed, 4 skipped pure-stdlib; plus 5 mocked-`fetch` TypeScript SDK tests; ruff + black + mypy clean). Shipped so far:

- **Local memory** ($0/offline): redact → gate → extract → embed → consolidate → store, with
  hybrid (dense + keyword + graph) retrieval, decay/reinforcement, and bi-temporal facts.
- **MCP server** + `helix connect` for 8 clients (Claude Code/Desktop, Cursor, Windsurf,
  VS Code, Gemini, Zed, Codex) and a `--path` override for any other.
- **Optional LLM router** (free-tier-first Gemini → gpt-4o-mini → Ollama), cached + budgeted.
- **Portable `.dna`** — signed (Ed25519), encrypted (XChaCha20-Poly1305, chunked), versioned;
  export/verify/import/merge/diff/rollback, re-embed on import.
- **Dashboard** (browse/search/add/edit/forget, provenance, history, graph) and **team sync**
  (encrypted push/pull).
- **SDKs** (Python + TypeScript) and a built-in **recall benchmark** (`helix eval`).

**v2 / Wave A is landing now** ([`docs/V2_PLAN.md`](docs/V2_PLAN.md), "Git for your AI's memory"):
secret + PII gate, conflict surfacing, staleness detection, tighter packing, erasure cascade +
tombstones + DSAR, sleep-time consolidation, an optional reranker, scoped redacted sharing with
quarantine, a memory copilot (`helix about`), an observability + **$0-meter** surface, and
LangGraph/AutoGen adapters — all $0/offline, behind 13 new `helix` commands.

Plus a **redesigned local dashboard** (`helix dashboard` — copilot, canvas knowledge graph,
review queue, $0-meter + heatmap, bitemporal time-travel, audit, cmd-K, and a "watch the graph
assemble itself" first-run), per-fact **Ed25519 signing**, procedural/skill memory, a
**GitHub/repo connector** (`helix repo`), and **VS Code** + **browser** extensions
(`editors/vscode`, `apps/browser-extension`).

**v3 / Wave A is landing now** ([`docs/V3_PLAN.md`](docs/V3_PLAN.md), "Memory that compounds"):
**outcome-driven credit assignment** for every fact (`record_outcome` → proven facts rank higher),
a **compounding meter**, **temporal reasoning** (`history_of` — the belief timeline), and the
**compaction bridge** (`distill_session` — the durable sink for an agent's dropped context), with
two new agent-facing MCP tools (`memory_outcome`, `memory_distill`) — all $0/offline (ADR-038).
Wave B adds **temporal-query recall** (a "what did we use before?" query resurfaces the superseded
belief), **`change_summary`**, automatic **skill distillation** from successful trajectories, and a
capability scorecard that *proves* it (`compounding_lift_rate` + `temporal_catch_rate` = 1.0) —
surfaced by `helix outcome / compounding / timeline / distill` (ADR-039). A **SWE-EVO-style
evolution benchmark** (`helix eval-evolution`) then proves it end-to-end across a 3-session project
— freshness / skill-reuse / temporal-accuracy all at 1.0 — enforced as a CI regression gate.

Optional BLAKE3 (`helix-dna-core[crypto]`) and `S3Backend` (mocked-tested in `test_sync.py`) are implemented; still pending (see the [Roadmap](ROADMAP.md)): PyPI/npm publishing, live S3/R2 & live Postgres testing, and finalizing the portable-memory open standard.

## Performance

Measured back-to-back on `Windows 11 (10.0.26300, AMD64 Family 25 Model 80, 16 CPUs)`, `Python 3.12.1`, with the deterministic `hashing` embedder (`HELIX_EMBEDDINGS_PROVIDER=hashing`; 3 runs each, median reported; `numpy==2.5.5` for `[fast]`; set `HELIX_DISABLE_NUMPY=1` to force the pure-stdlib path with identical rankings):

```text
HELIX_EMBEDDINGS_PROVIDER=hashing python tools/bench_scale.py --workload default --n 5000 --queries 50 --seed 42 --json
HELIX_EMBEDDINGS_PROVIDER=hashing python tools/bench_scale.py --workload audit --n 5000 --queries 50 --seed 42 --json
```

| Workload / Scale / Mode | Add Total (s) | Adds / s | Recall p50 (ms) | Recall p95 (ms) |
| --- | ---: | ---: | ---: | ---: |
| `default` 1,000 — baseline (`81a6002`) | 11.392 | 87.779 | 27.235 | 105.063 |
| `default` 1,000 — pure stdlib | 6.168 | 162.128 | 12.731 | 28.727 |
| `default` 1,000 — `[fast]` (`numpy`) | 5.483 | 182.366 | 10.169 | 21.910 |
| `default` 5,000 — baseline (`81a6002`) | 186.429 | 26.820 | 116.027 | 400.091 |
| `default` 5,000 — pure stdlib | 43.436 | 115.111 | 41.369 | 90.669 |
| `default` 5,000 — `[fast]` (`numpy`) | 16.602 | 301.177 | 30.284 | 72.840 |
| `audit` 1,000 — baseline (`81a6002`) | 7.581 | 131.904 | 11.874 | 18.466 |
| `audit` 1,000 — pure stdlib | 5.253 | 190.354 | 5.765 | 8.105 |
| `audit` 1,000 — `[fast]` (`numpy`) | 4.927 | 202.950 | 4.844 | 6.988 |
| `audit` 5,000 — baseline (`81a6002`) | 47.197 | 105.939 | 27.990 | 42.470 |
| `audit` 5,000 — pure stdlib | 17.638 | 283.483 | 10.620 | 13.631 |
| `audit` 5,000 — `[fast]` (`numpy`) | 10.286 | 486.087 | 7.262 | 10.803 |

The `default` workload produces ~4,190 unique stored rows (`ADD`) at `N=5000` (with `600 UPDATE`, `109 NOOP`, `101 SUPERSEDE`), whereas the `audit` service-template workload consolidates heavily into ~791 `ADD` rows (`4,209 UPDATE`), explaining the smaller scan working set and higher throughput on `audit`. `81a6002` also failed all FTS5 queries (`WHERE f MATCH ?`) and fell back to `LIKE`, whereas the current code executes FTS5 BM25 directly (`0` fallbacks).

Single-run comparison at `N=5000` (`default`, `numpy` absent, post-FTS5/lock fixes):
- Python 3.12 (`math.sumprod`): `57.780 s` (`86.535 adds/s`), recall `p50=43.415 ms`, `p95=99.239 ms` (`fingerprint=7aed5f9316569c5e92d9a8b5297c7571d8fb76929333ce52e79a78d18a5d9d7e`).
- Python 3.11 fallback simulated (`_SUMPROD=None`, `sum(map(operator.mul, ...))`): `94.888 s` (`52.694 adds/s`), recall `p50=59.856 ms`, `p95=151.874 ms` (same fingerprint). Because `151.874 ms` exceeds ADR-016's `150 ms` p95 target, `pip install helix-dna-core[fast]` (`numpy`) is recommended for larger strands or Python 3.11 environments (live Python 3.11 runtime was not installed on the test machine and is NOT verified).

Cache memory & limits: `SqliteStore` bounds the in-process vector cache at both `50,000` active vectors and `HELIX_VEC_CACHE_MAX_BYTES` (`268435456` / 256 MiB by default; set `0` to disable caching and use the streaming SQLite fallback; estimated ~111 MiB steady at `dim=256` and ~160 MiB at `dim=384` with `[fast]` NumPy at 50k rows). Access across `ThreadingHTTPServer` worker threads (`daemon.py`) is serialized by an `RLock` inside `SqliteStore`.

## Status and limitations

- **Default deployment model**: Helix is local-first (`SQLite` file + CLI + `helix-mcp`); nothing requires hosting. Relay (`relay.py`), HTTP storage, S3 (`S3Backend`), and Postgres (`PgVectorStore`) are optional, self-hosted extras.
- **`PgVectorStore` is experimental and NOT at parity**: compared to `SqliteStore`, it lacks `statuses` filtering on `vector_search` and `keyword_search`, erasure/tombstones (`delete_memory`, `add_tombstone`, `is_tombstoned`, `tombstone_count`), the hash-chained audit log (`add_audit`, `audit_log`, `verify_audit`), `edges_by_relation`, `set_status`, `get_memories`, `neighbor_ids`, `incr_meta`, `history_count`, and `backup_to`. Unsupported paths raise `NotImplementedError` pointing to `SqliteStore`. Live Postgres was not tested (`test_pgvector_store_roundtrip` skipped without `HELIX_TEST_PG_DSN`).
- **S3 sync (`S3Backend`) is mocked-tested only**: verified with a fake in-memory `boto3` client in `test_sync.py` (URI parsing, `put`/`get`/missing-key handling, prefix scoping, `ContinuationToken` pagination, error propagation, encrypted `.dna` roundtrip). Live S3 / Cloudflare R2 was not tested.
- **TypeScript SDK, Dashboard, and VS Code extension**: `@helix-dna/sdk` passes `tsc --noEmit`, `tsup` build, and 5 mocked-`fetch` Vitest tests; `@helix-dna/dashboard` passes `tsc --noEmit` and `vite build`; `editors/vscode` passes `tsc -p ./`. Runtime execution in a live browser, VS Code extension host, or against a live daemon was not tested. (`daemon.py` binds `127.0.0.1:8787` and rejects non-loopback `Host`/`Origin` headers with HTTP 403.)
- **Embedder & retrieval quality**: `helix eval`, `helix eval-evolution`, and `tools/eval_fts5_sanity.py` were measured only with the deterministic `hashing` embedder (`fastembed` was not installed or verified).
- **FTS5 keyword fix & sanity check**: prior code queried `WHERE f MATCH ?` against `memories_fts`, failing every FTS5 query (`no such column: f`) and silently falling back to `LIKE`. Fixed to `WHERE memories_fts MATCH ?` with Unicode word tokenization and double-quoted FTS5 terms (`0` fallbacks). On a small synthetic set (`tools/eval_fts5_sanity.py`: 42 facts across 3 scopes, 30 queries, `hashing` embedder only — embedder-dependent), sparse `keyword_fts5` scored `precision@5=0.711 / recall@5=0.867 / mrr=0.867` vs `keyword_like` `0.621 / 0.867 / 0.867`; `vector_only` scored `0.193 / 0.933 / 0.894`, `hybrid_fts5` `0.193 / 0.933 / 0.917`, and `hybrid_like` `0.200 / 0.967 / 0.907`.
- **Scale & Python 3.11 performance**: performance figures come from one Windows 11 host (`Python 3.12.1`, `hashing` embedder, 50 queries). Exact brute-force scan checks all candidates in scope (`O(N)` per write/recall) and will not scale to `10^5+` items. With `numpy` absent, the simulated Python 3.11 fallback (`_SUMPROD=None`) measured `151.874 ms` p95 at 5,000 `default` facts (exceeding ADR-016's `150 ms` p95 target); `pip install helix-dna-core[fast]` is recommended for larger strands or Python 3.11. Live Python 3.11 execution was not verified locally (3.11 is not installed on the test machine), and `.github/workflows/ci.yml` was YAML-validated locally only (not run on GitHub Actions).

## License

[Apache-2.0](LICENSE). Your memory is yours; the engine is open.

<div align="center">
<sub>Built in the open. Memory should belong to the human, not the model.</sub>
</div>
