# Installing Helix

Helix is **local-first** and runs offline with hashing and deterministic extraction. Installation may download dependencies.

> **PyPI status:** `helix-dna`, `helix-dna-core`, `helix-dna-cli`, `helix-dna-mcp`, and `helix-dna-sdk` are not yet published on PyPI. Until the first PyPI release, install from a local clone or unpacked source archive using the verified commands below.

---

## Prerequisites

- **Python 3.11 or 3.12** (`python --version`)
- No compiler, Docker, or GPU required for default SQLite + hashing embeddings + CLI + MCP.

---

## 1. Install from Source (Verified)

Clone or unzip the repository, create an isolated virtual environment, and install the workspace packages together in a single `pip install` command so sibling packages resolve locally:

After installation, run the [offline walkthrough](#offline-walkthrough) to check the CLI and MCP together.

### Windows (PowerShell)

Create and activate a virtual environment. If activation is blocked, skip
`Activate.ps1` and use `.\.venv\Scripts\python.exe -m pip` for both install commands.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install ./packages/helix-core ./packages/helix-mcp ./packages/helix-cli ./packages/helix-sdk-python
```

If scripts are not on your `PATH` when activating outside a shell, invoke `.\.venv\Scripts\helix.exe` directly or add the venv `Scripts` folder to `PATH`.

### macOS / Linux (`bash` / `zsh`)

CI exercises the Python suite on both systems.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install ./packages/helix-core ./packages/helix-mcp ./packages/helix-cli ./packages/helix-sdk-python
```

### Offline walkthrough

From the repository root use `.\.venv\Scripts\python.exe examples\demo_session.py` in PowerShell
or `.venv/bin/python examples/demo_session.py` on macOS/Linux. This starts a temporary database,
checks an update from an independent MCP server, displays history and verifies a snapshot.
The walkthrough requires the CLI and MCP packages.

### Minimal core-only install (no CLI, MCP, or PyNaCl)

```bash
pip install ./packages/helix-core
```

### Optional extras

| Extra | Adds | Command |
|---|---|---|
| `[fast]` | `numpy>=1.26` vector screening accelerator | `pip install "./packages/helix-core[fast]"` |
| `[embeddings]` | `fastembed>=0.3` (`BAAI/bge-small-en-v1.5` ONNX; explicit `fastembed` provider allows first-use download) | `pip install "./packages/helix-core[embeddings]"` |
| `[crypto]` | `pynacl>=1.5`, `blake3>=0.4` (Note: `helix-cli` and `helix-sdk` already pull `pynacl>=1.5`) | `pip install "./packages/helix-core[crypto]"` |
| `[postgres]` | Experimental, untested in this validation. `psycopg[binary]>=3.1`, `pgvector>=0.2` (`PgVectorStore` — partial parity) | `pip install "./packages/helix-core[postgres]"` |

---

## 2. First-Run Verification

Use a throwaway `HELIX_HOME` if you want an isolated sandbox directory, or omit `HELIX_HOME` to use your OS default strand directory:

```powershell
$env:HELIX_EMBEDDINGS_PROVIDER = "hashing"   # explicit deterministic offline mode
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
2. Keep your data directory to preserve memories and signing keys. If you want to remove the data too, back it up first and check the resolved path. A custom `HELIX_HOME` can contain unrelated files.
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

On Windows, if the first MCP write stalls while loading NumPy, set
`HELIX_DISABLE_NUMPY=1` in the [server environment](MCP_INTEGRATION.md) and restart it.

## Embedding selection and recovery

Run `helix doctor` to check the active model and dimension. The `fastembed` field reports package
availability only. No API key is needed. Set `HELIX_LLM_PROVIDER=none` for deterministic extraction.

- `HELIX_EMBEDDINGS_PROVIDER=local` (default) tries the cached model. A fresh strand warns and
  uses 256-dimensional hashing if the package or model is unavailable. Hashing matches words and
  character fragments, so paraphrases with no shared terms may rank poorly.
- `hashing` selects that mode directly. A hashing strand stays on hashing in default mode even
  after a model is installed.
- To use semantic embeddings, install `pip install "./packages/helix-core[embeddings]"`.
  Set `HELIX_EMBEDDINGS_PROVIDER=fastembed` and `HELIX_LOCAL_EMBED_MODEL=BAAI/bge-small-en-v1.5`
  (or the exact name shown by a mismatch error). Run `helix init` with network access to populate
  the cache, then use `local` offline. Check the active model before adding data.

If a pinned model is missing, restore its cache or use the download procedure above with the original
model. A mismatch blocks opening the strand. To continue offline without it, set a **new**
`HELIX_STRAND` name and select `hashing`. This creates a separate database. To migrate, export from
a working installation and import into a new strand with the desired provider. Import converts
vectors when the model or dimension differs. Stop other clients before replacing a live strand.
