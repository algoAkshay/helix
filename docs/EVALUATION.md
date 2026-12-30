# Helix 0.1.1 evaluation

These are measurements from [d850ae8](https://github.com/algoAkshay/helix/commit/d850ae8e14587f10b6f919d484771d66903966af).
They describe retrieval on small synthetic fixtures. They do not establish production latency,
agent task success, semantic model quality or a safe upper bound on database size.

## Environment and results

Windows 11 Home Single Language 10.0.26300, AMD Ryzen 7 5800H (8 cores, 16 logical processors), 15.86 GiB visible RAM. Python 3.12.1, SQLite 3.43.1, NumPy 2.5.5, helix-hashing-v1-256, LLM disabled. FastEmbed 0.9.1 could not load BAAI/bge-small-en-v1.5 from cache and fell back to hashing. No model weights downloaded. The FTS5 sanity and scale scripts explicitly force hashing.

| Run | Inputs / queries | P@5 | R@5 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| Core run_eval | 9 / 6 | .403 | 1.000 | .875 | .696 | 6.589 |
| examples/eval.py | same | .403 | 1.000 | .875 | 1.0 | 5.2 |
| CLI eval | same | .403 | 1.000 | .875 | .8 | 5.3 |
| Keyword FTS5 | 42 / 30 | .711 | .867 | .867 | — | — |
| Keyword LIKE | 42 / 30 | .621 | .867 | .867 | — | — |
| Vector only | 42 / 30 | .193 | .933 | .894 | — | — |
| Hybrid FTS5 | 42 / 30 | .193 | .933 | .917 | — | — |
| Hybrid LIKE | 42 / 30 | .200 | .967 | .907 | — | — |
| SQLite scale, k=8 | 1,000 writes / 50 | — | — | — | 4.678 | 15.663 |

Dashes indicate metrics the script does not produce. These are separate local runs on synthetic data. The first three rows reuse the same fixture. Precision divides matched results by the number actually returned up to five. The tiny benchmark has three independent cases with 4, 3 and 2 facts. Its p95 is the slowest of six calls. FTS5 ran 30 searches with zero fallbacks across three scopes. Hybrid FTS5 had the best MRR on that fixture, while hybrid LIKE had the best recall.

The scale run processed 392.38 write requests/s in 2.549 seconds with 851 adds, 107 updates, 20 supersessions and 22 no-ops. Some writes modify or reinforce existing records. Mean recall was 6.351 ms. Seed 42, default workload. Timing varies by machine and run.

## Scope, history and context

- The single isolated alpha/beta case returned Redis for alpha, excluding beta’s Memcached. Precision, recall and reciprocal rank were all 1.0. Five focused scope and budget tests passed, including inherited global reads and isolated writes.
- The capability evaluation reported 1.0 on secret blocking, PII blocking, stale detection, compounding lift and temporal catch. Inputs covered two secret examples, one PII example, three stale scenarios, two ranking scenarios and two temporal scenarios. The ranking check accepts an unchanged rank. The built-in temporal check accepts history evidence or prior text. Eight additional tests passed, including explicit superseded recall and history checks.
- Three evolution episodes scored 1.0 freshness, 1.0 skill reuse, 1.0 temporal accuracy and 0.8 average reliability. The built-in overall was 0.95.
- Query-specific Engine.context output at a budget of 1,500 tokens measured 264, 264, 264, 158, 158 and 48 characters, including formatting. Mean 192.7 characters. Line counts were 4, 4, 4, 3, 3 and 1. Helix estimates token cost from content length. No tokenizer count was measured.

## Scoring and interpretation

- The [FTS5 script](https://github.com/algoAkshay/helix/blob/d850ae8/tools/eval_fts5_sanity.py)
  compares returned IDs with labeled IDs. The [coding benchmark](https://github.com/algoAkshay/helix/blob/d850ae8/packages/helix-core/src/helix_core/eval.py)
  uses content matches. Both average per-query scores with equal weight.
- **Precision@5** divides the number of relevant hits among the first five by
  `max(1, number returned up to five)`. One relevant hit alone scores 1.0.
  That same hit with four distractors scores 0.2. An empty list scores zero.
  Keyword search can return short lists, so compare precision alongside coverage.
- **Recall@5** is the fraction of expected answers found in the first five.
  **MRR** averages the reciprocal of the first relevant rank, with zero for a miss.
  A rank-two hit contributes 0.5 even if other correct answers are missing.
- FTS5 favors exact terms. Hashing uses word and character overlap, so it can
  return more candidates but miss paraphrases. Hybrid FTS5 improved recall over
  keyword FTS5 by 6.6 percentage points at the cost of lower precision. It matched
  vector recall and improved first-hit rank on average. Hybrid LIKE recovered
  more gold IDs with slightly worse first-hit ranking than hybrid FTS5.
- The scale script fixes the clock and IDs, times each in-process `recall(k=8)`
  and divides input count by elapsed write time. It samples sorted latencies at
  zero-based index `round(p × (n − 1))` for p = 0.50 and 0.95. This excludes
  client startup and transport. SQLite scans candidate vectors, so larger scopes
  can cost more even with a warm cache.

### Earlier scale observations

An earlier Windows hashing run on 5,000 inputs and 50 queries recorded p95 of
99.239 ms with Python 3.12 stdlib and 151.874 ms with a simulated 3.11 fallback
(`_SUMPROD=None`). The latter exceeded the 150 ms design target. The earlier NumPy
three-run median p95 was 72.840 ms. These used different settings from the table.

## Validation boundaries

Stabilization recorded 393 Python passes, three optional skips and six TypeScript passes.
[All eight CI jobs passed](https://github.com/algoAkshay/helix/actions/runs/52773865246/attempts/2).
Two independent stdio servers shared SQLite. Codex exchanged updates with the Python
MCP SDK and two Codex sessions shared a decision. See [client limitations](MCP_INTEGRATION.md).
Simultaneous conflicting writes have limited coverage. PostgreSQL remains experimental
and was not exercised. No external leaderboard or production workload was evaluated.

## Reproduce

From a checkout with the [source installation](INSTALL.md) in `.venv`, use a fresh
PowerShell session. The recorded run had NumPy 2.5.5 installed and no
`HELIX_DISABLE_NUMPY` override. The test commands require pytest. The two scripts
under `tools` force hashing. The evaluations create temporary databases.

```powershell
$env:PYTHONPATH = (Get-Item packages/helix-core/src,packages/helix-cli/src,packages/helix-mcp/src).FullName -join ';'
$env:HELIX_HOME = Join-Path $env:TEMP ("helix-final-" + [guid]::NewGuid())
$env:HELIX_EMBEDDINGS_PROVIDER = 'hashing'
$env:HELIX_LLM_PROVIDER = 'none'
$env:HF_HUB_OFFLINE = '1'
$env:PYTHONUTF8 = '1'
$py = (Resolve-Path .venv/Scripts/python.exe).Path
& $py -c "import helix_core.eval as e,sqlite3,numpy;print(e.__file__,sqlite3.sqlite_version,numpy.__version__);print([(c.name,len(c.memories),len(c.queries)) for c in e.CODING_BENCHMARK]);print(e.run_eval(e.CODING_BENCHMARK,k=5));print(e.run_eval([e.CODING_BENCHMARK[-1]],k=5))"
& $py examples/eval.py
& $py -m helix_cli.main eval
& $py -m helix_cli.main capeval
& $py -m helix_cli.main eval-evolution --json
& $py tools/eval_fts5_sanity.py
& $py tools/bench_scale.py --n 1000 --queries 50 --seed 42 --json
& $py -m pytest -p no:cacheprovider packages/helix-mcp/tests/test_stdio_shared.py -v
@'
from helix_core.eval import CODING_BENCHMARK, Engine, Config
from pathlib import Path
from tempfile import TemporaryDirectory
with TemporaryDirectory() as d:
    for c in CODING_BENCHMARK:
        e=Engine(Config(home=Path(d),strand=c.name))
        for content,scope in c.memories: e.remember(content,scope=scope)
        for q in c.queries:
            s=e.context(scope=q.scope,query=q.query,budget_tokens=1500)
            print(c.name,len(s),s.count(chr(10))+bool(s))
            if c.name=='scope-isolation': print(s)
        e.close()
'@ | & $py -
& $py -m pytest -p no:cacheprovider packages/helix-core/tests/test_phase1.py::test_scope_isolation packages/helix-core/tests/test_supersede_replacement.py::test_write_scope_is_exact_but_recall_inherits_global packages/helix-core/tests/test_dashboard.py::test_context_scope_and_budget -v
& $py -m pytest -p no:cacheprovider packages/helix-core/tests/test_v3_temporal.py packages/helix-core/tests/test_supersede_replacement.py::test_history_of_shows_superseded_and_current packages/helix-core/tests/test_v3_experience.py::test_history_of_tracks_belief_changes -v
```

On macOS or Linux, activate the same installation and run the main measurements with:

```bash
source .venv/bin/activate
export HELIX_EMBEDDINGS_PROVIDER=hashing HELIX_LLM_PROVIDER=none HF_HUB_OFFLINE=1
python examples/eval.py
helix eval
helix capeval
helix eval-evolution --json
python tools/eval_fts5_sanity.py
python tools/bench_scale.py --n 1000 --queries 50 --seed 42 --json
```
