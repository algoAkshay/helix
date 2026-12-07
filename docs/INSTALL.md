# Installing Helix

Helix is **local-first** and runs **$0 and offline by default** with zero cloud keys and zero telemetry.

> **PyPI status:** `helix-dna`, `helix-dna-core`, `helix-dna-cli`, `helix-dna-mcp`, and `helix-dna-sdk` are not yet published on PyPI. Until the first PyPI release, install from a local clone or unpacked source archive using the verified commands below.

---

## Prerequisites

- **Python 3.11 or 3.12** (`python --version`)
- No compiler, Docker, or GPU required for default SQLite + hashing embeddings + CLI + MCP.

---

## 1. Install from Source (Verified)

Clone or unzip the repository, create an isolated virtual environment, and install the workspace packages together in a single `pip install` command so sibling packages resolve locally:

### Windows (PowerShell)

If PowerShell blocks `Activate.ps1` with `PSSecurityException` / execution policy error, run once for your user account:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Then create and activate a virtual environment and install Helix:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install ./packages/helix-core ./packages/helix-mcp ./packages/helix-cli ./packages/helix-sdk-python
```

If scripts are not on your `PATH` when activating outside a shell, invoke `.\.venv\Scripts\helix.exe` directly or add the venv `Scripts` folder to `PATH`.

### macOS / Linux (`bash` / `zsh`)

*(Note: macOS and Linux runtime steps follow standard Python venv conventions and were not executed live on this Windows verification host; GitHub-hosted CI matrices cover Linux, Windows, and macOS once enabled.)*

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install ./packages/helix-core ./packages/helix-mcp ./packages/helix-cli ./packages/helix-sdk-python
```

### Minimal core-only install (no CLI, MCP, or PyNaCl)

```bash
pip install ./packages/helix-core
```

### Optional extras

| Extra | Adds | Command |
|---|---|---|
| `[fast]` | `numpy>=1.26` vector screening accelerator | `pip install "./packages/helix-core[fast]"` |
| `[embeddings]` | `fastembed>=0.3` (`BAAI/bge-small-en-v1.5` ONNX; downloads model on first use) | `pip install "./packages/helix-core[embeddings]"` |
| `[crypto]` | `pynacl>=1.5`, `blake3>=0.4` (Note: `helix-cli` and `helix-sdk` already pull `pynacl>=1.5`) | `pip install "./packages/helix-core[crypto]"` |
| `[postgres]` | Experimental `psycopg[binary]>=3.1`, `pgvector>=0.2` (`PgVectorStore` — partial parity) | `pip install "./packages/helix-core[postgres]"` |

### After the first PyPI release

Once published to PyPI (not live yet):

```bash
pip install helix-dna            # or: pipx install helix-dna
```

---

## 2. First-Run Verification

Use a throwaway `HELIX_HOME` if you want an isolated sandbox directory, or omit `HELIX_HOME` to use your OS default strand directory:

```powershell
$env:HELIX_EMBEDDINGS_PROVIDER = "hashing"   # optional; avoids downloading fastembed if installed
helix --version
helix-mcp --version
helix init
helix add "We chose SQLite + FTS5 for local storage." --scope project:app
helix search "local storage" --scope project:app
```

Expected output from a verified fresh Windows venv (`Python 3.12.1`):

```text
helix-dna-cli 0.1.1
helix-dna-mcp 0.1.1
ADD deci_we-chose-sqlite-fts5-for-local_m995zkbetg9m
┏━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ score ┃ type     ┃ memory                                    ┃
┡━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│  0.70 │ decision │ We chose SQLite + FTS5 for local storage. │
└───────┴──────────┴───────────────────────────────────────────┘
```

---

## 3. Where Data Lives & Uninstalling

Default data directory (`helix_core.config.default_home()`):
- **Override:** `$HELIX_HOME`
- **Windows:** `%APPDATA%\helix` (e.g. `C:\Users\<you>\AppData\Roaming\helix\default.helix.db`)
- **Linux:** `$XDG_DATA_HOME/helix` or `~/.local/share/helix`
- **macOS:** `$XDG_DATA_HOME/helix` if set, otherwise `~/.local/share/helix`

To uninstall cleanly:
1. Remove Python packages:
   ```bash
   pip uninstall -y helix-dna helix-dna-sdk helix-dna-cli helix-dna-mcp helix-dna-core
   ```
2. Delete the local data directory (`%APPDATA%\helix`, `~/.local/share/helix`, or `$HELIX_HOME`).
3. Remove the `"helix"` server entry from any connected agent config (for example `~/.claude.json`, `~/.cursor/mcp.json`, `.vscode/mcp.json`, or `~/.codex/config.toml`). Note: `helix connect` saves a `.bak` backup before modifying existing config files.

---

## 4. Troubleshooting (Verified Errors)

- **`.dna` export fails without PyNaCl (`helix-dna-core` bare install):**
  - Error: `RuntimeError: the .dna strand needs PyNaCl for encryption/signing — install helix-dna-core[crypto] (or pip install pynacl)`
  - Fix: `pip install "./packages/helix-core[crypto]"` (or `pip install pynacl`).
- **`helix verify` fails on a non-`.dna` or corrupt file:**
  - Error: `not a valid .dna strand: File is not a zip file` (or `Bad CRC-32 ...`) (`exit 1`).
  - Fix: Verify the file is an intact `.dna` zip exported by `helix export`.
- **`helix search` before `helix init`:**
  - Behavior: Exits `0` and prints `no matching memories` while initializing an empty strand database cleanly. Add a fact with `helix add "..."` first.
- **`helix connect <unknown>` fails:**
  - Error: `unknown agent '...'. Supported: claude-code, claude-desktop, codex, cursor, gemini, vscode, windsurf, zed (or pass --path)` (`exit 1`).
  - Fix: Use one of the 8 built-in names or pass `--path <config-file> --key <json-key>`.
- **`helix connect` refuses to modify a JSON file with comments / invalid JSON:**
  - Error: `cannot parse existing JSON in ... (comments/trailing commas or invalid JSON); back it up and merge the snippet from --print manually.` (`exit 1`).
  - Fix: Run `helix connect <agent> --print` and paste the printed JSON block manually into your JSONC/settings file so existing comments are preserved.
