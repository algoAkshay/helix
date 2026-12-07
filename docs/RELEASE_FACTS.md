# Helix Release Facts (Website Source of Truth)

**Version:** `0.1.1-alpha` (`helix-dna*` Python packages `0.1.1`, `@helix-dna/sdk` `0.1.0`)
**Status:** Pre-website local verification complete; not yet published to PyPI or npm.

Only verified behavior, exact commands, and captured outputs appear in this file.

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

*(Note: After the first PyPI release, the planned install command will be `pip install helix-dna`. All five PyPI names — `helix-dna`, `helix-dna-core`, `helix-dna-cli`, `helix-dna-mcp`, `helix-dna-sdk` — and npm `@helix-dna/sdk` returned HTTP 404 / E404 free as of this audit.)*

---

## 2. Verified First-Run Session & Captured Output

Run with `HELIX_EMBEDDINGS_PROVIDER=hashing` and a throwaway `HELIX_HOME` (`examples/demo_session.ps1`, `exit 0`):

```text
=== 1. helix init (HELIX_HOME=C:\Users\LENOVO\AppData\Local\Temp\helix_demo_a7cbab83) ===
Helix strand ready
  strand:
C:\Users\LENOVO\AppData\Local\Temp\helix_demo_a7cbab83\default.helix.db
  embeddings: helix-hashing-v1-256 (256d)
  memories:   0

=== 2. helix add (initial facts) ===
  ADD fact_we-use-postgres-for-billing_m996a2zhrf28
  ADD fact_all-rest-api-errors-use-rfc_m996a3z36ya2

=== 3. helix search ===
┏━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ score ┃ type     ┃ memory                                                 ┃
┡━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│  0.63 │ fact     │ We use Postgres for billing.                           │
│  0.37 │ fact     │ All REST API errors use RFC-7807 JSON problem details. │
└───────┴──────────┴────────────────────────────────────────────────────────┘

=== 4. helix add (explicit replacement -> SUPERSEDE) ===
  SUPERSEDE fact_we-now-use-mysql-for-billing_m996a5vdvgq3

=== 5. helix search (after supersede) ===
┏━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ score ┃ type     ┃ memory                                                 ┃
┡━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│  0.59 │ fact     │ We now use MySQL for billing, no longer Postgres.      │
│  0.37 │ fact     │ All REST API errors use RFC-7807 JSON problem details. │
└───────┴──────────┴────────────────────────────────────────────────────────┘

=== 6. helix export + verify ===
exported ->
C:\Users\LENOVO\AppData\Local\Temp\helix_demo_a7cbab83\demo-brain.dna
  version 1 · 2 memories · 4 edges
  merkle bb75da850d5ad388…  signed by 4c25344b2d649b78…
signature: valid   integrity hash: valid
signed by: 4c25344b2d649b783924a5b6fc96ccd8fddd2cafb6f595c724b3797d23005778
```

---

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

## 4. Supported MCP Agents (`helix connect`)

| Agent | Target Config Path (from `connect.py`) | Key / Format | Verification Status |
|---|---|---|---|
| `claude-code` | `~/.claude.json` | `mcpServers` (JSON) | Tested against temp `home` & `--path` |
| `cursor` | `~/.cursor/mcp.json` | `mcpServers` (JSON) | Tested against temp `home` & `--path` |
| `claude-desktop` | Windows `%HOME%\AppData\Roaming\Claude\claude_desktop_config.json`; macOS `~/Library/Application Support/Claude/claude_desktop_config.json`; Linux `~/.config/Claude/claude_desktop_config.json` | `mcpServers` (JSON) | Path unit-tested; live desktop app NOT tested |
| `windsurf` | `~/.codeium/windsurf/mcp_config.json` | `mcpServers` (JSON) | Config format in code; live IDE NOT tested |
| `vscode` | `.vscode/mcp.json` (`type: "stdio"`) | `servers` (JSON) | Dialect unit-tested; live IDE NOT tested |
| `gemini` | `~/.gemini/settings.json` | `mcpServers` (JSON) | Config format in code; live CLI NOT tested |
| `zed` | `~/.config/zed/settings.json` | `context_servers` (JSON) | Dialect unit-tested; live editor NOT tested |
| `codex` | `~/.codex/config.toml` | `mcp_servers` (TOML) | Dialect unit-tested; live CLI NOT tested |
| Custom (`--path`) | User path (`--key` default `mcpServers`) | JSON | Tested with sibling preservation + `.bak` backup |

*Safety behavior:* Existing valid configs are merged (preserving sibling keys) and backed up to `<filename>.bak` before overwriting; unparseable JSON/JSONC files raise `ValueError` instead of wiping user files. There is no built-in `disconnect` command yet.

---

## 5. Default Data Paths & Privacy Summary

- **Override:** `HELIX_HOME`
- **Windows:** `%APPDATA%\helix`
- **Linux:** `$XDG_DATA_HOME/helix` or `~/.local/share/helix`
- **macOS:** `$XDG_DATA_HOME/helix` if set, otherwise `~/.local/share/helix`
- **Default local stack:** `HashingEmbedder` + deterministic heuristic extractor + `SqliteStore` (`default.helix.db`) — **zero network calls** (verified with `socket.socket` and `urllib.request.urlopen` monkeypatched to raise). `HELIX_TELEMETRY` defaults to `"off"` with no telemetry endpoint in code.
- **Opt-in network paths only:** `GeminiProvider` / `OpenAIProvider` (`HELIX_LLM_PROVIDER` + API key), `OllamaProvider` (localhost `127.0.0.1:11434`), `fastembed` (`[embeddings]` first model fetch), `HttpBackend` / `S3Backend` (`helix push`/`pull`), `PgVectorStore` (`[postgres]`), `daemon` (`127.0.0.1:8787`), `relay` (`127.0.0.1:8788`). Full table in [`PRIVACY.md`](PRIVACY.md).

---

## 6. Verified Limitations & Untested Areas

- **Not yet published:** PyPI (`helix-dna*`) and npm (`@helix-dna/sdk`) packages are built locally (`twine check` PASSED) but not published.
- **Test host scope:** Verified on Windows 11 (`Python 3.12.1`) using the deterministic `hashing` embedder. Live macOS, Linux, Python 3.11, and GitHub-hosted Actions CI were **not** executed locally.
- **`fastembed`:** Excluded from test runs (`test_polish.py:120,130` skipped); semantic embedding quality with `bge-small` is unverified here.
- **Optional external services:** `PgVectorStore` is experimental/partial (`test_store_protocol.py:21` skipped without `HELIX_TEST_PG_DSN`); `S3Backend` is mocked-tested only.
- **UIs & IDE extensions:** `apps/dashboard` React app is scaffolded (`vite build` passes); `editors/vscode` compiles (`tsc`) and `apps/browser-extension` passes `node --check`, with no live browser or VS Code host runtime tests run.
