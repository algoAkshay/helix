# Helix

### Take your AI's memory anywhere.

Helix stores project decisions and preferences in local SQLite. Search from the CLI
or an MCP client, inspect earlier decisions and export a signed, encrypted snapshot.
The offline hashing configuration works without an API key.

Start with [installation](INSTALL.md), [MCP setup](MCP_INTEGRATION.md) and
[measured results](EVALUATION.md). Version 0.1.1 is an alpha distributed from source.
PostgreSQL is experimental and live S3 sync was not tested. Design documents below
include proposals beyond the current implementation.

## Start here

- **Why & what** → [PRD](PRD.md), [Competitive Analysis](COMPETITIVE_ANALYSIS.md)
- **How it works** → [System Architecture](SYSTEM_ARCHITECTURE.md), [Technical Spec](TSD.md),
  [Memory Model](MEMORY_MODEL.md), [Retrieval](RETRIEVAL.md)
- **Portability** → [`.dna` Format](DNA_FORMAT.md), [Sync & Merge](SYNC.md)
- **Trust** → [Security Model](SECURITY_MODEL.md), [Privacy & Compliance](PRIVACY_COMPLIANCE.md)
- **The research behind it** → [Research Survey](RESEARCH.md)

The decision log (ADRs), roadmap, changelog, and source live in the
[GitHub repository](https://github.com/algoAkshay/helix).
