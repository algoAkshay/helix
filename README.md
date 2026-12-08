<div align="center">
 
<img src="assets/banner.svg" alt="Helix — take your AI's memory anywhere" width="760">
 
### Take your AI's memory anywhere.
 
One memory for every AI coding agent, stored on your machine and owned by you.
 
[![Visit Website](https://img.shields.io/badge/Visit_Website-F5A524?style=for-the-badge)](https://helix-site.algoakshay.workers.dev/)
 
![status](https://img.shields.io/badge/status-beta-yellow)
![license](https://img.shields.io/badge/license-Apache--2.0-blue)
![python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-blue)
![mcp](https://img.shields.io/badge/MCP-compatible-brightgreen)
 
</div>
 
---
 
## 🤔 Why Helix
 
AI coding tools lose what you told them when a session ends. Switch editors and you explain your stack, style and past decisions all over again.
 
**Helix keeps one shared memory on your computer that every compatible agent can read and update.**
 
## ✨ What you get
 
<table>
  <tr>
    <td>🔌 <strong>Works across agents</strong><br>Share one memory across coding tools over MCP.</td>
    <td>💻 <strong>Stays on your machine</strong><br>Stored locally, with no account required.</td>
    <td>✏️ <strong>Fully editable</strong><br>Inspect, update or erase any stored memory.</td>
  </tr>
  <tr>
    <td>🧬 <strong>Portable .dna file</strong><br>Export a signed, encrypted snapshot and move it anywhere.</td>
    <td>⏪ <strong>History and rollback</strong><br>See how facts changed and restore an earlier export.</td>
    <td>💸 <strong>Free by default</strong><br>Runs offline with no API key.</td>
  </tr>
</table>
 
## ⚙️ How it works
 
```text
  ┌──────────────┐     ┌──────────────┐     ┌──────────────┐
  │  Claude Code │     │    Cursor    │     │   VS Code    │
  └──────┬───────┘     └──────┬───────┘     └──────┬───────┘
         │  MCP               │  MCP               │  MCP
         └────────────────────┼────────────────────┘
                              ▼
                   ┌─────────────────────┐
                   │     Helix Engine    │
                   │ (runs on your box)  │
                   └──────────┬──────────┘
                              ▼
                     🧬  your-brain.dna
                  (signed · encrypted · versioned)
```
 
## 🚀 Quick start
 
> **Beta:** install from source. Helix is not on PyPI yet.
 
```bash
git clone https://github.com/algoAkshay/helix.git
cd helix
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install ./packages/helix-core ./packages/helix-mcp ./packages/helix-cli ./packages/helix-sdk-python
```
 
```bash
helix init                                  # create your memory
helix add "We use Postgres for billing."    # teach it something
helix search "billing database"             # recall it
helix connect cursor                        # plug in your agent
helix dashboard                             # browse in your browser
```
 
## 🤝 Works with
 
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
 
