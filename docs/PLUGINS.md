# Helix — Plugin & Extension Architecture
**Status:** Mixed (implemented core protocols + planned third-party extension roadmap) · **Related:** [TSD](TSD.md) · [MCP Integration](MCP_INTEGRATION.md) · [Decisions](https://github.com/algoAkshay/helix/blob/main/DECISIONS.md)

> [!NOTE]
> **Implemented vs. Planned:** Core interfaces and built-in backends are shipped today (`HashingEmbedder`, optional `LocalEmbedder` via `fastembed`, `SqliteStore`, experimental partial `PgVectorStore`, deterministic + optional LLM extractors, regex/entropy/Luhn `redact()`, `LocalDirSync`/`HttpSync`/`RelayBackend`/`S3Backend`, local HTTP daemon on `127.0.0.1:8787`). Third-party `entry_points` plugin discovery (`helix.embedders` / `HELIX_PLUGIN_API`), `LanceStore`, `QdrantStore`, `helix store migrate`, and the `127.0.0.1:7878` OpenAI memory-router proxy described in §§2, 3, 5.1, and 6 are **planned architecture** not yet implemented.

Helix is **pluggable by construction**: every component that could plausibly need swapping — the embedder, the vector/graph store, the extractor, the LLM router, the redactor, the agent connector, the sync backend — sits **behind an interface** and is discovered via **entry points**. The default configuration runs **local-only and `$0`**; every paid or networked component is opt-in.

> Design authority: **ADR-030** (plugin architecture) and **ADR-018** (store interface). See [Decisions](https://github.com/algoAkshay/helix/blob/main/DECISIONS.md).

---

## 1. Extension Points

```
                     ┌──────────────────────────────────────────────┐
   agent text  ──▶   │  AgentConnector   (Claude Code / Cursor / …) │
                     └───────────────┬──────────────────────────────┘
                                     ▼
                     ┌──────────────────────────────────────────────┐
                     │  Extractor   → memories (+ supersede hints)  │
                     │  Redactor    → strip secrets/PII             │
                     │  LLMRouter    → Provider (gemini/openai/…)    │
                     └───────────────┬──────────────────────────────┘
                                     ▼
                     ┌──────────────────────────────────────────────┐
                     │  Embedder   → vectors  (fastembed / gemini)  │
                     ├──────────────────────────────────────────────┤
                     │  VectorStore  +  GraphStore                  │
                     │  SQLite → Lance → pgvector → Qdrant          │
                     └───────────────┬──────────────────────────────┘
                                     ▼
                     ┌──────────────────────────────────────────────┐
                     │  SyncBackend  (optional, opt-in export/pull) │
                     └──────────────────────────────────────────────┘
```

| Interface | Responsibility | Shipped Default | Optional / Planned Impls |
|-----------|----------------|-----------------|--------------------------|
| `Embedder` | text → vector | `HashingEmbedder` (zero-dep) | `LocalEmbedder` (`fastembed` optional); Gemini/OpenAI planned |
| `VectorStore` + `GraphStore` | persist + cosine/FTS5 + graph | `SqliteStore` (+ `[fast]` NumPy) | `PgVectorStore` (experimental partial); `LanceStore`/`QdrantStore` (planned) |
| `Extractor` | turn turns into memories; emit supersede hints | Deterministic heuristic extractor | `LLMExtractor` (`Gemini`/`OpenAI`/`Ollama`) |
| `LLMProvider` | optional extraction / judging calls | None (`$0` offline) | `GeminiProvider`, `OpenAIProvider`, `OllamaProvider` |
| `Redactor` | strip secrets/PII before persist & log | `redact()` regex + Luhn + entropy | `LLMRedactor` (planned) |
| `AgentConnector` | speak a client's config dialect | 8 MCP clients + `--path` | `OpenAIRouterConnector` (`7878` proxy, planned) |
| `SyncBackend` | export/import strands to remote | `LocalDirSync` | `HttpSync`, `RelayBackend` (`helix relay`), `S3Backend` (mocked-tested) |

Every interface is small, synchronous-or-async-agnostic, and **versioned** (`HELIX_PLUGIN_API = "1"`).

---

## 2. Registration & Discovery (entry points)

Plugins are ordinary Python (or Node) packages that advertise themselves via **entry points**. Helix scans the named groups at daemon startup, builds a registry, and selects an implementation by config key.

**Python (`pyproject.toml`)**

```toml
[project.entry-points."helix.embedders"]
gemini = "helix_gemini.embed:GeminiEmbedder"

[project.entry-points."helix.stores"]
qdrant = "helix_qdrant.store:QdrantStore"

[project.entry-points."helix.extractors"]
llm = "helix_llm_extract:LLMExtractor"
```

**Entry-point groups**

| Group | Selected by |
|-------|-------------|
| `helix.embedders` | `embedder = "..."` |
| `helix.stores` | `store = "..."` |
| `helix.graph_stores` | `graph_store = "..."` |
| `helix.extractors` | `extractor = "..."` |
| `helix.providers` | `llm.provider = "..."` |
| `helix.redactors` | `redactor = "..."` |
| `helix.connectors` | `connectors = [...]` |
| `helix.sync` | `sync.backend = "..."` |

**`helix.toml` (planned plugin-config format)**

```toml
embedder   = "local"         # hashing floor built in; fastembed optional
store      = "sqlite"        # default
```

TS plugins register analogously through `package.json` `helix` manifest fields; the Node loader mirrors the Python registry.

---

## 3. Store Upgrade Path

The store interface (**ADR-018**) is the same for all four backends, so upgrading is a **migration, not a rewrite**. Pick the smallest store that fits the working set.

```
   SQLite          LanceStore        PgvectorStore        QdrantStore
   (default)   →   (embedded,     →  (shared Postgres, →  (dedicated ANN
   zero-dep        columnar ANN,     team / server)        service, scale-out)
   single file)    bigger local)
```

| Store | When | Tradeoff |
|-------|------|----------|
| `SQLiteStore` | Default. One project, single machine, `$0`. | Brute-force/IVF on small sets; fine to tens of thousands. |
| `LanceStore` | Larger local corpora, still embedded, no service. | Columnar, fast ANN, bigger disk footprint. |
| `PgvectorStore` | Team shares a Postgres; SQL ecosystem. | Needs a Postgres; ANN quality depends on index config. |
| `QdrantStore` | Large-scale / high-QPS ANN, payload filtering. | Runs a dedicated service; ops overhead. |

Migration command *(planned — not yet implemented in `helix-cli`)*:

```bash
# Planned future command:
# helix store migrate --to pgvector ...
```

Because **IDs are human-readable and stable** (see [API Reference](API_REFERENCE.md)), edges and citations are designed to survive migration cleanly.

---

## 4. Embedding Providers

| Provider | Network | Cost | Notes |
|----------|---------|------|-------|
| `hashing` / `local` | none | `$0` | Built-in `HashingEmbedder` always works offline; `fastembed` (`LocalEmbedder`) auto-used when `helix-dna-core[embeddings]` is installed |
| `gemini` *(planned)* | yes | metered | Opt-in; `GEMINI_API_KEY` |
| `openai` *(planned)* | yes | metered | Opt-in; `OPENAI_API_KEY` |

The embedder is recorded in the **strand manifest** so a corpus is never silently re-embedded with a mismatched model on import.

```toml
embedder = "gemini"
[embedder.gemini]
model = "text-embedding-004"
# api key from env GEMINI_API_KEY — never written to config or logs
```

---

## 5. Agent Connectors

Each coding agent reads MCP server config from a **different file with a different top-level key**. The `AgentConnector` for each client knows its dialect and can write the right snippet via `helix connect <client>`.

| Client | Config file | Top-level key | Notable cap |
|--------|-------------|---------------|-------------|
| Claude Code | `.mcp.json` / `~/.claude.json` | `mcpServers` | ~25k-token tool output |
| Cursor | `.cursor/mcp.json` | `mcpServers` | — |
| Windsurf | `~/.codeium/windsurf/mcp_config.json` | `mcpServers` | **100-tool cap** |
| VS Code | `.vscode/mcp.json` | `servers` | **128 tools/request** |
| Gemini CLI | `~/.gemini/settings.json` | `mcpServers` | — |
| Zed | settings | `context_servers` | — |
| Codex CLI | `~/.codex/config.toml` | `[mcp_servers.<name>]` (TOML) | — |

**JSON dialect (Claude Code / Cursor / Windsurf / Gemini)**

```json
{
  "mcpServers": {
    "helix": { "command": "helix-mcp", "args": ["--stdio"] }
  }
}
```

**VS Code dialect** — same shape, different key:

```json
{ "servers": { "helix": { "command": "helix-mcp", "args": ["--stdio"] } } }
```

**Zed dialect** — `context_servers`:

```json
{ "context_servers": { "helix": { "command": "helix-mcp", "args": ["--stdio"] } } }
```

**Codex CLI dialect** — TOML:

```toml
[mcp_servers.helix]
command = "helix-mcp"
args    = ["--stdio"]
```

All of these point at the **stdio shim**, which proxies to the one local daemon (see [API Reference §1](API_REFERENCE.md)).

### 5.1 OpenAI-compatible "memory router" fallback *(planned — not yet implemented)*

Agents that **don't speak MCP** are planned to get memory via an **OpenAI-compatible memory router** (base-URL swap with `x-api-key` — inspired by https://supermemory.ai/docs/memory-router/overview):

```python
# Planned design example (not shipped in current daemon):
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:7878/v1/openai/https://api.openai.com",  # planned prefix swap
    api_key="sk-...",
    default_headers={"x-api-key": "helix-local"},
)
```

For scripted use today, use the Python/TypeScript SDK or the local daemon REST API on `127.0.0.1:8787` (`GET /v1/memories`, `POST /v1/memories`, `POST /v1/search`, etc.; see [API Reference](API_REFERENCE.md)).

---

## 6. Worked Example — Planned Third-Party Plugin API

> [!NOTE]
> `helix.plugins` entry-point loading, `HELIX_PLUGIN_API` negotiation, and `helix daemon restart` shown below are a **target plugin contract** and are not shipped yet.

A minimal third-party embedder.

**`pyproject.toml`**

```toml
[project]
name = "helix-cohere"
dependencies = ["helix-sdk>=1", "cohere"]

[project.entry-points."helix.embedders"]
cohere = "helix_cohere:CohereEmbedder"
```

**`helix_cohere/__init__.py`**

```python
from helix.plugins import Embedder, register   # stable plugin API (v1)
import cohere, os

class CohereEmbedder(Embedder):
    api_version = "1"                 # must match HELIX_PLUGIN_API
    name = "cohere"
    dim = 1024

    def __init__(self, config: dict):
        self._client = cohere.Client(os.environ["COHERE_API_KEY"])
        self._model = config.get("model", "embed-english-v3.0")

    def embed(self, texts: list[str]) -> list[list[float]]:
        resp = self._client.embed(texts=texts, model=self._model,
                                  input_type="search_document")
        return resp.embeddings

register(CohereEmbedder)              # optional explicit registration
```

**Enable it**

```toml
embedder = "cohere"
[embedder.cohere]
model = "embed-english-v3.0"
```

```bash
pip install helix-cohere
helix doctor          # validates api_version, dim, env vars, round-trip embed
helix daemon restart
```

`helix doctor` rejects plugins whose `api_version` doesn't match the daemon's `HELIX_PLUGIN_API`, whose declared `dim` disagrees with a probe, or that touch the network when telemetry/offline mode forbids it.

---

## 7. Stability & Compatibility Policy

- **Plugin API is versioned** (`HELIX_PLUGIN_API`). Within a major version, interfaces are **additive-only**: new optional methods get safe defaults; existing signatures never change meaning.
- **Capability negotiation.** A plugin declares `api_version`; the daemon refuses to load mismatched majors rather than failing mysteriously at runtime.
- **Defaults stay `$0` and local.** A plugin that requires the network must declare `requires_network = True`; in offline/telemetry-off mode the daemon **will not load it** unless explicitly allowed.
- **Stores are forward-only.** The store interface (ADR-018) gains capabilities additively; migrations are one-way and re-use stable IDs so the graph survives.
- **Secrets stay in env.** Plugins read credentials from environment variables only; config and logs never carry keys (enforced by the `Redactor`; see [Observability](OBSERVABILITY.md) and [Security Model](SECURITY_MODEL.md)).

---

## Sources

- Supermemory OpenAI-compatible memory router (base-URL swap, `x-api-key`) — https://supermemory.ai/docs/memory-router/overview
- Mem0 open-source REST API — https://docs.mem0.ai/open-source/features/rest-api
- MCP client config dialects (mcpServers / servers / context_servers / TOML; tool caps) — https://modelcontextprotocol.io/specification/2025-06-18/basic/transports

**See also:** [API Reference](API_REFERENCE.md) · [TSD](TSD.md) · [MCP Integration](MCP_INTEGRATION.md) · [Observability](OBSERVABILITY.md) · [Security Model](SECURITY_MODEL.md) · [Decisions](https://github.com/algoAkshay/helix/blob/main/DECISIONS.md)
