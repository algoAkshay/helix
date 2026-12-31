# Examples

## Three-minute walkthrough

[Install the packages](../docs/INSTALL.md) first. From the repository root, run
one of these commands. Activation is optional when calling the interpreter directly.

**PowerShell**

```powershell
.\.venv\Scripts\python.exe .\examples\demo_session.py
```

**Linux or macOS**

```bash
.venv/bin/python examples/demo_session.py
```

With the environment active, the existing wrappers also work as
`./examples/demo_session.ps1` (where permitted) or `bash examples/demo_session.sh`.

1. **Write and recall.** The CLI initializes an empty SQLite database, saves the
   Postgres decision under `project:billing` and searches for billing.
2. **Change clients.** A Python MCP client launches an independent stdio server.
   Its first search reads the CLI decision. A replacement write returns `SUPERSEDE`.
3. **Check history.** Search returns only the MySQL decision. Fetching the old ID
   shows `superseded` and a validity end time. The CLI timeline shows both values.
4. **Check portability.** The demo exports a signed, encrypted snapshot and checks
   its signature and ciphertext hash. Expect two valid results.

The steps run automatically. Pause on each result when walking through the output.
The script uses a temporary working directory and `HELIX_HOME`, with
`HELIX_EMBEDDINGS_PROVIDER=hashing`, `HELIX_LLM_PROVIDER=none` and
`HELIX_DISABLE_NUMPY=1`. It generates a disposable passphrase, removes the temporary
files on exit and never registers a client. No running database service is required.

## Other recipes

| Recipe | Shows |
|---|---|
| [`quickstart.py`](quickstart.py) | Remember + recall via the Python SDK (local, free, offline) |
| [`transfer.py`](transfer.py) | The portable `.dna`: export → verify → import → recall elsewhere |
| [`team_sync.py`](team_sync.py) | Encrypted team sync: push, then pull + merge (backend sees only ciphertext) |
| [`eval.py`](eval.py) | Recall precision/recall@k, MRR, and latency on the built-in coding benchmark |

Preview a configuration with `helix connect <agent> --print` (see
[`docs/MCP_INTEGRATION.md`](../docs/MCP_INTEGRATION.md)). Status: [`ROADMAP.md`](../ROADMAP.md).
