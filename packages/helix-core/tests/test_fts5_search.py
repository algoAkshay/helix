"""Regression tests for FTS5 keyword search syntax, sanitization, and fallback (Part 2)."""

from __future__ import annotations

from pathlib import Path

import pytest

from helix_core.models import Memory, MemoryType, Status
from helix_core.stores.sqlite_store import SqliteStore


def _seed_fts_store(tmp_path: Path) -> SqliteStore:
    s = SqliteStore(tmp_path / "fts.db")
    docs = [
        ("m_svc", "project:alpha", Status.ACTIVE, "Service-0001 handles billing via postgres"),
        (
            "m_col",
            "global",
            Status.ACTIVE,
            "Endpoint project:billing runs at http://localhost:8080",
        ),
        ("m_q", "global", Status.ACTIVE, 'Use "postgres" instead of sqlite; it\'s fast'),
        ("m_par", "global", Status.ACTIVE, "Call func(a, b) for shard routing (primary)"),
        ("m_wild", "global", Status.ACTIVE, "Wildcard post* pattern and sql? lookup"),
        ("m_kw", "global", Status.ACTIVE, "Cache not enabled or near redis and kafka"),
        ("m_uni", "global", Status.ACTIVE, "Deployed café résumé gateway in 東京 cluster"),
        ("m_sup", "project:alpha", Status.SUPERSEDED, "Service-0001 old legacy mysql backend"),
    ]
    with s.tx():
        for mid, scope, st, text in docs:
            s.upsert_memory(
                Memory(id=mid, type=MemoryType.FACT, content=text, scope=scope, status=st)
            )
    return s


@pytest.mark.parametrize(
    ("query", "expected_id"),
    [
        ("Service-0001", "m_svc"),
        ("project:billing", "m_col"),
        ('use "postgres"', "m_q"),
        ("func(a, b)", "m_par"),
        ("post*", "m_wild"),
        ("sql?", "m_wild"),
        ("not near and or", "m_kw"),
        ("AND OR NOT NEAR", "m_kw"),
        ("café", "m_uni"),
        ("東京", "m_uni"),
    ],
)
def test_fts5_handles_special_syntax_and_reserved_words_without_fallback(
    tmp_path: Path, query: str, expected_id: str
) -> None:
    s = _seed_fts_store(tmp_path)
    try:
        assert s.fts is True
        hits = s.keyword_search(query, k=5)
        assert s._fts_fallbacks == 0
        assert s._fts_queries == 1
        assert any(mid == expected_id for mid, _ in hits), (query, hits)
    finally:
        s.close()


@pytest.mark.parametrize("query", ["", "   \t\n", "---:::***()[]\"'"])
def test_fts5_empty_and_punctuation_only_queries_never_raise(tmp_path: Path, query: str) -> None:
    s = _seed_fts_store(tmp_path)
    try:
        assert s.keyword_search(query, k=5) == []
        assert s._fts_fallbacks == 0
    finally:
        s.close()


def test_fts5_consistent_with_like_on_simple_queries_and_filters_status_scope(
    tmp_path: Path,
) -> None:
    s = _seed_fts_store(tmp_path)
    try:
        for query in ("postgres billing", "redis kafka", "legacy mysql"):
            fts_hits = s.keyword_search(query, k=10)
            like_hits = s._like_search(query, k=10, scope=None)
            assert s._fts_fallbacks == 0
            assert {mid for mid, _ in fts_hits} == {mid for mid, _ in like_hits}

        # Superseded row is removed from memories_fts by _sync_fts on supersession,
        # so keyword_search excludes it regardless of statuses filter.
        assert all(mid != "m_sup" for mid, _ in s.keyword_search("legacy", k=5))
        sup_hits = s.keyword_search(
            "legacy", k=5, scope="project:alpha", statuses=("active", "superseded")
        )
        assert all(mid != "m_sup" for mid, _ in sup_hits)
        assert s._fts_fallbacks == 0
    finally:
        s.close()


def test_fts5_retrieval_quality_sanity_report() -> None:
    """Verify the 42-fact / 30-query FTS5 vs LIKE sanity evaluation runs with zero fallbacks."""
    import importlib.util

    script = Path(__file__).resolve().parents[3] / "tools" / "eval_fts5_sanity.py"
    spec = importlib.util.spec_from_file_location("eval_fts5_sanity", script)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    res = mod.run_fts5_quality_sanity(k=5)
    assert res["n_facts"] == 42
    assert res["n_scopes"] == 3
    assert res["n_queries"] == 30
    assert res["fts_queries"] == 30
    assert res["fts_fallbacks"] == 0
    for key in ("keyword_fts5", "keyword_like", "vector_only", "hybrid_fts5", "hybrid_like"):
        metrics = res[key]
        assert 0.0 <= metrics["precision_at_5"] <= 1.0
        assert 0.0 <= metrics["recall_at_5"] <= 1.0
        assert 0.0 <= metrics["mrr"] <= 1.0
