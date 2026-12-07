# Helix

### Take your AI's memory anywhere.

**A local-first, portable, git-like memory layer for every AI coding agent.**

Helix gives your AI a long-term memory that *belongs to you* — your preferences, projects,
decisions, and coding style — and lets you carry it across Claude Code, Cursor, Copilot,
Windsurf, ChatGPT, Gemini, and any MCP-compatible agent. One memory. Every agent. Owned by you.

It runs **$0 and offline by default**: a dependency-free core, an embedded vector + graph store
in one SQLite file, and a portable, signed, encrypted **`.dna`** strand you can `export`,
`import`, `merge`, and `push`/`pull` like code.

## Start here

- **Why & what** → [PRD](PRD.md), [Competitive Analysis](COMPETITIVE_ANALYSIS.md)
- **How it works** → [System Architecture](SYSTEM_ARCHITECTURE.md), [Technical Spec](TSD.md),
  [Memory Model](MEMORY_MODEL.md), [Retrieval](RETRIEVAL.md)
- **Portability** → [`.dna` Format](DNA_FORMAT.md), [Sync & Merge](SYNC.md)
- **Trust** → [Security Model](SECURITY_MODEL.md), [Privacy & Compliance](PRIVACY_COMPLIANCE.md)
- **The research behind it** → [Research Survey](RESEARCH.md)

The decision log (ADRs), roadmap, changelog, and source live in the
[GitHub repository](https://github.com/algoAkshay/helix).

!!! note "Status & deployment model"
    Alpha (`v0.1.1`). Core engine, CLI (`helix`), MCP server (`helix-mcp`), and `.dna` codec run
    locally on your machine over SQLite (`372 passed, 3 skipped` with `[fast]` `numpy`; `371 passed, 4 skipped`
    pure-stdlib; `5` mocked-`fetch` TypeScript SDK tests). Python packages are validated locally as
    wheels/sdists and configured for PyPI Trusted Publishing (not yet published to PyPI);
    optional Postgres (`PgVectorStore`) is experimental and S3 sync is mocked-tested only.

## Install & agent setup (verified from source / built wheels)

```bash
# Run from a local clone (no fastembed/numpy required)
pip install -e packages/helix-core -e packages/helix-mcp -e packages/helix-cli

# Or add fastembed (semantic embeddings) / [fast] (NumPy vector screening)
pip install "packages/helix-core[fast]"
```

Connect supported agents over MCP (`helix connect <agent>` supports `claude-code`, `claude-desktop`,
`cursor`, `windsurf`, `vscode`, `gemini`, `zed`, `codex`, or `--path` for custom clients):

```bash
helix init
helix connect cursor
```
