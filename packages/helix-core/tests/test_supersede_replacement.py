"""Tests for deterministic explicit-replacement supersession in consolidate()."""

from __future__ import annotations

import pytest

from helix_core.config import Config
from helix_core.consolidate import GRAY_LOW, UPDATE_THRESHOLD, consolidate
from helix_core.embed import cosine
from helix_core.engine import Engine
from helix_core.models import CandidateFact, MemoryType, Origin, Provenance, Status


def _eng(tmp_path) -> Engine:
    return Engine(Config(home=tmp_path))


def _vector_at_sim(base: list[float], target_sim: float) -> list[float]:
    """Return a unit vector whose cosine similarity with `base` equals `target_sim`."""
    axis = [1.0 if i == 0 else 0.0 for i in range(len(base))]
    if abs(base[0]) > 0.9:
        axis = [0.0 if i != 1 else 1.0 for i in range(len(base))]
    dot = sum(a * b for a, b in zip(axis, base, strict=True))
    ortho = [a - dot * b for a, b in zip(axis, base, strict=True)]
    ortho_norm = sum(x * x for x in ortho) ** 0.5
    ortho = [x / ortho_norm for x in ortho]
    scale = (1.0 - target_sim * target_sim) ** 0.5
    return [target_sim * b + scale * o for b, o in zip(base, ortho, strict=True)]


def test_explicit_replacement_supersedes_old_fact(tmp_path):
    eng = _eng(tmp_path)
    r1 = eng.remember("We use Postgres for billing.", scope="project:billing")
    r2 = eng.remember("We now use MySQL for billing, no longer Postgres.", scope="project:billing")

    assert r1[0].op == "ADD"
    assert r2[0].op == "SUPERSEDE"

    old = eng.store.get_memory(r1[0].memory_id)
    new = eng.store.get_memory(r2[0].memory_id)
    assert old is not None and new is not None
    assert old.status == Status.SUPERSEDED
    assert old.valid_to is not None
    assert new.status == Status.ACTIVE

    edges = eng.store.edges_by_relation("supersedes")
    assert any(e.from_id == new.id and e.to_id == old.id for e in edges)

    hits = eng.recall("what database does billing use", scope="project:billing")
    assert hits
    assert hits[0].memory.id == new.id
    assert "mysql" in hits[0].memory.content.lower()
    assert all(h.memory.id != old.id for h in hits)

    # Even with temporal recall (which admits superseded facts), MySQL ranks above old Postgres.
    temporal_hits = eng.recall(
        "what database does billing use", scope="project:billing", temporal=True
    )
    ids = [h.memory.id for h in temporal_hits]
    if old.id in ids:
        assert ids.index(new.id) < ids.index(old.id)
    eng.close()


def test_unrelated_no_longer_does_not_supersede(tmp_path):
    eng = _eng(tmp_path)
    r1 = eng.remember("We deploy to AWS every Tuesday.", scope="project:ops")
    r2 = eng.remember("We no longer skip QA checks before Friday releases.", scope="project:ops")
    assert r1[0].op == "ADD"
    assert r2[0].op == "ADD"

    m1 = eng.store.get_memory(r1[0].memory_id)
    m2 = eng.store.get_memory(r2[0].memory_id)
    assert m1 is not None and m1.status == Status.ACTIVE
    assert m2 is not None and m2.status == Status.ACTIVE
    assert eng.store.edges_by_relation("supersedes") == []

    # Even with gray-band vector similarity, missing shared subject prevents supersession.
    unit_eng = _eng(tmp_path / "unit")
    unit_eng.remember("We deploy to AWS every Tuesday.", scope="project:ops")
    base_mem = unit_eng.list_memories(scope="project:ops")[0]
    base_vec = unit_eng.embedder.embed([base_mem.content])[0]
    gray_vec = _vector_at_sim(base_vec, 0.72)
    assert GRAY_LOW <= cosine(base_vec, gray_vec) < UPDATE_THRESHOLD

    cand = CandidateFact(
        type=MemoryType.FACT,
        content="We no longer skip QA checks before Friday releases.",
        scope="project:ops",
    )
    prov = Provenance(agent="test", extractor="test", origin=Origin.USER_ASSERTED)
    res = consolidate(unit_eng.store, cand, gray_vec, prov)
    assert res.op == "ADD"
    assert unit_eng.store.get_memory(base_mem.id).status == Status.ACTIVE
    assert unit_eng.store.get_memory(res.memory_id).status == Status.ACTIVE
    assert unit_eng.store.edges_by_relation("supersedes") == []
    unit_eng.close()
    eng.close()


def test_bare_negation_does_not_supersede_via_replacement_path(tmp_path):
    eng = _eng(tmp_path)
    r1 = eng.remember("We use Postgres for billing.", scope="project:billing")
    r2 = eng.remember("We don't use Redis for billing.", scope="project:billing")
    assert r1[0].op == "ADD"
    assert r2[0].op == "ADD"
    assert eng.store.get_memory(r1[0].memory_id).status == Status.ACTIVE
    assert eng.store.get_memory(r2[0].memory_id).status == Status.ACTIVE
    assert eng.store.edges_by_relation("supersedes") == []

    # In the gray band [GRAY_LOW, UPDATE_THRESHOLD), bare "don't"/"not" does NOT supersede.
    unit_eng = _eng(tmp_path / "gray")
    r_base = unit_eng.remember("We use Postgres for billing.", scope="project:billing")
    base_mem = unit_eng.store.get_memory(r_base[0].memory_id)
    assert base_mem is not None
    base_vec = unit_eng.embedder.embed([base_mem.content])[0]
    gray_vec = _vector_at_sim(base_vec, 0.72)
    assert GRAY_LOW <= cosine(base_vec, gray_vec) < UPDATE_THRESHOLD

    cand = CandidateFact(
        type=MemoryType.FACT,
        content="We don't use Redis for billing.",
        scope="project:billing",
    )
    res = consolidate(
        unit_eng.store,
        cand,
        gray_vec,
        Provenance(agent="test", extractor="test", origin=Origin.USER_ASSERTED),
    )
    assert res.op == "ADD"
    assert unit_eng.store.get_memory(base_mem.id).status == Status.ACTIVE
    assert unit_eng.store.get_memory(res.memory_id).status == Status.ACTIVE
    assert unit_eng.store.edges_by_relation("supersedes") == []
    unit_eng.close()
    eng.close()


def test_restated_duplicate_still_noops(tmp_path):
    eng = _eng(tmp_path)
    r1 = eng.remember("We use Postgres for billing.", scope="project:billing")
    r2 = eng.remember("We use Postgres for billing.", scope="project:billing")
    assert r1[0].op == "ADD"
    assert r2[0].op == "NOOP"
    assert r2[0].memory_id == r1[0].memory_id
    assert len(eng.list_memories(scope="project:billing")) == 1
    eng.close()


def test_history_of_shows_superseded_and_current(tmp_path):
    eng = _eng(tmp_path)
    eng.remember("We use Postgres for billing.", scope="project:billing")
    eng.remember("We now use MySQL for billing, no longer Postgres.", scope="project:billing")
    timeline = eng.history_of("billing")
    assert timeline["changes"] == 1
    assert len(timeline["transitions"]) == 1
    t = timeline["transitions"][0]
    assert "Postgres" in t["from"]
    assert "MySQL" in t["to"]
    assert len(timeline["current"]) == 1
    assert "MySQL" in timeline["current"][0]["content"]
    eng.close()


@pytest.mark.parametrize("backend", ["sql", "python", "numpy"])
def test_write_scope_is_exact_but_recall_inherits_global(tmp_path, monkeypatch, backend):
    from helix_core.stores import sqlite_store

    monkeypatch.setenv("HELIX_VEC_CACHE_MAX_BYTES", "0" if backend == "sql" else "10000000")
    if backend == "numpy":
        pytest.importorskip("numpy")
        monkeypatch.delenv("HELIX_DISABLE_NUMPY", raising=False)
        assert sqlite_store._load_numpy() is not None
    else:
        monkeypatch.setattr(sqlite_store, "_load_numpy", lambda: None)
    eng = _eng(tmp_path)
    try:
        text = "We use Postgres for billing."
        scope = "project:billing"
        shared = eng.remember(text)[0].memory_id
        original = eng.store.get_memory(shared)
        local = eng.remember(text, scope=scope)[0]
        assert local.op == "ADD" and local.memory_id != shared
        assert eng.remember(text, scope=scope)[0].op == "NOOP"
        changed = eng.remember("We now use MySQL for billing, no longer Postgres.", scope=scope)[0]
        assert changed.op == "SUPERSEDE"
        assert eng.store.get_memory(local.memory_id).status == Status.SUPERSEDED
        assert eng.store.get_memory(shared) == original
        visible = {h.memory.id for h in eng.recall("billing", scope=scope)}
        assert {shared, changed.memory_id} <= visible
    finally:
        eng.close()


def test_shorter_update_keeps_vector_for_retained_text(tmp_path):
    eng = _eng(tmp_path)
    try:
        content = "We use Postgres for the billing service in production."
        mid = eng.remember(content)[0].memory_id
        original = eng.store.get_memory(mid)
        vec = eng.embedder.embed([original.content])[0]
        candidate = CandidateFact(type=original.type, scope=original.scope, content="Shorter fact")
        with eng.store.tx():
            result = consolidate(
                eng.store, candidate, _vector_at_sim(vec, 0.9), Provenance(agent="test")
            )
        assert result.op == "UPDATE"
        assert eng.store.get_memory(mid).content == original.content
        assert eng.store.vector_search(vec, 1)[0][1] == pytest.approx(1.0)
    finally:
        eng.close()
