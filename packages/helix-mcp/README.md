# helix-mcp

Each stdio client runs a server against a local SQLite database. Live validation
covered Codex and the Python MCP SDK. Other client configuration templates do
not establish live compatibility.

Run it (installed): `helix-mcp serve --stdio`. From source: `python -m helix_mcp.server`.
Wire it into an agent with `helix connect <agent>` (Claude Code / Cursor / Windsurf / VS Code /
Gemini / Zed / Codex). Tools/resources are documented in
[`docs/MCP_INTEGRATION.md`](../../docs/MCP_INTEGRATION.md). The surface is intentionally small
and versioned; growing it requires an ADR ([ADR-003](../../DECISIONS.md)). Thin front-end over
[`helix-core`](../helix-core).
