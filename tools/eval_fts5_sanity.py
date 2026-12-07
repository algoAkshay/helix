"""Small synthetic FTS5 vs LIKE retrieval quality sanity check (42 facts, 30 queries).

Limitations: synthetic corpus, 30 queries, hashing embedder only; numbers are embedder-
dependent and intended solely as an honest directional check on sparse/hybrid ranking.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
_CORE_SRC = _REPO_ROOT / "packages" / "helix-core" / "src"
if _CORE_SRC.exists() and str(_CORE_SRC) not in sys.path:
    sys.path.insert(0, str(_CORE_SRC))

from helix_core.config import Config  # noqa: E402
from helix_core.engine import Engine  # noqa: E402
from helix_core.models import Memory, MemoryType  # noqa: E402

# 42 synthetic facts across 3 scopes ("project:alpha", "project:beta", "global").
# Explicit IDs so gold labels are stable independent of timestamp generation.
FACTS: list[tuple[str, str, str]] = [
    # project:alpha (14)
    ("a01", "project:alpha", "API gateway returns RFC-7807 problem+json error payloads."),
    ("a02", "project:alpha", "service-auth-v2 issues short-lived Ed25519 session tokens."),
    ("a03", "project:alpha", "Failed webhook deliveries retry via kafka-dlq-worker with backoff."),
    ("a04", "project:alpha", "Primary billing database uses pg-bouncer transaction pooling."),
    ("a05", "project:alpha", "Internal RPC calls traverse zero-trust-mesh mutual TLS proxies."),
    ("a06", "project:alpha", "Local CLI caches SQLite pages using sqlite-wal-checkpoint mode."),
    ("a07", "project:alpha", "Billing invoice generator exports deterministic PDF ledgers."),
    ("a08", "project:alpha", "Session revocation list refreshes every 30 seconds from Redis."),
    ("a09", "project:alpha", "Staging smoke harness seeds synthetic tenant-001 fixtures."),
    ("a10", "project:alpha", "Read replicas serve reporting queries in eu-central-1."),
    ("a11", "project:alpha", "Schema migrations run before container health checks pass."),
    ("a12", "project:alpha", "Audit logs chain blake2b hashes across every write transaction."),
    ("a13", "project:alpha", "Canary deployments shift 5 percent of webhook traffic first."),
    ("a14", "project:alpha", "Memory exporter compresses strand archives with zlib level 6."),
    # project:beta (14)
    ("b01", "project:beta", "Public API edge enforces rate-limiter-v3 sliding windows."),
    ("b02", "project:beta", "Search ingest pipeline streams updates through grpc-gateway."),
    ("b03", "project:beta", "Hourly funnel metrics materialize via clickhouse-rollup jobs."),
    ("b04", "project:beta", "Analytics dashboard caches chart aggregates in memcached-pool."),
    ("b05", "project:beta", "Mobile sync client compresses delta batches with zstd-fast."),
    ("b06", "project:beta", "Feature flags evaluate offline from signed json-snapshot bundles."),
    ("b07", "project:beta", "Batch billing exporter writes parquet shards to object storage."),
    ("b08", "project:beta", "Worker queue isolates noisy tenants in dedicated shards."),
    ("b09", "project:beta", "Tracing sampler keeps 100 percent of HTTP 5xx requests."),
    ("b10", "project:beta", "CI matrix verifies pure stdlib wheels without optional deps."),
    ("b11", "project:beta", "Webhook signing rotates HMAC secrets every 90 days."),
    ("b12", "project:beta", "Query planner pins hash index lookups for tenant isolation."),
    ("b13", "project:beta", "Logshipper batches structured JSON lines every two seconds."),
    ("b14", "project:beta", "Canary rollback triggers automatically when error budget drops."),
    # global (14)
    ("g01", "global", "Python services format code with black-26 and lint with ruff."),
    ("g02", "global", "Unit test suites forbid network calls and use temp-dir fixtures."),
    ("g03", "global", "All timestamps store UTC ISO-8601 strings with explicit Z suffix."),
    ("g04", "global", "Postgres connections enforce 5-second statement timeouts globally."),
    ("g05", "global", "Circuit breakers open after five consecutive upstream timeouts."),
    ("g06", "global", "CLI commands emit structured JSON when given the json-output flag."),
    ("g07", "global", "Secrets never log plaintext tokens or unmasked bearer credentials."),
    ("g08", "global", "Binary blobs store IEEE-754 float32 little-endian arrays."),
    ("g09", "global", "Documentation separates verified metrics from simulated benchmarks."),
    ("g10", "global", "Release tags follow semver-2 conventions without force pushes."),
    ("g11", "global", "Health endpoints verify disk writability and clock monotonicity."),
    ("g12", "global", "Background workers honor SIGTERM graceful shutdown drains."),
    ("g13", "global", "Database backups run online snapshots prior to vacuuming."),
    ("g14", "global", "Default config keeps telemetry and cloud calls disabled offline."),
]

# 30 queries: (query, scope, gold_ids)
# Includes hyphenated identifiers, exact non-synonym terms, and zero-overlap conceptual queries.
QUERIES: list[tuple[str, str | None, list[str]]] = [
    # Hyphenated identifiers (10)
    ("RFC-7807 error payloads", "project:alpha", ["a01"]),
    ("service-auth-v2 session tokens", "project:alpha", ["a02"]),
    ("kafka-dlq-worker retry", "project:alpha", ["a03"]),
    ("pg-bouncer pooling", "project:alpha", ["a04"]),
    ("zero-trust-mesh proxies", "project:alpha", ["a05"]),
    ("sqlite-wal-checkpoint mode", "project:alpha", ["a06"]),
    ("rate-limiter-v3 windows", "project:beta", ["b01"]),
    ("grpc-gateway ingest", "project:beta", ["b02"]),
    ("clickhouse-rollup metrics", "project:beta", ["b03"]),
    ("semver-2 release tags", None, ["g10"]),
    # Exact-term non-synonym queries across 3 scopes (14)
    ("billing postgres pooling", "project:alpha", ["a04", "g04"]),
    ("deterministic PDF ledgers", "project:alpha", ["a07"]),
    ("revocation Redis 30 seconds", "project:alpha", ["a08"]),
    ("synthetic tenant fixtures", "project:alpha", ["a09"]),
    ("eu-central-1 replicas", "project:alpha", ["a10"]),
    ("blake2b hashes write transaction", "project:alpha", ["a12"]),
    ("memcached-pool aggregates", "project:beta", ["b04"]),
    ("zstd-fast delta batches", "project:beta", ["b05"]),
    ("signed json-snapshot bundles", "project:beta", ["b06"]),
    ("parquet shards object storage", "project:beta", ["b07"]),
    ("HMAC secrets 90 days", "project:beta", ["b11"]),
    ("5xx tracing sampler", "project:beta", ["b09"]),
    ("UTC ISO-8601 timestamps", "global", ["g03"]),
    ("SIGTERM graceful shutdown", None, ["g12"]),
    # Zero / near-zero lexical overlap queries (6)
    ("how failures render over REST", "project:alpha", ["a01"]),
    ("credential issuing microservice", "project:alpha", ["a02"]),
    ("where undelivered callbacks go", "project:alpha", ["a03"]),
    ("throttling abuse at perimeter", "project:beta", ["b01"]),
    ("hardware shutdown signal cleanup", None, ["g12"]),
    ("telemetry disabled by default", None, ["g14"]),
]


def _score_mode(ranked_lists: list[list[str]], k: int = 5) -> dict[str, float]:
    precisions: list[float] = []
    recalls: list[float] = []
    rrs: list[float] = []
    for (_, _, gold), hits in zip(QUERIES, ranked_lists):
        top = hits[:k]
        gold_set = set(gold)
        matched = sum(1 for mid in top if mid in gold_set)
        precisions.append(matched / max(len(top), 1))
        recalls.append(matched / len(gold_set))
        rank = next((i + 1 for i, mid in enumerate(top) if mid in gold_set), 0)
        rrs.append(1.0 / rank if rank else 0.0)
    n = len(QUERIES)
    return {
        "n_queries": n,
        "precision_at_5": round(sum(precisions) / n, 3),
        "recall_at_5": round(sum(recalls) / n, 3),
        "mrr": round(sum(rrs) / n, 3),
    }


def run_fts5_quality_sanity(k: int = 5) -> dict[str, Any]:
    os.environ["HELIX_EMBEDDINGS_PROVIDER"] = "hashing"
    with tempfile.TemporaryDirectory() as td:
        eng = Engine(Config(home=Path(td), strand="fts_sanity", embeddings_provider="hashing"))
        try:
            vecs = eng.embedder.embed([content for _, _, content in FACTS])
            with eng.store.tx():
                for (mid, scope, content), vec in zip(FACTS, vecs):
                    eng.store.upsert_memory(
                        Memory(id=mid, type=MemoryType.FACT, content=content, scope=scope),
                        vec,
                    )

            eng.store._fts_queries = 0
            eng.store._fts_fallbacks = 0

            fts_ids = [
                [mid for mid, _ in eng.store.keyword_search(q, k=k, scope=sc)]
                for q, sc, _ in QUERIES
            ]
            fts_queries = eng.store._fts_queries
            fts_fallbacks = eng.store._fts_fallbacks

            like_ids = [
                [mid for mid, _ in eng.store._like_search(q, k=k, scope=sc, statuses=("active",))]
                for q, sc, _ in QUERIES
            ]

            vec_ids = [
                [
                    mid
                    for mid, _ in eng.store.vector_search(eng.embedder.embed([q])[0], k=k, scope=sc)
                ]
                for q, sc, _ in QUERIES
            ]

            hybrid_fts_ids = [
                [h.memory.id for h in eng.recall(q, scope=sc, k=k)] for q, sc, _ in QUERIES
            ]

            orig_fts = eng.store.fts
            try:
                eng.store.fts = False
                hybrid_like_ids = [
                    [h.memory.id for h in eng.recall(q, scope=sc, k=k)] for q, sc, _ in QUERIES
                ]
            finally:
                eng.store.fts = orig_fts

            return {
                "n_facts": len(FACTS),
                "n_scopes": len({sc for _, sc, _ in FACTS}),
                "n_queries": len(QUERIES),
                "embedder": eng.embedder.model,
                "fts_queries": fts_queries,
                "fts_fallbacks": fts_fallbacks,
                "keyword_fts5": _score_mode(fts_ids, k=k),
                "keyword_like": _score_mode(like_ids, k=k),
                "vector_only": _score_mode(vec_ids, k=k),
                "hybrid_fts5": _score_mode(hybrid_fts_ids, k=k),
                "hybrid_like": _score_mode(hybrid_like_ids, k=k),
            }
        finally:
            eng.close()


if __name__ == "__main__":
    print(json.dumps(run_fts5_quality_sanity(), indent=2))
