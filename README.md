<div align="center">

<img src="assets/banner.svg" alt="Helix — take your AI's memory anywhere" width="760">

### Take your AI's memory anywhere.

Shared memory for coding agents, stored on your machine and owned by you.

[![Visit Website](https://img.shields.io/badge/Visit_Website-F5A524?style=for-the-badge)](https://helix-site.algoakshay.workers.dev/)

![status](https://img.shields.io/badge/status-alpha-yellow)
![license](https://img.shields.io/badge/license-Apache--2.0-blue)
![python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-blue)
![mcp](https://img.shields.io/badge/MCP-compatible-brightgreen)

</div>

---

## 🤔 Why Helix

AI coding tools lose what you told them when a session ends. Switch editors and you explain your stack, style and past decisions all over again.

Helix stores decisions once and makes them available to the CLI and MCP clients.
When billing moves from Postgres to MySQL, a search can return the current decision
while the timeline still shows what changed. Project scopes keep unrelated decisions
apart and let projects inherit global preferences.

## ✨ What you get

<table>
  <tr>
    <td>🔌 <strong>Works across agents</strong><br>Share one memory across coding tools over MCP.</td>
    <td>💻 <strong>Stays on your machine</strong><br>Stored locally, with no account required.</td>
    <td>✏️ <strong>Manage memories</strong><br>Inspect history and forget active memories by ID.</td>
  </tr>
  <tr>
    <td>🧬 <strong>Portable .dna file</strong><br>Export a signed, encrypted snapshot and move it anywhere.</td>
    <td>⏪ <strong>History and rollback</strong><br>See how facts changed and restore an earlier export.</td>
    <td>💸 <strong>Free by default</strong><br>Runs offline with no API key.</td>
  </tr>
</table>

## ⚙️ How it works

```text
Coding client ── MCP over stdio ──┐
CLI / Python SDK ─────────────────┼── Python engine ── SQLite (facts, vectors, graph, history)
TypeScript SDK ── local HTTP API ─┘                         ↕ export / import
                                                     .dna snapshot
```

The engine redacts sensitive patterns, extracts facts and compares each write with
existing facts in the same scope. Search combines keyword and vector ranks with
graph neighbors, then packs selected results into a context budget on request.

The default local provider tries cached weights and falls back to offline hashing on a
new database. No model key is required. Protect the working SQLite file with local
access controls. Encryption applies to the exported snapshot. Connected agents and
optional remote providers can send content off-device.

## 🚀 Quick start

Use Python 3.11 or 3.12 and a [virtual environment](docs/INSTALL.md).
Install from source for the 0.1.1 preview.

```sh
git clone --branch stabilize/0.1.1 https://github.com/algoAkshay/helix.git
cd helix
```

Create and activate a virtual environment. If PowerShell blocks activation, follow the
[installation guide](docs/INSTALL.md) to run the virtual environment’s Python directly.

**PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Linux or macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Both platforms**

```sh
python -m pip install ./packages/helix-core ./packages/helix-mcp ./packages/helix-cli ./packages/helix-sdk-python
python examples/demo_session.py
```

The [demo](examples/README.md)
uses a temporary database. To keep your own decisions, run these commands in your normal environment.

```sh
helix init
helix add "We use Postgres for billing." --scope project:billing
helix search "billing database" --scope project:billing
helix timeline billing
```

## 📊 Local measurements

On 42 synthetic facts and 30 labeled queries, hybrid FTS5 achieved **93.3% Recall@5**
and **0.917 MRR**. Precision was lower than keyword search (19.3% vs 71.1%).
A separate 1,000-write SQLite run measured **4.678 ms median** and **15.663 ms p95**
across 50 queries. See [evaluation and reproduction steps](docs/EVALUATION.md) for
hardware, scoring and limitations.

## 🤝 MCP client configuration

Run `helix connect codex --print` to preview a configuration without writing it.
Clients can launch `helix-mcp serve --stdio` using the executable in the virtual
environment. See [MCP setup](docs/MCP_INTEGRATION.md) for the shared database settings.

The badges below indicate configuration support. Live testing covered Codex sessions
and the Python MCP SDK. Cursor and Claude Code tool execution remain unverified.
On Windows, set `HELIX_DISABLE_NUMPY=1` in the server environment if the first write stalls.

![Claude Code](https://img.shields.io/badge/Claude_Code-262A33?style=flat-square)
![Claude Desktop](https://img.shields.io/badge/Claude_Desktop-262A33?style=flat-square)
![Cursor](https://img.shields.io/badge/Cursor-262A33?style=flat-square)
![Windsurf](https://img.shields.io/badge/Windsurf-262A33?style=flat-square)
![VS Code](https://img.shields.io/badge/VS_Code-262A33?style=flat-square)
![Gemini CLI](https://img.shields.io/badge/Gemini_CLI-262A33?style=flat-square)
![Zed](https://img.shields.io/badge/Zed-262A33?style=flat-square)
![Codex](https://img.shields.io/badge/Codex-262A33?style=flat-square)

---

<div align="center">

[Website](https://helix-site.algoakshay.workers.dev/) · [Install Guide](docs/INSTALL.md) · [Contributing](CONTRIBUTING.md) · [License](LICENSE)

</div>
