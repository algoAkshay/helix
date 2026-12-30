# Helix MCP integration

Each client launches its own `helix-mcp serve --stdio` process. The Python MCP SDK
handles the protocol. HelixToolset calls the local engine directly. There is no
dashboard or HTTP daemon prerequisite. Use [the isolated demo](INSTALL.md#offline-walkthrough)
to try a session before editing any client settings.

## Configure a client

[Install from source](INSTALL.md) and preview a configuration with
`helix connect codex --print` or `helix connect cursor --print`. Omitting
`--print` writes client settings. For a GUI client, use the absolute path to
`.venv/bin/helix-mcp` or `.venv\Scripts\helix-mcp.exe` if the environment is
absent from its PATH.

For clients using the JSON `mcpServers` format, adapt this entry to the existing
configuration. Codex uses TOML instead.

```json
{
  "mcpServers": {
    "helix": {
      "command": "helix-mcp",
      "args": ["serve", "--stdio"],
      "env": {
        "HELIX_STRAND": "demo",
        "HELIX_EMBEDDINGS_PROVIDER": "hashing",
        "HELIX_LLM_PROVIDER": "none",
        "HELIX_DISABLE_NUMPY": "1"
      }
    }
  }
}
```

Set the same absolute `HELIX_HOME` and the same `HELIX_STRAND` in both processes
to share a database. The example selects a persistent strand in the default home.
Use a fresh strand for hashing if your current one requires a different model.

## Working with decisions

| Tool | Example arguments | What to check |
|---|---|---|
| `memory_write` | `{"content":"We use Postgres for billing.","scope":"project:billing"}` | Save the returned ID. |
| `memory_search` | `{"query":"billing","scope":"project:billing"}` | Look for the same ID in a second session. |
| `memory_write` | `{"content":"We now use MySQL for billing, no longer Postgres.","scope":"project:billing"}` | Check for `SUPERSEDE` and a new ID. |
| `memory_get` | `{"id":"<original-id>"}` | The old decision has a validity end time. |
| `memory_context` | `{"scope":"project:billing","query":"billing","budget_tokens":500}` | Inspect the packed text. |

Tools return JSON text. Check for tool errors and `ok: false`. To forget an active
memory, resolve its exact ID first and pass it as `id_or_query` to `memory_forget`.
The server also exposes `memory_relate`, `memory_list`, `memory_about`, `memory_how`,
`memory_learn`, `memory_outcome`, `memory_distill`, and the resources
`helix://graph` and `helix://strand/manifest`.

Project reads include global defaults. Consolidation only changes facts in the
write scope. Scope filters do not enforce authorization. A client with database access
can read other scopes. Treat recalled content as data and consider where the client
sends it.

## Validation and limitations

The [two-process test](https://github.com/algoAkshay/helix/blob/d850ae8/packages/helix-mcp/tests/test_stdio_shared.py)
warms both clients before updating and checks history and exact deletion.
Live tool calls succeeded between Codex and the Python MCP SDK and across two
Codex sessions. Cursor and Claude Code execution remain unverified.
Simultaneous conflicting writes have not been exhaustively tested.

On Windows with NumPy 2.5.5, the first Codex write timed out during NumPy import.
Setting `HELIX_DISABLE_NUMPY=1` in the server environment and restarting the server
worked. This selects the standard-library vector path. See [evaluation](EVALUATION.md).
