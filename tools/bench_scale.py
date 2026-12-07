"""Deterministic scale benchmark for Helix SQLite store performance (B1 / B5)."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import random
import statistics
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# Ensure repo-local helix_core works even without editable install in throwaway venvs.
_REPO_ROOT = Path(__file__).resolve().parents[1]
_CORE_SRC = _REPO_ROOT / "packages" / "helix-core" / "src"
if _CORE_SRC.exists() and str(_CORE_SRC) not in sys.path:
    sys.path.insert(0, str(_CORE_SRC))

SCOPES = ("global", "project:alpha", "project:beta", "project:gamma")
DOMAINS = (
    "handler",
    "module",
    "cluster",
    "queue",
    "endpoint",
    "cache",
    "worker",
    "pipeline",
    "replica",
    "ledger",
    "shard",
    "gateway",
)
REGIONS = ("us-east", "us-west", "eu-central", "ap-south")
STORES = ("postgres", "mysql", "sqlite", "redis", "clickhouse", "kafka")
AUDIT_ENVS = ("prod", "staging", "dev", "canary")
AUDIT_TOPICS = ("billing", "auth", "webhooks", "search", "exports", "metrics")
AUDIT_TOOLS = ("postgres", "redis", "kafka", "fastapi", "nats", "clickhouse")


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile matching helix_core.eval._percentile."""
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(int(round((pct / 100) * (len(ordered) - 1))), len(ordered) - 1)
    return ordered[idx]


@contextlib.contextmanager
def deterministic_ids_and_clock(seed: int) -> Iterator[datetime]:
    """Pin id timestamps/randomness and utcnow for reproducible IDs and scores.

    Does NOT touch time.perf_counter so measured durations reflect real wall time.
    """
    import helix_core.consolidate as mod_cons
    import helix_core.decay as mod_decay
    import helix_core.engine as mod_engine
    import helix_core.ids as mod_ids
    import helix_core.models as mod_models
    import helix_core.retrieve as mod_retrieve

    rng = random.Random(seed)
    base_epoch = 1_750_000_000.0
    base_dt = datetime.fromtimestamp(base_epoch, tz=timezone.utc)
    tick = {"n": 0}

    def fake_utcnow() -> datetime:
        tick["n"] += 1
        return base_dt + timedelta(milliseconds=tick["n"])

    class _FakeTime:
        def time(self) -> float:
            tick["n"] += 1
            return base_epoch + tick["n"] * 0.001

    class _FakeOS:
        def urandom(self, n: int) -> bytes:
            return rng.randbytes(n)

    orig_ids_time = mod_ids.time
    orig_ids_os = mod_ids.os
    orig_utcnow = (
        mod_models.utcnow,
        mod_cons.utcnow,
        mod_engine.utcnow,
        mod_decay.utcnow,
        mod_retrieve.utcnow,
    )

    mod_ids.time = _FakeTime()  # type: ignore[assignment]
    mod_ids.os = _FakeOS()  # type: ignore[assignment]
    for mod in (mod_models, mod_cons, mod_engine, mod_decay, mod_retrieve):
        mod.utcnow = fake_utcnow  # type: ignore[attr-defined]
    try:
        yield base_dt + timedelta(days=1)
    finally:
        mod_ids.time = orig_ids_time
        mod_ids.os = orig_ids_os
        (
            mod_models.utcnow,
            mod_cons.utcnow,
            mod_engine.utcnow,
            mod_decay.utcnow,
            mod_retrieve.utcnow,
        ) = orig_utcnow


def generate_workload(
    n: int, seed: int
) -> tuple[list[tuple[str, str]], list[tuple[str, str | None]]]:
    """Generate N deterministic facts (with NOOP/UPDATE/SUPERSEDE mix) and query set."""
    rng = random.Random(seed)
    facts: list[tuple[str, str]] = []
    # Track base items per scope for near-duplicate NOOP, UPDATE, and SUPERSEDE triggers.
    distinct_bases: list[tuple[int, str, str, str, str]] = []
    update_bases: list[tuple[int, str, int]] = []
    supersede_bases: list[tuple[int, str, str]] = []

    for i in range(n):
        scope = SCOPES[i % len(SCOPES)]
        # Reserve modulo slots after initial warm-up so target memories already exist in scope.
        if i >= 40 and i % 37 == 0 and distinct_bases:
            _, b_scope, b_text, _, _ = distinct_bases[(i // 37) % len(distinct_bases)]
            facts.append((b_text, b_scope))
            continue
        if i >= 50 and i % 43 == 0 and update_bases:
            u_idx, u_scope, u_port = update_bases[(i // 43) % len(update_bases)]
            dom = DOMAINS[u_idx % len(DOMAINS)]
            reg = REGIONS[u_idx % len(REGIONS)]
            text = (
                f"Team alpha unit u{u_idx} tag t{u_idx}x{u_port} {dom} host h{u_idx} "
                f"port {u_port} zone {reg} tls mls retry backoff quota v2"
            )
            facts.append((text, u_scope))
            continue
        if i >= 60 and i % 47 == 0 and supersede_bases:
            s_idx, s_scope, old_store = supersede_bases[(i // 47) % len(supersede_bases)]
            new_store = STORES[(STORES.index(old_store) + 1) % len(STORES)]
            text = (
                f"Billing ledger slot b{s_idx} now uses {new_store} "
                f"instead of {old_store} for invoices"
            )
            facts.append((text, s_scope))
            continue

        # Distinct ADD base facts (avoid cue keywords so DeterministicExtractor yields FACT).
        if i % 10 == 1:
            port = 6000 + i
            dom = DOMAINS[i % len(DOMAINS)]
            reg = REGIONS[i % len(REGIONS)]
            text = (
                f"Team alpha unit u{i} tag t{i}x{port} {dom} host h{i} "
                f"port {port} zone {reg} tls retry backoff quota"
            )
            update_bases.append((i, scope, port))
        elif i % 10 == 2:
            old_store = STORES[i % len(STORES)]
            text = f"Billing ledger slot b{i} uses {old_store} for invoices"
            supersede_bases.append((i, scope, old_store))
        else:
            dom = DOMAINS[rng.randrange(len(DOMAINS))]
            reg = REGIONS[rng.randrange(len(REGIONS))]
            store = STORES[rng.randrange(len(STORES))]
            port = 7000 + rng.randrange(3000)
            ttl = 15 + rng.randrange(300)
            tok = f"k{i}_{rng.randrange(100000)}"
            text = (
                f"Tenant t{i} deploys {dom} backend {store} tag {tok} in region {reg} "
                f"port {port} cache ttl {ttl}s"
            )
        facts.append((text, scope))
        distinct_bases.append(
            (i, scope, text, DOMAINS[i % len(DOMAINS)], REGIONS[i % len(REGIONS)])
        )

    return facts, _generate_queries(n, seed)


def _generate_queries(n: int, seed: int) -> list[tuple[str, str | None]]:
    rng = random.Random(seed + 999)
    queries: list[tuple[str, str | None]] = []
    # Fixed structural mix across queries: scoped and global/unscoped queries.
    target_indices = [max(0, min(n - 1, (n * q) // 100)) for q in range(2, 100, 2)]
    for qi in range(100):
        idx = target_indices[qi % len(target_indices)]
        dom = DOMAINS[rng.randrange(len(DOMAINS))]
        reg = REGIONS[rng.randrange(len(REGIONS))]
        store = STORES[rng.randrange(len(STORES))]
        scope = None if qi % 5 == 0 else SCOPES[qi % len(SCOPES)]
        kind = qi % 4
        if kind == 0:
            q = f"Tenant t{idx} {store} {reg}"
        elif kind == 1:
            q = f"Billing ledger slot b{idx} invoices"
        elif kind == 2:
            q = f"Team alpha {dom} unit u{idx} shard quota"
        else:
            q = f"{dom} backend {store} cache ttl {reg}"
        queries.append((q, scope))
    return queries


def generate_audit_workload(
    n: int, seed: int
) -> tuple[list[tuple[str, str]], list[tuple[str, str | None]]]:
    """Generate N distinct-service audit facts across 4 scopes + 100 service shard queries."""
    facts: list[tuple[str, str]] = []
    for i in range(n):
        scope = SCOPES[i % len(SCOPES)]
        env = AUDIT_ENVS[i % len(AUDIT_ENVS)]
        topic = AUDIT_TOPICS[(i // len(AUDIT_ENVS)) % len(AUDIT_TOPICS)]
        tool = AUDIT_TOOLS[(i // (len(AUDIT_ENVS) * len(AUDIT_TOPICS))) % len(AUDIT_TOOLS)]
        facts.append(
            (f"Service-{i:04d} in {env} handles {topic} via {tool} shard-{i % 97}.", scope)
        )

    target_indices = [max(0, min(n - 1, (n * q) // 100)) for q in range(1, 100, 2)]
    queries: list[tuple[str, str | None]] = []
    for qi in range(100):
        q = target_indices[qi % len(target_indices)]
        topic = AUDIT_TOPICS[(q // len(AUDIT_ENVS)) % len(AUDIT_TOPICS)]
        tool = AUDIT_TOOLS[(q // (len(AUDIT_ENVS) * len(AUDIT_TOPICS))) % len(AUDIT_TOOLS)]
        scope = None if qi % 5 == 0 else SCOPES[q % len(SCOPES)]
        queries.append((f"which {tool} shard handles {topic} for Service-{q:04d}", scope))
    return facts, queries


def run_benchmark(n: int, n_queries: int, seed: int, workload: str = "default") -> dict[str, Any]:
    os.environ["HELIX_EMBEDDINGS_PROVIDER"] = "hashing"
    from helix_core.config import Config
    from helix_core.engine import Engine

    if workload == "audit":
        facts, query_pool = generate_audit_workload(n, seed)
    elif workload == "default":
        facts, query_pool = generate_workload(n, seed)
    else:
        raise ValueError(f"unknown workload {workload!r}")
    queries = [query_pool[i % len(query_pool)] for i in range(n_queries)]

    op_counts: Counter[str] = Counter()
    block_times_s: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="helix_bench_") as tmpdir:
        cfg = Config(home=Path(tmpdir), strand="bench", embeddings_provider="hashing")
        db_path = cfg.strand_path
        wal_path = Path(str(db_path) + "-wal")

        with deterministic_ids_and_clock(seed) as fixed_recall_now:
            eng = Engine(cfg)
            try:
                t_add_start = time.perf_counter()
                block_start = t_add_start
                for i, (text, scope) in enumerate(facts, start=1):
                    results = eng.remember(text, scope=scope)
                    for res in results:
                        op_counts[res.op] += 1
                    if i % 500 == 0 or i == len(facts):
                        now_t = time.perf_counter()
                        block_times_s.append(
                            {
                                "upto": i,
                                "elapsed_s": round(now_t - block_start, 6),
                            }
                        )
                        block_start = now_t
                add_total_s = time.perf_counter() - t_add_start

                wal_size_bytes = wal_path.stat().st_size if wal_path.exists() else 0
                eng.store.checkpoint()
                db_size_bytes = db_path.stat().st_size if db_path.exists() else 0

                latencies_ms: list[float] = []
                fingerprint_rows: list[list[Any]] = []
                for qtext, qscope in queries:
                    t0 = time.perf_counter()
                    hits = eng.recall(qtext, scope=qscope, k=8, now=fixed_recall_now)
                    latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                    fingerprint_rows.append([[h.memory.id, round(h.score, 9)] for h in hits])

                fp_payload = json.dumps(fingerprint_rows, separators=(",", ":"))
                fingerprint = hashlib.sha256(fp_payload.encode("utf-8")).hexdigest()
            finally:
                eng.close()

    return {
        "workload": workload,
        "n": n,
        "queries": n_queries,
        "seed": seed,
        "add_total_s": round(add_total_s, 6),
        "adds_per_sec": round(n / add_total_s, 3) if add_total_s > 0 else 0.0,
        "per_500_blocks_s": block_times_s,
        "op_counts": dict(sorted(op_counts.items())),
        "wal_size_bytes": wal_size_bytes,
        "db_size_bytes": db_size_bytes,
        "recall_p50_ms": round(percentile(latencies_ms, 50), 3),
        "recall_p95_ms": round(percentile(latencies_ms, 95), 3),
        "recall_mean_ms": round(statistics.fmean(latencies_ms), 3) if latencies_ms else 0.0,
        "result_fingerprint": fingerprint,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Helix SQLite scale benchmark")
    parser.add_argument("--n", type=int, default=1000)
    parser.add_argument("--queries", type=int, default=50)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--workload", choices=("default", "audit"), default="default")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    result = run_benchmark(args.n, args.queries, args.seed, workload=args.workload)
    encoded = json.dumps(result, indent=2)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    if args.json or args.out is None:
        print(encoded)


if __name__ == "__main__":
    main()
