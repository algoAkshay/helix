"""Equivalence, coherence, and determinism tests for SqliteStore & Engine recall (B3)."""

from __future__ import annotations

import contextlib
import hashlib
import math
import random
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import helix_core.consolidate as mod_cons
import helix_core.decay as mod_decay
import helix_core.engine as mod_engine
import helix_core.ids as mod_ids
import helix_core.models as mod_models
import helix_core.retrieve as mod_retrieve
from helix_core.config import Config
from helix_core.consolidate import GRAY_LOW, UPDATE_THRESHOLD, consolidate
from helix_core.embed import HashingEmbedder
from helix_core.engine import Engine
from helix_core.eval import CODING_BENCHMARK
from helix_core.models import (
    CandidateFact,
    Cognitive,
    Memory,
    MemoryType,
    Origin,
    Provenance,
    Status,
)
from helix_core.stores.sqlite_store import SqliteStore


@contextlib.contextmanager
def _deterministic_env(seed: int) -> Iterator[datetime]:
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

    orig_time, orig_os = mod_ids.time, mod_ids.os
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
        mod_ids.time = orig_time
        mod_ids.os = orig_os
        (
            mod_models.utcnow,
            mod_cons.utcnow,
            mod_engine.utcnow,
            mod_decay.utcnow,
            mod_retrieve.utcnow,
        ) = orig_utcnow


def _unit_vec(seed: int, dim: int = 16) -> list[float]:
    rng = random.Random(seed)
    raw = [rng.gauss(0.0, 1.0) for _ in range(dim)]
    norm = math.sqrt(sum(v * v for v in raw)) or 1.0
    return [v / norm for v in raw]


def _make_synthetic_300() -> tuple[list[tuple[str, str]], list[tuple[str, str | None]]]:
    scopes = ("global", "project:alpha", "project:beta", "project:gamma")
    domains = (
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
    regions = ("us-east", "us-west", "eu-central", "ap-south")
    stores = ("postgres", "mysql", "sqlite", "redis", "clickhouse", "kafka")
    rng = random.Random(77)
    facts: list[tuple[str, str]] = []
    distinct_bases: list[tuple[int, str, str]] = []
    update_bases: list[tuple[int, str, int]] = []
    supersede_bases: list[tuple[int, str, str]] = []

    for i in range(300):
        scope = scopes[i % len(scopes)]
        if i >= 40 and i % 37 == 0 and distinct_bases:
            _, b_scope, b_text = distinct_bases[(i // 37) % len(distinct_bases)]
            facts.append((b_text, b_scope))
            continue
        if i >= 50 and i % 43 == 0 and update_bases:
            u_idx, u_scope, u_port = update_bases[(i // 43) % len(update_bases)]
            dom = domains[u_idx % len(domains)]
            reg = regions[u_idx % len(regions)]
            text = (
                f"Team alpha unit u{u_idx} tag t{u_idx}x{u_port} {dom} host h{u_idx} "
                f"port {u_port} zone {reg} tls mls retry backoff quota v2"
            )
            facts.append((text, u_scope))
            continue
        if i >= 60 and i % 47 == 0 and supersede_bases:
            s_idx, s_scope, old_store = supersede_bases[(i // 47) % len(supersede_bases)]
            new_store = stores[(stores.index(old_store) + 1) % len(stores)]
            text = (
                f"Billing ledger slot b{s_idx} now uses {new_store} "
                f"instead of {old_store} for invoices"
            )
            facts.append((text, s_scope))
            continue
        if i % 10 == 1:
            port = 6000 + i
            dom = domains[i % len(domains)]
            reg = regions[i % len(regions)]
            text = (
                f"Team alpha unit u{i} tag t{i}x{port} {dom} host h{i} "
                f"port {port} zone {reg} tls retry backoff quota"
            )
            update_bases.append((i, scope, port))
        elif i % 10 == 2:
            old_store = stores[i % len(stores)]
            text = f"Billing ledger slot b{i} uses {old_store} for invoices"
            supersede_bases.append((i, scope, old_store))
        else:
            dom = domains[rng.randrange(len(domains))]
            reg = regions[rng.randrange(len(regions))]
            store = stores[rng.randrange(len(stores))]
            port = 7000 + rng.randrange(3000)
            ttl = 15 + rng.randrange(300)
            tok = f"k{i}_{rng.randrange(100000)}"
            text = (
                f"Tenant t{i} deploys {dom} backend {store} tag {tok} in region {reg} "
                f"port {port} cache ttl {ttl}s"
            )
        facts.append((text, scope))
        distinct_bases.append((i, scope, text))

    qrng = random.Random(77 + 999)
    targets = [max(0, min(299, (300 * q) // 100)) for q in range(2, 100, 2)]
    queries: list[tuple[str, str | None]] = []
    for qi in range(10):
        idx = targets[qi]
        dom = domains[qrng.randrange(len(domains))]
        reg = regions[qrng.randrange(len(regions))]
        store = stores[qrng.randrange(len(stores))]
        scope = None if qi % 5 == 0 else scopes[qi % len(scopes)]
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
    return facts, queries


# --- 1. SqliteStore.vector_search semantics ----------------------------------


def test_vector_search_empty_zero_k_bounds_and_ties(tmp_path: Path) -> None:
    store = SqliteStore(tmp_path / "vec.db")
    try:
        assert store.vector_search([1.0, 0.0, 0.0, 0.0], k=5) == []

        with store.tx():
            for mid in ("m_b", "m_a", "m_c"):
                store.upsert_memory(
                    Memory(id=mid, type=MemoryType.FACT, content=mid, scope="global"),
                    [1.0, 0.0, 0.0, 0.0],
                )
            for mid in ("z_b", "z_a"):
                store.upsert_memory(
                    Memory(id=mid, type=MemoryType.FACT, content=mid, scope="global"),
                    [0.0, 0.0, 0.0, 0.0],
                )

        hits = store.vector_search([1.0, 0.0, 0.0, 0.0], k=100)
        assert [h[0] for h in hits] == ["m_b", "m_a", "m_c", "z_b", "z_a"]
        assert hits[0][1] == pytest.approx(1.0, abs=1e-9)
        assert hits[3][1] == pytest.approx(0.0, abs=1e-9)

        zero_hits = store.vector_search([0.0, 0.0, 0.0, 0.0], k=10)
        assert [(mid, round(sc, 9)) for mid, sc in zero_hits] == [
            ("m_b", 0.0),
            ("m_a", 0.0),
            ("m_c", 0.0),
            ("z_b", 0.0),
            ("z_a", 0.0),
        ]
    finally:
        store.close()


def test_vector_search_scope_status_and_deletions(tmp_path: Path) -> None:
    emb = HashingEmbedder()
    store = SqliteStore(tmp_path / "filter.db")
    try:
        rows = [
            ("g1", "global", Status.ACTIVE, "Postgres ACID billing storage"),
            ("a1", "project:alpha", Status.ACTIVE, "FastAPI billing service on Fly"),
            ("b1", "project:beta", Status.ACTIVE, "Kafka consumer worker metrics"),
            ("a_sup", "project:alpha", Status.SUPERSEDED, "Legacy billing service v1"),
            ("a_for", "project:alpha", Status.FORGOTTEN, "Forgotten billing password note"),
            ("a_quar", "project:alpha", Status.QUARANTINED, "Untrusted third party snippet"),
            ("a_del", "project:alpha", Status.ACTIVE, "Will be hard-deleted with tombstone"),
        ]
        vecs = {mid: emb.embed([txt])[0] for mid, _, _, txt in rows}
        with store.tx():
            for mid, sc, st, txt in rows:
                store.upsert_memory(
                    Memory(id=mid, type=MemoryType.FACT, content=txt, scope=sc, status=st),
                    vecs[mid],
                )
            store.delete_memory("a_del", tombstone=True)

        q = emb.embed(["billing service Postgres FastAPI"])[0]
        all_active = store.vector_search(q, k=20, scope=None)
        assert {mid for mid, _ in all_active} == {"g1", "a1", "b1"}

        alpha_active = store.vector_search(q, k=20, scope="project:alpha")
        assert {mid for mid, _ in alpha_active} == {"g1", "a1"}

        global_only = store.vector_search(q, k=20, scope="global")
        assert [mid for mid, _ in global_only] == ["g1"]

        alpha_with_sup = store.vector_search(
            q, k=20, scope="project:alpha", statuses=("active", "superseded")
        )
        assert {mid for mid, _ in alpha_with_sup} == {"g1", "a1", "a_sup"}

        sup_only = store.vector_search(q, k=20, scope="project:alpha", statuses=("superseded",))
        assert [mid for mid, _ in sup_only] == ["a_sup"]

        # Exact expected dot scores for multiple queries match pure cosine helper.
        from helix_core.embed.base import cosine, from_bytes, to_bytes

        for qtxt in ("Postgres billing", "Kafka metrics", "FastAPI"):
            qv = emb.embed([qtxt])[0]
            got = store.vector_search(qv, k=5, scope=None)
            expected_ids = {"g1", "a1", "b1"}
            assert {mid for mid, _ in got} == expected_ids
            for mid, score in got:
                f32_vec = from_bytes(to_bytes(vecs[mid]))
                assert score == pytest.approx(cosine(qv, f32_vec), abs=1e-9)
    finally:
        store.close()


# --- 2. Mutation coherence (upsert, supersede, delete, reembed, merge, rollback) -


def test_mutation_coherence_across_lifecycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HELIX_EMBEDDINGS_PROVIDER", "hashing")
    store = SqliteStore(tmp_path / "mut.db")
    try:
        v1 = _unit_vec(1)
        v2 = _unit_vec(2)
        m1 = Memory(id="m1", type=MemoryType.FACT, content="first fact", scope="project:x")
        m2 = Memory(id="m2", type=MemoryType.FACT, content="second fact", scope="project:x")
        with store.tx():
            store.upsert_memory(m1, v1)
            store.upsert_memory(m2, v2)

        assert store.vector_search(v1, k=2, scope="project:x")[0][0] == "m1"

        # Upsert existing id with new vector changes top hit immediately.
        with store.tx():
            m2.content = "updated second fact"
            store.upsert_memory(m2, v1)
            store.upsert_memory(m1, v2)
        assert store.vector_search(v1, k=2, scope="project:x")[0][0] == "m2"

        # set_status excludes superseded from active immediately.
        with store.tx():
            store.set_status("m2", Status.SUPERSEDED)
        active_ids = [mid for mid, _ in store.vector_search(v1, k=5, scope="project:x")]
        assert active_ids == ["m1"]
        assert "m2" in [
            mid
            for mid, _ in store.vector_search(
                v1, k=5, scope="project:x", statuses=("active", "superseded")
            )
        ]

        # Re-embed updates stored vectors immediately.
        class _AltEmbedder:
            model = "alt-embed-v1"
            dim = 16

            def embed(self, texts: list[str]) -> list[list[float]]:
                return [
                    _unit_vec(int(hashlib.blake2b(t.encode(), digest_size=4).hexdigest(), 16))
                    for t in texts
                ]

        alt = _AltEmbedder()
        n_reembedded = store.reembed(alt)
        assert n_reembedded == 2
        alt_q = alt.embed(["first fact"])[0]
        hits_after_reembed = store.vector_search(alt_q, k=1, scope="project:x")
        assert hits_after_reembed[0][0] == "m1"
        assert hits_after_reembed[0][1] == pytest.approx(1.0, abs=1e-6)

        # Delete removes from searches and tombstones.
        with store.tx():
            assert store.delete_memory("m1", tombstone=True) is True
        assert store.vector_search(alt_q, k=5, scope="project:x") == []
        assert store.tombstone_count() == 1
    finally:
        store.close()


def test_engine_merge_import_and_rollback_coherence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HELIX_EMBEDDINGS_PROVIDER", "hashing")
    home_a = tmp_path / "home_a"
    home_b = tmp_path / "home_b"
    dna_snapshot = tmp_path / "snap.dna"
    dna_other = tmp_path / "other.dna"

    pw = "equivalency-passphrase"
    eng_a = Engine(Config(home=home_a, strand="main", embeddings_provider="hashing"))
    eng_b = Engine(Config(home=home_b, strand="other", embeddings_provider="hashing"))
    try:
        eng_a.remember("Service checkout uses Stripe webhooks for billing.", scope="project:app")
        eng_a.export_strand(dna_snapshot, passphrase=pw)

        # Mutate eng_a after snapshot (supersede + add).
        eng_a.remember(
            "Service checkout now uses Adyen instead of Stripe for billing.",
            scope="project:app",
        )
        eng_a.remember("Background workers execute via Celery on Redis.", scope="project:app")
        assert any(
            "Adyen" in h.memory.content
            for h in eng_a.recall("checkout billing", scope="project:app")
        )

        # Rollback restores pre-mutation strand cleanly.
        eng_a.rollback(dna_snapshot, passphrase=pw)
        after_rb = eng_a.recall("checkout billing", scope="project:app")
        assert any("Stripe" in h.memory.content for h in after_rb)
        assert all("Adyen" not in h.memory.content for h in after_rb)
        assert all(
            "Celery" not in h.memory.content
            for h in eng_a.recall("Celery Redis", scope="project:app")
        )

        # Merge from eng_b brings new memory cleanly.
        eng_b.remember("Edge proxy terminates TLS with Envoy.", scope="project:app")
        eng_b.export_strand(dna_other, passphrase=pw)
        eng_a.merge_strand(dna_other, passphrase=pw)
        assert any(
            "Envoy" in h.memory.content for h in eng_a.recall("Envoy TLS", scope="project:app")
        )

        # Tombstoned fact is NOT resurrected by merge.
        stripe_id = eng_a.recall("Stripe billing", scope="project:app")[0].memory.id
        eng_a.erase(stripe_id)
        assert all(
            "Stripe" not in h.memory.content for h in eng_a.recall("Stripe", scope="project:app")
        )
        eng_a.merge_strand(dna_snapshot, passphrase=pw)
        assert all(
            "Stripe" not in h.memory.content for h in eng_a.recall("Stripe", scope="project:app")
        )

        # Replace-import restores snapshot over Envoy + erased state cleanly.
        eng_a.import_strand(dna_snapshot, passphrase=pw, replace=True)
        assert any(
            "Stripe" in h.memory.content for h in eng_a.recall("Stripe", scope="project:app")
        )
        assert all(
            "Envoy" not in h.memory.content for h in eng_a.recall("Envoy TLS", scope="project:app")
        )
    finally:
        eng_a.close()
        eng_b.close()


# --- 3. Consolidate outcomes: ADD / UPDATE / NOOP / SUPERSEDE / conflict ------


def test_consolidate_all_deterministic_outcomes(tmp_path: Path) -> None:
    emb = HashingEmbedder()
    store = SqliteStore(tmp_path / "cons.db")
    prov = Provenance(agent="test", extractor="deterministic", origin=Origin.USER_ASSERTED)
    try:
        with store.tx():
            # 1. ADD
            c_base = CandidateFact(
                type=MemoryType.FACT,
                content="We use Postgres for billing transactions.",
                scope="project:bill",
            )
            r1 = consolidate(store, c_base, emb.embed([c_base.content])[0], prov)
            assert r1.op == "ADD"
            assert store.get_memory(r1.memory_id).status == Status.ACTIVE  # type: ignore[union-attr]

            # 2. NOOP (identical statement -> reinforce)
            r2 = consolidate(store, c_base, emb.embed([c_base.content])[0], prov)
            assert r2.op == "NOOP"
            assert r2.memory_id == r1.memory_id

            # 3. UPDATE (sim >= UPDATE_THRESHOLD, no negation)
            c_upd = CandidateFact(
                type=MemoryType.FACT,
                content="We use Postgres for billing transactions and reporting.",
                scope="project:bill",
            )
            v_upd = emb.embed([c_upd.content])[0]
            sim_upd = store.vector_search(v_upd, 1, scope="project:bill")[0][1]
            assert UPDATE_THRESHOLD <= sim_upd < 0.97
            r3 = consolidate(store, c_upd, v_upd, prov)
            assert r3.op == "UPDATE"
            assert r3.memory_id == r1.memory_id
            assert store.get_memory(r1.memory_id).status == Status.ACTIVE  # type: ignore[union-attr]

            # 4. SUPERSEDE via _REPLACEMENT + _shares_subject in gray band
            c_old_rep = CandidateFact(
                type=MemoryType.FACT,
                content="We use Postgres for billing.",
                scope="project:rep",
            )
            r_old_rep = consolidate(store, c_old_rep, emb.embed([c_old_rep.content])[0], prov)
            assert r_old_rep.op == "ADD"
            c_rep = CandidateFact(
                type=MemoryType.FACT,
                content="We now use MySQL for billing, no longer Postgres.",
                scope="project:rep",
            )
            v_rep = emb.embed([c_rep.content])[0]
            sim_rep = store.vector_search(v_rep, 1, scope="project:rep")[0][1]
            assert GRAY_LOW <= sim_rep < UPDATE_THRESHOLD
            r4 = consolidate(store, c_rep, v_rep, prov)
            assert r4.op == "SUPERSEDE"
            assert r4.memory_id != r_old_rep.memory_id
            old_mem = store.get_memory(r_old_rep.memory_id)
            assert old_mem is not None and old_mem.status == Status.SUPERSEDED
            assert old_mem.valid_to is not None
            assert store.get_memory(r4.memory_id).status == Status.ACTIVE  # type: ignore[union-attr]

            # 5. SUPERSEDE via singleton identity type (>= UPDATE_THRESHOLD without negation)
            c_id1 = CandidateFact(
                type=MemoryType.IDENTITY,
                content="I am a staff backend engineer working on distributed storage systems.",
                scope="global",
                cognitive=Cognitive.SEMANTIC,
            )
            r5 = consolidate(store, c_id1, emb.embed([c_id1.content])[0], prov)
            assert r5.op == "ADD"
            c_id2 = CandidateFact(
                type=MemoryType.IDENTITY,
                content="I am a principal backend engineer working on distributed storage systems.",
                scope="global",
                cognitive=Cognitive.SEMANTIC,
            )
            r6 = consolidate(store, c_id2, emb.embed([c_id2.content])[0], prov)
            assert r6.op == "SUPERSEDE"
            assert store.get_memory(r5.memory_id).status == Status.SUPERSEDED  # type: ignore[union-attr]
            assert store.get_memory(r6.memory_id).status == Status.ACTIVE  # type: ignore[union-attr]

            # 6. ADD + flagged conflict (gray band negation cue that is NOT _REPLACEMENT)
            c_cf1 = CandidateFact(
                type=MemoryType.FACT,
                content="Queue system RabbitMQ handles async ledger payment jobs reliably.",
                scope="project:q",
            )
            r7 = consolidate(store, c_cf1, emb.embed([c_cf1.content])[0], prov)
            assert r7.op == "ADD"
            c_cf2 = CandidateFact(
                type=MemoryType.FACT,
                content="Queue system RabbitMQ is deprecated for async ledger payment jobs.",
                scope="project:q",
            )
            v_cf2 = emb.embed([c_cf2.content])[0]
            sim_cf2 = store.vector_search(v_cf2, 1, scope="project:q")[0][1]
            assert GRAY_LOW <= sim_cf2 < UPDATE_THRESHOLD
            r8 = consolidate(store, c_cf2, v_cf2, prov)
            assert r8.op == "ADD"
            assert r8.memory_id != r7.memory_id
            m7 = store.get_memory(r7.memory_id)
            m8 = store.get_memory(r8.memory_id)
            assert m7 is not None and m7.attributes.get("_conflict") is True
            assert m8 is not None and m8.attributes.get("_conflict") is True
            assert any(e.relation == "conflicts_with" for e in store.all_edges())
    finally:
        store.close()


# --- 4. End-to-end pinned rankings & determinism ---------------------------


# Updated for working FTS5 BM25 sparse search (Run 2.5 fixed broken `WHERE f MATCH ?` SQL).
_CODING_BENCHMARK_PINNED: list[tuple[str, str, list[tuple[str, str, float]]]] = [
    (
        "project-facts",
        "which database did we choose for billing",
        [
            (
                "deci_we-chose-postgres-over-mongodb-for_jxt21q025hmm",
                "We chose Postgres over MongoDB for billing because it needs ACID.",
                0.670060417,
            ),
            (
                "proj_the-billing-service-is-built-with_jxt21q0746qq",
                "The billing service is built with FastAPI and deployed on Fly.io.",
                0.566889566,
            ),
            (
                "fact_all-api-errors-use-the-rfc_jxt21q05xpsh",
                "All API errors use the RFC-7807 problem+json format.",
                0.366410308,
            ),
            (
                "fact_events-flow-through-nats-not-kafka_jxt21q09f2fc",
                "Events flow through NATS, not Kafka.",
                0.350558735,
            ),
        ],
    ),
    (
        "project-facts",
        "how should API errors be formatted",
        [
            (
                "fact_all-api-errors-use-the-rfc_jxt21q05xpsh",
                "All API errors use the RFC-7807 problem+json format.",
                0.62474195,
            ),
            (
                "deci_we-chose-postgres-over-mongodb-for_jxt21q025hmm",
                "We chose Postgres over MongoDB for billing because it needs ACID.",
                0.401834209,
            ),
            (
                "proj_the-billing-service-is-built-with_jxt21q0746qq",
                "The billing service is built with FastAPI and deployed on Fly.io.",
                0.379624143,
            ),
            (
                "fact_events-flow-through-nats-not-kafka_jxt21q09f2fc",
                "Events flow through NATS, not Kafka.",
                0.357789887,
            ),
        ],
    ),
    (
        "project-facts",
        "what message bus do we use",
        [
            (
                "deci_we-chose-postgres-over-mongodb-for_jxt21q025hmm",
                "We chose Postgres over MongoDB for billing because it needs ACID.",
                0.594784544,
            ),
            (
                "fact_all-api-errors-use-the-rfc_jxt21q05xpsh",
                "All API errors use the RFC-7807 problem+json format.",
                0.561618344,
            ),
            (
                "proj_the-billing-service-is-built-with_jxt21q0746qq",
                "The billing service is built with FastAPI and deployed on Fly.io.",
                0.365204026,
            ),
            (
                "fact_events-flow-through-nats-not-kafka_jxt21q09f2fc",
                "Events flow through NATS, not Kafka.",
                0.350558735,
            ),
        ],
    ),
    (
        "preferences",
        "what testing framework do I prefer",
        [
            (
                "pref_i-prefer-pytest-over-unittest_jxt21q0bd5kq",
                "I prefer pytest over unittest.",
                0.632083699,
            ),
            (
                "fact_always-write-type-hints-in-core_jxt21q0fdpd9",
                "Always write type hints in core modules.",
                0.389461107,
            ),
            (
                "fact_use-ruff-and-black-for-python_jxt21q0dytrc",
                "Use ruff and black for Python formatting and linting.",
                0.385416493,
            ),
        ],
    ),
    (
        "preferences",
        "which linter and formatter should be used",
        [
            (
                "fact_use-ruff-and-black-for-python_jxt21q0dytrc",
                "Use ruff and black for Python formatting and linting.",
                0.591538415,
            ),
            (
                "fact_always-write-type-hints-in-core_jxt21q0fdpd9",
                "Always write type hints in core modules.",
                0.386295301,
            ),
            (
                "pref_i-prefer-pytest-over-unittest_jxt21q0bd5kq",
                "I prefer pytest over unittest.",
                0.379344142,
            ),
        ],
    ),
    (
        "scope-isolation",
        "what cache does this service use",
        [
            (
                "proj_this-service-uses-redis-for-caching_jxt21q0hbsm0",
                "This service uses Redis for caching.",
                0.651400171,
            ),
        ],
    ),
]


_SYNTH_300_PINNED: list[tuple[str, str | None, list[tuple[str, float]]]] = [
    (
        "Tenant t6 postgres us-west",
        None,
        [
            ("fact_tenant-t25-deploys-cluster-backend-postgres_jxt21q1qz9j2", 0.729156446),
            ("fact_tenant-t125-deploys-queue-backend-postgres_jxt21q7ns8m1", 0.728800453),
            ("fact_tenant-t93-deploys-cache-backend-postgres_jxt21q5swpck", 0.719331672),
            ("fact_tenant-t9-deploys-cache-backend-postgres_jxt21q0qdr9w", 0.689686796),
            ("fact_tenant-t249-deploys-ledger-backend-postgres_jxt21qezsmdw", 0.668243261),
            ("fact_tenant-t146-deploys-cluster-backend-postgres_jxt21q8x8n1a", 0.657430645),
            ("fact_tenant-t189-deploys-queue-backend-postgres_jxt21qbe0bxj", 0.653549538),
            ("fact_tenant-t155-deploys-worker-backend-postgres_jxt21q9e75f0", 0.651701947),
        ],
    ),
    (
        "Billing ledger slot b12 invoices",
        "project:alpha",
        [
            ("fact_billing-ledger-slot-b12-uses-postgres_jxt21q0x17r0", 0.6959266),
            ("fact_billing-ledger-slot-b152-uses-sqlite_jxt21q985zdh", 0.688928379),
            ("fact_billing-ledger-slot-b292-uses-clickhouse_jxt21qhgpsgh", 0.6844033),
            ("fact_billing-ledger-slot-b32-now-uses_jxt21q8k5758", 0.652132104),
            ("fact_billing-ledger-slot-b52-now-uses_jxt21qe42kph", 0.64395947),
            ("fact_tenant-t120-deploys-ledger-backend-mysql_jxt21q7cahqv", 0.550145572),
            ("fact_tenant-t273-deploys-ledger-backend-redis_jxt21qganvjp", 0.534076417),
            ("fact_tenant-t220-deploys-ledger-backend-kafka_jxt21qd8d75z", 0.531515872),
        ],
    ),
    (
        "Team alpha shard unit u18 shard quota",
        "project:beta",
        [
            ("fact_tenant-t254-deploys-shard-backend-kafka_jxt21qf8a72k", 0.70434513),
            ("fact_tenant-t18-deploys-shard-backend-mysql_jxt21q19zx1g", 0.692191092),
            ("fact_tenant-t78-deploys-shard-backend-mysql_jxt21q4y054g", 0.657995466),
            ("fact_tenant-t118-deploys-shard-backend-postgres_jxt21q782rw0", 0.652411834),
            ("fact_tenant-t50-deploys-shard-backend-postgres_jxt21q392wzb", 0.645057206),
            ("fact_tenant-t140-deploys-shard-backend-sqlite_jxt21q8hr1gq", 0.585982664),
            ("fact_tenant-t240-deploys-shard-backend-sqlite_jxt21qeerf74", 0.573478346),
            ("fact_tenant-t248-deploys-shard-backend-kafka_jxt21qexqa1d", 0.55295792),
        ],
    ),
    (
        "cluster backend postgres cache ttl us-west",
        "project:gamma",
        [
            ("fact_tenant-t283-deploys-cache-backend-postgres_jxt21qgypg95", 0.666490325),
            ("fact_tenant-t24-deploys-cluster-backend-sqlite_jxt21q1n6pp7", 0.651912659),
            ("fact_tenant-t155-deploys-worker-backend-postgres_jxt21q9e75f0", 0.648241875),
            ("fact_tenant-t239-deploys-gateway-backend-postgres_jxt21qec1a9c", 0.647917777),
            ("fact_tenant-t208-deploys-gateway-backend-postgres_jxt21qcjczdv", 0.636009316),
            ("fact_tenant-t64-deploys-endpoint-backend-postgres_jxt21q442th3", 0.62621379),
            ("fact_tenant-t299-deploys-cluster-backend-mysql_jxt21qhxawc5", 0.625294787),
            ("fact_tenant-t8-deploys-ledger-backend-postgres_jxt21q0n504w", 0.602383713),
        ],
    ),
    (
        "Tenant t30 sqlite eu-central",
        "global",
        [
            ("fact_tenant-t140-deploys-shard-backend-sqlite_jxt21q8hr1gq", 0.616122391),
            ("fact_tenant-t36-deploys-module-backend-sqlite_jxt21q2dga6d", 0.613124566),
            ("fact_tenant-t240-deploys-shard-backend-sqlite_jxt21qeerf74", 0.610530214),
            ("fact_tenant-t280-deploys-module-backend-sqlite_jxt21qgrzrpb", 0.596016184),
            ("fact_tenant-t116-deploys-module-backend-sqlite_jxt21q74g16y", 0.589449002),
            ("fact_tenant-t68-deploys-ledger-backend-sqlite_jxt21q4cvz08", 0.584714898),
            ("fact_tenant-t220-deploys-ledger-backend-kafka_jxt21qd8d75z", 0.568298378),
            ("fact_tenant-t28-deploys-worker-backend-clickhouse_jxt21q1xysgj", 0.558778276),
        ],
    ),
    (
        "Billing ledger slot b36 invoices",
        None,
        [
            ("fact_billing-ledger-slot-b42-now-uses_jxt21qbcm32w", 0.776859153),
            ("fact_billing-ledger-slot-b62-now-uses_jxt21qgw2y98", 0.77494769),
            ("fact_billing-ledger-slot-b2-uses-sqlite_jxt21q0730sj", 0.764813035),
            ("fact_billing-ledger-slot-b142-uses-clickhouse_jxt21q8n1ygv", 0.763912644),
            ("fact_billing-ledger-slot-b12-uses-postgres_jxt21q0x17r0", 0.693172067),
            ("fact_billing-ledger-slot-b292-uses-clickhouse_jxt21qhgpsgh", 0.685540767),
            ("fact_billing-ledger-slot-b152-uses-sqlite_jxt21q985zdh", 0.673831445),
            ("fact_tenant-t274-deploys-ledger-backend-sqlite_jxt21qgc5vn4", 0.664788089),
        ],
    ),
    (
        "Team alpha ledger unit u42 shard quota",
        "project:beta",
        [
            ("fact_tenant-t254-deploys-shard-backend-kafka_jxt21qf8a72k", 0.684027595),
            ("fact_tenant-t278-deploys-ledger-backend-postgres_jxt21qgmh154", 0.679205634),
            ("fact_tenant-t50-deploys-shard-backend-postgres_jxt21q392wzb", 0.677142302),
            ("fact_tenant-t178-deploys-ledger-backend-sqlite_jxt21qatxsv0", 0.665035308),
            ("fact_tenant-t78-deploys-shard-backend-mysql_jxt21q4y054g", 0.653416056),
            ("fact_billing-ledger-slot-b42-now-uses_jxt21qbcm32w", 0.653154169),
            ("fact_billing-ledger-slot-b62-now-uses_jxt21qgw2y98", 0.652414124),
            ("fact_tenant-t54-deploys-ledger-backend-sqlite_jxt21q3h2vre", 0.645502258),
        ],
    ),
    (
        "queue backend sqlite cache ttl us-west",
        "project:gamma",
        [
            ("fact_tenant-t184-deploys-queue-backend-sqlite_jxt21qb5rcgm", 0.667956654),
            ("fact_tenant-t59-deploys-queue-backend-sqlite_jxt21q3v824v", 0.662175065),
            ("fact_tenant-t24-deploys-cluster-backend-sqlite_jxt21q1n6pp7", 0.641275942),
            ("fact_tenant-t44-deploys-gateway-backend-sqlite_jxt21q2xbdza", 0.632486992),
            ("fact_tenant-t88-deploys-replica-backend-sqlite_jxt21q5grjvw", 0.613195026),
            ("fact_tenant-t99-deploys-queue-backend-sqlite_jxt21q65m682", 0.61096005),
            ("fact_tenant-t84-deploys-queue-backend-kafka_jxt21q59bf15", 0.598278084),
            ("fact_tenant-t243-deploys-queue-backend-mysql_jxt21qekb28b", 0.5908448),
        ],
    ),
    (
        "Tenant t54 mysql us-east",
        "global",
        [
            ("fact_tenant-t56-deploys-worker-backend-mysql_jxt21q3ncpfs", 0.629757649),
            ("fact_tenant-t104-deploys-handler-backend-mysql_jxt21q6essv3", 0.621691929),
            ("fact_tenant-t256-deploys-shard-backend-mysql_jxt21qfcrtvw", 0.601874266),
            ("fact_tenant-t180-deploys-replica-backend-mysql_jxt21qayzncf", 0.597718732),
            ("fact_tenant-t128-deploys-gateway-backend-mysql_jxt21q7v3cbr", 0.584750816),
            ("fact_tenant-t120-deploys-ledger-backend-mysql_jxt21q7cahqv", 0.580568864),
            ("fact_tenant-t84-deploys-queue-backend-kafka_jxt21q59bf15", 0.569795123),
            ("fact_tenant-t248-deploys-shard-backend-kafka_jxt21qexqa1d", 0.566649248),
        ],
    ),
    (
        "Billing ledger slot b60 invoices",
        "project:alpha",
        [
            ("fact_billing-ledger-slot-b12-uses-postgres_jxt21q0x17r0", 0.693814718),
            ("fact_billing-ledger-slot-b292-uses-clickhouse_jxt21qhgpsgh", 0.678806488),
            ("fact_billing-ledger-slot-b152-uses-sqlite_jxt21q985zdh", 0.676825554),
            ("fact_billing-ledger-slot-b32-now-uses_jxt21q8k5758", 0.650320384),
            ("fact_billing-ledger-slot-b52-now-uses_jxt21qe42kph", 0.636579105),
            ("fact_tenant-t120-deploys-ledger-backend-mysql_jxt21q7cahqv", 0.549792599),
            ("fact_tenant-t8-deploys-ledger-backend-postgres_jxt21q0n504w", 0.543040563),
            ("fact_tenant-t220-deploys-ledger-backend-kafka_jxt21qd8d75z", 0.540415698),
        ],
    ),
]


def test_coding_benchmark_pinned_exact(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HELIX_EMBEDDINGS_PROVIDER", "hashing")
    actual: list[tuple[str, str, list[tuple[str, str, float]]]] = []
    with _deterministic_env(101) as fixed_now:
        for ci, case in enumerate(CODING_BENCHMARK):
            eng = Engine(Config(home=tmp_path, strand=f"cb_{ci}", embeddings_provider="hashing"))
            try:
                for text, scope in case.memories:
                    eng.remember(text, scope=scope)
                for q in case.queries:
                    hits = eng.recall(q.query, scope=q.scope, k=5, now=fixed_now)
                    actual.append(
                        (
                            case.name,
                            q.query,
                            [(h.memory.id, h.memory.content, h.score) for h in hits],
                        )
                    )
            finally:
                eng.close()

    assert len(actual) == len(_CODING_BENCHMARK_PINNED)
    for (ac, aq, ahits), (ec, eq, ehits) in zip(actual, _CODING_BENCHMARK_PINNED):
        assert (ac, aq) == (ec, eq)
        assert [(mid, content) for mid, content, _ in ahits] == [
            (mid, content) for mid, content, _ in ehits
        ]
        for (_, _, ascore), (_, _, escore) in zip(ahits, ehits):
            assert ascore == pytest.approx(escore, abs=1e-9)


def test_synthetic_300_pinned_exact(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HELIX_EMBEDDINGS_PROVIDER", "hashing")
    facts, queries = _make_synthetic_300()
    with _deterministic_env(77) as fixed_now:
        eng = Engine(Config(home=tmp_path, strand="s300", embeddings_provider="hashing"))
        try:
            for text, scope in facts:
                eng.remember(text, scope=scope)
            for (qtext, qscope), (eq, escope, ehits) in zip(queries, _SYNTH_300_PINNED):
                assert (qtext, qscope) == (eq, escope)
                hits = eng.recall(qtext, scope=qscope, k=8, now=fixed_now)
                assert [h.memory.id for h in hits] == [mid for mid, _ in ehits]
                for h, (_, escore) in zip(hits, ehits):
                    assert h.score == pytest.approx(escore, abs=1e-9)
        finally:
            eng.close()


def test_fresh_engines_identical_determinism(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HELIX_EMBEDDINGS_PROVIDER", "hashing")
    facts, queries = _make_synthetic_300()
    runs: list[list[list[tuple[str, float]]]] = []
    for run_idx in range(2):
        with _deterministic_env(55) as fixed_now:
            eng = Engine(
                Config(
                    home=tmp_path / f"r{run_idx}",
                    strand="det",
                    embeddings_provider="hashing",
                )
            )
            try:
                for text, scope in facts[:80]:
                    eng.remember(text, scope=scope)
                per_q = [
                    [(h.memory.id, h.score) for h in eng.recall(qt, scope=qs, k=8, now=fixed_now)]
                    for qt, qs in queries
                ]
                runs.append(per_q)
            finally:
                eng.close()
    assert len(runs[0]) == len(runs[1])
    for q_a, q_b in zip(runs[0], runs[1]):
        assert [m for m, _ in q_a] == [m for m, _ in q_b]
        for (_, sa), (_, sb) in zip(q_a, q_b):
            assert sa == pytest.approx(sb, abs=1e-12)


# --- 5. Cache coherence (external connections, tx rollback, raw SQL, bound) -


def test_two_store_external_write_cache_invalidation(tmp_path: Path) -> None:
    db_path = tmp_path / "shared.helix.db"
    s1 = SqliteStore(db_path)
    s2 = SqliteStore(db_path)
    try:
        v1 = _unit_vec(10)
        v2 = _unit_vec(20)
        v3 = _unit_vec(30)
        with s1.tx():
            s1.upsert_memory(
                Memory(id="m1", type=MemoryType.FACT, content="first", scope="project:x"),
                v1,
            )
            s1.upsert_memory(
                Memory(id="m2", type=MemoryType.FACT, content="second", scope="project:x"),
                v2,
            )
        # Warm s1's in-memory vector cache.
        warm = s1.vector_search(v1, k=5, scope="project:x")
        assert [mid for mid, _ in warm] == ["m1", "m2"]

        # s2 deletes m1, supersedes m2, and adds m3 on the same SQLite file.
        with s2.tx():
            assert s2.delete_memory("m1", tombstone=True) is True
            s2.set_status("m2", Status.SUPERSEDED)
            s2.upsert_memory(
                Memory(id="m3", type=MemoryType.FACT, content="third", scope="project:x"),
                v3,
            )

        # s1 MUST immediately observe all external writes via PRAGMA data_version.
        after = s1.vector_search(v3, k=5, scope="project:x")
        assert [mid for mid, _ in after] == ["m3"]
        with_sup = s1.vector_search(v2, k=5, scope="project:x", statuses=("active", "superseded"))
        assert {mid for mid, _ in with_sup} == {"m2", "m3"}
    finally:
        s1.close()
        s2.close()


def test_tx_rollback_and_raw_sql_cache_invalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SqliteStore(tmp_path / "rb.db")
    try:
        v1 = _unit_vec(1)
        v2 = _unit_vec(2)
        with store.tx():
            store.upsert_memory(
                Memory(id="keep", type=MemoryType.FACT, content="keep", scope="global"),
                v1,
            )
        assert [mid for mid, _ in store.vector_search(v1, k=5)] == ["keep"]

        # Aborted tx must invalidate/rollback cache entries written inside tx.
        with pytest.raises(RuntimeError):
            with store.tx():
                store.upsert_memory(
                    Memory(id="aborted", type=MemoryType.FACT, content="bad", scope="global"),
                    v2,
                )
                assert any(mid == "aborted" for mid, _ in store.vector_search(v2, k=5))
                raise RuntimeError("boom")
        assert [mid for mid, _ in store.vector_search(v2, k=5)] == ["keep"]

        # Direct SQL bypassing Store methods must also be detected via total_changes.
        with store.tx() as conn:
            conn.execute("UPDATE memories SET status='forgotten' WHERE id='keep'")
        assert store.vector_search(v1, k=5) == []

        # Bounded cache falls back cleanly to SQL when exceeding max row limit.
        import helix_core.stores.sqlite_store as mod_sql

        monkeypatch.setattr(mod_sql, "_VEC_CACHE_MAX_ROWS", 1)
        with store.tx():
            store.upsert_memory(
                Memory(id="a1", type=MemoryType.FACT, content="a1", scope="global"),
                v1,
            )
            store.upsert_memory(
                Memory(id="a2", type=MemoryType.FACT, content="a2", scope="global"),
                v2,
            )
        hits = store.vector_search(v2, k=5)
        assert [mid for mid, _ in hits] == ["a2", "a1"]
        assert store._vec_cache_disabled is True
    finally:
        store.close()


def test_numpy_matches_pure_stdlib_exact(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("numpy")
    facts, queries = _make_synthetic_300()
    db_dir = tmp_path / "np_parity"
    with _deterministic_env(77) as fixed_now:
        eng = Engine(Config(home=db_dir, strand="parity", embeddings_provider="hashing"))
        try:
            for text, scope in facts:
                eng.remember(text, scope=scope)
            # Add equal and zero vectors to verify identical tie-breaking across backends.
            with eng.store.tx():
                v_eq = [1.0] + [0.0] * 255
                v_z = [0.0] * 256
                for mid in ("tie_b", "tie_a"):
                    eng.store.upsert_memory(
                        Memory(id=mid, type=MemoryType.FACT, content=mid, scope="global"),
                        v_eq,
                    )
                for mid in ("zero_b", "zero_a"):
                    eng.store.upsert_memory(
                        Memory(id=mid, type=MemoryType.FACT, content=mid, scope="global"),
                        v_z,
                    )

            np_recall = [
                [(h.memory.id, h.score) for h in eng.recall(qt, scope=qs, k=8, now=fixed_now)]
                for qt, qs in queries
            ]
            np_ties = eng.store.vector_search([1.0] + [0.0] * 255, k=5, scope="global")
            np_zeros = eng.store.vector_search([0.0] * 256, k=5, scope="global")

            monkeypatch.setenv("HELIX_DISABLE_NUMPY", "1")
            pure_recall = [
                [(h.memory.id, h.score) for h in eng.recall(qt, scope=qs, k=8, now=fixed_now)]
                for qt, qs in queries
            ]
            pure_ties = eng.store.vector_search([1.0] + [0.0] * 255, k=5, scope="global")
            pure_zeros = eng.store.vector_search([0.0] * 256, k=5, scope="global")

            assert np_ties[:2] == pure_ties[:2]
            assert [m for m, _ in np_zeros] == [m for m, _ in pure_zeros]
            for np_hits, pure_hits in zip(np_recall, pure_recall):
                assert [m for m, _ in np_hits] == [m for m, _ in pure_hits]
                for (_, s_np), (_, s_pure) in zip(np_hits, pure_hits):
                    assert s_np == pytest.approx(s_pure, abs=1e-9)
        finally:
            eng.close()


def test_remember_with_auto_link_avoids_duplicate_vector_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eng = Engine(Config(home=tmp_path, auto_link=True, embeddings_provider="hashing"))
    try:
        calls = 0
        orig = eng.store.vector_search

        def counting_search(*args, **kwargs):
            nonlocal calls
            calls += 1
            return orig(*args, **kwargs)

        monkeypatch.setattr(eng.store, "vector_search", counting_search)
        eng.remember("We use Postgres for billing", scope="project:billing")
        eng.remember("We use Postgres for analytics warehouse", scope="project:billing")
        assert calls == 2  # 1 per remember(), not 2
        assert eng.store.edges_by_relation("related_to")
    finally:
        eng.close()


def test_sumprod_fallback_matches_312_exact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import helix_core.stores.sqlite_store as mod_sql

    facts, queries = _make_synthetic_300()
    with _deterministic_env(77) as fixed_now:
        eng = Engine(Config(home=tmp_path, strand="sumprod_cmp", embeddings_provider="hashing"))
        try:
            for text, scope in facts:
                eng.remember(text, scope=scope)
            with eng.store.tx():
                v_eq = [1.0] + [0.0] * 255
                v_z = [0.0] * 256
                for mid in ("fb_tie_b", "fb_tie_a"):
                    eng.store.upsert_memory(
                        Memory(id=mid, type=MemoryType.FACT, content=mid, scope="global"),
                        v_eq,
                    )
                for mid in ("fb_zero_b", "fb_zero_a"):
                    eng.store.upsert_memory(
                        Memory(id=mid, type=MemoryType.FACT, content=mid, scope="global"),
                        v_z,
                    )

            monkeypatch.setenv("HELIX_DISABLE_NUMPY", "1")
            normal_recall = [
                [(h.memory.id, h.score) for h in eng.recall(qt, scope=qs, k=8, now=fixed_now)]
                for qt, qs in queries
            ]
            normal_ties = eng.store.vector_search([1.0] + [0.0] * 255, k=5, scope="global")
            normal_zeros = eng.store.vector_search([0.0] * 256, k=5, scope="global")

            # Force Python 3.11 fallback (`_SUMPROD = None` -> sum(map(operator.mul, a, b))).
            monkeypatch.setattr(mod_sql, "_SUMPROD", None)
            fb_recall = [
                [(h.memory.id, h.score) for h in eng.recall(qt, scope=qs, k=8, now=fixed_now)]
                for qt, qs in queries
            ]
            fb_ties = eng.store.vector_search([1.0] + [0.0] * 255, k=5, scope="global")
            fb_zeros = eng.store.vector_search([0.0] * 256, k=5, scope="global")

            assert fb_ties == normal_ties
            assert fb_zeros == normal_zeros
            for fb_hits, norm_hits in zip(fb_recall, normal_recall):
                assert [m for m, _ in fb_hits] == [m for m, _ in norm_hits]
                for (_, s_fb), (_, s_norm) in zip(fb_hits, norm_hits):
                    assert s_fb == pytest.approx(s_norm, abs=1e-9)
        finally:
            eng.close()


def _ref_cosine_search(
    store: SqliteStore,
    query_vec: list[float],
    k: int,
    scope: str | None,
    statuses: tuple[str, ...],
) -> list[tuple[str, float]]:
    """Reference float64 cosine oracle reading stored binary32 blobs directly from SQL."""
    from helix_core.embed.base import cosine, from_bytes

    if k <= 0 or not statuses:
        return []
    ph = ",".join("?" for _ in statuses)
    sql = (
        f"SELECT v.id, v.data FROM vectors v JOIN memories m ON m.id=v.id "
        f"WHERE m.status IN ({ph})"
    )
    args: list[str] = list(statuses)
    if scope is not None:
        sql += " AND (m.scope=? OR m.scope='global')"
        args.append(scope)
    rows = store.conn.execute(sql, args).fetchall()
    scored = [(cosine(query_vec, from_bytes(blob)), mid) for mid, blob in rows]
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [(mid, sim) for sim, mid in scored[:k]]


def _assert_matches_ref_oracle(
    actual: list[tuple[str, float]],
    ref: list[tuple[str, float]],
) -> None:
    """Assert top-k exactness against the reference oracle within 1e-12.

    Exact float ties (e.g., identical duplicates or zero vectors) may order tied IDs
    differently across storage paths, while non-tied positions must match identically.
    """
    assert len(actual) == len(ref)
    for idx, ((a_id, a_score), (r_id, r_score)) in enumerate(zip(actual, ref)):
        assert a_score == pytest.approx(r_score, abs=1e-12)
        prev_gap = abs(ref[idx - 1][1] - r_score) if idx > 0 else float("inf")
        next_gap = abs(r_score - ref[idx + 1][1]) if idx + 1 < len(ref) else float("inf")
        if prev_gap > 1e-11 and next_gap > 1e-11:
            assert a_id == r_id


def test_vector_search_randomized_differential_all_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """220-trial randomized differential test across NumPy, pure-cached, and SQL fallback paths."""
    import importlib
    from helix_core.embed.base import normalize
    import helix_core.stores.sqlite_store as mod_sql

    has_numpy = importlib.util.find_spec("numpy") is not None
    rng = random.Random(202605)
    dims = (64, 256, 384)
    scopes = ("global", "project:alpha", "project:beta")
    stores: dict[int, tuple[SqliteStore, list[list[float]]]] = {}

    def _rand_unit(dim: int) -> list[float]:
        return normalize([rng.gauss(0.0, 1.0) for _ in range(dim)])

    try:
        for dim in dims:
            s = SqliteStore(tmp_path / f"diff_{dim}.helix.db")
            anchor = _rand_unit(dim)
            ortho = _rand_unit(dim)
            vecs: list[list[float]] = []
            with s.tx():
                for i in range(120):
                    if i < 4:
                        v = [0.0] * dim
                    elif i < 8:
                        v = list(anchor)
                    elif i < 16:
                        # ~1e-7 near-tie offsets around anchor to stress float32 screening cutoff
                        eps = (i - 7) * 1e-7
                        v = normalize([a + eps * b for a, b in zip(anchor, ortho)])
                    else:
                        v = _rand_unit(dim)
                    vecs.append(v)
                    # Keep >=75 rows per major scope so NumPy float32 n>64 screening executes.
                    sc = scopes[0] if i < 80 else scopes[(i % 2) + 1]
                    st = Status.SUPERSEDED if i % 15 == 1 else Status.ACTIVE
                    s.upsert_memory(
                        Memory(
                            id=f"m_{dim}_{i:03d}",
                            type=MemoryType.FACT,
                            content=f"mem {i}",
                            scope=sc,
                            status=st,
                        ),
                        v,
                    )
            stores[dim] = (s, vecs)

        trials: list[tuple[int, list[float], int, str | None, tuple[str, ...]]] = []
        for t_idx in range(220):
            dim = dims[t_idx % len(dims)]
            _, vecs = stores[dim]
            if t_idx % 20 == 0:
                q = [0.0] * dim
            elif t_idx % 20 == 1:
                q = list(vecs[4])  # matches exact duplicates + 1e-7 near-ties
            else:
                q = _rand_unit(dim)
            k = rng.choice([1, 2, 5, 10, 32, 90, 130])
            sc = rng.choice([None, "global", "project:alpha", "project:beta"])
            sts = rng.choice([("active",), ("active", "superseded")])
            trials.append((dim, q, k, sc, sts))

        # Oracles computed directly from stored SQLite vectors
        oracles = [
            _ref_cosine_search(stores[dim][0], q, k, sc, sts) for dim, q, k, sc, sts in trials
        ]

        # Path 1: NumPy float32 screening + exact re-score (if numpy installed)
        if has_numpy:
            monkeypatch.delenv("HELIX_DISABLE_NUMPY", raising=False)
            for (dim, q, k, sc, sts), ref in zip(trials, oracles):
                res = stores[dim][0].vector_search(q, k=k, scope=sc, statuses=sts)
                _assert_matches_ref_oracle(res, ref)

        # Path 2: Pure stdlib cached path (HELIX_DISABLE_NUMPY=1)
        monkeypatch.setenv("HELIX_DISABLE_NUMPY", "1")
        for (dim, q, k, sc, sts), ref in zip(trials, oracles):
            res = stores[dim][0].vector_search(q, k=k, scope=sc, statuses=sts)
            _assert_matches_ref_oracle(res, ref)

        # Path 3: Cache-disabled SQL fallback path (_VEC_CACHE_MAX_ROWS = 5)
        monkeypatch.setattr(mod_sql, "_VEC_CACHE_MAX_ROWS", 5)
        for dim in dims:
            stores[dim][0]._invalidate_vec_cache()
        for (dim, q, k, sc, sts), ref in zip(trials[:60], oracles[:60]):
            s = stores[dim][0]
            res = s.vector_search(q, k=k, scope=sc, statuses=sts)
            assert s._vec_cache_disabled is True
            _assert_matches_ref_oracle(res, ref)
    finally:
        for s, _ in stores.values():
            s.close()


def test_vector_search_cache_disabled_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When vector count exceeds _VEC_CACHE_MAX_ROWS, SQL streaming fallback stays exact."""
    from helix_core.embed.base import normalize
    import helix_core.stores.sqlite_store as mod_sql

    monkeypatch.setattr(mod_sql, "_VEC_CACHE_MAX_ROWS", 8)
    rng = random.Random(99)
    s = SqliteStore(tmp_path / "cap.helix.db")
    try:
        with s.tx():
            for i in range(12):
                v = normalize([rng.gauss(0.0, 1.0) for _ in range(32)])
                s.upsert_memory(
                    Memory(
                        id=f"c_{i:02d}",
                        type=MemoryType.FACT,
                        content=f"cap {i}",
                        scope="global" if i % 2 == 0 else "project:alpha",
                    ),
                    v,
                )
        q = normalize([rng.gauss(0.0, 1.0) for _ in range(32)])
        ref = _ref_cosine_search(s, q, k=5, scope="project:alpha", statuses=("active",))
        actual = s.vector_search(q, k=5, scope="project:alpha", statuses=("active",))
        assert s._vec_cache_disabled is True
        assert s._vec_ids == []
        assert s._vec_arrays == []
        _assert_matches_ref_oracle(actual, ref)
    finally:
        s.close()


def test_sqlite_store_concurrent_reader_writer_threads(tmp_path: Path) -> None:
    """Concurrent readers and writers on one shared SqliteStore (daemon ThreadingHTTPServer path)."""
    import threading
    from helix_core.embed.base import normalize

    db_path = tmp_path / "concurrent.helix.db"
    store = SqliteStore(db_path)
    errors: list[BaseException] = []
    rng = random.Random(4242)
    dim = 64

    def _unit() -> list[float]:
        return normalize([rng.gauss(0.0, 1.0) for _ in range(dim)])

    initial_vecs = [_unit() for _ in range(40)]
    q_vecs = [_unit() for _ in range(10)]
    try:
        with store.tx():
            for i, v in enumerate(initial_vecs):
                store.upsert_memory(
                    Memory(
                        id=f"init_{i:03d}",
                        type=MemoryType.FACT,
                        content=f"initial topic alpha item {i}",
                        scope="global" if i % 2 == 0 else "project:alpha",
                    ),
                    v,
                )

        start_barrier = threading.Barrier(6)

        def writer_worker(wid: int) -> None:
            try:
                start_barrier.wait(timeout=5)
                wrng = random.Random(1000 + wid)
                for step in range(30):
                    mid = f"w{wid}_{step:03d}"
                    vec = normalize([wrng.gauss(0.0, 1.0) for _ in range(dim)])
                    with store.tx():
                        store.upsert_memory(
                            Memory(
                                id=mid,
                                type=MemoryType.FACT,
                                content=f"writer {wid} topic beta step {step}",
                                scope="project:alpha",
                            ),
                            vec,
                        )
                        if step % 3 == 0:
                            store.set_status(mid, Status.SUPERSEDED)
                        elif step % 5 == 0:
                            store.delete_memory(mid, tombstone=False)
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        def reader_worker(rid: int) -> None:
            try:
                start_barrier.wait(timeout=5)
                for step in range(45):
                    qv = q_vecs[step % len(q_vecs)]
                    vhits = store.vector_search(qv, k=8, scope="project:alpha")
                    khits = store.keyword_search("topic alpha beta", k=8, scope="project:alpha")
                    _ = store.all_memories(scope="project:alpha", limit=20)
                    for mid, _ in vhits + khits:
                        m = store.get_memory(mid)
                        if m is not None:
                            assert m.status in (Status.ACTIVE, Status.SUPERSEDED, Status.FORGOTTEN)
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [
            threading.Thread(target=writer_worker, args=(0,)),
            threading.Thread(target=writer_worker, args=(1,)),
            *[threading.Thread(target=reader_worker, args=(r,)) for r in range(4)],
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        assert not errors, f"Thread errors: {errors!r}"
        assert all(not t.is_alive() for t in threads)

        # Final cache state must exactly match a clean SqliteStore opened from disk.
        fresh = SqliteStore(db_path)
        try:
            for qv in q_vecs:
                assert store.vector_search(qv, k=10, scope="project:alpha") == fresh.vector_search(
                    qv, k=10, scope="project:alpha"
                )
                assert store.keyword_search("topic", k=10, scope="project:alpha") == (
                    fresh.keyword_search("topic", k=10, scope="project:alpha")
                )
        finally:
            fresh.close()
    finally:
        store.close()


def test_vector_cache_max_bytes_env_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """HELIX_VEC_CACHE_MAX_BYTES disables cache cleanly when estimated memory exceeds cap."""
    from helix_core.embed.base import normalize

    rng = random.Random(314)
    s = SqliteStore(tmp_path / "memcap.helix.db")
    try:
        with s.tx():
            for i in range(16):
                v = normalize([rng.gauss(0.0, 1.0) for _ in range(128)])
                s.upsert_memory(
                    Memory(
                        id=f"mc_{i:02d}",
                        type=MemoryType.FACT,
                        content=f"memcap {i}",
                        scope="global",
                    ),
                    v,
                )
        q = normalize([rng.gauss(0.0, 1.0) for _ in range(128)])
        ref = _ref_cosine_search(s, q, k=5, scope="global", statuses=("active",))

        # Tight byte cap (below 16 * 128 * 8 bytes) forces SQL fallback cleanly.
        monkeypatch.setenv("HELIX_VEC_CACHE_MAX_BYTES", "2048")
        s._invalidate_vec_cache()
        hits = s.vector_search(q, k=5, scope="global")
        assert s._vec_cache_disabled is True
        assert s._vec_ids == []
        _assert_matches_ref_oracle(hits, ref)

        # Explicit 0 also disables the cache.
        monkeypatch.setenv("HELIX_VEC_CACHE_MAX_BYTES", "0")
        s._invalidate_vec_cache()
        hits_zero = s.vector_search(q, k=5, scope="global")
        assert s._vec_cache_disabled is True
        _assert_matches_ref_oracle(hits_zero, ref)
    finally:
        s.close()


@pytest.mark.parametrize(
    ("seed", "expected_counts", "expected_fp"),
    [
        (
            101,
            {"ADD": 166, "NOOP": 16, "SUPERSEDE": 5, "UPDATE": 13},
            "81face5223446e1243cfb92fed2a89e379ba8ae4ab4cbed2afa6400cd1b152b2",
        ),
        (
            202,
            {"ADD": 166, "NOOP": 16, "SUPERSEDE": 5, "UPDATE": 13},
            "fb0295afcc0ba70b0890e748d3d2ab02b64e8df55432608aff9edc9d694357f6",
        ),
    ],
)
def test_multi_seed_consolidation_graph_pinned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    seed: int,
    expected_counts: dict[str, int],
    expected_fp: str,
) -> None:
    """Pin multi-seed ADD/NOOP/UPDATE/SUPERSEDE op stream, memories, and edges across NumPy/pure."""
    import json
    from collections import Counter

    scopes = ("global", "project:alpha", "project:beta", "project:gamma")
    domains = ("handler", "module", "cluster", "queue", "cache", "worker", "ledger", "shard")
    stores = ("postgres", "mysql", "sqlite", "redis", "clickhouse", "kafka")

    rng = random.Random(seed)
    items: list[tuple[str, str]] = []
    bases: list[tuple[str, str]] = []
    updates: list[tuple[int, str, int]] = []
    replaces: list[tuple[int, str, str]] = []
    for i in range(200):
        sc = scopes[i % len(scopes)]
        if i >= 20 and i % 19 == 0 and bases:
            items.append(bases[(i // 19) % len(bases)])
            continue
        if i >= 25 and i % 23 == 0 and updates:
            uidx, usc, uport = updates[(i // 23) % len(updates)]
            dom = domains[uidx % len(domains)]
            items.append(
                (
                    f"Cluster unit u{uidx} tag c{uidx}x{uport} {dom} host h{uidx} "
                    f"port {uport} zone us-west tls v2",
                    usc,
                )
            )
            continue
        if i >= 30 and i % 29 == 0 and replaces:
            ridx, rsc, old_st = replaces[(i // 29) % len(replaces)]
            new_st = stores[(stores.index(old_st) + 1) % len(stores)]
            items.append(
                (
                    f"Billing ledger slot b{ridx} now uses {new_st} instead of {old_st} for invoices",
                    rsc,
                )
            )
            continue
        if i == 35:
            items.append(("My primary editor is Neovim.", "global"))
            continue
        if i == 75:
            items.append(("My primary editor is Helix.", "global"))
            continue
        if i % 9 == 1:
            port = 6000 + i
            dom = domains[i % len(domains)]
            txt = f"Cluster unit u{i} tag c{i}x{port} {dom} host h{i} port {port} zone us-west tls"
            updates.append((i, sc, port))
        elif i % 9 == 2:
            old_st = stores[i % len(stores)]
            txt = f"Billing ledger slot b{i} uses {old_st} for invoices"
            replaces.append((i, sc, old_st))
        else:
            dom = domains[rng.randrange(len(domains))]
            st = stores[rng.randrange(len(stores))]
            txt = f"Tenant t{i} deploys {dom} backend {st} tag k{i}_{rng.randrange(10000)}"
        items.append((txt, sc))
        bases.append((txt, sc))

    monkeypatch.setenv("HELIX_EMBEDDINGS_PROVIDER", "hashing")
    for mode_idx, disable_np in enumerate(("1", "0")):
        monkeypatch.setenv("HELIX_DISABLE_NUMPY", disable_np)
        with _deterministic_env(seed):
            eng = Engine(
                Config(
                    home=tmp_path / f"m{mode_idx}",
                    strand=f"p{seed}",
                    embeddings_provider="hashing",
                )
            )
            try:
                counts: Counter[str] = Counter()
                for text, sc in items:
                    for res in eng.remember(text, scope=sc):
                        counts[res.op] += 1
                assert dict(sorted(counts.items())) == expected_counts
                mems = eng.store.all_memories(statuses=tuple(s.value for s in Status), limit=2000)
                edges = eng.store.all_edges()
                by_id = {m.id: m.scope for m in mems}
                for edge in edges:
                    if edge.relation in {"has_member", "supersedes", "conflicts_with"}:
                        assert by_id[edge.from_id] == by_id[edge.to_id]
                digest_src = json.dumps(
                    {
                        "mems": sorted((m.id, m.content, m.scope, m.status.value) for m in mems),
                        "edges": sorted((e.from_id, e.to_id, e.relation) for e in edges),
                    },
                    separators=(",", ":"),
                )
                assert hashlib.sha256(digest_src.encode()).hexdigest() == expected_fp
            finally:
                eng.close()
