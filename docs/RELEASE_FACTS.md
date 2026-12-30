# Helix Release Facts (Website Source of Truth)

**Version:** `0.1.1-alpha` (`helix-dna*` Python packages `0.1.1`, `@helix-dna/sdk` `0.1.0`)
**Status:** Pre-website local verification complete; not yet published to PyPI or npm.

This page preserves earlier installation and CLI captures. See [evaluation](EVALUATION.md)
and [MCP setup](MCP_INTEGRATION.md) for the 0.1.1 stabilization results.

---

## 1. Verified Install Commands (Pre-PyPI)

From a repository checkout or unpacked source ZIP (`Python 3.11` or `3.12`, no `.git` directory required):

```powershell
# Windows PowerShell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install ./packages/helix-core ./packages/helix-mcp ./packages/helix-cli ./packages/helix-sdk-python
```

Bare zero-dependency core only:

```powershell
pip install ./packages/helix-core
```


---

## 2. First-run session

The [isolated walkthrough](INSTALL.md#offline-walkthrough) now uses one temporary database
for CLI and MCP. It checks a superseded decision and verifies a portable snapshot.

## 3. Real CLI `--version` & `--help`

```text
$ helix --version
helix-dna-cli 0.1.1

$ helix-mcp --version
helix-dna-mcp 0.1.1

$ helix-mcp --help
usage: helix-mcp [serve] [--stdio | --http] [--help] [--version]

Helix MCP server (stdio is the default transport).
  --stdio      Run MCP over stdin/stdout (default)
  --http       Run MCP over streamable HTTP
  -h, --help   Show this help message and exit
  --version    Show helix-dna-mcp version and exit
```

`helix --help` lists `58` commands (`init`, `add`, `ingest`, `repo`, `export-portable`, `conform`, `export-md`, `search`, `list`, `context`, `forget`, `relate`, `maintain`, `purge`, `reflect`, `connect`, `dashboard`, `relay`, `eval`, `doctor`, `status`, `export`, `verify`, `import`, `merge`, `diff`, `rollback`, `push`, `pull`, `about`, `conflicts`, `review`, `erase`, `sleep`, `savings`, `analytics`, `share`, `import-share`, `propose`, `handoff`, `sign`, `verify-facts`, `audit`, `review-incoming`, `approve`, `dsar`, `capeval`, `eval-evolution`, `learn`, `proactive`, `themes`, `changes`, `how`, `outcome`, `compounding`, `timeline`, `distill`, `log`).

MCP `tools/list` (`helix-mcp serve --stdio`) exposes **12 tools**:
`memory_search`, `memory_context`, `memory_write`, `memory_get`, `memory_forget`, `memory_relate`, `memory_list`, `memory_about`, `memory_how`, `memory_learn`, `memory_outcome`, `memory_distill`.

---

## 4. MCP configuration targets (`helix connect`)

| Agent | Target Config Path (from `connect.py`) | Key / Format | Verification Status |
|---|---|---|---|
| `claude-code` | `~/.claude.json` | `mcpServers` (JSON) | Temporary configuration tested only |
| `cursor` | `~/.cursor/mcp.json` | `mcpServers` (JSON) | Temporary configuration tested only |
| `claude-desktop` | Windows `%HOME%\AppData\Roaming\Claude\claude_desktop_config.json`; macOS `~/Library/Application Support/Claude/claude_desktop_config.json`; Linux `~/.config/Claude/claude_desktop_config.json` | `mcpServers` (JSON) | Path unit-tested; live desktop app NOT tested |
| `windsurf` | `~/.codeium/windsurf/mcp_config.json` | `mcpServers` (JSON) | Config format in code; live IDE NOT tested |
| `vscode` | `.vscode/mcp.json` (`type: "stdio"`) | `servers` (JSON) | Dialect unit-tested; live IDE NOT tested |
| `gemini` | `~/.gemini/settings.json` | `mcpServers` (JSON) | Config format in code; live CLI NOT tested |
| `zed` | `~/.config/zed/settings.json` | `context_servers` (JSON) | Dialect unit-tested; live editor NOT tested |
| `codex` | `~/.codex/config.toml` | `mcp_servers` (TOML) | Codex app-server tool calls verified |
| Custom (`--path`) | User path (`--key` default `mcpServers`) | JSON | Tested with sibling preservation + `.bak` backup |

*Safety behavior:* Existing valid configs are merged (preserving sibling keys) and backed up to `<filename>.bak` before overwriting; unparseable JSON/JSONC files raise `ValueError` instead of wiping user files. There is no built-in `disconnect` command yet.

---

## 5. Default Data Paths & Privacy Summary

- **Override:** `HELIX_HOME`
- **Windows:** `%APPDATA%\helix`
- **Linux:** `$XDG_DATA_HOME/helix` or `~/.local/share/helix`
- **macOS:** `$XDG_DATA_HOME/helix` if set, otherwise `~/.local/share/helix`
- **Explicit offline configuration:** `HashingEmbedder` + deterministic heuristic extractor + `SqliteStore` (`default.helix.db`) — **zero network calls** (verified with `socket.socket` and `urllib.request.urlopen` monkeypatched to raise). `HELIX_TELEMETRY` defaults to `"off"` with no telemetry endpoint in code.
- **Opt-in network paths only:** `GeminiProvider` / `OpenAIProvider` (`HELIX_LLM_PROVIDER` + API key), `OllamaProvider` (localhost `127.0.0.1:11434`), `fastembed` (`[embeddings]` first model fetch), `HttpBackend` / `S3Backend` (`helix push`/`pull`), `PgVectorStore` (`[postgres]`), `daemon` (`127.0.0.1:8787`), `relay` (`127.0.0.1:8788`). Full table in [`PRIVACY.md`](PRIVACY.md).

---

## 6. Verified Limitations & Untested Areas

- The five Python wheels and five source distributions passed `twine check --strict`. Use source installation for this preview.
- Local validation used Windows 11 and Python 3.12.1. CI passed on Linux, Windows and macOS with Python 3.11 and 3.12.
- The local provider attempts cached weights before falling back to hashing for new strands. FastEmbed quality remains unverified because weights were unavailable.
- **Optional external services:** `PgVectorStore` is experimental/partial (`test_store_protocol.py:21` skipped without `HELIX_TEST_PG_DSN`); `S3Backend` is mocked-tested only.
- **UIs & IDE extensions:** `apps/dashboard` React app is scaffolded (`vite build` passes); `editors/vscode` compiles (`tsc`) and `apps/browser-extension` passes `node --check`, with no live browser or VS Code host runtime tests run.
